"""Small labelled tables of sessions for the detector's tests. Everything here is made up."""

import numpy as np

from heartline.detect.dataset import Dataset

GROUPS_PER_LABEL = 10
SESSIONS_PER_GROUP = 6


def table(carries_label: bool, seed: int = 0, groups: int = GROUPS_PER_LABEL, random_labels=False):
    """Two labels, `groups` groups of each and six sessions in a group. `signal` is the label (0 or
    2) plus noise when `carries_label`, else noise; `noise` is noise. With `random_labels` the
    label of a group is drawn, so no feature can know it."""
    rng = np.random.default_rng(seed)
    labels, names, signal = [], [], []
    for n in range(2 * groups):
        label = int(rng.integers(0, 2)) if random_labels else n % 2
        for _ in range(SESSIONS_PER_GROUP):
            labels.append("autonomous" if label else "human")
            names.append(f"g{n:02d}")
            signal.append(2.0 * label + rng.normal(0, 0.4) if carries_label else rng.normal())
    values = np.column_stack([signal, rng.normal(size=len(labels))])
    return Dataset(
        names=("signal", "noise"),
        versions=(1, 1),
        fingerprint="synthetic",
        values=values,
        labels=tuple(labels),
        groups={"subject": tuple(names)},
    )
