"""The metrics, the reliability table and the threshold of the evaluation (backlog T086).

The worked example: six sessions, three positive.

    y        0    0     1     1    1    0
    score  0.10 0.40  0.35  0.80 0.70 0.20

ROC AUC counts the positive-negative pairs the score orders right: the positives 0.35, 0.80 and
0.70 against the negatives 0.10, 0.40 and 0.20 are 2 + 3 + 3 = 8 of 9 pairs, 8/9. Average
precision walks the scores down: 0.80 (1 of 1), 0.70 (2 of 2), 0.40 (negative), 0.35 (3 of 4) is
(1 + 1 + 3/4) / 3 = 11/12. At a threshold of 0.5 the sessions called positive are 0.80 and 0.70:
a true positive rate of 2/3 and a true negative rate of 3/3 give a balanced accuracy of 5/6. The
Brier score is the mean of the squared errors 0.01, 0.16, 0.4225, 0.04, 0.09 and 0.04: 0.7625/6.
"""

import numpy as np
import pytest
from sklearn import metrics as sk

from heartline.detect.evaluate import BINS, choose_threshold, metrics, reliability

Y = np.array([0, 0, 1, 1, 1, 0])
P = np.array([0.10, 0.40, 0.35, 0.80, 0.70, 0.20])


def test_the_worked_example_by_hand():
    found = metrics(Y, P, 0.5)
    assert (found.sessions, found.positives) == (6, 3)
    assert found.roc_auc == pytest.approx(8 / 9)
    assert found.pr_auc == pytest.approx(11 / 12)
    assert found.balanced_accuracy == pytest.approx(5 / 6)
    assert found.brier == pytest.approx(0.7625 / 6)


def test_the_worked_example_equals_scikit_learn_s_own():
    found = metrics(Y, P, 0.5)
    called = (P >= 0.5).astype(int)
    assert found.roc_auc == sk.roc_auc_score(Y, P)
    assert found.pr_auc == sk.average_precision_score(Y, P)
    assert found.balanced_accuracy == sk.balanced_accuracy_score(Y, called)
    assert found.brier == sk.brier_score_loss(Y, P)


def test_a_set_with_one_label_has_no_auc_or_balanced_accuracy():
    only_negative = metrics(np.zeros(4, dtype=int), np.array([0.1, 0.2, 0.3, 0.4]), 0.5)
    assert (only_negative.roc_auc, only_negative.pr_auc, only_negative.balanced_accuracy) == (
        None,
        None,
        None,
    )
    assert only_negative.brier == pytest.approx((0.01 + 0.04 + 0.09 + 0.16) / 4)
    only_positive = metrics(np.ones(3, dtype=int), np.array([0.9, 0.8, 0.7]), 0.5)
    assert (only_positive.roc_auc, only_positive.balanced_accuracy) == (None, None)
    assert only_positive.pr_auc == 1.0


def test_the_reliability_bins_hold_every_session_once():
    table = reliability(Y, P)
    assert len(table) == BINS
    assert sum(b.sessions for b in table) == len(Y)
    assert [(b.low, b.high) for b in table][:2] == [(0.0, 0.1), (0.1, 0.2)]
    assert table[-1].high == 1.0


def test_the_reliability_bins_by_hand():
    # 0.10 and 0.20 are the lower edges of bins 1 and 2 ([low, high)), 0.35 is in bin 3, 0.40 in
    # bin 4, 0.70 in bin 7 and 0.80 in bin 8.
    table = {round(b.low, 1): b for b in reliability(Y, P)}
    assert [(low, table[low].sessions, table[low].observed) for low in (0.1, 0.2, 0.3, 0.4)] == [
        (0.1, 1, 0.0),
        (0.2, 1, 0.0),
        (0.3, 1, 1.0),
        (0.4, 1, 0.0),
    ]
    assert (table[0.7].sessions, table[0.7].mean_predicted, table[0.7].observed) == (1, 0.7, 1.0)
    assert (table[0.0].sessions, table[0.0].mean_predicted, table[0.0].observed) == (
        0,
        None,
        None,
    )


def test_a_score_of_exactly_one_is_in_the_last_bin():
    table = reliability(np.array([1, 0]), np.array([1.0, 0.0]))
    assert (table[0].sessions, table[-1].sessions) == (1, 1)
    assert sum(b.sessions for b in table) == 2


def test_the_threshold_maximises_balanced_accuracy_on_the_scores_it_is_given():
    # Calling 0.35 and up positive gets 3 of 3 positives and 2 of 3 negatives (0.40 is wrong), and
    # 0.70 and up gets 2 of 3 and 3 of 3: both are 5/6, and the higher threshold wins the tie.
    assert choose_threshold(Y, P) == pytest.approx(0.70)
    best = metrics(Y, P, choose_threshold(Y, P)).balanced_accuracy
    for other in (0.15, 0.3, 0.5, 0.75, 0.9):
        assert metrics(Y, P, other).balanced_accuracy <= best + 1e-12


def test_a_separable_set_is_split_between_its_classes():
    y = np.array([0, 0, 0, 1, 1, 1])
    p = np.array([0.1, 0.2, 0.3, 0.7, 0.8, 0.9])
    threshold = choose_threshold(y, p)
    assert 0.3 < threshold <= 0.7
    assert metrics(y, p, threshold).balanced_accuracy == 1.0


def test_a_set_with_one_label_has_the_default_threshold():
    assert choose_threshold(np.zeros(3, dtype=int), np.array([0.1, 0.2, 0.3])) == 0.5
