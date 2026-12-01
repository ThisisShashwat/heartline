"""Checks that a score is not a leak (backlog T087, docs/model-card.md "Checks").

An evaluation can be high for a reason that has nothing to do with telling behaviour apart: a column
that names the group, the same group on both sides of a fold, a feature that only records how a
worker was launched, hours of the day, which tool sent the rows, or a pipeline that looked at its
test labels. Each check here asks one of those questions of the table and the folds, and the answer
is printed beside every evaluation. Two of them stop it: a group on both sides of a fold and an
identity column as a feature make every number meaningless, so they raise `LeakageError`. The rest
report `pass`, `fail` or `skipped` (the check could not be asked) and leave the numbers to the
reader.

A check that has to evaluate again is given the function that does it, `Scorer`, so this module sits
below `detect.evaluate` and a test can hand it a pipeline that leaks on purpose.
"""

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict

from heartline.detect.dataset import Dataset, LeakageError, require_no_identity
from heartline.detect.models import EXCLUDED
from heartline.detect.split import Fold, Group
from heartline.features.groups import source, timeofday

SHUFFLES = 20
SHUFFLE_TOLERANCE = 0.05  # the least the mean of the shuffled scores may stray from a half
ABLATION_GAIN = 0.05  # what a kind of feature may add to the ROC AUC before it is a finding
SHIFT_DAYS = 28  # four whole weeks, so the weekday and the hour stay the same
TOLERANCE = 1e-9

TIME_OF_DAY = tuple(feature.name for feature in timeofday.FEATURES)
SOURCE = tuple(feature.name for feature in source.FEATURES)
CONSTRUCTION = tuple(name for name in EXCLUDED if name not in TIME_OF_DAY and name not in SOURCE)
"""The features a launch fixes (`detect.models.EXCLUDED` less the hours of the day and the source
features, which say which tool sent the rows and not how a run was launched)."""

Scorer = Callable[[Dataset, Sequence[str]], float | None]
"""The pooled held-out ROC AUC of grouped folds over a table and the features it reads (None when
it is not defined). `detect.evaluate` makes one from its own settings."""


class Check(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    status: Literal["pass", "fail", "skipped"]
    detail: str  # what was found, with the numbers
    numbers: dict[str, float] = {}


def group_overlap(plan: Sequence[Fold], groups: dict[str, Group]) -> Check:
    """Every group is in exactly one test fold and never in its own fold's training folds. Raises
    `LeakageError` naming the groups otherwise."""
    for number, fold in enumerate(plan, start=1):
        shared = sorted(set(fold.train) & set(fold.test))
        if shared:
            raise LeakageError(
                f"fold {number} trains and tests on {_named(shared)}: a model tested on a group it "
                "was fitted on is tested on what it memorised"
            )
    held = [name for fold in plan for name in fold.test]
    twice = sorted({name for name in held if held.count(name) > 1})
    never = sorted(set(groups) - set(held))
    if twice or never:
        found = [f"{_named(twice)} in two test sets" if twice else ""]
        found += [f"{_named(never)} in none" if never else ""]
        raise LeakageError(
            "the folds do not test each group once: " + ", ".join(filter(None, found))
        )
    return Check(
        name="group_overlap",
        status="pass",
        detail=f"{len(groups)} groups, each in one test fold and never in its own training folds",
        numbers={"groups": len(groups), "folds": len(plan)},
    )


def identity_columns(names: Sequence[str]) -> Check:
    """No feature the model reads is a column that says who, which run or when. Raises
    `LeakageError` naming them otherwise."""
    require_no_identity(names)
    return Check(
        name="identity_columns",
        status="pass",
        detail=f"none of the {len(names)} features is a subject, a run, a session or a time",
        numbers={"features": len(names)},
    )


def label_shuffle(
    data: Dataset,
    group: str,
    names: Sequence[str],
    auc: Scorer,
    real: float | None,
    shuffles: int = SHUFFLES,
    seed: int = 0,
) -> Check:
    """The pooled ROC AUC when the labels of the `group`s are dealt out again at random, `shuffles`
    times, beside the real one. Every label keeps its number of groups, so the folds stay valid;
    only the link between a group's behaviour and its label is cut, and a pipeline that is honest
    scores a half. It fails when the mean of the shuffled scores is further from a half than the
    larger of `SHUFFLE_TOLERANCE` and three standard errors of that mean: something other than the
    labels' link to behaviour is getting a score, so a high real score cannot be believed."""
    if not shuffles:
        return _skipped("label_shuffle", "no shuffles were asked for")
    if real is None:
        return _skipped("label_shuffle", "the real evaluation has no ROC AUC")
    found = [auc(_shuffled(data, group, seed, n), names) for n in range(shuffles)]
    scores = np.array([a for a in found if a is not None])
    if not len(scores):
        return _skipped("label_shuffle", "no shuffled table has both labels in its test sets")
    mean, spread = float(scores.mean()), float(scores.std())
    allowed = max(SHUFFLE_TOLERANCE, 3 * spread / np.sqrt(len(scores)))
    reaching = int((scores >= real).sum())
    near = abs(mean - 0.5) <= allowed
    detail = (
        f"real ROC AUC {real:.3f}; {len(scores)} shuffles of the {group} labels: mean {mean:.3f} "
        f"(from {scores.min():.3f} to {scores.max():.3f}), {reaching} of them at or above the real"
        f" one. {'Near' if near else 'Not near'} a half (within {allowed:.3f})."
    )
    numbers = {"real": real, "mean": mean, "std": spread, "min": float(scores.min())}
    numbers |= {"max": float(scores.max()), "allowed": allowed, "shuffles": len(scores)}
    return Check(
        name="label_shuffle",
        status="pass" if near else "fail",
        detail=detail,
        numbers=numbers,
    )


def construction_features(data: Dataset, names: Sequence[str], auc: Scorer) -> Check:
    """The score with the features a launch fixes (`CONSTRUCTION`) and without them: a model that
    only knows "one prompt" scores well with them and badly without."""
    return _ablation("construction_features", CONSTRUCTION, data, names, auc, "the launch fixes")


def time_of_day(data: Dataset, names: Sequence[str], auc: Scorer) -> Check:
    """The score with the hours-of-the-day features and without them: a detector that keys on
    night hours flags the students of another time zone."""
    return _ablation("time_of_day", TIME_OF_DAY, data, names, auc, "of the hours of the day")


def source_features(data: Dataset, names: Sequence[str], auc: Scorer) -> Check:
    """The score with the features that say which tool sent the rows (`SOURCE`) and without them: a
    person prompting the tool an agent uses looks the same, so a score that gains from them has
    learned the tool and a pair of labels that differ by tool will pass for a detector."""
    return _ablation(
        "source_features", SOURCE, data, names, auc, "that say which tool sent the rows"
    )


def time_shift(data: Dataset, shifted: Dataset | None, names: Sequence[str]) -> Check:
    """The table recomputed `SHIFT_DAYS` days later (`from_database(..., shift_s=...)`) must give
    the same values for every feature the model reads: a feature that moves has absolute time in
    it, and a model that reads it learns the date. `shifted` is None when the table was not built
    from heartbeats (a Parquet file), and the check cannot be asked."""
    if shifted is None:
        return _skipped(
            "time_shift", "the table was not built from heartbeats, so it cannot be moved"
        )
    if shifted.names != data.names or shifted.sessions != data.sessions:
        return Check(
            name="time_shift",
            status="fail",
            detail=f"the table has {data.sessions} sessions and, shifted, {shifted.sessions}",
            numbers={"sessions": data.sessions, "shifted_sessions": shifted.sessions},
        )
    moved = _moved(data, shifted)
    read = [name for name in names if name in moved]
    detail = f"{data.sessions} sessions recomputed {SHIFT_DAYS} days later: " + (
        f"the features {', '.join(read)} changed"
        if read
        else "every feature the model reads is equal"
    )
    other = sorted(set(moved) - set(names))
    if other:
        detail += f" (changed but not read: {', '.join(other)})"
    return Check(
        name="time_shift",
        status="fail" if read else "pass",
        detail=detail + ".",
        numbers={"sessions": data.sessions, "changed_read": len(read)},
    )


def _ablation(
    name: str,
    kind: Sequence[str],
    data: Dataset,
    names: Sequence[str],
    auc: Scorer,
    meaning: str,
) -> Check:
    present = [n for n in kind if n in data.names]
    without = [n for n in names if n not in present]
    if not present:
        return _skipped(name, "the table has none of these features")
    if not without:
        return _skipped(name, "the model would read nothing else")
    with_, plain = auc(data, [*without, *present]), auc(data, without)
    if with_ is None or plain is None:
        return _skipped(name, "a test set has one label, so there is no ROC AUC")
    gain = with_ - plain
    verdict = f"adding them raises it by {gain:+.3f}"
    return Check(
        name=name,
        status="fail" if gain > ABLATION_GAIN else "pass",
        detail=(
            f"ROC AUC {with_:.3f} with the {len(present)} features {meaning} and {plain:.3f} "
            f"without: {verdict}"
            + (f", more than {ABLATION_GAIN}." if gain > ABLATION_GAIN else ".")
        ),
        numbers={"with": with_, "without": plain, "gain": gain, "features": len(present)},
    )


def _shuffled(data: Dataset, group: str, seed: int, number: int) -> Dataset:
    """`data` with the labels of its `group`s dealt out again, each label keeping its groups."""
    held = data.by_group(group)
    names = sorted(held)
    order = np.random.default_rng([seed, number]).permutation(len(names))
    given = {name: held[names[i]].label for name, i in zip(names, order, strict=True)}
    return replace(data, labels=tuple(given[name] for name in data.groups[group]))


def _moved(data: Dataset, shifted: Dataset) -> list[str]:
    """The features whose values differ between the two tables (NaN equals NaN)."""
    same = np.isclose(data.values, shifted.values, rtol=TOLERANCE, atol=TOLERANCE, equal_nan=True)
    return [name for name, ok in zip(data.names, same.all(axis=0), strict=True) if not ok]


def _skipped(name: str, why: str) -> Check:
    return Check(name=name, status="skipped", detail=f"not run: {why}.")


def _named(groups: Sequence[str], most: int = 3) -> str:
    shown = ", ".join(repr(g) for g in groups[:most])
    return shown + (f" and {len(groups) - most} more" if len(groups) > most else "")
