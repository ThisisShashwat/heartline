"""Folds that never put a group on both sides (backlog T084, docs/features.md "Runs and the split").

The sessions of one run, or of one subject, are not independent: they share the task, the model, the
day and the machine. A model tested on a session whose neighbours it trained on is tested on what it
memorised, so a fold's test set holds whole groups and no group is in a fold's train and test sets.

The folds are stratified by label and deterministic. A label's groups are dealt out largest first,
each to the fold that holds the fewest groups of that label so far, then the fewest sessions, then
the lowest number, with a hash of the seed and the group's name breaking ties between groups of one
size. So the same groups, sizes and seed give the same folds whatever order they come in, and every
label has groups in at least two folds: every evaluation set has every label.
"""

import hashlib
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from heartline.features.split import DEFAULT_TEST_FRACTION, split_runs

MIN_FOLDS = 2


@dataclass(frozen=True)
class Group:
    label: str
    sessions: int  # the sessions of the group, which balance the folds


@dataclass(frozen=True)
class Fold:
    train: tuple[str, ...]  # group names, sorted
    test: tuple[str, ...]


def grouped_folds(groups: Mapping[str, Group], folds: int, seed: int = 0) -> list[Fold]:
    """`folds` train and test splits in which each group is in exactly one test set.

    Raises ValueError for fewer than two folds and for a label with fewer groups than folds: a
    test set with none of a label measures nothing about it.
    """
    if folds < MIN_FOLDS:
        raise ValueError(f"a split needs at least {MIN_FOLDS} folds, got {folds}")
    check_labels(groups, folds)
    held: list[list[str]] = [[] for _ in range(folds)]
    sessions = [0] * folds
    per_label: Counter[tuple[str, int]] = Counter()
    for name in _dealing_order(groups, seed):
        group = groups[name]
        fold = min(range(folds), key=lambda n: (per_label[group.label, n], sessions[n], n))
        held[fold].append(name)
        per_label[group.label, fold] += 1
        sessions[fold] += group.sessions
    everyone = set(groups)
    return [Fold(tuple(sorted(everyone - set(test))), tuple(sorted(test))) for test in held]


def holdout(
    groups: Mapping[str, Group], test_fraction: float = DEFAULT_TEST_FRACTION, seed: int = 0
) -> Fold:
    """One train and test split by group: `features.split.split_runs` over the groups' labels, so
    each label has groups on both sides. Raises ValueError for a fraction that is not between 0
    and 1, a label with fewer than two groups and a table with one label."""
    check_labels(groups, MIN_FOLDS)
    split = split_runs({name: group.label for name, group in groups.items()}, test_fraction, seed)
    return Fold(tuple(split.train), tuple(split.test))


def check_labels(groups: Mapping[str, Group], folds: int) -> None:
    """Raises ValueError unless there are two labels or more and each has `folds` groups or more."""
    counts = Counter(group.label for group in groups.values())
    if len(counts) < 2:
        raise ValueError(f"a split needs two labels or more, got {sorted(counts) or 'none'}")
    short = sorted(label for label, n in counts.items() if n < folds)
    if short:
        has = ", ".join(f"{label!r} has {counts[label]}" for label in short)
        raise ValueError(f"{folds} folds need {folds} groups of every label: {has}")


def _dealing_order(groups: Mapping[str, Group], seed: int) -> list[str]:
    """Labels in name order, and within a label the largest group first."""
    return sorted(
        groups, key=lambda name: (groups[name].label, -groups[name].sessions, _rank(name, seed))
    )


def _rank(name: str, seed: int) -> str:
    return hashlib.sha256(f"{seed}:{name}".encode()).hexdigest()
