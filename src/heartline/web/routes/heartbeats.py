"""The heartbeats of a window, as points or, past the limit, as time buckets."""

from fastapi import APIRouter

from heartline.durations.report import resolve_subject, subject_relation
from heartline.sessions.timeline import build_timeline
from heartline.web.deps import Cursor
from heartline.web.models import HeartbeatBucket, HeartbeatPoint, HeartbeatWindow
from heartline.web.params import HeartbeatsParams

router = APIRouter(prefix="/api")


@router.get("/heartbeats")
def heartbeats(cur: Cursor, query: HeartbeatsParams) -> HeartbeatWindow:
    """The heartbeats of one subject in `[since, until)` in time order, narrowed by `scope`.

    With at most `limit` of them they are all returned as `points`. With more, `points` is empty
    and `buckets` has at most `limit` time buckets of `bucket_s` seconds, aligned to multiples of
    it, each with its heartbeat count, how many are `ai coding` and how many are writes.
    """
    subject = resolve_subject(cur, query.subject)
    with subject_relation(cur, subject) as relation:
        found = build_timeline(cur, relation, query.engine_params(), query.limit)
    return HeartbeatWindow(
        subject=subject,
        total=found.total,
        first=found.first,
        last=found.last,
        limit=query.limit,
        bucket_s=found.bucket_s,
        points=[HeartbeatPoint(**point._asdict()) for point in found.points],
        buckets=[HeartbeatBucket(**bucket._asdict()) for bucket in found.buckets],
    )
