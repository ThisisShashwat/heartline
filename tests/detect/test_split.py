"""Grouped folds (T084): a group is on one side of every fold, every evaluation set has every label,
and the same groups give the same folds whatever order they come in.

The golden is worked out by hand, label by label, largest group first, each to the fold with the
fewest groups of that label so far, then the fewest sessions, then the lowest number (two folds):

- `x`: A 10 -> fold 0 (nothing anywhere), B 6 -> fold 1 (it has none of x), C 5 -> fold 1 (one of x
  each, 10 sessions against 6), D 3 -> fold 0 (one of x against two)
- `y`: E 8 -> fold 1 (none of y, 13 sessions against 11), F 7 -> fold 0, G 4 -> fold 1 (one of y
  each, 20 against 19), H 2 -> fold 0

so fold 0 tests A, D, F and H and fold 1 tests B, C, E and G.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.detect.split import Fold, Group, grouped_folds, holdout
from heartline.features.split import split_runs

GOLDEN = {
    "A": Group("x", 10),
    "B": Group("x", 6),
    "C": Group("x", 5),
    "D": Group("x", 3),
    "E": Group("y", 8),
    "F": Group("y", 7),
    "G": Group("y", 4),
    "H": Group("y", 2),
}


@st.composite
def cohorts(draw):
    """Groups of two or three labels, each label with at least as many groups as there are folds."""
    folds = draw(st.integers(2, 5))
    groups = {}
    for label in draw(st.lists(st.sampled_from("xyz"), min_size=2, max_size=3, unique=True)):
        for n in range(draw(st.integers(folds, folds + 4))):
            groups[f"{label}{n}"] = Group(label, draw(st.integers(1, 50)))
    return groups, folds, draw(st.integers(0, 3))


def test_the_folds_worked_out_by_hand():
    assert grouped_folds(GOLDEN, 2) == [
        Fold(("B", "C", "E", "G"), ("A", "D", "F", "H")),
        Fold(("A", "D", "F", "H"), ("B", "C", "E", "G")),
    ]


@given(cohorts())
def test_a_group_is_never_in_a_folds_train_and_test_sets(case):
    groups, folds, seed = case
    for fold in grouped_folds(groups, folds, seed):
        assert not set(fold.train) & set(fold.test)
        assert set(fold.train) | set(fold.test) == set(groups)


@given(cohorts())
def test_a_group_is_in_the_test_set_of_exactly_one_fold(case):
    groups, folds, seed = case
    tested = [name for fold in grouped_folds(groups, folds, seed) for name in fold.test]
    assert sorted(tested) == sorted(groups)


@given(cohorts())
def test_every_label_is_in_each_training_set_and_each_test_set(case):
    groups, folds, seed = case
    labels = {group.label for group in groups.values()}
    for fold in grouped_folds(groups, folds, seed):
        assert {groups[name].label for name in fold.train} == labels
        assert {groups[name].label for name in fold.test} == labels


@given(cohorts(), st.randoms())
def test_the_order_the_groups_come_in_changes_nothing(case, random):
    groups, folds, seed = case
    names = list(groups)
    random.shuffle(names)
    shuffled = {name: groups[name] for name in names}
    assert grouped_folds(shuffled, folds, seed) == grouped_folds(groups, folds, seed)


@given(cohorts())
def test_a_labels_groups_are_spread_over_the_folds_to_within_one(case):
    groups, folds, seed = case
    held = grouped_folds(groups, folds, seed)
    for label in {group.label for group in groups.values()}:
        counts = [sum(groups[name].label == label for name in fold.test) for fold in held]
        assert max(counts) - min(counts) <= 1


def test_equal_groups_are_ranked_by_a_hash_of_the_seed_so_a_seed_can_change_the_folds():
    same = {f"g{n}": Group("x" if n % 2 else "y", 4) for n in range(8)}
    tests = {tuple(fold.test) for seed in range(10) for fold in grouped_folds(same, 2, seed)}
    assert len(tests) > 2


@given(cohorts())
def test_a_holdout_is_split_runs_over_the_labels_with_every_label_on_both_sides(case):
    groups, _, seed = case
    held = holdout(groups, 0.3, seed)
    expected = split_runs({name: group.label for name, group in groups.items()}, 0.3, seed)
    assert (held.train, held.test) == (tuple(expected.train), tuple(expected.test))
    assert not set(held.train) & set(held.test)
    labels = {group.label for group in groups.values()}
    assert {groups[name].label for name in held.train} == labels
    assert {groups[name].label for name in held.test} == labels


def test_a_holdout_refuses_one_label_a_lonely_label_and_a_bad_fraction():
    with pytest.raises(ValueError, match="two labels or more"):
        holdout({"a": Group("x", 1), "b": Group("x", 1)})
    with pytest.raises(ValueError, match="'z' has 1"):
        holdout({**GOLDEN, "I": Group("z", 3)})
    with pytest.raises(ValueError, match="between 0 and 1"):
        holdout(GOLDEN, 1.0)


def test_fewer_than_two_folds_is_refused():
    for folds in (1, 0, -3):
        with pytest.raises(ValueError, match="at least 2 folds"):
            grouped_folds(GOLDEN, folds)


def test_a_label_with_fewer_groups_than_folds_is_refused_and_named():
    groups = {**GOLDEN, "I": Group("z", 3)}
    with pytest.raises(ValueError, match="'z' has 1"):
        grouped_folds(groups, 2)
    with pytest.raises(ValueError, match="5 groups of every label: 'x' has 4, 'y' has 4"):
        grouped_folds(GOLDEN, 5)


def test_one_label_is_refused():
    with pytest.raises(ValueError, match=r"two labels or more, got \['x'\]"):
        grouped_folds({"a": Group("x", 1), "b": Group("x", 1)}, 2)
    with pytest.raises(ValueError, match="two labels or more, got none"):
        grouped_folds({}, 2)
