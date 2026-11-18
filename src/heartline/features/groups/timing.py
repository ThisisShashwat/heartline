"""Timing features: how many heartbeats a session has, how long it lasts and how its gaps look.

The gaps of a session are the gaps between its consecutive heartbeats. The gap into its first
heartbeat is between two sessions and belongs to neither (the input column `starts` marks that
heartbeat), so a session of one heartbeat has no gaps and the features that need them are NULL.
Every engine is credited at its own default timeout, so `credited_s_hackatime` means the same thing
in every table (`assemble` ignores a timeout in the params for that reason).
"""

from heartline.durations.registry import ENGINES, get_engine
from heartline.features.registry import Feature, check_unique, credit_column

CAP_S = get_engine("hackatime").default_timeout_s

IN_SESSION = "NOT starts"  # a gap is the session's when its heartbeat does not begin one
GAPS = f"FILTER (WHERE {IN_SESSION})"
WALL = "(max(time) - min(time))"
NONZERO_WALL = f"nullif({WALL}, 0)"  # NULL for a session that is one instant


def _credited(engine: str) -> str:
    return f"coalesce(sum({credit_column(engine)}) {GAPS}, 0.0)"


def _credited_feature(engine: str) -> Feature:
    return Feature(
        f"credited_s_{engine}",
        1,
        "DOUBLE",
        f"The seconds the {engine} engine credits for the gaps inside the session, at its own "
        "default timeout.",
        _credited(engine),
    )


def _ratio_feature(engine: str) -> Feature:
    return Feature(
        f"credit_ratio_{engine}",
        1,
        "DOUBLE",
        f"The credited seconds under the {engine} engine over the session's wall seconds, NULL "
        "for a session that is one instant.",
        f"{_credited(engine)} / {NONZERO_WALL}",
    )


def _quantile_feature(percent: int) -> Feature:
    return Feature(
        f"gap_p{percent}_s",
        1,
        "DOUBLE",
        f"The {percent}th percentile of the gaps between the session's heartbeats in seconds, "
        "interpolated linearly, NULL for a session of one heartbeat.",
        f"quantile_cont(gap_s, {percent / 100}) {GAPS}",
    )


FEATURES = check_unique(
    [
        Feature(
            "heartbeats",
            1,
            "BIGINT",
            "The number of heartbeats in the session.",
            "count(*)",
        ),
        Feature(
            "wall_s",
            1,
            "DOUBLE",
            "The seconds from the session's first heartbeat to its last, 0 for one heartbeat.",
            WALL,
        ),
        *(_credited_feature(engine) for engine in ENGINES),
        *(_ratio_feature(engine) for engine in ENGINES),
        *(_quantile_feature(percent) for percent in (50, 90, 99)),
        Feature(
            "gap_cv",
            1,
            "DOUBLE",
            "The sample standard deviation of the session's gaps over their mean, NULL for fewer "
            "than two gaps or when every gap is 0.",
            f"stddev_samp(gap_s) {GAPS} / nullif(avg(gap_s) {GAPS}, 0)",
        ),
        Feature(
            "capped_gap_fraction",
            1,
            "DOUBLE",
            f"The share of the session's gaps that are at least the Hackatime cap of {CAP_S:g} "
            "seconds, NULL for a session of one heartbeat.",
            f"count(*) FILTER (WHERE {IN_SESSION} AND gap_s >= {CAP_S!r}) "
            f"/ nullif(count(*) {GAPS}, 0)",
        ),
        Feature(
            "rate_per_min",
            1,
            "DOUBLE",
            "The gaps per minute of wall time, so one heartbeat every 10 seconds is 6, NULL for a "
            "session that is one instant.",
            f"(count(*) - 1) * 60.0 / {NONZERO_WALL}",
        ),
    ]
)
