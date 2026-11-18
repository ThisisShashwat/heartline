"""Sessions: runs of work, with the time each engine credits for them."""

from fastapi import APIRouter

from heartline.sessions import metrics
from heartline.web.deps import Cursor
from heartline.web.models import EngineUsed, SessionMetrics, Sessions, Share
from heartline.web.params import SessionsParams

router = APIRouter(prefix="/api")


@router.get("/sessions")
def sessions(cur: Cursor, query: SessionsParams) -> Sessions:
    """What `heartline sessions` shows: each session's span, heartbeats, the credit of the gaps
    inside it under each engine, its write ratio and its project and language mix."""
    report = metrics.build_session_report(
        cur, query.subject, query.engine, query.engine_params(query.timeout), query.threshold
    )
    return Sessions(
        subject=report.subject,
        threshold_s=report.threshold_s,
        tz=query.tz,
        engines=[EngineUsed.model_validate(used, from_attributes=True) for used in report.engines],
        sessions=[_session(session) for session in report.sessions],
    )


def _session(session: metrics.SessionMetrics) -> SessionMetrics:
    return SessionMetrics(
        session=session.session,
        start=session.start,
        end=session.end,
        wall_s=session.wall_s,
        heartbeats=session.heartbeats,
        writes=session.writes,
        known_writes=session.known_writes,
        write_ratio=session.write_ratio,
        credited_s=session.credited_s,
        credit_ratio={name: session.credit_ratio(name) for name in session.credited_s},
        projects=[Share.model_validate(share, from_attributes=True) for share in session.projects],
        languages=[Share.model_validate(s, from_attributes=True) for s in session.languages],
    )
