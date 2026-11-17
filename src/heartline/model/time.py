"""Heartbeat time normalisation (architecture.md section 3, rule 2).

Ported from `normalize_epoch_time` and `normalize_heartbeat_time` in Hackatime's
`app/services/heartbeat_ingest.rb` (commit 64955ee0, read 2026-11-18). A time is Unix epoch seconds
in [EPOCH_MIN, EPOCH_MAX). Hackatime's own bounds are kept, so a time before 2001-09-09 or from
2033-05-18 on is rejected, as it would be by the server. A value outside that band is repaired only
when it is mechanically recognisable as milliseconds, microseconds or nanoseconds, or as a
1601-based (Windows FILETIME style) timestamp. Anything else is rejected with a reason, never
clamped.

Differences from Hackatime: a time string must carry a UTC offset (Ruby's `Time.parse` assumes the
local zone, which would make an import depend on the machine), and booleans are rejected.
"""

import math
import re
from datetime import datetime

EPOCH_MIN = 1_000_000_000
EPOCH_MAX = 2_000_000_000
WINDOWS_EPOCH_OFFSET = 11_644_473_600
SUBSECOND_SCALES = (1e3, 1e6, 1e9)

_NUMERIC_TEXT = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")
_SHOWN_CHARS = 40


class InvalidTime(ValueError):
    """The value is not a time heartline can place on the epoch, the message says why."""


def normalize_time(value: object) -> float:
    """Return epoch seconds for a number, a numeric string or an ISO 8601 string with an offset."""
    kind = value.__class__
    if (kind is float or kind is int) and EPOCH_MIN <= value < EPOCH_MAX:
        return float(value)  # the common case, kept free of the checks below
    return _repair_scale(_as_float(value))


def _as_float(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise InvalidTime(f"time must be a number or a string, not {type(value).__name__}")
    if isinstance(value, str):
        text = value.strip()
        return _finite(text) if _NUMERIC_TEXT.fullmatch(text) else _parse_iso(text)
    return _finite(value)


def _finite(value: int | float | str) -> float:
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise InvalidTime(f"time {_shown(value)} is not a finite number")
    return number


def _parse_iso(text: str) -> float:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise InvalidTime(f"time {_shown(text)} is not a number or an ISO 8601 timestamp") from None
    if moment.tzinfo is None:
        raise InvalidTime(f"ISO 8601 time {_shown(text)} has no UTC offset")
    return moment.timestamp()


def _repair_scale(seconds: float) -> float:
    if EPOCH_MIN <= seconds < EPOCH_MAX:
        return seconds
    for scale in SUBSECOND_SCALES:
        if EPOCH_MIN <= seconds / scale < EPOCH_MAX:
            return seconds / scale
    if EPOCH_MIN <= seconds - WINDOWS_EPOCH_OFFSET < EPOCH_MAX:
        return seconds - WINDOWS_EPOCH_OFFSET
    raise InvalidTime(
        f"time {seconds!r} is not epoch seconds in [{EPOCH_MIN}, {EPOCH_MAX}), "
        "nor milliseconds, microseconds, nanoseconds or a 1601-based timestamp of such a time"
    )


def _shown(value: object) -> str:
    text = repr(value)
    return text if len(text) <= _SHOWN_CHARS else text[:_SHOWN_CHARS] + "..."
