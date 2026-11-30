"""Evaluating a baseline on groups it has not seen (backlog T086, docs/model-card.md).

Every number here comes from sessions that were not in the model's training: the folds are whole
groups (`detect.split.grouped_folds`) and the model is refitted on each fold's training sessions
alone, medians and standardisation included. The sessions are scored with the pure Python
`scoring.model.score`, the function a shipped model file is run with, so what is measured is what is
shipped; scikit-learn is only used to fit and to compute the metrics. The threshold that turns a
score into a label is chosen on the training sessions of the fold, never on the test ones.

A score is only as good as the labels it was fitted against, and the result says so first.
"""

import numpy as np
from pydantic import BaseModel, ConfigDict
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    roc_auc_score,
    roc_curve,
)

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
