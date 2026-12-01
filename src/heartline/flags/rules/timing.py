"""Timing rules: the shape of the gaps inside a session (backlog T042).

All three look at a session's own gaps, the gaps between its consecutive heartbeats; the gap into
its first heartbeat is between two sessions and belongs to neither (`starts` marks that heartbeat,
and its `seq` is the evidence row's `seq`). A session is a run with no gap over the session
threshold, 15 minutes unless `--threshold` says otherwise. The rules describe how regular, how
capped and how long a stretch of heartbeats is. A person at a keyboard and a program that sends
heartbeats can both produce each shape, which is what every caveat says.

The input has `session`, `gap_s` and `starts` besides the stored columns (`Flag.sessions`).
"""

from heartline.durations.registry import get_engine
from heartline.flags.registry import Flag, Param, check_unique

HACKATIME_CAP_S = get_engine("hackatime").default_timeout_s

METRONOMIC_CADENCE = Flag(
    "metronomic_cadence",
    "Sessions with many gaps between heartbeats that are almost all the same length, with the "
    "number of gaps, their mean and their spread.",
    "A plugin that throttles itself to a fixed interval while someone types in one file is just as "
    "regular, so this tells sessions apart by their shape and says nothing about who was typing.",
    (
        Param(
            "min_gaps",
            30.0,
            "The fewest gaps a session needs, so that a short run of similar gaps is not a "
            "pattern.",
            minimum=2.0,
        ),
        Param(
            "max_cv",
            0.1,
            "The largest ratio of the gaps' standard deviation to their mean that counts as "
            "regular, one tenth.",
        ),
    ),
    """
    WITH stats AS (
        SELECT min(seq) FILTER (WHERE starts) AS seq, min(time) AS start_time,
               max(time) AS end_time, count(*) FILTER (WHERE NOT starts) AS gaps,
               avg(gap_s) FILTER (WHERE NOT starts) AS mean_s,
               stddev_samp(gap_s) FILTER (WHERE NOT starts) AS sd_s
        FROM {rows}
        GROUP BY session
    )
    SELECT seq, start_time, end_time, sd_s / mean_s AS value,
           CAST(gaps AS VARCHAR) || ' gaps in one session, mean ' || printf('%.1f', mean_s)
           || ' s, standard deviation ' || printf('%.2f', sd_s) || ' s' AS detail
    FROM stats
    WHERE gaps >= {min_gaps} AND mean_s > 0 AND sd_s / mean_s <= {max_cv}
    """,
    sessions=True,
    unit="session",
    look_next=(
        "Open the session and look at the `editor` and `entity` of its heartbeats and at its "
        "gaps: a plugin that throttles itself looks regular."
    ),
)

GAPS_JUST_ABOVE_CAP = Flag(
    "gaps_just_above_cap",
    "Sessions where many gaps are only a little longer than the Hackatime cap, so Hackatime "
    "credits the cap for each of them and nothing for the rest of the gap.",
    "A sender that waits a fixed interval and then adds a little delay (a throttle, a timer) makes "
    "these gaps whoever is working, and a gap just under the cap would have been credited in full.",
    (
        Param(
            "cap_s",
            HACKATIME_CAP_S,
            "The gap above which a heartbeat's credit is cut, Hackatime's 120 seconds.",
            minimum=1.0,
        ),
        Param(
            "margin_s",
            10.0,
            "How far above the cap a gap may be and still count as just above it.",
        ),
        Param(
            "min_count",
            10.0,
            "The fewest such gaps a session needs.",
            minimum=1.0,
        ),
        Param(
            "min_share",
            0.5,
            "The share of the session's gaps that must be such gaps, a half.",
            maximum=1.0,
        ),
    ),
    """
    WITH stats AS (
        SELECT min(seq) FILTER (WHERE starts) AS seq, min(time) AS start_time,
               max(time) AS end_time, count(*) FILTER (WHERE NOT starts) AS gaps,
               count(*) FILTER (
                   WHERE NOT starts AND gap_s > {cap_s} AND gap_s <= {cap_s} + {margin_s}
               ) AS near
        FROM {rows}
        GROUP BY session
    )
    SELECT seq, start_time, end_time, near / gaps AS value,
           CAST(near AS VARCHAR) || ' of ' || CAST(gaps AS VARCHAR) || ' gaps ('
           || printf('%.1f', 100.0 * near / gaps) || ' percent) are longer than '
           || printf('%g', {cap_s}) || ' s by at most ' || printf('%g', {margin_s})
           || ' s' AS detail
    FROM stats
    WHERE near >= {min_count} AND near / gaps >= {min_share}
    """,
    sessions=True,
    unit="session",
    look_next=(
        "Open the session and look at its gaps and at the `editor` that sent them: a sender that "
        "waits a fixed interval makes gaps of one length."
    ),
)

CONTINUOUS_COVERAGE = Flag(
    "continuous_coverage",
    "Sessions that last a day or more with no break longer than the session threshold, so "
    "heartbeats cover the clock without a pause.",
    "Anything that keeps sending heartbeats while nobody is at the keyboard (a long build, an "
    "agent run, an editor left open) covers the clock the same way.",
    (
        Param(
            "min_hours",
            24.0,
            "The shortest span that counts, one day.",
        ),
    ),
    """
    WITH stats AS (
        SELECT min(seq) FILTER (WHERE starts) AS seq, min(time) AS start_time,
               max(time) AS end_time, count(*) AS heartbeats,
               max(gap_s) FILTER (WHERE NOT starts) AS longest_s
        FROM {rows}
        GROUP BY session
    )
    SELECT seq, start_time, end_time, (end_time - start_time) / 3600.0 AS value,
           'one session of ' || printf('%.1f', (end_time - start_time) / 3600.0) || ' h with '
           || CAST(heartbeats AS VARCHAR) || ' heartbeats, the longest gap inside it '
           || printf('%.1f', longest_s) || ' s' AS detail
    FROM stats
    WHERE end_time - start_time >= {min_hours} * 3600.0
    """,
    sessions=True,
    unit="session",
    look_next=(
        "Open the session and look at its longest gap, its `editor` and its `category`: a build "
        "or an editor left open covers the clock too."
    ),
)

FLAGS = [METRONOMIC_CADENCE, GAPS_JUST_ABOVE_CAP, CONTINUOUS_COVERAGE]
check_unique([flag.id for flag in FLAGS])
