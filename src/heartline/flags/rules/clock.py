"""Clock rules: times that do not fit with when a heartbeat was received (backlog T041).

Three views of the same thing. A time later than the moment of receipt cannot be a time that was
read from a clock that was right. A `created_at` long after the time is a heartbeat sent late, which
queues do on purpose. A whole-second time in a source that sends fractions is a time that did not
come from the usual client's clock. Each is a fact about the data and none says who did it.

The input has `time`, `created_at`, `category`, `source_format` and `imported_at_s`, the epoch
seconds of the import that brought the row in (`evaluate.flag_rows`).
"""

from heartline.flags.registry import Flag, Param, check_unique

FUTURE_TIME = Flag(
    "future_time",
    "Heartbeats whose time is later than the moment they were received: created_at when the row "
    "has one, else the moment the file that holds it was imported.",
    "A device clock set ahead, or a local time sent as if it were UTC, does the same, so look at "
    "whether the excess is a round number of hours (a zone) or arbitrary.",
    (
        Param(
            "tolerance_s",
            300.0,
            "How far a time may run ahead of its reference before it counts, 5 minutes, because "
            "a clock that is a little off is ordinary.",
        ),
    ),
    """
    WITH received AS (
        SELECT seq, time, coalesce(created_at, imported_at_s) AS received_at,
               created_at IS NOT NULL AS from_server
        FROM {rows}
    )
    SELECT seq, time AS start_time, time AS end_time, time - received_at AS value,
           'time is ' || printf('%.1f', time - received_at) || ' s after '
           || CASE WHEN from_server THEN 'created_at, when the server received it'
                   ELSE 'the moment the file that holds it was imported' END AS detail
    FROM received
    WHERE time - received_at > {tolerance_s}
    """,
    look_next=(
        "Compare `time` with `created_at` on each listed heartbeat: an excess of whole hours "
        "points to a zone, and any other excess to a clock."
    ),
)

LATE_ARRIVAL = Flag(
    "late_arrival",
    "Heartbeats the server received long after their own time, with how long and in which "
    "category.",
    "wakatime-cli's offline queue and its AI sync both send heartbeats late by design "
    "(docs/claude-parser-rules.md section 12.1), so lateness alone shows nothing; what matters is "
    "how it is spread over the data.",
    (
        Param(
            "min_lag_s",
            86_400.0,
            "The smallest lag that counts, one day, because shorter lags are common when a "
            "machine was offline for a while.",
        ),
    ),
    """
    SELECT seq, time AS start_time, time AS end_time, created_at - time AS value,
           'created_at is ' || printf('%.1f', (created_at - time) / 3600.0)
           || ' h after time (category ' || coalesce(category, 'none') || ')' AS detail
    FROM {rows}
    WHERE created_at - time > {min_lag_s}
    """,
    look_next=(
        "Look at `created_at` and `category` on the listed heartbeats, and at whether the late "
        "ones sit on a few days or on every day."
    ),
)

WHOLE_SECOND_TIMES = Flag(
    "whole_second_times",
    "Heartbeats with a whole-second time in a source where most heartbeats have a fraction of a "
    "second.",
    "A client that sends whole seconds (a script, a plugin that rounds) looks the same; the flag "
    "only looks at a source that mostly sends fractions, and the Hackatime export, which always "
    "cuts times to whole seconds, never triggers it.",
    (
        Param(
            "fraction_share",
            0.9,
            "The share of a source's heartbeats that must have a fraction before the source "
            "counts as one that sends them, at least 9 in 10.",
            maximum=1.0,
        ),
        Param(
            "min_rows",
            20.0,
            "The fewest heartbeats a source needs before its share means anything.",
            minimum=1.0,
        ),
    ),
    """
    WITH sources AS (
        SELECT source_format, count(*) AS total,
               avg(CASE WHEN time = floor(time) THEN 0.0 ELSE 1.0 END) AS fractional_share
        FROM {rows}
        GROUP BY source_format
    )
    SELECT r.seq, r.time AS start_time, r.time AS end_time, s.fractional_share AS value,
           'time is a whole second, where ' || printf('%.1f', 100 * s.fractional_share)
           || ' percent of the ' || CAST(s.total AS VARCHAR) || ' heartbeats from '
           || r.source_format || ' have a fraction' AS detail
    FROM {rows} AS r
    JOIN sources AS s ON r.source_format = s.source_format
    WHERE s.total >= {min_rows} AND s.fractional_share >= {fraction_share}
      AND r.time = floor(r.time)
    """,
    look_next=(
        "Look at `source_format` and `user_agent` on the listed heartbeats: a client that rounds "
        "its times sends whole seconds."
    ),
)

FLAGS = [FUTURE_TIME, LATE_ARRIVAL, WHOLE_SECOND_TIMES]
check_unique([flag.id for flag in FLAGS])
