"""The two baseline models: fitted with scikit-learn, written down as JSON, scored in pure Python
(T085).

Preprocessing worked out by hand on `HAND` (feature `a` is 1, 3, missing, 5 and then 2, 4, 6, 8; `b`
is 7 in every session; `c` is never there):

- the median of `a`'s seven values is 4 and the missing one becomes 4, so the training mean of the
  filled column is (1 + 3 + 4 + 5 + 2 + 4 + 6 + 8) / 8 = 4.125
- `b` is constant, so its scale is 1 rather than 0, and `c` has no value, so its median is 0
- `a` and `c` were missing, so they get an indicator column and `b`, which was not, does not
"""

import math
from typing import ClassVar

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from heartline.detect.dataset import Dataset
from heartline.detect.models import (
    EXCLUDED,
    LEAF_GROUPS,
    PHASE3,
    READ,
    TREE_DEPTH,
    feature_names,
    fit_model,
)
from heartline.features.groups import all_features, source, timeofday
from heartline.scoring.model import check_table, load, save, score

NAN = math.nan
HAND = Dataset(
    names=("a", "b", "c"),
    versions=(1, 2, 3),
    fingerprint="fp",
    values=np.array(
        [
            [1, 7, NAN],
            [3, 7, NAN],
            [NAN, 7, NAN],
            [5, 7, NAN],
            [2, 7, NAN],
            [4, 7, NAN],
            [6, 7, NAN],
            [8, 7, NAN],
        ],
        dtype=float,
    ),
    labels=("autonomous", "human") * 4,
    groups={"subject": tuple("pqrs" * 2)},
)


def rows_of(names: list[str], matrix: np.ndarray):
    """The sessions of `matrix` as the mappings `score` reads, NaN left as it is."""
    return [dict(zip(names, row, strict=True)) for row in matrix.tolist()]


class TestPreprocessingByHand:
    @pytest.fixture
    def model(self):
        return fit_model(HAND, "logistic", "autonomous", names=["a", "b", "c"]).model

    def test_a_missing_value_gets_the_median_of_the_values_that_are_there(self, model):
        assert model.medians == [4.0, 7.0, 0.0]

    def test_a_feature_that_was_ever_missing_gets_an_indicator_and_one_that_was_not_does_not(
        self, model
    ):
        assert model.indicators == ["a", "c"]
        assert model.columns() == ["a", "b", "c", "a is missing", "c is missing"]

    def test_the_mean_and_scale_are_of_the_filled_column_and_a_constant_has_scale_one(self, model):
        assert model.means == pytest.approx([4.125, 7.0, 0.0])
        spread = np.std([1, 3, 4, 5, 2, 4, 6, 8])
        assert model.scales == pytest.approx([spread, 1.0, 1.0])

    def test_a_tree_keeps_its_values_in_their_own_units_and_has_no_means(self):
        model = fit_model(HAND, "tree", "autonomous", names=["a", "b", "c"]).model
        assert model.means == model.scales == model.coefficients == []
        assert model.medians == [4.0, 7.0, 0.0]

    def test_the_fit_uses_the_training_rows_and_nothing_else(self):
        rows = [0, 1, 3, 4, 5]  # without the missing value and without a, 6 and 8
        model = fit_model(HAND, "logistic", "autonomous", names=["a", "b"], rows=rows).model
        assert model.medians == [3.0, 7.0]  # the median of 1, 3, 5, 2, 4
        assert model.means == pytest.approx([3.0, 7.0])
        assert model.indicators == []
        assert model.trained.sessions == 5

    def test_what_the_model_says_about_its_training(self, model):
        assert model.trained.sessions == 8
        assert model.trained.groups == 4
        assert model.trained.group_by == "subject"
        assert model.trained.labels == {"autonomous": 4, "human": 4}
        assert model.positive == "autonomous"
        assert model.negative == "human"
        assert [(f.name, f.version) for f in model.features] == [("a", 1), ("b", 2), ("c", 3)]
        assert model.fingerprint == "fp"
        assert "placeholder" in model.status


def tables():
    """A random labelled table: some features missing in some sessions, a few groups."""

    @st.composite
    def draw_table(draw):
        sessions = draw(st.integers(24, 60))
        count = draw(st.integers(2, 5))
        values = draw(
            st.lists(
                st.lists(
                    st.one_of(st.floats(-100, 100), st.just(NAN)),
                    min_size=count,
                    max_size=count,
                ),
                min_size=sessions,
                max_size=sessions,
            )
        )
        labels = ["autonomous", "human", "human-prompted"]
        picked = draw(
            st.lists(st.sampled_from(labels), min_size=sessions - 2, max_size=sessions - 2)
        )
        names = tuple(f"f{n}" for n in range(count))
        return Dataset(
            names,
            (1,) * count,
            "fp",
            np.array(values, dtype=float),
            ("autonomous", "human", *picked),
            {"subject": tuple(f"s{n % 7}" for n in range(sessions))},
        )

    return draw_table()


def fresh_rows(count: int):
    """Sessions the model has not seen, with features missing that were never missing before."""
    return st.lists(st.one_of(st.floats(-1e3, 1e3), st.just(NAN)), min_size=count, max_size=count)


@pytest.mark.parametrize("kind", ["logistic", "tree"])
class TestThePureScoreIsScikitLearns:
    @settings(deadline=None)
    @given(tables())
    def test_on_the_sessions_it_was_fitted_on(self, kind, data):
        fitted = fit_model(data, kind, "autonomous", names=list(data.names))
        expected = fitted.estimator.predict_proba(fitted.matrix(data.values))[:, 1]
        got = [score(fitted.model, row) for row in rows_of(list(data.names), data.values)]
        assert np.max(np.abs(np.array(got) - expected)) < 1e-9

    @settings(deadline=None)
    @given(tables(), st.data())
    def test_on_sessions_it_has_not_seen(self, kind, data, draw):
        fitted = fit_model(data, kind, "autonomous", names=list(data.names))
        new = np.array(draw.draw(st.lists(fresh_rows(len(data.names)), min_size=1, max_size=20)))
        expected = fitted.estimator.predict_proba(fitted.matrix(new))[:, 1]
        got = [score(fitted.model, row) for row in rows_of(list(data.names), new)]
        assert np.max(np.abs(np.array(got) - expected)) < 1e-9

    def test_it_is_the_same_after_a_round_trip_through_the_file(self, kind, tmp_path):
        fitted = fit_model(HAND, kind, "autonomous", names=["a", "b", "c"])
        save(fitted.model, tmp_path / "m.json")
        row = {"a": 5.0, "b": None, "c": 1.0}
        assert score(load(tmp_path / "m.json"), row) == score(fitted.model, row)


def test_a_value_at_a_trees_threshold_and_a_hair_either_side_goes_where_scikit_learn_sends_it():
    """scikit-learn compares a tree's values as 32-bit floats; a value 1e-9 above a threshold rounds
    to it, and goes left in both."""
    values = np.arange(1.0, 41.0).reshape(40, 1)  # no groups: a leaf must hold 5 sessions
    data = Dataset(("a",), (1,), "fp", values, ("human",) * 20 + ("autonomous",) * 20, {})
    fitted = fit_model(data, "tree", "autonomous", names=["a"])
    threshold = fitted.model.nodes[0].threshold
    assert threshold == 20.5
    around = np.array([[threshold - 1e-9], [threshold], [threshold + 1e-9], [threshold + 1e-3]])
    expected = fitted.estimator.predict_proba(around)[:, 1]
    got = [score(fitted.model, {"a": x}) for x in around[:, 0]]
    assert got == pytest.approx(expected, abs=1e-12)
    assert got[0] == got[1] == got[2] != got[3]


class TestTheTrees:
    def data(self):
        """Forty groups of four sessions: `x` tells the labels apart, `y` is noise."""
        rng = np.random.default_rng(1)
        x = np.repeat(np.arange(160) % 2, 1) + rng.normal(0, 0.3, 160)
        y = rng.normal(0, 1, 160)
        labels = tuple("autonomous" if n % 2 else "human" for n in range(160))
        groups = tuple(f"g{n // 4}" for n in range(160))
        return Dataset(
            ("x", "y"), (1, 1), "fp", np.column_stack([x, y]), labels, {"run_id": groups}
        )

    def test_it_is_at_most_three_deep_and_a_leaf_holds_five_groups_worth_of_sessions(self):
        data = self.data()
        model = fit_model(data, "tree", "autonomous", group="run_id").model
        assert TREE_DEPTH == 3
        leaves = [n for n in model.nodes if n.column is None]
        assert all(leaf.sessions >= LEAF_GROUPS * 4 for leaf in leaves)
        assert sum(leaf.sessions for leaf in leaves) == 160
        assert len(model.nodes) > 1  # `x` is worth a split

    def test_few_groups_make_a_stump_and_not_a_split_on_one_groups_quirks(self):
        model = fit_model(HAND, "tree", "autonomous", names=["a"]).model
        assert [n.column for n in model.nodes] == [None]  # 4 groups of 2 sessions: a leaf is 10

    def test_a_split_is_on_the_feature_that_tells_the_labels_apart(self):
        model = fit_model(self.data(), "tree", "autonomous", group="run_id").model
        assert model.nodes[0].column == "x"
        assert 0.3 < model.nodes[0].threshold < 0.7


class TestTheFeatureSets:
    names: ClassVar[list[str]] = [f.name for f in all_features()]

    def test_the_default_leaves_out_what_a_launch_fixes_and_the_time_of_day(self):
        kept = feature_names(self.names)
        assert not set(kept) & set(EXCLUDED)
        assert set(self.names) - set(kept) == set(EXCLUDED)
        assert {f.name for f in timeofday.FEATURES} <= set(EXCLUDED)
        assert {"prompt_count", "first_prompt_offset_s"} <= set(EXCLUDED)
        assert {
            "ai_line_changes_sum",
            "human_line_changes_sum",
            "ai_input_tokens_sum",
            "ai_output_tokens_sum",
        } <= set(EXCLUDED)

    def test_every_excluded_name_is_a_feature_and_has_a_reason(self):
        assert set(EXCLUDED) <= set(self.names)
        assert all(len(reason) > 20 for reason in EXCLUDED.values())

    def test_every_phase_3_feature_is_read_or_left_out_with_a_reason_and_never_both(self):
        assert set(PHASE3) == set(READ) | (set(PHASE3) & set(EXCLUDED))
        assert not set(READ) & set(EXCLUDED)
        assert set(READ) <= set(PHASE3)
        assert all(len(reason) > 20 for reason in READ.values())
        kept = feature_names(self.names)
        assert set(READ) <= set(kept)
        assert set(PHASE3) & set(kept) == set(READ)

    def test_the_source_features_and_the_relaunch_count_are_left_out_and_the_two_rates_read(self):
        assert {f.name for f in source.FEATURES} <= set(EXCLUDED)
        assert "agent_sessions" in EXCLUDED
        assert set(READ) == {"prompts_per_credited_hour", "prompts_per_agent_session"}

    def test_all_puts_them_back_in_the_tables_order(self):
        assert feature_names(self.names, "all") == self.names

    def test_an_ablation_drops_one_more_by_name(self):
        kept = feature_names(self.names, drop=["gap_cv"])
        assert "gap_cv" not in kept
        assert kept == [n for n in feature_names(self.names) if n != "gap_cv"]

    def test_a_name_that_is_not_there_a_bad_choice_and_an_empty_set_are_refused(self):
        with pytest.raises(ValueError, match="cannot drop features the table does not have: nope"):
            feature_names(self.names, drop=["nope"])
        with pytest.raises(ValueError, match="'default' or 'all', not 'some'"):
            feature_names(self.names, "some")
        with pytest.raises(ValueError, match="set is empty"):
            feature_names(["prompt_count"])


class TestFittingRefuses:
    def test_a_positive_label_the_rows_do_not_have(self):
        with pytest.raises(ValueError, match="the rows need 'bot'"):
            fit_model(HAND, "logistic", "bot", names=["a"])

    def test_rows_with_only_the_positive_label(self):
        with pytest.raises(ValueError, match="one other label at least, got \\['autonomous'\\]"):
            fit_model(HAND, "tree", "autonomous", names=["a"], rows=[0, 2, 4])

    def test_a_feature_the_table_lacks(self):
        with pytest.raises(ValueError, match="the table lacks the features zzz"):
            fit_model(HAND, "tree", "autonomous", names=["a", "zzz"])


class TestOnTheCohort:
    def test_a_model_fits_the_default_features_and_a_table_it_does_not_match_is_refused(
        self, cohort_data
    ):
        fitted = fit_model(cohort_data, "logistic", "autonomous")
        names = feature_names(cohort_data.names)
        assert [f.name for f in fitted.model.features] == names
        check_table(
            fitted.model,
            list(cohort_data.names),
            list(cohort_data.versions),
            cohort_data.fingerprint,
        )
        versions = zip(cohort_data.names, cohort_data.versions, strict=True)
        newer = [v + 1 if n == names[0] else v for n, v in versions]
        with pytest.raises(ValueError, match="feature versions differ"):
            check_table(fitted.model, list(cohort_data.names), newer, cohort_data.fingerprint)
        with pytest.raises(ValueError, match="fingerprint"):
            check_table(fitted.model, list(cohort_data.names), list(cohort_data.versions), "other")

    @pytest.mark.parametrize("kind", ["logistic", "tree"])
    def test_the_pure_score_is_scikit_learns_on_the_cohort(self, cohort_data, kind):
        fitted = fit_model(cohort_data, kind, "autonomous")
        names = [f.name for f in fitted.model.features]
        columns = [cohort_data.names.index(n) for n in names]
        values = cohort_data.values[:, columns]
        expected = fitted.estimator.predict_proba(fitted.matrix(values))[:, 1]
        got = [score(fitted.model, row) for row in rows_of(names, values)]
        assert np.max(np.abs(np.array(got) - expected)) < 1e-9
