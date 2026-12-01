"""Activity rules: what the heartbeats of a session say was being done (backlog T043).

Each reads the fields a heartbeat carries about its own activity: whether it was a prompt, a line
change, a write, which entity it touched and which category it was filed under. They restate the
meaning of the matching features in SQL (`prompt_count`, `write_ratio`, `distinct_entities`,
docs/features.md) because `flags` cannot import `features`. A field a source leaves out is NULL,
and a rule never counts NULL as evidence: a source with no line changes does not look like a
session without edits to anything but the first rule, whose caveat says so.

The input has `session`, `gap_s` and `starts` besides the stored columns (`Flag.sessions`), and the
evidence is the session. `sparse_prompts` is the exception: its unit is a Claude session (the rows
that share an `ai_session`), which can be part of a session at the threshold or span several, and
its input is the plain rows.
"""

from heartline.durations.registry import get_engine
from heartline.flags.registry import Flag, Param, check_unique

HACKATIME_CAP_S = get_engine("hackatime").default_timeout_s

PROMPTS_WITHOUT_EDITS = Flag(
    "prompts_without_edits",
    "Sessions with several prompts to an AI tool and no heartbeat that records a line change.",
    "A session spent asking questions, planning or reading code has prompts and no edits, and a "
    "source that does not record line changes shows none whatever was done.",
    (
        Param(
            "min_prompts",
            5.0,
            "The fewest prompts a session needs, so that a single question is not a pattern.",
            minimum=1.0,
        ),
    ),
    """
    WITH stats AS (
        SELECT min(seq) FILTER (WHERE starts) AS seq, min(time) AS start_time,
               max(time) AS end_time, count(*) FILTER (WHERE ai_prompt_length > 0) AS prompts,
               count(*) FILTER (
                   WHERE coalesce(ai_line_changes, 0) <> 0 OR coalesce(human_line_changes, 0) <> 0
               ) AS edits
        FROM {rows}
        GROUP BY session
    )
    SELECT seq, start_time, end_time, CAST(prompts AS DOUBLE) AS value,
           CAST(prompts AS VARCHAR) || ' prompts and no heartbeat with a line change' AS detail
    FROM stats
    WHERE prompts >= {min_prompts} AND edits = 0
    """,
    sessions=True,
    unit="session",
    look_next=(
        "Open the session and look at `ai_prompt_length` and `ai_line_changes` on its heartbeats, "
        "and at whether its source records line changes at all."
    ),
)

WRITE_RATIO_EXTREME = Flag(
    "write_ratio_extreme",
    "Sessions in which almost none, or almost all, of the heartbeats that say whether they are "
    "writes are writes.",
    "A session that only reads files has no writes and one that only saves generated files has "
    "nothing else, and a heartbeat with no is_write field says nothing and is not counted.",
    (
        Param(
            "min_heartbeats",
            30.0,
            "The fewest heartbeats that say, so that a short session cannot be extreme by chance.",
            minimum=1.0,
        ),
        Param(
            "low_share",
            0.02,
            "A session whose share of writes is at most this counts, two in a hundred.",
            maximum=1.0,
        ),
        Param(
            "high_share",
            0.98,
            "A session whose share of writes is at least this counts, 98 in a hundred.",
            maximum=1.0,
        ),
    ),
    """
    WITH stats AS (
        SELECT min(seq) FILTER (WHERE starts) AS seq, min(time) AS start_time,
               max(time) AS end_time, count(is_write) AS saying,
               count(*) FILTER (WHERE is_write) AS writes
        FROM {rows}
        GROUP BY session
    )
    SELECT seq, start_time, end_time, writes / saying AS value,
           CAST(writes AS VARCHAR) || ' of ' || CAST(saying AS VARCHAR)
           || ' heartbeats that say are writes (' || printf('%.1f', 100.0 * writes / saying)
           || ' percent)' AS detail
    FROM stats
    WHERE saying >= {min_heartbeats}
      AND (writes / saying <= {low_share} OR writes / saying >= {high_share})
    """,
    sessions=True,
    unit="session",
    look_next=(
        "Open the session and look at `is_write` and `entity` on its heartbeats: a session that "
        "only reads, or only saves, has an extreme ratio."
    ),
)

SINGLE_ENTITY_LOOP = Flag(
    "single_entity_loop",
    "Sessions in which at least the given share of the heartbeats that name an entity name the "
    "same one, with that entity.",
    "Working in one file for a long stretch does the same; the rule measures how concentrated a "
    "session is and not what happened in it.",
    (
        Param(
            "min_heartbeats",
            50.0,
            "The fewest heartbeats with an entity a session needs.",
            minimum=1.0,
        ),
        Param(
            "min_share",
            1.0,
            "The share of those heartbeats on the most common entity, all of them by default.",
            maximum=1.0,
        ),
    ),
    """
    WITH counted AS (
        SELECT session, entity, count(*) AS n
        FROM {rows}
        WHERE entity IS NOT NULL
        GROUP BY session, entity
    ),
    top AS (
        SELECT session, sum(n) AS total, max(n) AS n,
               arg_max(entity, struct_pack(n := n, e := entity)) AS entity
        FROM counted
        GROUP BY session
    ),
    spans AS (
        SELECT session, min(seq) FILTER (WHERE starts) AS seq, min(time) AS start_time,
               max(time) AS end_time
        FROM {rows}
        GROUP BY session
    )
    SELECT s.seq, s.start_time, s.end_time, t.n / t.total AS value,
           CAST(t.n AS VARCHAR) || ' of ' || CAST(t.total AS VARCHAR)
           || ' heartbeats with an entity are on ' || t.entity AS detail
    FROM top AS t
    JOIN spans AS s ON s.session = t.session
    WHERE t.total >= {min_heartbeats} AND t.n / t.total >= {min_share}
    """,
    sessions=True,
    unit="session",
    look_next=(
        "Open the session and look at the `entity` it names and at `is_write` on its heartbeats: "
        "one file for a long stretch does the same."
    ),
)

AI_CODING_ONLY_TIME = Flag(
    "ai_coding_only_time",
    "Sessions in which at least the given share of the credited time, counted as Hackatime counts "
    "it, comes from heartbeats in the ai coding category.",
    "An agent run is ai coding whether or not a person was prompting, watching or reviewing it, "
    "so this says only that no editor heartbeat carries the session's time.",
    (
        Param(
            "cap_s",
            HACKATIME_CAP_S,
            "The longest gap credited in full, Hackatime's 120 seconds.",
            minimum=1.0,
        ),
        Param(
            "min_credited_s",
            600.0,
            "The fewest credited seconds a session needs, ten minutes.",
            minimum=1.0,
        ),
        Param(
            "min_share",
            1.0,
            "The share of the credited seconds that must come from ai coding heartbeats, all of "
            "them by default.",
            maximum=1.0,
        ),
    ),
    """
    WITH stats AS (
        SELECT min(seq) FILTER (WHERE starts) AS seq, min(time) AS start_time,
               max(time) AS end_time,
               coalesce(sum(least(gap_s, {cap_s})) FILTER (WHERE NOT starts), 0.0) AS credited,
               coalesce(sum(least(gap_s, {cap_s})) FILTER (
                   WHERE NOT starts AND category = 'ai coding'
               ), 0.0) AS ai
        FROM {rows}
        GROUP BY session
    )
    SELECT seq, start_time, end_time, ai / credited AS value,
           printf('%.0f', ai) || ' of ' || printf('%.0f', credited) || ' credited seconds ('
           || printf('%.1f', 100.0 * ai / credited) || ' percent) are from ai coding heartbeats'
           AS detail
    FROM stats
    WHERE credited >= {min_credited_s} AND ai / credited >= {min_share}
    """,
    sessions=True,
    role="context",
    unit="session",
    look_next=(
        "Open the session and look at the `editor` and the `ai_session` of its heartbeats, and at "
        "its prompts for each credited hour."
    ),
)

SPARSE_PROMPTS = Flag(
    "sparse_prompts",
    "Claude sessions (the heartbeats that share an ai_session) with at least the given credited "
    "time in which the prompts come no more often than the given rate per credited hour, with the "
    "prompts, the credited minutes and the rate.",
    "One large task given to an agent that then runs for an hour, plan mode and a long refactor "
    "look the same, and a source that reports no prompt at all looks like a session that had none, "
    "so a session needs at least one prompt to count.",
    (
        Param(
            "cap_s",
            HACKATIME_CAP_S,
            "The longest gap credited in full, Hackatime's 120 seconds.",
            minimum=1.0,
        ),
        Param(
            "min_credited_s",
            1800.0,
            "The fewest credited seconds a Claude session needs, half an hour, so that one prompt "
            "and a short tool run is not a pattern.",
            minimum=1.0,
        ),
        Param(
            "max_per_hour",
            2.0,
            "The most prompts for each credited hour, one every half hour: a person who drives a "
            "session types that often, and one who does not is not driving it.",
        ),
    ),
    """
    WITH gaps AS (
        SELECT seq, time, ai_session, ai_prompt_length > 0 AS is_prompt,
               time - lag(time) OVER (PARTITION BY ai_session ORDER BY time, seq) AS gap_s
        FROM {rows}
        WHERE ai_session IS NOT NULL
    ),
    stats AS (
        SELECT arg_min(seq, struct_pack(t := time, s := seq)) AS seq, min(time) AS start_time,
               max(time) AS end_time, count(*) FILTER (WHERE is_prompt) AS prompts,
               coalesce(sum(least(gap_s, {cap_s})) FILTER (WHERE gap_s IS NOT NULL), 0.0)
                   AS credited
        FROM gaps
        GROUP BY ai_session
    )
    SELECT seq, start_time, end_time, prompts / (credited / 3600.0) AS value,
           CAST(prompts AS VARCHAR)
           || CASE WHEN prompts = 1 THEN ' prompt heartbeat' ELSE ' prompt heartbeats' END
           || ' in ' || printf('%.1f', credited / 60.0) || ' credited minutes ('
           || printf('%.2f', prompts / (credited / 3600.0)) || ' an hour) in one Claude session'
           AS detail
    FROM stats
    WHERE prompts >= 1 AND credited >= {min_credited_s}
      AND prompts / (credited / 3600.0) <= {max_per_hour}
    """,
    unit="Claude session",
    look_next=(
        "Open the Claude session (the heartbeats that share an `ai_session`) and look at when its "
        "prompts came against its credited minutes: one large task given at the start looks the "
        "same."
    ),
)

FLAGS = [
    PROMPTS_WITHOUT_EDITS,
    WRITE_RATIO_EXTREME,
    SINGLE_ENTITY_LOOP,
    AI_CODING_ONLY_TIME,
    SPARSE_PROMPTS,
]
check_unique([flag.id for flag in FLAGS])
