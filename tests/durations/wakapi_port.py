"""A literal Python port of Wakapi's `getLive` loop, the oracle the Wakapi engine is held to.

Written from `DurationService.getLive` in vendor-src/wakapi/services/duration.go and
`NewDurationFromHeartbeat` in models/duration.go, name for name, and nothing else: the engine is a
query that does not keep a `latest` duration, and this keeps one. Go counts in integer nanoseconds
and this in floats, which agree on the dyadic times the tests generate (tests/factories.py).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass
class Duration:
    time: float  # of the first heartbeat
    duration: float
    group_hash: tuple
    seq: int  # of the first heartbeat


def extension_of(entity: str) -> str:
    """`NewDurationFromHeartbeat`'s file extension: the last one or two dot-separated parts."""
    filename = entity
    separators = [filename.rfind("/"), filename.rfind("\\")]  # LastIndexAny(filename, "/\\")
    if (i := max(separators)) != -1:
        filename = filename[i + 1 :]
    parts = filename.split(".")
    if len(parts) > 1:
        start = max(len(parts) - 2, 1)
        return ".".join(parts[start:])
    return ""


def group_hash(heartbeat: Any) -> tuple:
    """What `Hashed` compares, with the entity ignored: the fields `HashInclude` lets through."""
    return (
        heartbeat.project or "",
        heartbeat.language or "",
        heartbeat.editor or "",
        heartbeat.operating_system or "",
        heartbeat.machine or "",
        heartbeat.category or "",
        heartbeat.ai_model or "",
        heartbeat.branch or "",
        extension_of(heartbeat.entity or ""),
    )


def excluded(heartbeat: Any) -> bool:
    """`ExcludeFromDurations`: type app with category ai coding."""
    return (heartbeat.type or "") == "app" and (heartbeat.category or "") == "ai coding"


def get_live(
    heartbeats: list[Any], timeout: float, day_of: Callable[[float], object]
) -> list[Duration]:
    """The durations `getLive` builds from heartbeats in `(time, seq)` order.

    Each heartbeat needs `time`, `seq` and the fields of `group_hash`, and `day_of` maps a time to
    its local day (`BeginOfDay` in the user's zone).
    """
    heartbeat_padding = 0.0
    durations: list[Duration] = []
    latest: Duration | None = None

    for h in (h for h in heartbeats if not excluded(h)):
        d1 = Duration(h.time, 0.0, group_hash(h), h.seq)

        # first heartbeat
        if latest is None:
            durations.append(d1)
            latest = d1
            continue

        same_day = day_of(d1.time) == day_of(latest.time)
        dur = d1.time - (latest.time + latest.duration) if same_day else 0.0
        latest.duration += dur if dur < timeout else heartbeat_padding

        if dur >= timeout or latest.group_hash != d1.group_hash or not same_day:
            durations.append(d1)
            latest = d1

    return durations
