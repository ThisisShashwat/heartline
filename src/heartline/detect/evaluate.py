"""Evaluating a baseline on groups it has not seen (backlog T086, docs/model-card.md).

Every number here comes from sessions that were not in the model's training: the folds are whole
groups (`detect.split.grouped_folds`) and the model is refitted on each fold's training sessions
alone, medians and standardisation included. The sessions are scored with the pure Python
`scoring.model.score`, the function a shipped model file is run with, so what is measured is what is
shipped; scikit-learn is only used to fit and to compute the metrics. The threshold that turns a
score into a label is chosen on the training sessions of the fold, never on the test ones.

A score is only as good as the labels it was fitted against, and the result says so first.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    roc_auc_score,
    roc_curve,
)

from heartline.detect.checks import (
    SHUFFLES,
    Check,
    Scorer,
    construction_features,
    group_overlap,
    identity_columns,
    label_shuffle,
    source_features,
    time_of_day,
    time_shift,
)
from heartline.detect.dataset import Dataset
from heartline.detect.models import Kind, feature_names, fit_model
from heartline.detect.split import Fold, grouped_folds
from heartline.scoring.model import Model, score

SCHEMA = "heartline.evaluation/1"
BINS = 10  # the reliability table's equal-width bins of the score
LABELS_CAVEAT = "A score is only as good as the labels it was fitted against."


class Metrics(BaseModel):
    """The numbers for one set of test sessions: a fold's or all of them pooled. A metric that
    needs both labels in the set is None when the set has one."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sessions: int
    positives: int
    roc_auc: float | None
    pr_auc: float | None  # average precision: the area under the precision-recall curve
    balanced_accuracy: float | None  # at the fold's own threshold
    brier: float


class ReliabilityBin(BaseModel):
    """The sessions whose score is in `[low, high)` (the last bin also holds 1): how many, what the
    model said on average and the share that really were positive."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    low: float
    high: float
    sessions: int
    mean_predicted: float | None
    observed: float | None


def metrics(y: np.ndarray, scores: np.ndarray, threshold: float) -> Metrics:
    """`y` is 1 for the positive label, `scores` the probability of it and `threshold` the score at
    or above which a session is called positive."""
    both = 0 < int(y.sum()) < len(y)
    called = (scores >= threshold).astype(int)
    return Metrics(
        sessions=len(y),
        positives=int(y.sum()),
        roc_auc=float(roc_auc_score(y, scores)) if both else None,
        pr_auc=float(average_precision_score(y, scores)) if y.sum() else None,
        balanced_accuracy=float(balanced_accuracy_score(y, called)) if both else None,
        brier=float(brier_score_loss(y, scores)),
    )


def reliability(y: np.ndarray, scores: np.ndarray, bins: int = BINS) -> list[ReliabilityBin]:
    """`bins` equal-width bins of the score from 0 to 1, empty ones included, so the counts add up
    to the number of sessions."""
    which = np.minimum(np.floor(scores * bins).astype(int), bins - 1)
    table = []
    for n in range(bins):
        here = which == n
        count = int(here.sum())
        table.append(
            ReliabilityBin(
                low=n / bins,
                high=(n + 1) / bins,
                sessions=count,
                mean_predicted=float(scores[here].mean()) if count else None,
                observed=float(y[here].mean()) if count else None,
            )
        )
    return table


def choose_threshold(y: np.ndarray, scores: np.ndarray) -> float:
    """The score at or above which a session is called positive, the one that maximises balanced
    accuracy (the true positive rate less the false positive rate) over `y` and `scores`, and the
    highest of them on a tie. Meant for training sessions; 0.5 when `y` has one label only, since
    there is nothing to separate."""
    if not 0 < int(y.sum()) < len(y):
        return 0.5
    false_positive, true_positive, thresholds = roc_curve(y, scores)
    best = int(np.argmax(np.round(true_positive - false_positive, 12)))  # a tie is not noise
    return float(min(thresholds[best], 1.0))


class FoldResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    fold: int  # from 1
    threshold: float  # chosen on this fold's training sessions
    train_groups: int
    test_groups: int
    metrics: Metrics  # on this fold's test sessions, at `threshold`


class Coefficient(BaseModel):
    """A logistic model's coefficient of one column. The features are standardised, so the sizes
    compare with each other; an indicator column (`x is missing`) is 0 or 1."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    column: str
    value: float


class Importance(BaseModel):
    """How much shuffling one feature among the held-out sessions lowers the ROC AUC, on average
    over the folds and the shuffles. Near 0 means the model does not use it, or its neighbours say
    the same."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    feature: str
    drop: float


class Evaluation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    schema_: Literal["heartline.evaluation/1"] = Field(default=SCHEMA, alias="schema")
    caveat: str = LABELS_CAVEAT
    status: str  # of the model: a baseline trained on invented data is a placeholder
    kind: Literal["logistic", "tree"]
    positive: str
    negative: str
    group_by: str
    folds: int
    seed: int
    features: list[str]
    sessions: int
    sessions_per_label: dict[str, int]
    groups_per_label: dict[str, int]
    fold_results: list[FoldResult]
    pooled: Metrics  # every session once, each from the fold that held it out
    reliability: list[ReliabilityBin]  # of the pooled scores
    coefficients: list[Coefficient]  # logistic only, of a model fitted on every session
    importance: list[Importance]  # most important first
    checks: list[Check] = []  # the leakage and sanity checks of `detect.checks`


def evaluate(
    data: Dataset,
    kind: Kind,
    positive: str = "autonomous",
    group: str = "subject",
    folds: int = 5,
    names: Sequence[str] | None = None,
    seed: int = 0,
    repeats: int = 3,
    shuffles: int = SHUFFLES,
    shifted: Dataset | None = None,
    checks: bool = True,
) -> Evaluation:
    """The held-out performance of a `kind` model telling `positive` from every other label.

    `group` is the column whose groups are kept whole ("subject" or "run_id"), `folds` the number of
    them, `names` the features (the default set when None), `seed` the folds' and the shuffles', and
    `repeats` how many times each feature is shuffled per fold for its importance (0 skips it).

    The checks of `detect.checks` come with the result: `shuffles` is how many times the labels are
    dealt out again (0 skips that check), `shifted` the table recomputed four weeks later (without
    it the time shift is skipped) and `checks=False` skips every check that evaluates again. An
    identity column as a feature and a group on both sides of a fold stop the evaluation with a
    `LeakageError`. Raises ValueError for what `grouped_folds`, `fit_model` and `feature_names`
    refuse.
    """
    names = feature_names(data.names) if names is None else list(names)
    identity = identity_columns(names)
    groups = data.by_group(group)
    plan = grouped_folds(groups, folds, seed)
    overlap = group_overlap(plan, groups)
    held = _fold_loop(data, kind, positive, group, plan, names, seed, repeats)
    pooled = _pooled(held.y, held.p, held.thresholds)
    final = fit_model(data, kind, positive, group, names).model
    if checks:
        auc = scorer(kind, positive, group, folds, seed)
        done = [
            label_shuffle(data, group, names, auc, pooled.roc_auc, shuffles, seed),
            overlap,
            construction_features(data, names, auc),
            time_of_day(data, names, auc),
            source_features(data, names, auc),
            identity,
            time_shift(data, shifted, names),
        ]
    else:
        done = [overlap, identity]  # these two stop the evaluation, so they always run
    return Evaluation(
        status=final.status,
        kind=kind,
        positive=positive,
        negative=final.negative,
        group_by=group,
        folds=folds,
        seed=seed,
        features=names,
        sessions=data.sessions,
        sessions_per_label=dict(sorted(Counter(data.labels).items())),
        groups_per_label=dict(sorted(Counter(g.label for g in groups.values()).items())),
        fold_results=held.results,
        pooled=pooled,
        reliability=reliability(held.y, held.p),
        coefficients=_coefficients(final),
        importance=_ranked(held.shuffled),
        checks=done,
    )


def scorer(kind: Kind, positive: str, group: str, folds: int, seed: int) -> Scorer:
    """The pooled held-out ROC AUC of `evaluate`'s own settings over any table and feature set,
    which is what each check asks again with other labels or other features."""

    def auc(data: Dataset, names: Sequence[str]) -> float | None:
        plan = grouped_folds(data.by_group(group), folds, seed)
        held = _fold_loop(data, kind, positive, group, plan, list(names), seed, 0)
        return _pooled(held.y, held.p, held.thresholds).roc_auc

    return auc


@dataclass(frozen=True)
class _Held:
    """What the folds left: each fold's result and, over every held-out session once, the label,
    the score, the threshold of the session's own fold and the importance drops."""

    results: list[FoldResult]
    y: np.ndarray
    p: np.ndarray
    thresholds: np.ndarray
    shuffled: dict[str, list[float]]


def _fold_loop(
    data: Dataset,
    kind: Kind,
    positive: str,
    group: str,
    plan: Sequence[Fold],
    names: list[str],
    seed: int,
    repeats: int,
) -> _Held:
    members = _members(data, group)
    y = np.array([label == positive for label in data.labels], dtype=int)
    results, pooled_y, pooled_p, pooled_called = [], [], [], []
    shuffled: dict[str, list[float]] = {name: [] for name in names}
    for number, fold in enumerate(plan, start=1):
        train, test = _rows(members, fold.train), _rows(members, fold.test)
        model = fit_model(data, kind, positive, group, names, rows=train).model
        threshold = choose_threshold(y[train], _scores(model, data, train))
        test_scores = _scores(model, data, test)
        results.append(
            FoldResult(
                fold=number,
                threshold=threshold,
                train_groups=len(fold.train),
                test_groups=len(fold.test),
                metrics=metrics(y[test], test_scores, threshold),
            )
        )
        pooled_y.append(y[test])
        pooled_p.append(test_scores)
        pooled_called.append(np.full(len(test), threshold))
        for name, drops in _importance(model, data, test, y[test], seed, number, repeats).items():
            shuffled[name] += drops
    return _Held(
        results,
        np.concatenate(pooled_y),
        np.concatenate(pooled_p),
        np.concatenate(pooled_called),
        shuffled,
    )


def _members(data: Dataset, group: str) -> dict[str, list[int]]:
    """The sessions of each group, as row numbers in the table."""
    members: dict[str, list[int]] = {}
    for row, name in enumerate(data.groups[group]):
        members.setdefault(name, []).append(row)
    return members


def _rows(members: dict[str, list[int]], names: Sequence[str]) -> list[int]:
    return sorted(row for name in names for row in members[name])


def _scores(model: Model, data: Dataset, rows: Sequence[int], values: np.ndarray | None = None):
    """The pure Python score of each of `rows` (or of the matrix `values` laid out as the table's,
    for a shuffle), which is what a shipped model file gives."""
    matrix = data.values[rows] if values is None else values
    columns = {f.name: data.names.index(f.name) for f in model.features}
    return np.array(
        [
            score(
                model, {n: None if np.isnan(v := row[i]) else float(v) for n, i in columns.items()}
            )
            for row in matrix
        ]
    )


def _pooled(y: np.ndarray, p: np.ndarray, thresholds: np.ndarray) -> Metrics:
    """Pooled metrics, where each session is called positive at the threshold of its own fold."""
    both = 0 < int(y.sum()) < len(y)
    called = (p >= thresholds).astype(int)
    return Metrics(
        sessions=len(y),
        positives=int(y.sum()),
        roc_auc=float(roc_auc_score(y, p)) if both else None,
        pr_auc=float(average_precision_score(y, p)) if y.sum() else None,
        balanced_accuracy=float(balanced_accuracy_score(y, called)) if both else None,
        brier=float(brier_score_loss(y, p)),
    )


def _importance(
    model: Model,
    data: Dataset,
    test: Sequence[int],
    y: np.ndarray,
    seed: int,
    fold: int,
    repeats: int,
) -> dict[str, list[float]]:
    """For each feature, the fall in ROC AUC on the held-out sessions when its column is shuffled
    among them, once per repeat. Nothing when the test set has one label (no AUC) or no repeats."""
    if not repeats or not 0 < int(y.sum()) < len(y):
        return {}
    values = data.values[test]
    base = roc_auc_score(y, _scores(model, data, test, values))
    drops: dict[str, list[float]] = {}
    for column, feature in enumerate(f.name for f in model.features):
        index = data.names.index(feature)
        for repeat in range(repeats):
            shuffled = values.copy()
            order = np.random.default_rng([seed, fold, column, repeat]).permutation(len(values))
            shuffled[:, index] = values[order, index]
            drop = base - roc_auc_score(y, _scores(model, data, test, shuffled))
            drops.setdefault(feature, []).append(float(drop))
    return drops


def _ranked(drops: dict[str, list[float]]) -> list[Importance]:
    found = [Importance(feature=name, drop=float(np.mean(d))) for name, d in drops.items() if d]
    return sorted(found, key=lambda item: (-item.drop, item.feature))


def _coefficients(model: Model) -> list[Coefficient]:
    if model.kind != "logistic":
        return []
    return [
        Coefficient(column=c, value=v)
        for c, v in zip(model.columns(), model.coefficients, strict=True)
    ]


def to_markdown(found: Evaluation) -> str:
    """The evaluation as Markdown. It opens with the size of the table, the groups of each label
    and the sentence that a score is only as good as its labels, before any number of the model's.
    """
    parts = [
        f"# Evaluation of the {found.kind} baseline",
        found.caveat,
        _opening(found),
        found.status,
        _section(
            "Pooled test sessions", _table(METRIC_HEADERS, [_metric_row("all folds", found.pooled)])
        ),
        _section("Checks", _check_table(found.checks)),
        _section("Folds", _fold_table(found.fold_results)),
        _section("Reliability", _reliability_table(found.reliability)),
    ]
    if found.coefficients:
        parts.append(_section("Coefficients", _coefficient_table(found.coefficients)))
    if found.importance:
        heading = "Permutation importance on the held-out sessions"
        parts.append(_section(heading, _importance_table(found.importance)))
    return "\n\n".join(parts) + "\n"


def _section(heading: str, body: str) -> str:
    return f"## {heading}\n\n{body}"


def _opening(found: Evaluation) -> str:
    labels = ", ".join(
        f"{label}: {found.groups_per_label[label]} groups and {sessions} sessions"
        for label, sessions in found.sessions_per_label.items()
    )
    return (
        f"The table has {found.sessions} sessions in {sum(found.groups_per_label.values())} "
        f"groups (one group is one {found.group_by}) ({labels}). Every number below is from "
        f"sessions of groups the model was not fitted on: {found.folds} folds, seed {found.seed}, "
        f"the model refitted on each fold's training sessions, the threshold chosen on those and "
        f"never on the test sessions. The model tells `{found.positive}` from "
        f"`{found.negative}`."
    )


METRIC_HEADERS = ["", "sessions", "positive", "ROC AUC", "PR AUC", "balanced accuracy", "Brier"]


def _number(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def _table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    return "\n".join([*lines, *("| " + " | ".join(row) + " |" for row in rows)])


def _metric_row(name: str, m: Metrics) -> list[str]:
    scores = [m.roc_auc, m.pr_auc, m.balanced_accuracy, m.brier]
    return [name, str(m.sessions), str(m.positives), *map(_number, scores)]


def _check_table(checks: list[Check]) -> str:
    """Every check with its result: a `fail` is a finding the reader must look at before trusting
    a number above, and a check not run says so."""
    if not checks:
        return "No check was run."
    rows = [[c.name.replace("_", " "), c.status, c.detail] for c in checks]
    return _table(["check", "result", "what it found"], rows)


def _fold_table(results: list[FoldResult]) -> str:
    headers = ["fold", "threshold", "train groups", "test groups", *METRIC_HEADERS[1:]]
    rows = [
        [
            str(r.fold),
            _number(r.threshold),
            str(r.train_groups),
            str(r.test_groups),
            *_metric_row("", r.metrics)[1:],
        ]
        for r in results
    ]
    return _table(headers, rows)


def _reliability_table(bins: list[ReliabilityBin]) -> str:
    rows = [
        [
            f"{b.low:.1f}",
            f"{b.high:.1f}",
            str(b.sessions),
            _number(b.mean_predicted),
            _number(b.observed),
        ]
        for b in bins
    ]
    return _table(["score from", "to", "sessions", "mean score", "share positive"], rows)


def _coefficient_table(coefficients: list[Coefficient]) -> str:
    ranked = sorted(coefficients, key=lambda c: -abs(c.value))
    return _table(["column", "coefficient"], [[f"`{c.column}`", f"{c.value:+.3f}"] for c in ranked])


def _importance_table(importance: list[Importance]) -> str:
    rows = [[f"`{i.feature}`", f"{i.drop:+.4f}"] for i in importance]
    return _table(["feature", "fall in ROC AUC when shuffled"], rows)
