"""`detect.evaluate.evaluate` on tables built for the questions it has to answer (backlog T086).

The tables are made here and are synthetic: groups of sessions with a feature that carries the label
and one that does not, or no feature that carries it.
"""

import numpy as np
import pytest

from heartline.detect.evaluate import Evaluation, choose_threshold, evaluate
from heartline.detect.models import fit_model
from heartline.detect.split import grouped_folds
from heartline.scoring.model import score
from synthetic_tables import table


@pytest.mark.parametrize("kind", ["logistic", "tree"])
def test_a_table_where_a_feature_is_the_label_gives_an_auc_of_one(kind):
    found = evaluate(table(True), kind, folds=5, repeats=2)
    assert found.pooled.roc_auc == 1.0
    # The ranking is perfect, but the threshold comes from the training sessions: a held-out session
    # just past the lowest positive the model saw is called negative, so this is a little under 1.
    assert found.pooled.balanced_accuracy > 0.95
    assert all(f.metrics.roc_auc == 1.0 for f in found.fold_results)
    assert found.pooled.brier < 0.1


def test_the_feature_that_is_the_label_is_the_important_one():
    found = evaluate(table(True), "logistic", folds=5, repeats=3)
    assert found.importance[0].feature == "signal"
    by_name = {i.feature: i.drop for i in found.importance}
    assert by_name["signal"] > 0.3  # shuffling the signal breaks the ranking
    assert abs(by_name["noise"]) < 0.02  # the model does not read it
    by_column = {c.column: c.value for c in found.coefficients}
    assert abs(by_column["signal"]) > 5 * abs(by_column["noise"])


def test_a_tree_has_importances_and_no_coefficients():
    found = evaluate(table(True), "tree", folds=5, repeats=2)
    assert found.coefficients == []
    assert {i.feature for i in found.importance} == {"signal", "noise"}


def test_no_repeats_skips_the_importance():
    assert evaluate(table(True), "logistic", folds=5, repeats=0).importance == []


def test_the_pooled_set_holds_every_session_once_and_the_bins_add_up():
    found = evaluate(table(True), "logistic", folds=5, repeats=0)
    data = table(True)
    assert found.pooled.sessions == data.sessions == found.sessions
    assert sum(f.metrics.sessions for f in found.fold_results) == data.sessions
    assert sum(b.sessions for b in found.reliability) == data.sessions
    assert found.sessions_per_label == {"autonomous": 60, "human": 60}
    assert found.groups_per_label == {"autonomous": 10, "human": 10}
    assert sum(f.test_groups for f in found.fold_results) == 20
    assert all(f.train_groups + f.test_groups == 20 for f in found.fold_results)


def test_the_reliability_of_a_separable_table_is_confident_at_both_ends():
    bins = evaluate(table(True), "logistic", folds=5, repeats=0).reliability
    assert bins[0].observed == 0.0
    assert bins[-1].observed == 1.0
    assert all(b.mean_predicted is None or b.low <= b.mean_predicted <= b.high for b in bins)


def test_a_table_whose_label_is_random_scores_about_a_half_over_many_seeds():
    # 400 sessions, 200 of each label on average. A pooled AUC of labels no feature can know has a
    # standard deviation of about sqrt((n + 1) / (12 n+ n-)) = 0.029 for 200 and 200, so the mean
    # of 30 tables has a standard error of 0.005; 0.04 is eight of them, with room for the small
    # downward bias that cross-validation puts on a chance-level AUC.
    aucs, balanced = [], []
    for seed in range(30):
        found = evaluate(
            table(False, seed, 20, random_labels=True),
            "logistic",
            repeats=0,
            seed=seed,
            checks=False,
        )
        aucs.append(found.pooled.roc_auc)
        balanced.append(found.pooled.balanced_accuracy)
    assert np.mean(aucs) == pytest.approx(0.5, abs=0.04)
    # The same for the threshold: chosen on the training sessions it cannot make a table of chance
    # better than chance. Chosen on the test fold it would give about 0.58 on these sizes.
    assert np.mean(balanced) == pytest.approx(0.5, abs=0.03)


def test_each_threshold_is_the_one_the_training_sessions_choose():
    data = table(False, 3, 20, random_labels=True)
    found = evaluate(data, "logistic", repeats=0, seed=3, checks=False)
    y = np.array([label == "autonomous" for label in data.labels], dtype=int)
    groups = data.by_group("subject")
    members = {}
    for row, name in enumerate(data.groups["subject"]):
        members.setdefault(name, []).append(row)
    differs = 0
    for result, fold in zip(found.fold_results, grouped_folds(groups, 5, 3), strict=True):
        train = sorted(r for g in fold.train for r in members[g])
        test = sorted(r for g in fold.test for r in members[g])
        model = fit_model(
            data, "logistic", "autonomous", "subject", ["signal", "noise"], train
        ).model
        rows = [{"signal": v[0], "noise": v[1]} for v in data.values]
        on_train = choose_threshold(y[train], np.array([score(model, rows[i]) for i in train]))
        on_test = choose_threshold(y[test], np.array([score(model, rows[i]) for i in test]))
        assert result.threshold == pytest.approx(on_train)
        differs += abs(on_train - on_test) > 1e-9
    assert differs >= 1  # so that choosing on the test fold would have been a different number


def test_the_result_names_itself_and_says_what_it_was_fitted_on():
    found = evaluate(table(True), "logistic", folds=4, seed=7, repeats=0)
    assert isinstance(found, Evaluation)
    assert found.model_dump(by_alias=True)["schema"] == "heartline.evaluation/1"
    assert (found.kind, found.positive, found.negative) == ("logistic", "autonomous", "human")
    assert (found.group_by, found.folds, found.seed, found.features) == (
        "subject",
        4,
        7,
        ["signal", "noise"],
    )
    assert "placeholder" in found.status
    assert found.caveat == "A score is only as good as the labels it was fitted against."


def test_the_same_inputs_give_the_same_result():
    first = evaluate(table(True), "tree", folds=5, seed=1, repeats=2)
    second = evaluate(table(True), "tree", folds=5, seed=1, repeats=2)
    assert first == second


def test_a_label_with_too_few_groups_for_the_folds_is_refused():
    with pytest.raises(ValueError, match="5 folds need 5 groups of every label"):
        evaluate(table(True, groups=4), "logistic", folds=5)


def test_the_positive_label_has_to_be_in_the_table():
    with pytest.raises(ValueError, match="'robot'"):
        evaluate(table(True), "logistic", positive="robot", repeats=0)
