"""Synthetic Hackatime exports for tests and demos (backlog T059, docs/synthetic.md).

**The output is not a person's data and says so**: the `export_info` of every file has a
`synthetic` entry (what made it, with which seed, and a sentence saying it is generated), which
makes `heartline import` store it with `source_format = 'synthetic'`, and its projects, machine and
paths carry the word. The same profile, days, seed and start date give the same bytes.

A profile is a function of a seeded random generator, the UTC midnight of the first day and a
number of days, yielding a dict per heartbeat in time order (`rows.export_row` makes the export row
of it). Its module says what it assumes.
"""

import json
import random
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from heartline.model.time import EPOCH_MAX, EPOCH_MIN
from heartline.synth import autonomous, human, prompted, source
from heartline.synth.rows import export_row, iso

NOTE = (
    "SYNTHETIC DATA made by `heartline synth` from a seeded random generator. It is not any "
    "person's activity. Use it for tests and demos, and never present it as real."
)
DEFAULT_START = date(2024, 1, 1)
DAY_S = 24 * 3600
HACKATIME_TIMEOUT_S = 120  # the cap the export's `total_duration_seconds` is computed with
MAX_DAYS = 3650


@dataclass(frozen=True)
class Profile:
    label: str  # what the generated sessions are, as a run's `mode` would say
    summary: str
    beats: Callable[[random.Random, int, int], Iterator[dict]]


PROFILES = {
    "human": Profile("human", "one person at an editor, in blocks, with breaks", human.beats),
    "autonomous": Profile(
        "autonomous", "an agent in a tool loop, day and night, one prompt a run", autonomous.beats
    ),
    "prompted": Profile(
        "human-prompted", "a person prompting an agent a cycle at a time", prompted.beats
    ),
}


@dataclass(frozen=True)
class Written:
    path: Path
    rows: int
    total_duration_s: int  # what the file says the server credited (Hackatime's rule)


def export_rows(profile: str, days: int, seed: int, start: date) -> Iterator[dict]:
    """The export rows, ids from 1. Raises ValueError for an unknown profile, a number of days
    outside 1 to `MAX_DAYS` or a span that leaves the times heartline reads."""
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}, expected one of: {', '.join(PROFILES)}")
    if not 1 <= days <= MAX_DAYS:
        raise ValueError(f"days must be from 1 to {MAX_DAYS}, not {days}")
    first = midnight(start)
    if first < EPOCH_MIN or first + (days + 1) * DAY_S >= EPOCH_MAX:
        raise ValueError(f"{days} days from {start} leave the times heartline reads")
    beats = PROFILES[profile].beats(random.Random(seed), first, days)
    lags = source.arrivals(seed)  # a generator of its own: the profile's stream is not shared
    return (export_row(n, beat, source.lag_s(lags, beat)) for n, beat in enumerate(beats, 1))


def write_export(
    path: Path, profile: str, days: int, seed: int, start: date = DEFAULT_START
) -> Written:
    """Write the file. The rows are generated twice, the first time to count them and to total
    their duration for `export_info` (which comes first in the file), so that nothing is held in
    memory and the header is right. The generator is deterministic, so both passes agree."""
    rows = export_rows(profile, days, seed, start)  # raises before the file is opened
    count, total = tally(row["time"] for row in rows)
    info = header(profile, days, seed, start, count, total)
    with path.open("w", encoding="utf-8", newline="\n") as file:
        file.write(f'{{"export_info": {json.dumps(info)},\n"heartbeats": [\n')
        for n, row in enumerate(export_rows(profile, days, seed, start)):
            file.write(("" if n == 0 else ",\n") + json.dumps(row))
        file.write("\n]}\n")
    return Written(path, count, total)


def tally(times: Iterator[str]) -> tuple[int, int]:
    """How many heartbeats there are and the seconds Hackatime credits for them: the gap to the
    heartbeat before, capped at 120 s, for each but the first."""
    count, total, previous = 0, 0, None
    for text in times:
        seconds = int(datetime.fromisoformat(text).timestamp())
        total += 0 if previous is None else min(seconds - previous, HACKATIME_TIMEOUT_S)
        count, previous = count + 1, seconds
    return count, total


def header(profile: str, days: int, seed: int, start: date, count: int, total_s: int) -> dict:
    end = midnight(start) + days * DAY_S
    last_day = datetime.fromtimestamp(end - 1, UTC).date().isoformat()
    return {
        "exported_at": iso(end),
        "date_range": {"start_date": start.isoformat(), "end_date": last_day},
        "total_heartbeats": count,
        "total_duration_seconds": total_s,
        "synthetic": {
            "note": NOTE,
            "generator": "heartline synth",
            "profile": profile,
            "label": PROFILES[profile].label,
            "seed": seed,
            "days": days,
            "start_date": start.isoformat(),
        },
    }


def midnight(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp())
