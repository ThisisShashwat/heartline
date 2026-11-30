"""A model file is read as JSON and scored in pure Python (T085).

Two small models are worked out by hand. The logistic one has features `a` and `b` and a column
that says `b` was missing; `a` has mean 10 and scale 2, `b` has mean 5 and scale 5, their medians
are 10 and 0, the coefficients are 1, -0.5 and 2 and the intercept 0.25:

- `a=12, b=10`: scaled 1 and 1, nothing missing, z = 0.25 + 1 - 0.5 = 0.75
- `a=None, b=5`: `a` becomes its median 10, scaled 0, `b` scaled 0, z = 0.25
- `a=10, b=None`: `b` becomes its median 0, scaled -1, and the indicator is 1, so
  z = 0.25 + 0 + 0.5 + 2 = 2.75

and the score is 1 / (1 + e^-z). The tree is the one in `TREE`: `a` at most 5 is a leaf of 0.1,
otherwise `b is missing` at most 0.5 gives 0.6 and above it 0.9.
"""

import json
import math
import pickle
from pathlib import Path

import pytest

from heartline.scoring.model import (
    STATUS,
    Feature,
    Model,
    Node,
    Trained,
    check_table,
    dumps,
    load,
    row_values,
    save,
    score,
)

TRAINED = Trained(sessions=40, groups=8, group_by="subject", labels={"autonomous": 20, "human": 20})
FEATURES = [Feature(name="a", version=1), Feature(name="b", version=2)]
TREE = [
    Node(column="a", threshold=5, left=1, right=2, probability=0.5, sessions=40),
    Node(probability=0.1, sessions=10),
    Node(column="b is missing", threshold=0.5, left=3, right=4, probability=0.7, sessions=30),
    Node(probability=0.6, sessions=20),
    Node(probability=0.9, sessions=10),
]


def sigmoid(z):
    return 1 / (1 + math.exp(-z))


def logistic(**changes):
    parts = {
        "kind": "logistic",
        "status": STATUS,
        "positive": "autonomous",
        "negative": "human",
        "features": FEATURES,
        "fingerprint": "abc123",
        "medians": [10.0, 0.0],
        "indicators": ["b"],
        "means": [10.0, 5.0],
        "scales": [2.0, 5.0],
        "coefficients": [1.0, -0.5, 2.0],
        "intercept": 0.25,
        "trained": TRAINED,
    }
    return Model(**{**parts, **changes})


def tree(**changes):
    parts = {
        "kind": "tree",
        "status": STATUS,
        "positive": "autonomous",
        "negative": "human",
        "features": FEATURES,
        "fingerprint": "abc123",
        "medians": [10.0, 0.0],
        "indicators": ["b"],
        "nodes": TREE,
        "trained": TRAINED,
    }
    return Model(**{**parts, **changes})


class TestTheLogisticScoreByHand:
    def test_a_session_with_nothing_missing(self):
        assert score(logistic(), {"a": 12, "b": 10}) == pytest.approx(sigmoid(0.75), abs=1e-12)

    def test_a_missing_feature_without_an_indicator_is_its_median(self):
        assert score(logistic(), {"a": None, "b": 5}) == pytest.approx(sigmoid(0.25), abs=1e-12)

    def test_a_missing_feature_with_an_indicator_is_its_median_and_says_so(self):
        assert score(logistic(), {"a": 10, "b": None}) == pytest.approx(sigmoid(2.75), abs=1e-12)

    def test_a_feature_left_out_of_the_row_and_nan_are_missing_too(self):
        expected = score(logistic(), {"a": 10, "b": None})
        assert score(logistic(), {"a": 10}) == expected
        assert score(logistic(), {"a": 10, "b": math.nan}) == expected

    def test_a_missing_value_is_not_zero(self):
        """`b` is 0 at its median here, so the difference is the indicator; for `a`, whose median is
        10, a missing value scores as 10 and not as 0."""
        assert score(logistic(), {"a": None, "b": 5}) != score(logistic(), {"a": 0, "b": 5})

    def test_a_large_z_does_not_overflow_either_way(self):
        high, low = logistic(intercept=2000.0), logistic(intercept=-2000.0)
        assert score(high, {"a": 10, "b": 5}) == 1.0
        assert score(low, {"a": 10, "b": 5}) == 0.0

    def test_the_columns_are_the_features_then_the_indicators(self):
        assert logistic().columns() == ["a", "b", "b is missing"]
        assert row_values(logistic(), {"a": 1, "b": None}) == [1.0, 0.0, 1.0]


class TestTheTreeByHand:
    @pytest.mark.parametrize(
        ("row", "probability"),
        [
            ({"a": 3, "b": 1}, 0.1),
            ({"a": 5, "b": 1}, 0.1),  # at most the threshold goes left
            ({"a": 5.0001, "b": 1}, 0.6),
            ({"a": 7, "b": None}, 0.9),  # the indicator is 1, above 0.5
            ({"a": None, "b": 1}, 0.6),  # `a` becomes its median 10, which is above 5
        ],
    )
    def test_the_leaf_a_session_reaches(self, row, probability):
        assert score(tree(), row) == probability


class TestWhatAModelRefuses:
    @pytest.mark.parametrize(
        ("changes", "said"),
        [
            ({"medians": [1.0]}, "one median for each feature"),
            ({"features": [FEATURES[0], FEATURES[0]], "medians": [1.0, 1.0]}, "different names"),
            ({"indicators": ["c"]}, "indicator must name"),
            ({"positive": "human"}, "must differ"),
            ({"means": [10.0]}, "a mean and a scale"),
            ({"scales": [2.0, 0.0]}, "scale must be positive"),
            ({"coefficients": [1.0, 2.0]}, "a coefficient for each column"),
            ({"intercept": math.inf}, "must be finite"),
            ({"nodes": TREE}, "no tree"),
        ],
    )
    def test_an_inconsistent_logistic_model(self, changes, said):
        with pytest.raises(ValueError, match=said):
            logistic(**changes)

    @pytest.mark.parametrize(
        ("nodes", "said"),
        [
            ([], "has nodes"),
            (
                [Node(column="zzz", threshold=1, left=1, right=2, probability=0.5, sessions=1)],
                "neither a leaf",
            ),
            (
                [Node(column="a", threshold=1, left=0, right=1, probability=0.5, sessions=1)],
                "children after it",
            ),
            ([Node(column="a", threshold=1, probability=0.5, sessions=1)], "neither a leaf"),
            (
                [
                    Node(
                        column="a", threshold=math.inf, left=1, right=2, probability=0.5, sessions=3
                    ),
                    Node(probability=0.5, sessions=1),
                    Node(probability=0.5, sessions=2),
                ],
                "threshold that is not a number",
            ),
        ],
    )
    def test_an_inconsistent_tree(self, nodes, said):
        with pytest.raises(ValueError, match=said):
            tree(nodes=nodes)

    def test_a_tree_with_coefficients(self):
        with pytest.raises(ValueError, match="no coefficients"):
            tree(coefficients=[1.0])


class TestCheckTable:
    def test_the_table_the_model_was_fitted_on_is_accepted(self):
        check_table(logistic(), ["b", "a", "extra"], [2, 1, 7], "abc123")

    def test_a_missing_feature_is_named(self):
        with pytest.raises(ValueError, match="lacks features the model reads: b"):
            check_table(logistic(), ["a"], [1], "abc123")

    def test_a_different_version_is_named_with_both(self):
        with pytest.raises(ValueError, match=r"b \(model 2, table 3\)"):
            check_table(logistic(), ["a", "b"], [1, 3], "abc123")

    def test_a_different_fingerprint_is_refused_even_when_the_versions_agree(self):
        with pytest.raises(ValueError, match="'zzz' is not the model's 'abc123'"):
            check_table(logistic(), ["a", "b"], [1, 2], "zzz")


class TestTheFile:
    def test_a_model_is_what_was_saved(self, tmp_path):
        for model in (logistic(), tree()):
            path = tmp_path / f"{model.kind}.json"
            save(model, path)
            assert load(path) == model

    def test_the_file_is_indented_json_that_starts_with_its_schema(self, tmp_path):
        save(logistic(), tmp_path / "m.json")
        text = (tmp_path / "m.json").read_text(encoding="utf-8")
        assert text.startswith('{\n  "schema": "heartline.model/1",\n  "kind": "logistic"')
        assert json.loads(text)["status"] == STATUS
        assert text == dumps(logistic())

    def test_a_score_is_the_same_after_a_round_trip_through_the_file(self, tmp_path):
        save(logistic(), tmp_path / "m.json")
        row = {"a": 11.5, "b": 3.25}
        assert score(load(tmp_path / "m.json"), row) == score(logistic(), row)

    @pytest.mark.parametrize(
        ("text", "said"),
        [
            ("not json", "is not a heartline model"),
            ("[]", "is not a heartline model"),
            ('{"schema": "heartline.model/2"}', "schema"),
        ],
    )
    def test_text_that_is_not_a_model(self, tmp_path, text, said):
        path = tmp_path / "m.json"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match=said):
            load(path)

    def test_a_key_the_schema_does_not_have_is_refused(self, tmp_path):
        body = json.loads(dumps(logistic()))
        path = tmp_path / "m.json"
        path.write_text(json.dumps({**body, "extra": 1}), encoding="utf-8")
        with pytest.raises(ValueError, match="extra"):
            load(path)

    def test_a_number_that_is_not_finite_is_refused(self, tmp_path):
        path = tmp_path / "m.json"
        path.write_text(dumps(logistic()).replace('"intercept": 0.25', '"intercept": NaN'))
        with pytest.raises(ValueError, match="finite"):
            load(path)

    def test_a_file_that_is_not_there_is_refused(self, tmp_path):
        with pytest.raises(ValueError, match="cannot be read"):
            load(tmp_path / "nope.json")


class Boom:
    """Unpickling this writes `marker`: what a pickled model could do to the machine loading it."""

    def __init__(self, marker: Path):
        self.marker = marker

    def __reduce__(self):
        return (Path.write_text, (self.marker, "ran"))


def test_loading_a_model_file_never_executes_anything(tmp_path):
    """The payload is a pickle that writes a file when it is unpickled. Unpickling it here does,
    which shows the payload works; `load` of the same bytes refuses and writes nothing."""
    control, checked = tmp_path / "control", tmp_path / "checked"
    pickle.loads(pickle.dumps(Boom(control)))
    assert control.read_text() == "ran"
    path = tmp_path / "model.pkl"
    path.write_bytes(pickle.dumps(Boom(checked)))
    with pytest.raises(ValueError, match="cannot be read as a text file"):
        load(path)
    assert not checked.exists()
    protocol0 = tmp_path / "ascii.pkl"
    protocol0.write_bytes(pickle.dumps(Boom(checked), protocol=0))
    with pytest.raises(ValueError, match="is not a heartline model"):
        load(protocol0)
    assert not checked.exists()
