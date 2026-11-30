"""The numbers of docs/model-card.md, regenerated: the evaluation of both baselines on the cohort
fixture's twelve subjects (four of each profile, three days each) with four folds, seed 0.

`render` returns the Markdown between the card's `evaluation` markers, and
`tests/detect/test_card.py` holds the card to it. When a change moves a number, the failure message
of that test prints the block the card should hold.
"""

from heartline.detect.checks import SHIFT_DAYS, SOURCE
from heartline.detect.dataset import Dataset
from heartline.detect.evaluate import Evaluation, evaluate
from heartline.detect.models import READ, feature_names

FOLDS = 4
SEED = 0


def _row(label: str, found: Evaluation) -> str:
    p = found.pooled
    cells = [label, f"{p.sessions}", f"{p.roc_auc:.3f}", f"{p.pr_auc:.3f}"]
    cells += [f"{p.balanced_accuracy:.3f}", f"{p.brier:.3f}"]
    return "| " + " | ".join(cells) + " |"


def feature_sets(data: Dataset) -> dict[str, list[str]]:
    """The sets the second table scores, each of the logistic model: the default set, with the
    features phase 3 added taken out and put in, and what each group of them reads alone."""
    default = feature_names(data.names)
    return {
        f"the default set ({len(default)} features)": default,
        f"without the {len(READ)} prompt rates": [n for n in default if n not in READ],
        f"with the {len(SOURCE)} source features": [*default, *SOURCE],
        f"the {len(SOURCE)} source features alone": list(SOURCE),
        f"the {len(READ)} prompt rates alone": list(READ),
    }


def _table(head: list[str], rows: list[str]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *rows]


def render(data: Dataset, shifted: Dataset) -> str:
    """Three tables: the pooled held-out metrics of each model, the logistic model on the sets of
    features of `feature_sets`, and the checks of the logistic one."""
    both = [
        evaluate(data, k, folds=FOLDS, seed=SEED, repeats=0, shifted=shifted)
        for k in ("logistic", "tree")
    ]
    head = ["sessions", "ROC AUC", "PR AUC", "balanced accuracy", "Brier"]
    metrics = _table(["model", *head], [_row(found.kind, found) for found in both])
    sets = [
        _row(
            label,
            evaluate(
                data, "logistic", folds=FOLDS, seed=SEED, repeats=0, names=names, checks=False
            ),
        )
        for label, names in feature_sets(data).items()
    ]
    ablations = _table(["logistic model on", *head], sets)
    checks = _table(
        ["check", "result", "what it found"],
        [
            f"| {check.name.replace('_', ' ')} | {check.status} | {check.detail} |"
            for check in both[0].checks
        ],
    )
    return "\n".join([*metrics, "", *ablations, "", *checks])


def shift_seconds() -> float:
    return SHIFT_DAYS * 86_400
