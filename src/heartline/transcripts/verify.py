"""Predicted against observed heartbeats, per run window (backlog T034, architecture.md section 10).

A predictor that is not measured against what the server recorded is a guess. For one run, the
predicted heartbeats and the observed ones of its window are matched one to one by `(type,
entity)` and by time within a tolerance, and the report gives precision (the share of predicted
heartbeats that were observed) and recall (the share of observed heartbeats that were predicted).
Only observed heartbeats of the category the parser emits (`ai coding`) are compared, since a
human heartbeat in the same window is not something a transcript can predict.

Two more questions are asked of the observed data:

- **Does `ai_session` identify the run?** If the observed `ai_session` equals the Claude
  `session_id` in the run's end event, that is the precise join key. `SessionKey` counts the
  heartbeats of the window that have it, have another one or have none, and says whether the key
  holds. Whatever has another session or none cannot be attributed to the run by it, and the share
  is reported, so contamination is measured and not assumed to be zero.
- **Where do the seconds go?** Each side is credited by the engine, and the seconds the engine
  loses are split by cause, which is the outcome of the gap (`capped` by Hackatime's timeout,
  `dropped` by WakaTime's, `split` by Wakapi's rules).

The entity is compared as it is. wakatime-cli may rewrite a path before it is sent (that code is
not vendored, rules 12.2), and a rewritten entity is then both an unpredicted and an unobserved
heartbeat; the report cannot tell it from a real miss.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import NamedTuple

import duckdb

from heartline.durations.base import EngineParams
from heartline.durations.registry import get_engine
from heartline.durations.report import resolve_subject, subject_relation
from heartline.transcripts.predict import CATEGORY
from heartline.transcripts.runs import NEVER, Run, load_runs, windows

DEFAULT_TOLERANCE_S = 60.0  # the relabel's own window for calling two heartbeats one


class Beat(NamedTuple):
    time: float
    type: str | None
    entity: str | None


@dataclass(frozen=True)
class Matching:
    predicted: int
    observed: int
    matched: int

    @property
    def precision(self) -> float | None:
        """Matched over predicted. None when nothing was predicted."""
        return self.matched / self.predicted if self.predicted else None

    @property
    def recall(self) -> float | None:
        """Matched over observed. None when nothing was observed."""
        return self.matched / self.observed if self.observed else None


def match_beats(
    predicted: Sequence[Beat], observed: Sequence[Beat], tolerance_s: float
) -> Matching:
    """How many predicted heartbeats can be paired with an observed one of the same type and
    entity at most `tolerance_s` seconds away, each used once. For each `(type, entity)` the times
    are sorted and walked together, pairing the earliest unpaired two that are close enough, which
    gives the largest possible number of pairs on a line."""
    by_key: dict[tuple, tuple[list[float], list[float]]] = defaultdict(lambda: ([], []))
    for beat in predicted:
        by_key[(beat.type, beat.entity)][0].append(beat.time)
    for beat in observed:
        by_key[(beat.type, beat.entity)][1].append(beat.time)
    matched = sum(_pairs(sorted(p), sorted(o), tolerance_s) for p, o in by_key.values())
    return Matching(len(predicted), len(observed), matched)


def _pairs(predicted: list[float], observed: list[float], tolerance_s: float) -> int:
    i = j = pairs = 0
    while i < len(predicted) and j < len(observed):
        if abs(predicted[i] - observed[j]) <= tolerance_s:
            pairs += 1
            i += 1
            j += 1
        elif predicted[i] < observed[j]:
            i += 1
        else:
            j += 1
    return pairs


@dataclass(frozen=True)
class SessionKey:
    """The heartbeats of a run's window by their `ai_session`, against the run's `session_id`."""

    window: int  # all heartbeats of the subject in the window
    same: int  # `ai_session` equals the run's session
    other: int  # another `ai_session`
    none: int  # no `ai_session`

    @property
    def unattributed(self) -> int:
        return self.other + self.none

    @property
    def unattributed_share(self) -> float | None:
        return self.unattributed / self.window if self.window else None

    @property
    def holds(self) -> bool | None:
        """Whether every heartbeat that has an `ai_session` has the run's: True, False, or None
        when no heartbeat has one, which is no evidence either way."""
        if self.same + self.other == 0:
            return None
        return self.other == 0


@dataclass(frozen=True)
class SideCredit:
    heartbeats: int
    credited_s: float
    lost_s: dict[str, float]  # per outcome: the seconds of gaps the engine did not credit


@dataclass(frozen=True)
class RunValidation:
    run: Run
    start: float
    end: float
    tolerance_s: float
    matching: Matching
    session: SessionKey | None  # None when the run has no session id (no end event)
    observed: dict[str, SideCredit]  # per engine
    predicted: dict[str, SideCredit]


def validate_runs(
    con: duckdb.DuckDBPyConnection,
    observed: str,
    predicted: str,
    engine_names: list[str] | None,
    params: EngineParams,
    tolerance_s: float = DEFAULT_TOLERANCE_S,
) -> list[RunValidation]:
    """Every saved run, oldest first, with its window checked. `params` gives the scope, zone and
    timeout for the engines; its window is replaced by each run's own.

    Raises ValueError for a tolerance that is not positive, or an engine, scope or subject that
    does not exist.
    """
    if not tolerance_s > 0:
        raise ValueError(f"the tolerance must be a positive number of seconds, got {tolerance_s!r}")
    engines = [get_engine(name) for name in dict.fromkeys(engine_names or ["hackatime"])]
    spans = windows(load_runs(con))
    seen = resolve_subject(con, observed), resolve_subject(con, predicted)
    return [
        _validate(con, run, start, end, seen, engines, params, tolerance_s)
        for run, start, end in spans
    ]


def _validate(con, run, start, end, subjects, engines, params, tolerance_s) -> RunValidation:
    observed, predicted = subjects
    window = replace(params, group_by=(), window=(start, end))
    observed_beats = _beats(con, observed, start, end, CATEGORY)
    predicted_beats = _beats(con, predicted, start, end, CATEGORY)
    return RunValidation(
        run,
        start,
        end,
        tolerance_s,
        match_beats(predicted_beats, observed_beats, tolerance_s),
        _session_key(con, observed, start, end, run.session_id),
        _credit(con, observed, engines, window),
        _credit(con, predicted, engines, window),
    )


def _beats(con, subject: str, start: float, end: float, category: str) -> list[Beat]:
    rows = con.execute(
        "SELECT time, type, entity FROM heartbeats "
        "WHERE subject = ? AND category = ? AND time >= ? AND time < ?",
        [subject, category, start, end],
    ).fetchall()
    return [Beat(*row) for row in rows]


def _session_key(con, subject: str, start: float, end: float, session_id: str | None):
    if session_id is None:
        return None
    ((total, same, other),) = con.execute(
        "SELECT count(*), count(*) FILTER (WHERE ai_session = ?), "
        "count(*) FILTER (WHERE ai_session IS NOT NULL AND ai_session <> ?) "
        "FROM heartbeats WHERE subject = ? AND time >= ? AND time < ?",
        [session_id, session_id, subject, start, end],
    ).fetchall()
    return SessionKey(total, same, other, total - same - other)


def _credit(con, subject: str, engines, params: EngineParams) -> dict[str, SideCredit]:
    found = {}
    with subject_relation(con, subject) as relation:
        for engine in engines:
            credits = engine.credits(con, relation, params)
            ((count, total),) = credits.aggregate(
                "count(*), coalesce(sum(credit_s), 0.0)"
            ).fetchall()
            lost = credits.aggregate(
                "outcome, coalesce(sum(gap_s - credit_s), 0.0)", "outcome"
            ).fetchall()
            found[engine.name] = SideCredit(count, total, dict(lost))
    return found


def as_dict(v: RunValidation) -> dict:
    """The JSON of one validated run: what `heartline runs validate --json` prints and
    `/api/runs/validation` answers. An open last run's window end (infinite) is None."""
    return {
        "run_id": v.run.run_id,
        "task": v.run.task,
        "label": v.run.mode,
        "status": v.run.status,
        "end_source": v.run.end_source,
        "start": v.start,
        "window_end": None if v.end == NEVER else v.end,
        "tolerance_s": v.tolerance_s,
        "matching": {
            "predicted": v.matching.predicted,
            "observed": v.matching.observed,
            "matched": v.matching.matched,
            "precision": v.matching.precision,
            "recall": v.matching.recall,
        },
        "session": None if v.session is None else _key_dict(v),
        "observed": _side_dict(v.observed),
        "predicted": _side_dict(v.predicted),
    }


def _key_dict(v: RunValidation) -> dict:
    key = v.session
    return {
        "session_id": v.run.session_id,
        "window": key.window,
        "same": key.same,
        "other": key.other,
        "none": key.none,
        "unattributed_share": key.unattributed_share,
        "holds": key.holds,
    }


def _side_dict(side: dict[str, SideCredit]) -> dict:
    return {
        name: {"heartbeats": c.heartbeats, "credited_s": c.credited_s, "lost_s": c.lost_s}
        for name, c in side.items()
    }
