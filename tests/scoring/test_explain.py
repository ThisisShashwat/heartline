"""A model in words, and what moved one session's score (T088).

The two models are the hand-worked ones of `test_model.py`, rebuilt here: a logistic one with
features `a` (mean 10, scale 2, median 10) and `b` (mean 5, scale 5, median 0) and a column that
says `b` was missing, coefficients 1, -0.5 and 2 and the intercept 0.25; and a tree that sends `a`
at most 5 to a leaf of 0.1, and otherwise looks at `b is missing`: 0.6 when it is 0, 0.9 when it
is 1.
"""

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.scoring.explain import contributions, describe
from heartline.scoring.model import STATUS, Feature, Model, Node, Trained, score

TRAINED = Trained(sessions=40, groups=8, group_by="subject", labels={"autonomous": 20, "human": 20})
FEATURES = [Feature(name="a", version=1), Feature(name="b", version=2)]
COMMON = {
    "status": STATUS,
    "positive": "autonomous",
    "negative": "human",
    "features": FEATURES,
    "fingerprint": "abc123",
    "medians": [10.0, 0.0],
    "indicators": ["b"],
    "trained": TRAINED,
}
LOGISTIC = Model(
    kind="logistic",
    means=[10.0, 5.0],
    scales=[2.0, 5.0],
    coefficients=[1.0, -0.5, 2.0],
    intercept=0.25,
    **COMMON,
)
TREE = Model(
    kind="tree",
    nodes=[
        Node(column="a", threshold=5, left=1, right=2, probability=0.5, sessions=40),
        Node(probability=0.1, sessions=10),
        Node(column="b is missing", threshold=0.5, left=3, right=4, probability=0.7, sessions=30),
        Node(probability=0.6, sessions=20),
        Node(probability=0.9, sessions=10),
    ],
    **COMMON,
)


def test_a_logistic_sessions_columns_are_ranked_by_their_share_of_the_log_odds():
    found = contributions(LOGISTIC, {"a": 12, "b": 10})
    assert [(c.column, round(c.effect, 9)) for c in found] == [
        ("a", 1.0),  # scaled 1, coefficient 1
        ("b", -0.5),  # scaled 1, coefficient -0.5
        ("b is missing", 0.0),
    ]
    assert found[0].value == 12
    assert "a 12: +1.000 log-odds, towards autonomous" in found[0].text
    assert "b 10: -0.500 log-odds, away from autonomous" in found[1].text


def test_a_missing_feature_is_its_median_and_its_indicator_is_the_biggest_share():
    found = contributions(LOGISTIC, {"a": 10, "b": None})
    assert [c.column for c in found] == ["b is missing", "b", "a"]
    assert [round(c.effect, 9) for c in found] == [2.0, 0.5, 0.0]
    assert found[0].value == 1.0  # the indicator column is 1
    assert found[1].value == 0.0  # `b` read as its median, 0


def test_top_limits_the_logistic_columns():
    assert len(contributions(LOGISTIC, {"a": 12, "b": 10}, top=1)) == 1
    assert len(contributions(LOGISTIC, {"a": 12, "b": 10}, top=10)) == 3


@given(
    a=st.one_of(st.none(), st.floats(-100, 100)),
    b=st.one_of(st.none(), st.floats(-100, 100)),
)
def test_every_column_with_the_intercept_adds_up_to_the_score(a, b):
    row = {"a": a, "b": b}
    z = LOGISTIC.intercept + sum(c.effect for c in contributions(LOGISTIC, row, top=10))
    assert 1 / (1 + math.exp(-z)) == pytest.approx(score(LOGISTIC, row), abs=1e-12)


def test_a_tree_sessions_contributions_are_the_branches_it_passed():
    assert [c.text for c in contributions(TREE, {"a": 3, "b": 1})] == ["a 3 is at most 5"]
    both = contributions(TREE, {"a": 12, "b": 10})
    assert [c.text for c in both] == ["a 12 is above 5", "b is missing 0 is at most 0.5"]
    assert all(c.effect is None for c in both)
    missing = contributions(TREE, {"a": 12, "b": None})
    assert missing[-1].text == "b is missing 1 is above 0.5"
    assert score(TREE, {"a": 12, "b": None}) == 0.9


def test_the_logistic_model_in_words_ranks_its_coefficients_and_says_what_it_is():
    text = describe(LOGISTIC)
    lines = text.splitlines()
    assert lines[0].startswith(
        "Logistic regression telling `autonomous` from `human`, fitted on 40"
    )
    assert "autonomous 20, human 20" in lines[0]
    assert "+2.0000  b is missing" in text
    assert "+1.0000  a  (mean 10, one standard deviation 2)" in text
    assert "-0.5000  b  (mean 5, one standard deviation 5)" in text
    assert "intercept +0.2500" in text
    assert text.index("b is missing") < text.index("  +1.0000") < text.index("  -0.5000")
    assert lines[-1] == STATUS


def test_the_tree_in_words_is_its_rules_with_the_leaves_probabilities():
    text = describe(TREE)
    assert text.splitlines()[0].startswith("Decision tree telling `autonomous` from `human`")
    assert "  if a <= 5:" in text
    assert "    -> 0.100 autonomous (10 training sessions)" in text
    assert "    if b is missing <= 0.5:" in text
    assert "      -> 0.600 autonomous (20 training sessions)" in text
    assert "      -> 0.900 autonomous (10 training sessions)" in text
    assert text.splitlines()[-1] == STATUS
