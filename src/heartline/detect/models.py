"""Fitting the two baseline models and saving them as JSON (backlog T085, docs/model-card.md).

A logistic regression (L2, balanced class weights) and a decision tree (depth 3, balanced, a leaf
holds at least five groups' worth of sessions) are fitted here with scikit-learn and then written
down as a `scoring.model.Model`: what scores a session is that file and `scoring.model.score`, in
pure Python, so what is evaluated is what is shipped and nobody needs scikit-learn or a pickle to
run it.

Preprocessing is fitted on the rows the model is fitted on and nothing else. A missing feature gets
the median of those rows and, when it was ever missing in them, a column that says so. A logistic
model also standardises (mean and population standard deviation, a constant feature has scale 1);
a tree reads the values in their own units so that its rules can be read.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier

from heartline.detect.dataset import Dataset, require_no_identity
from heartline.features.groups import prompt, source, timeofday
from heartline.scoring.model import STATUS, Feature, Model, Node, Trained

Kind = Literal["logistic", "tree"]
TREE_DEPTH = 3
LEAF_GROUPS = 5  # a leaf holds at least this many groups' worth of sessions
SOLVER_ITERATIONS = 1000

_SETUP = (
    "a worker's own setup fixes it: the model, the plugin and the prompt decide what is reported"
)
_TOOL = (
    "added in phase 3 and left out by T115: it says which tool sent the rows, and a person "
    "prompting the same tool looks the same; a model fitted on invented data that reads it scores "
    "the real account's ordinary Claude Code work as more autonomous and tells the agent fleet from it "
    "less well (docs/signals.md), so the `source_features` check reports what it would add"
)
_LAUNCH = (
    "added in phase 3 and left out by T115: per session at 900 s it counts the workers an "
    "scheduler relaunched in a row, which is how this agent fleet launches them, and the autonomous "
    "side of the labelled data is this agent fleet, so a model that read it would learn the agent fleet"
)
_RATE = (
    "added in phase 3 and read from T115: how often someone prompts is behaviour and not setup; "
    "per session at 900 s it joins every Claude session that shares the hours, so a Claude "
    "session's own rate is what the `sparse_prompts` flag reads"
)
EXCLUDED: dict[str, str] = {
    **{
        feature.name: (
            "time of day is a proxy for where a person lives, and a detector that keys on night "
            "hours flags students in other time zones"
        )
        for feature in timeofday.FEATURES
    },
    "prompt_count": "a worker launched with one prompt has a count of 1 by construction",
    "first_prompt_offset_s": (
        "a worker launched with one prompt has its prompt in the first heartbeat"
    ),
    "ai_line_changes_sum": f"{_SETUP}, and so the lines the AI changed",
    "human_line_changes_sum": f"{_SETUP}, and so the lines a human changed",
    "ai_input_tokens_sum": f"{_SETUP}, and so the input tokens",
    "ai_output_tokens_sum": f"{_SETUP}, and so the output tokens",
    **{feature.name: _TOOL for feature in source.FEATURES},
    "agent_sessions": _LAUNCH,
}
"""The features the default set leaves out, each with why. `--features all` puts them back."""
READ: dict[str, str] = {
    "prompts_per_credited_hour": _RATE,
    "prompts_per_agent_session": _RATE,
}
"""The features phase 3 added that the default set reads, each with why (T115). Every phase 3
feature is in `READ` or in `EXCLUDED`, never both."""
PHASE3 = (*(feature.name for feature in source.FEATURES), *prompt.CADENCE)
"""The features phase 3 added to the prompt and source groups, which T115 took up or left out."""


@dataclass(frozen=True)
class Fitted:
    """A model and the scikit-learn estimator it was written down from, so that the two can be
    compared: `matrix` is what the estimator reads for a table of the model's features."""

    model: Model
    estimator: LogisticRegression | DecisionTreeClassifier

    def matrix(self, values: np.ndarray) -> np.ndarray:
        """The estimator's input for `values`, sessions by the model's features, NaN for missing."""
        return design(self.model, values)


def feature_names(
    names: Sequence[str], choice: str = "default", drop: Iterable[str] = ()
) -> list[str]:
    """The features of `names` a model reads: `choice` is "default" (all but `EXCLUDED`) or "all",
    and `drop` takes more out (an ablation). Raises ValueError for another choice, a name that is
    not one of `names` and a set left with no feature."""
    if choice not in ("default", "all"):
        raise ValueError(f"the feature set is 'default' or 'all', not {choice!r}")
    dropped = set(drop)
    unknown = sorted(dropped - set(names))
    if unknown:
        raise ValueError(f"cannot drop features the table does not have: {', '.join(unknown)}")
    kept = [n for n in names if n not in dropped and (choice == "all" or n not in EXCLUDED)]
    if not kept:
        raise ValueError("the feature set is empty")
    return kept


def fit_model(
    data: Dataset,
    kind: Kind,
    positive: str,
    group: str = "subject",
    names: Sequence[str] | None = None,
    rows: Sequence[int] | None = None,
) -> Fitted:
    """A model of `kind` fitted on `rows` of `data` (all of them when None), telling the label
    `positive` from every other, over the features `names` (the default set when None). The
    groups of `group`, when the table has them, set the leaf size of a tree.

    Raises ValueError for a positive label the rows do not have, rows with no other label and
    features the table lacks.
    """
    names = feature_names(data.names) if names is None else list(names)
    require_no_identity(names)
    absent = sorted(set(names) - set(data.names))
    if absent:
        raise ValueError(f"the table lacks the features {', '.join(absent)}")
    chosen = np.arange(data.sessions) if rows is None else np.asarray(rows, dtype=int)
    labels = [data.labels[i] for i in chosen]
    if positive not in labels or all(label == positive for label in labels):
        found = sorted(set(labels))
        raise ValueError(f"the rows need {positive!r} and one other label at least, got {found}")
    values = data.values[np.ix_(chosen, [data.names.index(name) for name in names])]
    groups = {data.groups[group][i] for i in chosen} if group in data.groups else set()
    medians, indicators = _fit_missing(values, names)
    start = Model(
        kind=kind,
        status=STATUS,
        positive=positive,
        negative=", ".join(sorted(set(labels) - {positive})),
        features=[Feature(name=n, version=data.versions[data.names.index(n)]) for n in names],
        fingerprint=data.fingerprint,
        medians=medians,
        indicators=indicators,
        means=[0.0] * len(names) if kind == "logistic" else [],
        scales=[1.0] * len(names) if kind == "logistic" else [],
        coefficients=[0.0] * (len(names) + len(indicators)) if kind == "logistic" else [],
        nodes=[Node(probability=0.5, sessions=0)] if kind == "tree" else [],
        trained=Trained(
            sessions=len(labels),
            groups=len(groups),
            group_by=group,
            labels={label: labels.count(label) for label in sorted(set(labels))},
        ),
    )
    y = np.array([label == positive for label in labels], dtype=int)
    if kind == "logistic":
        return _fit_logistic(start, values, y)
    return _fit_tree(start, values, y, _leaf_size(len(labels), len(groups)))


def design(model: Model, values: np.ndarray) -> np.ndarray:
    """The columns of `model` for `values`, sessions by the model's features with NaN where a value
    is missing: a missing value becomes its median, a logistic model's values are standardised, and
    the indicator columns say which were missing."""
    filled = np.where(np.isnan(values), np.array(model.medians), values)
    if model.kind == "logistic":
        filled = (filled - np.array(model.means)) / np.array(model.scales)
    names = [f.name for f in model.features]
    flags = np.isnan(values[:, [names.index(name) for name in model.indicators]]).astype(float)
    return np.hstack([filled, flags])


def _fit_missing(values: np.ndarray, names: Sequence[str]) -> tuple[list[float], list[str]]:
    """The median of each column ignoring NaN (0 for a column with no value at all) and the names
    of the columns that have a NaN."""
    missing = np.isnan(values)
    medians = [
        float(np.median(values[~missing[:, n], n])) if (~missing[:, n]).any() else 0.0
        for n in range(values.shape[1])
    ]
    return medians, [names[n] for n in np.flatnonzero(missing.any(axis=0))]


def _fit_logistic(start: Model, values: np.ndarray, y: np.ndarray) -> Fitted:
    filled = np.where(np.isnan(values), np.array(start.medians), values)
    means, scales = filled.mean(axis=0), filled.std(axis=0)
    scales = np.where(scales > 0, scales, 1.0)
    standardised = start.model_copy(update={"means": means.tolist(), "scales": scales.tolist()})
    estimator = LogisticRegression(class_weight="balanced", max_iter=SOLVER_ITERATIONS)
    estimator.fit(design(standardised, values), y)
    model = standardised.model_copy(
        update={
            "coefficients": estimator.coef_[0].tolist(),
            "intercept": float(estimator.intercept_[0]),
        }
    )
    return Fitted(_checked(model), estimator)


def _fit_tree(start: Model, values: np.ndarray, y: np.ndarray, leaf: int) -> Fitted:
    estimator = DecisionTreeClassifier(
        max_depth=TREE_DEPTH, min_samples_leaf=leaf, class_weight="balanced", random_state=0
    )
    estimator.fit(design(start, values), y)
    model = start.model_copy(update={"nodes": _nodes(estimator, start.columns())})
    return Fitted(_checked(model), estimator)


def _checked(model: Model) -> Model:
    """`model` run through the validation that `model_copy` skips."""
    return Model.model_validate(model.model_dump(by_alias=True))


def _leaf_size(sessions: int, groups: int) -> int:
    """`LEAF_GROUPS` groups' worth of sessions, a group being the mean number of sessions in one
    (a table with no groups has a session for each)."""
    return max(1, LEAF_GROUPS * round(sessions / groups)) if groups else LEAF_GROUPS


def _nodes(estimator: DecisionTreeClassifier, columns: Sequence[str]) -> list[Node]:
    tree = estimator.tree_
    positive = list(estimator.classes_).index(1)
    nodes = []
    for n in range(tree.node_count):
        counts = tree.value[n][0]
        leaf = tree.children_left[n] == -1
        nodes.append(
            Node(
                column=None if leaf else columns[tree.feature[n]],
                threshold=None if leaf else float(tree.threshold[n]),
                left=None if leaf else int(tree.children_left[n]),
                right=None if leaf else int(tree.children_right[n]),
                probability=float(counts[positive] / counts.sum()),
                sessions=int(tree.n_node_samples[n]),
            )
        )
    return nodes
