"""The flags: what in the data a reviewer may want to look at, each with its evidence."""

import duckdb
from fastapi import APIRouter

from heartline.durations.base import EngineParams
from heartline.durations.report import resolve_subject, subject_relation
from heartline.flags import report
from heartline.flags.evaluate import build_flag_report
from heartline.sessions.sessionize import sessions
from heartline.web.deps import Cursor
from heartline.web.models import Flags
from heartline.web.params import FlagsParams, FlagsQuery

router = APIRouter(prefix="/api")


@router.get("/flags")
def flags(cur: Cursor, query: FlagsParams) -> Flags:
    """What `heartline flags --json` prints, with the flags' own default thresholds (the API has no
    `heartline.toml`): every flag asked for, with the settings it used, how much evidence it found
    and the first `limit` rows of it. With `session`, only the evidence inside that session."""
    params = query.engine_params()
    span = None if query.session is None else _session_span(cur, query, params)
    found = build_flag_report(
        cur,
        query.subject,
        query.flag,
        params,
        query.limit,
        threshold_s=query.threshold,
        span=span,
    )
    return Flags.model_validate(report.as_dict(found))


def _session_span(
    cur: duckdb.DuckDBPyConnection, query: FlagsQuery, params: EngineParams
) -> tuple[float, float]:
    """The first and last heartbeat of session `query.session`, numbered as `/api/sessions` does
    (over the same scope and window). Raises ValueError when the subject has no such session."""
    subject = resolve_subject(cur, query.subject)
    with subject_relation(cur, subject) as relation:
        found = sessions(cur, relation, params, query.threshold)
        rows = found.filter(f"session = {query.session}").fetchall()
    if not rows:
        raise ValueError(
            f"subject {subject!r} has no session {query.session} at a threshold of "
            f"{query.threshold:g} s"
        )
    _, start, end, _ = rows[0]
    return start, end
