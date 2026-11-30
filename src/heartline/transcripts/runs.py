"""The runs of `runs.jsonl`: one start event and one end event per agent run (backlog T033).

The file is the ground truth that labels a window of time, and it is written only by
`scripts/agent.sh`: this module reads it and never writes it. A start event has `run_id`, `at`
(RFC 3339, UTC), `task`, `model`, `mode`, `claude` and `wakatime_cli`; an end event has `run_id`,
`at`, `session_id`, `exit_code` and `is_error`. The reader keeps the keys it knows and ignores the
rest, and copes with what a crashed run leaves: a start with no end is an open run. A line it
cannot use (not JSON, not an object, an event it does not know, a missing or bad `run_id` or `at`,
an end whose start is missing, a repeat of an event it already has) is counted and skipped.

A run has at most one start and one end. When the file holds a second one, the first stays and the
later one is a `Repeat`: counted in `skipped`, listed in `RunsFile.repeats` and counted in
`Run.repeats`, so a command can warn and name the run. (`scripts/agent.sh` once wrote a second end
event for a run, one second after the real one, from a broken script tail; it must never replace
the real one.)

A run killed before `scripts/agent.sh` could write its end event is `incomplete`. It is never
dropped: it is read, listed and given a window. `transcripts/runends.py` can fill its end from the
last line of its transcript, and `end_source` records that the end was not an event.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path

import duckdb

from heartline.transcripts.lines import parse_timestamp

START = "start"
END = "end"
EVENT = "event"
TRANSCRIPT = "transcript"
NEVER = float("inf")


@dataclass(frozen=True)
class Run:
    run_id: str
    started_at: float  # epoch seconds
    ended_at: float | None  # the end event's time, or the transcript's last line (`end_source`)
    task: str | None
    model: str | None
    mode: str | None  # the label
    claude: str | None
    wakatime_cli: str | None
    session_id: str | None  # from the end event, or the transcript's file name
    exit_code: int | None
    is_error: bool | None
    end_source: str | None = None  # EVENT, TRANSCRIPT, or None when no end is known
    repeats: int = 0  # later start or end events of this run that were ignored

    @property
    def open(self) -> bool:
        """No end event: the run crashed, was killed, or is still going."""
        return self.end_source != EVENT

    @property
    def status(self) -> str:
        """`incomplete` (no end event), `error` (the file says so or the exit code is not 0), `ok`,
        or `?`."""
        if self.open:
            return "incomplete"
        if self.is_error or self.exit_code not in (0, None):
            return "error"
        return "ok" if self.exit_code == 0 and self.is_error is False else "?"


@dataclass(frozen=True)
class Repeat:
    """A later start or end event of a run that already has one: ignored, the first is kept."""

    run_id: str
    event: str  # START or END
    line: int  # 1-based, in the file


@dataclass(frozen=True)
class RunsFile:
    runs: list[Run]  # in the order their start events appear
    skipped: int  # non-empty lines that gave nothing, the repeats among them
    repeats: list[Repeat]  # the repeated events, in file order


def read_runs(path: Path) -> RunsFile:
    """The runs in the file. Raises OSError when it cannot be read."""
    starts: dict[str, dict] = {}
    ends: dict[str, dict] = {}
    repeats: list[Repeat] = []
    skipped = 0
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for number, text in enumerate(handle, start=1):
            if not text.strip():
                continue
            event = _event(text)
            if not _keep(event, starts, ends):
                skipped += 1
                if event is not None:
                    repeats.append(Repeat(event["run_id"], event["event"], number))
    skipped += sum(1 for run_id in ends if run_id not in starts)
    runs = [_run(start, ends.get(run_id), repeats) for run_id, start in starts.items()]
    return RunsFile(runs, skipped, repeats)


def _event(text: str) -> dict | None:
    """The event on a line with a usable `run_id` and `at` (turned into epoch seconds), or None."""
    try:
        event = json.loads(text)
        at = parse_timestamp(event["at"])
    except (ValueError, KeyError, TypeError, RecursionError):  # the last: a line nested very deep
        return None
    run_id = event.get("run_id")
    if event.get("event") not in (START, END) or not isinstance(run_id, str) or not run_id:
        return None
    return {**event, "at": at}


def _keep(event: dict | None, starts: dict[str, dict], ends: dict[str, dict]) -> bool:
    """File the event under its run, unless it is unusable or the run already has one of its kind.
    Returns whether it was used."""
    if event is None:
        return False
    table = starts if event["event"] == START else ends
    if event["run_id"] in table:
        return False
    table[event["run_id"]] = event
    return True


def _run(start: dict, end: dict | None, repeats: list[Repeat]) -> Run:
    end = end or {}
    return Run(
        run_id=start["run_id"],
        started_at=start["at"],
        ended_at=end.get("at"),
        task=_text(start.get("task")),
        model=_text(start.get("model")),
        mode=_text(start.get("mode")),
        claude=_text(start.get("claude")),
        wakatime_cli=_text(start.get("wakatime_cli")),
        session_id=_text(end.get("session_id")) or None,  # a killed run's end line has ""
        exit_code=_integer(end.get("exit_code")),
        is_error=end["is_error"] if isinstance(end.get("is_error"), bool) else None,
        end_source=EVENT if end else None,
        repeats=sum(1 for repeat in repeats if repeat.run_id == start["run_id"]),
    )


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _integer(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def save_runs(con: duckdb.DuckDBPyConnection, runs: list[Run]) -> None:
    """Put the runs in the `runs` table, replacing a run that is there already: a run that was
    open when it was first saved gets its end when the file is saved again."""
    con.executemany(
        "INSERT OR REPLACE INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                r.run_id,
                r.started_at,
                r.ended_at,
                r.task,
                r.model,
                r.mode,
                r.claude,
                r.wakatime_cli,
                r.session_id,
                r.exit_code,
                r.is_error,
                r.end_source,
                r.repeats,
            )
            for r in runs
        ],
    )


def load_runs(con: duckdb.DuckDBPyConnection) -> list[Run]:
    """The saved runs, oldest first."""
    rows = con.execute("SELECT * FROM runs ORDER BY started_at, run_id").fetchall()
    return [Run(*row) for row in rows]


def windows(runs: list[Run]) -> list[tuple[Run, float, float]]:
    """Each run with the window of time it owns, `[start, end)` in epoch seconds.

    The end is the run's end event. Where the end is the last line of the run's transcript
    (`end_source`), the window ends just after that line, so the heartbeat it made is inside. A run
    with no end at all ends where the next run starts (runs are sequential, so what comes after a
    crashed run belongs to the next one), or is open-ended when it is the last.
    """
    ordered = sorted(runs, key=lambda run: run.started_at)
    result = []
    for index, run in enumerate(ordered):
        end = run.ended_at
        if end is not None and run.end_source == TRANSCRIPT:
            end = math.nextafter(end, math.inf)
        elif end is None:
            following = ordered[index + 1 :]
            end = following[0].started_at if following else NEVER
        result.append((run, run.started_at, end))
    return result
