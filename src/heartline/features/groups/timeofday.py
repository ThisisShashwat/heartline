"""Time-of-day features: when in the local day a session happens.

Local means the wall clock in the zone the params give (`--tz`), daylight saving included, read from
`local_time`. The same session has different features in different zones, which is the point: a
run at 03:00 in Bengaluru is a night run there and an afternoon one in Los Angeles. The start of a
session is its first heartbeat in time, which on the night the clocks go back is not the heartbeat
with the smallest wall clock.

The item that asked for these listed an "active-span fraction" and defined it nowhere. It is built
here as the share of the 24 clock hours in which the session has a heartbeat, so a session that
runs round the clock is 1 and the feature is not a copy of `wall_s` (decisions.md).
"""

from heartline.features.registry import Feature, InputColumn, check_unique

NIGHT_FROM_H = 22  # a heartbeat from 22:00 up to, not including, 06:00 is a night heartbeat
NIGHT_TO_H = 6

COLUMNS = [
    InputColumn(
        "local_hour",
        "date_part('hour', local_time) + date_part('minute', local_time) / 60.0 "
        "+ date_part('microsecond', local_time) / 3.6e9",
    ),
]

FEATURES = check_unique(
    [
        Feature(
            "start_hour_local",
            1,
            "DOUBLE",
            "The local hour of day at which the session's first heartbeat falls, from 0 up to "
            "24, with the minutes as a fraction.",
            "arg_min(local_hour, time)",
        ),
        Feature(
            "night_share",
            1,
            "DOUBLE",
            f"The share of the session's heartbeats made from {NIGHT_FROM_H}:00 up to "
            f"{NIGHT_TO_H:02d}:00 local time.",
            f"count(*) FILTER (WHERE local_hour >= {NIGHT_FROM_H} OR local_hour < {NIGHT_TO_H}) "
            "/ count(*)",
        ),
        Feature(
            "start_weekday_local",
            1,
            "BIGINT",
            "The local day of the week of the session's first heartbeat, 1 for Monday up to 7 "
            "for Sunday.",
            "isodow(arg_min(local_time, time))",
        ),
        Feature(
            "active_hours_fraction",
            1,
            "DOUBLE",
            "The share of the 24 local clock hours in which the session has a heartbeat, so a "
            "session that runs round the clock is 1.",
            "count(DISTINCT CAST(floor(local_hour) AS INTEGER)) / 24.0",
        ),
    ]
)
