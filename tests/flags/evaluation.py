"""Helpers shared by the flag tests: run flags over the stored heartbeats."""

from heartline.durations.base import EngineParams
from heartline.flags.evaluate import build_flag_report

T = 1_700_000_000.0  # 22:13:20 UTC on 14 November 2023, a whole second
TICK = 1 / 1024  # a time that differs from another by a tick is exactly representable


def run(con, flag_id, overrides=None, params=None, limit=50, threshold_s=900.0, span=None):
    """The one `FlagResult` of `flag_id` over the subject `me`, with its default settings unless
    `overrides` (a dict of parameter values) says otherwise, and sessions ended by `threshold_s`.
    With `span` only the evidence that starts inside it is reported."""
    report = build_flag_report(
        con,
        "me",
        [flag_id],
        params or EngineParams(),
        limit,
        {flag_id: overrides or {}},
        threshold_s,
        span,
    )
    (result,) = report.results
    return result


def seen(result):
    """What a result shows as `(time offset from T, value)` pairs, in the order reported."""
    return [(row.start_time - T, row.value) for row in result.evidence]


def import_at(con, epoch_s):
    """Pretend every stored import happened at `epoch_s` (the default is the moment of the test)."""
    con.execute(
        "UPDATE imports SET imported_at = to_timestamp(?) AT TIME ZONE 'UTC'", [float(epoch_s)]
    )
