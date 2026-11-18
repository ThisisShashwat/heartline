"""The time each duration engine credits for a subject, in total and per group."""

from fastapi import APIRouter

from heartline.durations import report
from heartline.durations.registry import ENGINES
from heartline.web.deps import Cursor
from heartline.web.models import Durations, EngineDurations, Group, Total
from heartline.web.params import DurationsParams

router = APIRouter(prefix="/api")


@router.get("/durations")
def durations(cur: Cursor, query: DurationsParams) -> Durations:
    """What `heartline durations` shows, for each engine asked for (all of them when none is): the
    credited time in total and per `group_by` group, with the engine's trust label."""
    params = query.engine_params(query.timeout, tuple(query.group_by or ()))
    found = [
        report.build_report(cur, query.subject, name, params)
        for name in query.engine or list(ENGINES)
    ]
    return Durations(subject=found[0].subject, tz=query.tz, engines=[_engine(f) for f in found])


def _engine(found: report.Report) -> EngineDurations:
    return EngineDurations(
        engine=found.engine,
        fidelity=found.fidelity,
        description=found.description,
        grouping=found.grouping,
        timeout_s=found.timeout_s,
        total=Total(**_fields(found.total)),
        group_by=list(found.group_by),
        groups=[
            Group(group=_group(found.group_by, values), **_fields(total))
            for values, total in found.groups
        ],
    )


def _fields(total: report.Total) -> dict:
    return {
        "heartbeats": total.heartbeats,
        "credited_s": total.credited_s,
        "server_s": total.server_s,
        "lost_s": total.lost_s,
    }


def _group(columns: tuple[str, ...], values: tuple) -> dict[str, str | None]:
    """Each group value as text, `day` included, so that the JSON is one type per field."""
    return {
        column: None if value is None else str(value)
        for column, value in zip(columns, values, strict=True)
    }
