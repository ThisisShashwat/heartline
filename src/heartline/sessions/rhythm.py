"""When the credited time happened: seconds credited by local day and hour (backlog T069).

A credit row belongs to the heartbeat that ends its gap (`durations/base.py`), so the seconds of a
gap are counted in the day and hour of that heartbeat, even when the gap began in the hour before.
That is the same rule the sessions use for "inside" and "between". The cells are sparse: only a
day and hour that earned something appear, oldest first.
"""

from dataclasses import dataclass, replace
from datetime import date

import duckdb

from heartline.durations.base import EngineParams, check_zone
from heartline.durations.registry import get_engine
from heartline.durations.report import subject_relation
from heartline.durations.scoped import text
from heartline.store.queries import resolve_subject


@dataclass(frozen=True)
class Cell:
    day: date  # the local calendar day
    hour: int  # the local hour, 0 to 23
    credited_s: float


@dataclass(frozen=True)
class Rhythm:
    subject: str
    engine: str
    tz: str
    total_s: float  # what the cells add up to, which is the engine's total credit
    cells: list[Cell]


def build_rhythm(
    con: duckdb.DuckDBPyConnection, subject: str | None, engine_name: str, params: EngineParams
) -> Rhythm:
    """Raises ValueError for a wrong engine, subject, scope or zone."""
    check_zone(params.tz)
    engine = get_engine(engine_name)
    subject = resolve_subject(con, subject)
    with subject_relation(con, subject) as relation:
        credits = engine.credits(con, relation, replace(params, group_by=()))
        local = f"to_timestamp(time) AT TIME ZONE {text(params.tz)}"
        rows = credits.aggregate(
            f"CAST(date_trunc('day', {local}) AS DATE) AS day, "
            f"CAST(date_part('hour', {local}) AS INTEGER) AS hour, sum(credit_s) AS credited_s",
            "day, hour",
        ).order("day, hour")
        cells = [Cell(*row) for row in rows.fetchall() if row[2] > 0]
    return Rhythm(subject, engine.name, params.tz, sum(c.credited_s for c in cells), cells)


def as_dict(rhythm: Rhythm) -> dict:
    return {
        "subject": rhythm.subject,
        "engine": rhythm.engine,
        "tz": rhythm.tz,
        "total_s": rhythm.total_s,
        "cells": [
            {"day": str(cell.day), "hour": cell.hour, "credited_s": cell.credited_s}
            for cell in rhythm.cells
        ],
    }
