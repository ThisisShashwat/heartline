"""The numbers of docs/model-card.md, regenerated: the evaluation of both baselines on the cohort
fixture's twelve subjects (four of each profile, three days each) with four folds, seed 0.

`render` returns the Markdown between the card's `evaluation` markers, and
`tests/detect/test_card.py` holds the card to it. When a change moves a number, the failure message
of that test prints the block the card should hold.
"""

from heartline.detect.checks import SHIFT_DAYS
from heartline.detect.dataset import Dataset
from heartline.detect.evaluate import Evaluation, evaluate

FOLDS = 4
SEED = 0


def _row(found: Evaluation) -> str:
    p = found.pooled
    cells = [found.kind, f"{p.sessions}", f"{p.roc_auc:.3f}", f"{p.pr_auc:.3f}"]
    cells += [f"{p.balanced_accuracy:.3f}", f"{p.brier:.3f}"]
    return "| " + " | ".join(cells) + " |"


def render(data: Dataset, shifted: Dataset) -> str:
    """Two tables: the pooled held-out metrics of each model, and the checks of the logistic one."""
    both = [
        evaluate(data, k, folds=FOLDS, seed=SEED, repeats=0, shifted=shifted)
        for k in ("logistic", "tree")
    ]
    head = ["model", "sessions", "ROC AUC", "PR AUC", "balanced accuracy", "Brier"]
    metrics = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *map(_row, both)]
    checks = ["| check | result | what it found |", "|---|---|---|"]
    for check in both[0].checks:
        checks.append(f"| {check.name.replace('_', ' ')} | {check.status} | {check.detail} |")
    return "\n".join([*metrics, "", *checks])


def shift_seconds() -> float:
    return SHIFT_DAYS * 86_400
