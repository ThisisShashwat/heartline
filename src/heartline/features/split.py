"""Train and test sets split by run (backlog T040, architecture.md section 10).

The sessions of one run are not independent: they share the task, the model, the day and the
wakatime-cli version. A model that is tested on a session whose neighbours it was trained on is
tested on the run it memorised, so every run is wholly in the train set or wholly in the test set.

The split is stratified by label, so each kind of run is on both sides when it has two runs or
more, and it is deterministic: runs are ordered by a hash of the seed and the run id, so the same
runs and seed give the same split whatever order they come in, and adding a run does not move the
others relative to each other. A label with a single run goes to the train set, because one run
cannot be on both sides.
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_TEST_FRACTION = 0.25


@dataclass(frozen=True)
class Split:
    train: list[str]  # run ids, sorted
    test: list[str]


def split_runs(
    labels: Mapping[str, str | None],
    test_fraction: float = DEFAULT_TEST_FRACTION,
    seed: int = 0,
) -> Split:
    """Assign every run id in `labels` (run id to label, None for an unlabelled run) to the train
    or the test set. Of each label's `n` runs, `round(n * test_fraction)` go to the test set, at
    least one and at most `n - 1`.

    Raises ValueError for a fraction that is not strictly between 0 and 1.
    """
    if not 0 < test_fraction < 1:
        raise ValueError(f"the test fraction must be between 0 and 1, got {test_fraction!r}")
    by_label: dict[str | None, list[str]] = {}
    for run_id, label in labels.items():
        by_label.setdefault(label, []).append(run_id)
    train: list[str] = []
    test: list[str] = []
    for runs in by_label.values():
        ordered = sorted(runs, key=lambda run_id: _rank(run_id, seed))
        held_out = _test_count(len(ordered), test_fraction)
        test += ordered[:held_out]
        train += ordered[held_out:]
    return Split(sorted(train), sorted(test))


def _test_count(runs: int, test_fraction: float) -> int:
    if runs < 2:
        return 0
    return min(max(1, round(runs * test_fraction)), runs - 1)


def _rank(run_id: str, seed: int) -> str:
    return hashlib.sha256(f"{seed}:{run_id}".encode()).hexdigest()
