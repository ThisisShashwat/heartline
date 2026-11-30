"""The leakage and sanity checks (T087), each asked of a table made to fail it and of one that does
not.

The tables are made here and are synthetic (`synthetic_tables.table`): groups of sessions with a
feature that carries the label or none that does. A check is shown to fail by building the leak it
is for: a label copied into a launch-fixed feature, hours of the day that are the label, a group on
both sides of a fold, a run id as a feature, a pipeline that fits on its own test labels, a feature
that moves with the date.
"""

from dataclasses import replace

import numpy as np
import pytest
from sklearn.metrics import roc_auc_score

from heartline.detect import evaluate as evaluation
from heartline.detect.checks import (
    ABLATION_GAIN,
    CONSTRUCTION,
    SHIFT_DAYS,
    SOURCE,
    TIME_OF_DAY,
    _shuffled,
    construction_features,
    group_overlap,
    identity_columns,
    label_shuffle,
    source_features,
    time_of_day,
    time_shift,
)
from heartline.detect.dataset import LeakageError, from_database
from heartline.detect.evaluate import evaluate, scorer, to_markdown
from heartline.detect.models import feature_names, fit_model
from heartline.detect.split import Fold, Group, grouped_folds
from heartline.durations.base import EngineParams
from heartline.scoring.model import score
from heartline.store.connect import connect
from synthetic_tables import table

HONEST = scorer("logistic", "autonomous", "subject", 5, 0)


def with_columns(data, **columns):
    """`data` with more feature columns, each a number per session."""
    added = np.column_stack(list(columns.values()))
    return replace(
        data,
        names=(*data.names, *columns),
        versions=(*data.versions, *[1] * len(columns)),
        values=np.hstack([data.values, added]),
    )


def label_of(data):
    return np.array([label == "autonomous" for label in data.labels], dtype=float)


def noise(data, columns, seed=0):
    return np.random.default_rng(seed).normal(size=(data.sessions, columns))


def wide(data, columns=10):
    """`data` and `columns` more features of pure noise, enough for a model to fit chance."""
    extra = noise(data, columns)
    return with_columns(data, **{f"n{i}": extra[:, i] for i in range(columns)})


def fits_its_test_labels(data, names):
    """A pipeline that looked at its test labels: it fits on every session and scores those."""
    model = fit_model(data, "logistic", "autonomous", "subject", names).model
    rows = [dict(zip(data.names, row, strict=True)) for row in data.values]
    scores = [score(model, {n: r[n] for n in names}) for r in rows]
    return float(roc_auc_score(label_of(data), scores))


# --- label shuffle ---------------------------------------------------------------------------


def test_an_honest_pipeline_scores_a_half_when_the_labels_are_dealt_out_again():
    data = wide(table(True))
    names = ["signal", "noise"]
    real = HONEST(data, names)
    found = label_shuffle(data, "subject", names, HONEST, real)
    assert real == 1.0
    assert found.status == "pass", found.detail
    assert found.numbers["real"] == 1.0
    assert abs(found.numbers["mean"] - 0.5) <= found.numbers["allowed"]
    assert found.numbers["shuffles"] == 20
    assert "real ROC AUC 1.000" in found.detail
    assert "20 shuffles" in found.detail


def test_a_pipeline_that_fits_its_test_labels_fails_the_shuffle():
    data = wide(table(False))
    names = list(data.names)
    real = fits_its_test_labels(data, names)
    found = label_shuffle(data, "subject", names, fits_its_test_labels, real)
    assert found.status == "fail"
    assert found.numbers["mean"] > 0.5 + found.numbers["allowed"]
    assert "Not near a half" in found.detail
    # the same table and the honest pipeline: chance, as it should be
    assert label_shuffle(data, "subject", names, HONEST, HONEST(data, names)).status == "pass"


def test_the_allowance_is_at_least_the_tolerance_and_grows_with_the_spread():
    data = wide(table(False))
    names = list(data.names)
    found = label_shuffle(data, "subject", names, HONEST, 0.5)
    assert found.numbers["allowed"] >= 0.05
    assert found.numbers["allowed"] == pytest.approx(
        max(0.05, 3 * found.numbers["std"] / np.sqrt(20))
    )


def test_no_shuffles_or_no_real_score_skips_the_shuffle():
    data = table(True)
    assert label_shuffle(data, "subject", ["signal"], HONEST, 1.0, shuffles=0).status == "skipped"
    assert label_shuffle(data, "subject", ["signal"], HONEST, None).status == "skipped"


def test_dealing_the_labels_out_again_keeps_each_labels_groups_and_each_group_whole():
    data = table(True)
    original = data.by_group("subject")
    for number in range(10):
        shuffled = _shuffled(data, "subject", 0, number)
        again = shuffled.by_group("subject")  # raises if a group had two labels
        for label in ("autonomous", "human"):
            assert sum(g.label == label for g in again.values()) == sum(
                g.label == label for g in original.values()
            )
    assert _shuffled(data, "subject", 0, 3).labels == _shuffled(data, "subject", 0, 3).labels
    assert _shuffled(data, "subject", 0, 3).labels != _shuffled(data, "subject", 0, 4).labels
    assert _shuffled(data, "subject", 0, 3).labels != data.labels


# --- group overlap ---------------------------------------------------------------------------


def test_folds_that_keep_groups_whole_pass():
    groups = table(True).by_group("subject")
    found = group_overlap(grouped_folds(groups, 5), groups)
    assert found.status == "pass"
    assert found.numbers == {"groups": 20, "folds": 5}


def test_a_group_in_a_folds_training_and_test_sets_is_an_error():
    groups = {name: Group("x" if name < "c" else "y", 3) for name in "abcd"}
    plan = [Fold(("a", "b", "c"), ("c", "d")), Fold(("a", "c", "d"), ("b",))]
    with pytest.raises(LeakageError, match="fold 1 trains and tests on 'c'"):
        group_overlap(plan, groups)


def test_a_group_tested_twice_or_never_is_an_error():
    groups = {name: Group("x" if name < "c" else "y", 3) for name in "abcd"}
    twice = [Fold(("c", "d"), ("a", "b")), Fold(("c", "d"), ("a", "b"))]
    with pytest.raises(LeakageError, match="'a', 'b' in two test sets"):
        group_overlap(twice, groups)
    with pytest.raises(LeakageError, match="'d' in none"):
        group_overlap([Fold(("a", "d"), ("b", "c"))], groups)


def test_an_evaluation_with_folds_that_share_a_group_stops(monkeypatch):
    groups = table(True).by_group("subject")
    plan = grouped_folds(groups, 5)
    leaky = [Fold(plan[0].train, (*plan[0].test, plan[0].train[0])), *plan[1:]]
    monkeypatch.setattr(evaluation, "grouped_folds", lambda *args: leaky)
    with pytest.raises(LeakageError, match="trains and tests on"):
        evaluate(table(True), "logistic", repeats=0)


# --- identity columns ------------------------------------------------------------------------


@pytest.mark.parametrize("column", ["subject", "run_id", "ai_session", "wakatime_cli", "end_time"])
def test_an_identity_column_as_a_feature_stops_the_evaluation(column):
    data = with_columns(table(True), **{column: np.arange(table(True).sessions, dtype=float)})
    with pytest.raises(LeakageError, match=f"{column} cannot be a feature"):
        evaluate(data, "logistic", names=["signal", column], repeats=0)
    with pytest.raises(LeakageError, match=f"{column} cannot be a feature"):
        fit_model(data, "logistic", "autonomous", names=["signal", column])
    assert identity_columns(["signal", "noise"]).status == "pass"


def test_a_run_id_among_the_default_features_is_refused_too():
    data = with_columns(table(True), run_id=np.arange(table(True).sessions, dtype=float))
    assert "run_id" in feature_names(data.names)  # the default set would read it
    with pytest.raises(LeakageError, match="run_id cannot be a feature"):
        evaluate(data, "tree", repeats=0)


# --- construction features and the hours of the day ------------------------------------------


ABLATIONS = [
    (construction_features, CONSTRUCTION[0]),
    (time_of_day, TIME_OF_DAY[0]),
    (source_features, SOURCE[0]),
]


@pytest.mark.parametrize(("check", "column"), ABLATIONS)
def test_a_feature_that_is_the_label_fails_the_ablation_it_belongs_to(check, column):
    data = with_columns(table(False), **{column: label_of(table(False))})
    found = check(data, ["signal", "noise", column], HONEST)
    assert found.status == "fail"
    assert found.numbers["with"] == 1.0
    assert found.numbers["without"] < 0.7
    assert found.numbers["gain"] > ABLATION_GAIN
    assert f"more than {ABLATION_GAIN}" in found.detail


@pytest.mark.parametrize(("check", "column"), ABLATIONS)
def test_the_same_feature_as_noise_passes_and_the_signal_elsewhere_is_not_blamed(check, column):
    data = with_columns(table(True), **{column: noise(table(True), 1)[:, 0]})
    found = check(data, ["signal", "noise", column], HONEST)
    assert found.status == "pass"
    assert abs(found.numbers["gain"]) < ABLATION_GAIN
    assert found.numbers["without"] == 1.0  # the signal is in `signal`, which stays


def test_the_source_check_asks_about_features_the_model_does_not_read_too():
    """The default set leaves the source features out, and the check still says what reading them
    would add: that is how a table whose labels differ by tool shows it."""
    data = with_columns(table(False), **{SOURCE[0]: label_of(table(False))})
    found = source_features(data, ["signal", "noise"], HONEST)
    assert found.status == "fail"
    assert found.numbers["features"] == 1
    assert found.numbers["with"] == 1.0
    assert "that say which tool sent the rows" in found.detail


def test_an_ablation_the_table_cannot_ask_is_skipped_and_says_why():
    data = table(True)
    assert construction_features(data, ["signal"], HONEST).detail.endswith(
        "has none of these features."
    )
    only = with_columns(data, **{CONSTRUCTION[0]: label_of(data)})
    found = construction_features(only, [CONSTRUCTION[0]], HONEST)
    assert found.status == "skipped"
    assert "would read nothing else" in found.detail


def test_the_feature_sets_of_the_ablations_are_the_excluded_ones_split_three_ways():
    from heartline.detect.models import EXCLUDED

    assert set(CONSTRUCTION) | set(TIME_OF_DAY) | set(SOURCE) == set(EXCLUDED)
    assert not set(CONSTRUCTION) & set(TIME_OF_DAY)
    assert not set(CONSTRUCTION) & set(SOURCE)
    assert not set(TIME_OF_DAY) & set(SOURCE)
    assert {"prompt_count", "first_prompt_offset_s", "agent_sessions"} <= set(CONSTRUCTION)


# --- time shift ------------------------------------------------------------------------------


def test_a_table_that_is_the_same_four_weeks_later_passes():
    data = table(True)
    found = time_shift(data, replace(data), ["signal", "noise"])
    assert found.status == "pass"
    assert found.numbers == {"sessions": 120, "changed_read": 0}


def test_a_feature_that_moves_with_the_date_fails_by_name():
    data = table(True)
    later = replace(data, values=data.values + np.array([4.0, 0.0]))  # `signal` drifts
    found = time_shift(data, later, ["signal", "noise"])
    assert found.status == "fail"
    assert "the features signal changed" in found.detail
    assert found.numbers["changed_read"] == 1


def test_a_feature_that_moved_but_is_not_read_is_named_without_failing():
    data = table(True)
    later = replace(data, values=data.values + np.array([0.0, 4.0]))
    found = time_shift(data, later, ["signal"])
    assert found.status == "pass"
    assert "changed but not read: noise" in found.detail


def test_a_value_that_is_missing_in_both_is_equal_and_one_that_appears_is_not():
    data = table(True)
    hole = data.values.copy()
    hole[0, 0] = np.nan
    assert (
        time_shift(replace(data, values=hole), replace(data, values=hole), ["signal"]).status
        == "pass"
    )
    assert time_shift(replace(data, values=hole), data, ["signal"]).status == "fail"


def test_a_shifted_table_with_other_sessions_fails_and_none_is_skipped():
    data = table(True)
    fewer = replace(
        data,
        values=data.values[:-1],
        labels=data.labels[:-1],
        groups={"subject": data.groups["subject"][:-1]},
    )
    found = time_shift(data, fewer, ["signal"])
    assert found.status == "fail"
    assert "120 sessions and, shifted, 119" in found.detail
    assert time_shift(data, None, ["signal"]).status == "skipped"


# --- the checks with an evaluation -----------------------------------------------------------

ORDER = [
    "label_shuffle",
    "group_overlap",
    "construction_features",
    "time_of_day",
    "source_features",
    "identity_columns",
    "time_shift",
]


def test_an_evaluation_carries_the_checks_in_a_fixed_order_and_prints_them():
    found = evaluate(table(True), "logistic", repeats=0)
    assert [c.name for c in found.checks] == ORDER
    assert [c.status for c in found.checks] == [
        "pass",
        "pass",
        "skipped",
        "skipped",
        "skipped",
        "pass",
        "skipped",
    ]
    text = to_markdown(found)
    assert "## Checks" in text
    for name in ORDER:
        assert name.replace("_", " ") in text
    assert "real ROC AUC 1.000" in text


def test_without_checks_only_the_two_that_stop_the_evaluation_run():
    found = evaluate(table(True), "logistic", repeats=0, checks=False)
    assert [c.name for c in found.checks] == ["group_overlap", "identity_columns"]


def test_no_shuffles_skips_that_check_alone():
    found = evaluate(table(True), "logistic", repeats=0, shuffles=0)
    statuses = {c.name: c.status for c in found.checks}
    assert statuses["label_shuffle"] == "skipped"
    assert statuses["group_overlap"] == "pass"


def test_the_clean_cohort_passes_every_check_it_can_be_asked(cohort):
    with connect(cohort.path, read_only=True) as con:
        data = from_database(con, EngineParams())
        later = from_database(con, EngineParams(), shift_s=SHIFT_DAYS * 86_400)
    found = evaluate(data, "logistic", folds=4, repeats=0, shifted=later)
    assert {c.name: c.status for c in found.checks} == dict.fromkeys(ORDER, "pass")
    assert found.pooled.roc_auc == 1.0


def test_a_shift_that_is_not_whole_weeks_moves_features_the_check_names(cohort, cohort_data):
    """Why the shift is four whole weeks. A day later only the weekday moves (a feature the default
    set does not read); an hour later a session may cross local midnight, and Wakapi's credit is
    cut at midnight, so two of the default features change: found while writing the check."""
    with connect(cohort.path, read_only=True) as con:
        day = from_database(con, EngineParams(), shift_s=86_400)
        hour = from_database(con, EngineParams(), shift_s=3600)
    names = feature_names(cohort_data.names)
    moved_day = time_shift(cohort_data, day, names)
    assert moved_day.status == "pass"
    assert "changed but not read: start_weekday_local" in moved_day.detail
    moved_hour = time_shift(cohort_data, hour, names)
    assert moved_hour.status == "fail"
    assert "credited_s_wakapi" in moved_hour.detail
    assert time_shift(cohort_data, hour, feature_names(cohort_data.names, "all")).status == "fail"
