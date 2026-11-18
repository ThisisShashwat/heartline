"""Credited time per run: what was observed and what was predicted in each run's window (T033).

A run owns the window `[start, end)` of `runs.windows`. For a subject, the heartbeats in that
window are credited by each engine, with the engine's usual rule (the first heartbeat inside the
window earns nothing, a gap is measured only between heartbeats of the window). Two subjects are
compared the same way: the observed one (heartbeats Hackatime recorded) and the predicted one
(`heartline transcripts predict`). Either can be left out.
"""

from dataclasses import dataclass, replace

import duckdb

from heartline.durations.base import EngineParams
from heartline.durations.registry import get_engine
from heartline.durations.report import resolve_subject, subject_relation
from heartline.durations.scoped import scoped_rows
from heartline.transcripts.runs import Run, load_runs, windows


@dataclass(frozen=True)
class WindowCredit:
    heartbeats: int  # in the window, after the scope
    credited_s: dict[str, float]  # per engine


@dataclass(frozen=True)
class RunRow:
    run: Run
    start: float
    end: float  # `inf` for the last run when it has no end event
    observed: WindowCredit | None
    predicted: WindowCredit | None


def build_runs_report(
    con: duckdb.DuckDBPyConnection,
    observed: str | None,
    predicted: str | None,
    engine_names: list[str] | None,
    params: EngineParams,
) -> list[RunRow]:
    """The saved runs with their credit, oldest first. `params` gives the scope, the zone and a
    timeout for every engine; its window is replaced by each run's own.

    Raises ValueError for anything the user chose wrongly: engine, scope, subject.
    """
    engines = [get_engine(name) for name in dict.fromkeys(engine_names or ["hackatime"])]
    spans = windows(load_runs(con))
    observed_credit = _credits(con, observed, engines, params, spans)
    predicted_credit = _credits(con, predicted, engines, params, spans)
    return [
        RunRow(run, start, end, observed_credit.get(run.run_id), predicted_credit.get(run.run_id))
        for run, start, end in spans
    ]


def _credits(con, subject, engines, params, spans) -> dict[str, WindowCredit]:
    """Each run's credit for `subject`, keyed by run id, or nothing when there is no subject."""
    if subject is None:
        return {}
    found = {}
    with subject_relation(con, resolve_subject(con, subject)) as relation:
        for run, start, end in spans:
            window = replace(params, group_by=(), window=(start, end))
            ((count,),) = con.sql(scoped_rows(relation, window)).aggregate("count(*)").fetchall()
            found[run.run_id] = WindowCredit(
                count, {e.name: _total(con, relation, e, window) for e in engines}
            )
    return found


def _total(con, relation: str, engine, params: EngineParams) -> float:
    credits = engine.credits(con, relation, params)
    ((total,),) = credits.aggregate("coalesce(sum(credit_s), 0.0)").fetchall()
    return total
