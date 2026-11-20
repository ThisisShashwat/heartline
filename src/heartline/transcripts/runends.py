"""The end of a run that has no end event, from the last line of its own transcript (T095).

`scripts/agent.sh` writes a run's end event after `claude -p` exits. A run killed before that (an
app restart, a power cut) has a start line and nothing else, and `runs.windows` would give it every
second until the next run starts: with a long outage between the two, hours that nobody worked in
would carry the run's label. A worker's own transcript says when it really stopped.

The transcript of a run with no end event is found by its first line: a worker's session starts
within seconds of the start event, so exactly one transcript directly under the root whose first
timestamped line lies in `[start, start + SLACK_S]` and before the next run's start is the run's.
None, or several, is not a match: guessing would put a stranger's time in a run. The end is the
latest timestamp in that transcript (a line cut off by the kill is skipped, as everywhere), and a
transcript that goes on after the next run started is refused, since runs are sequential. A
subagent's transcript is never a candidate. Runs that have an end event are not touched.
"""

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from heartline.transcripts.claude import SUFFIX, Malformed, read_lines, session_id_of
from heartline.transcripts.runs import NEVER, TRANSCRIPT, Run

SLACK_S = 300.0


@dataclass(frozen=True)
class Resolution:
    """What became of a run with no end event: the run (with an end when one was found) and why."""

    run: Run
    found: bool
    reason: str


@dataclass(frozen=True)
class _Start:
    path: Path
    first: float


def resolve_ends(runs: list[Run], root: Path) -> tuple[list[Run], list[Resolution]]:
    """The runs in the order given, each run with no end event given its end when its transcript
    is found under `root`, and one `Resolution` per such run. Raises OSError when `root` cannot be
    listed or a candidate transcript cannot be read."""
    starts = _starts(root)
    following = _next_starts(runs)
    resolutions = [_resolve(run, following[run.run_id], starts, root) for run in runs if run.open]
    by_id = {resolution.run.run_id: resolution.run for resolution in resolutions}
    return [by_id.get(run.run_id, run) for run in runs], resolutions


def _next_starts(runs: list[Run]) -> dict[str, float]:
    ordered = sorted(runs, key=lambda run: run.started_at)
    after = [*(run.started_at for run in ordered[1:]), NEVER]
    return {run.run_id: start for run, start in zip(ordered, after, strict=False)}


def _starts(root: Path) -> list[_Start]:
    """The transcripts directly under `root` that have a timestamped line, with their first."""
    found = []
    for path in sorted(root.iterdir()):
        if path.suffix == SUFFIX and path.is_file() and (first := _first_time(path)) is not None:
            found.append(_Start(path, first))
    return found


def _first_time(path: Path) -> float | None:
    for item in read_lines(path):
        if not isinstance(item, Malformed) and item.timestamp is not None:
            return item.timestamp
    return None


def _last_time(path: Path) -> float:
    """The latest timestamp in a transcript that has at least one."""
    times = (
        item.timestamp
        for item in read_lines(path)
        if not isinstance(item, Malformed) and item.timestamp is not None
    )
    return max(times)


def _resolve(run: Run, next_start: float, starts: list[_Start], root: Path) -> Resolution:
    candidates = [
        s
        for s in starts
        if run.started_at <= s.first <= run.started_at + SLACK_S and s.first < next_start
    ]
    if not candidates:
        return _unmatched(run, f"no transcript under {root} starts within {SLACK_S:g} s of it")
    if len(candidates) > 1:
        names = ", ".join(s.path.name for s in candidates)
        return _unmatched(
            run,
            f"{len(candidates)} transcripts start within {SLACK_S:g} s of it, so"
            f" none is taken for its own ({names})",
        )
    (match,) = candidates
    last = _last_time(match.path)
    if last >= next_start:
        return _unmatched(
            run, f"its transcript {match.path.name} goes on after the next run started"
        )
    found = replace(run, ended_at=last, session_id=session_id_of(match.path), end_source=TRANSCRIPT)
    return Resolution(found, True, f"its end is the last line of {match.path.name}, {_utc(last)}")


def _unmatched(run: Run, why: str) -> Resolution:
    return Resolution(run, False, why)


def _utc(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
