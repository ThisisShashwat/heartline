"""The split by run: a golden worked out from the hash order, then the properties for any runs.

The golden has eight runs `a` to `h` of one label and a test fraction of 1/4, so 8 x 1/4 = 2 runs
are held out. Runs are ordered by the SHA-256 of `<seed>:<run id>`, which for seed 0 is
h f g d a c b e (computed apart from the module) and for seed 1 d g a f e b h c, and the first two
are the test set.
"""

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.features.split import Split, split_runs

LABELS = st.sampled_from([None, "autonomous", "prompted"])
RUNS = st.dictionaries(st.text("abcdefghij0123456789", min_size=1, max_size=6), LABELS, max_size=40)


def golden(seed):
    return split_runs(dict.fromkeys("abcdefgh", "x"), 0.25, seed)


def test_the_hash_order_decides_which_runs_are_held_out():
    assert golden(0) == Split(train=list("abcdeg"), test=["f", "h"])
    assert golden(1) == Split(train=list("abcefh"), test=["d", "g"])


def test_the_default_fraction_is_a_quarter():
    assert split_runs(dict.fromkeys("abcdefgh", "x")) == golden(0)


@given(labels=RUNS, fraction=st.floats(0.05, 0.95), seed=st.integers(0, 3))
def test_every_run_is_on_exactly_one_side(labels, fraction, seed):
    split = split_runs(labels, fraction, seed)
    assert set(split.train).isdisjoint(split.test)
    assert set(split.train) | set(split.test) == set(labels)
    assert len(split.train) + len(split.test) == len(labels)


@given(labels=RUNS, data=st.data())
def test_no_run_has_sessions_on_both_sides(labels, data):
    # A session table: any number of sessions, each belonging to one of the runs.
    runs = list(labels)
    sessions = data.draw(st.lists(st.sampled_from(runs), max_size=60)) if runs else []
    split = split_runs(labels)
    train_rows = [run for run in sessions if run in split.train]
    test_rows = [run for run in sessions if run in split.test]
    assert set(train_rows).isdisjoint(test_rows)
    assert len(train_rows) + len(test_rows) == len(sessions)


@given(labels=RUNS, fraction=st.floats(0.05, 0.95))
def test_each_label_with_two_runs_or_more_is_on_both_sides(labels, fraction):
    split = split_runs(labels, fraction)
    for label in set(labels.values()):
        runs = [run for run, found in labels.items() if found == label]
        on_test = [run for run in runs if run in split.test]
        if len(runs) >= 2:
            assert on_test
            assert len(on_test) < len(runs)
            assert len(on_test) == min(max(1, round(len(runs) * fraction)), len(runs) - 1)
        else:
            assert on_test == []  # a lone run cannot be on both sides, so it trains


@given(labels=RUNS, seed=st.integers(0, 3), data=st.data())
def test_the_order_the_runs_come_in_does_not_matter(labels, seed, data):
    shuffled = dict(data.draw(st.permutations(list(labels.items()))))
    assert split_runs(shuffled, seed=seed) == split_runs(labels, seed=seed)


def test_the_seed_changes_the_split():
    assert golden(0) != golden(1)


def test_the_sides_are_sorted():
    split = split_runs(dict.fromkeys("hgfedcba"))
    assert split.train == sorted(split.train)
    assert split.test == sorted(split.test)


def test_a_label_with_one_run_trains_and_an_empty_input_is_empty():
    assert split_runs({"only": "prompted"}) == Split(train=["only"], test=[])
    assert split_runs({}) == Split(train=[], test=[])


def test_two_labels_are_split_separately():
    # Four autonomous runs hold out one (1/4 x 4 = 1), two prompted runs hold out one (the least
    # is 1 and the most is 2 - 1), and one unlabelled run trains.
    labels = {
        **{f"a{n}": "autonomous" for n in range(4)},
        "p0": "prompted",
        "p1": "prompted",
        "u0": None,
    }
    split = split_runs(labels)
    assert sum(run.startswith("a") for run in split.test) == 1
    assert sum(run.startswith("p") for run in split.test) == 1
    assert "u0" in split.train


@pytest.mark.parametrize("fraction", [0, 1, -0.1, 1.5, math.nan, math.inf])
def test_a_fraction_that_is_not_between_zero_and_one_is_refused(fraction):
    with pytest.raises(ValueError, match="between 0 and 1"):
        split_runs({"a": "x", "b": "x"}, fraction)
