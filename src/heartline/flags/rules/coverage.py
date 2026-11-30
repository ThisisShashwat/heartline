"""Coverage rules: how much of the clock heartbeats cover while no editor spoke (backlog T106).

Both look at heartbeats that no editor filled in, the fields an editor sends and an agent plugin
does not (`lineno`, `cursorpos`, `human_line_changes`). Length and coverage alone do not tell an
agent from a person: in the author's real export the account's own editor sessions run to 22.7 h
with no pause of 15 minutes, so a flag that ignored the tool would fire on ordinary editor work
at any default that catches the agent fleet (docs/signals.md "Unbroken sessions"). Holding the tool
constant by the data's own fields is what makes the number mean something.
"""

from heartline.flags.registry import Flag, Param, check_unique

EDITOR_FIELD = "lineno IS NOT NULL OR cursorpos IS NOT NULL OR human_line_changes IS NOT NULL"

UNBROKEN_AGENT_SESSION = Flag(
    "unbroken_agent_session",
    "Sessions of several hours with no break longer than the session threshold in which few or "
    "none of the heartbeats carry a field that an editor fills in, with the hours, the heartbeats "
    "and the share an editor filled in.",
    "A long build, a long task that a person watched from start to finish and a recording left "
    "running look the same, and a person can work half a day without a pause of 15 minutes.",
    (
        Param(
            "min_hours",
            6.0,
            "The shortest span that counts, half a working day without a pause of the session "
            "threshold.",
        ),
        Param(
            "max_editor_share",
            0.0,
            "The largest share of the session's heartbeats that an editor filled in, none by "
            "default: a session in which an editor spoke is a person's own.",
            maximum=1.0,
        ),
    ),
    f"""
    WITH stats AS (
        SELECT min(seq) FILTER (WHERE starts) AS seq, min(time) AS start_time,
               max(time) AS end_time, count(*) AS heartbeats,
               max(gap_s) FILTER (WHERE NOT starts) AS longest_s,
               count(*) FILTER (WHERE {EDITOR_FIELD}) / count(*) AS editor_share
        FROM {{rows}}
        GROUP BY session
    )
    SELECT seq, start_time, end_time, (end_time - start_time) / 3600.0 AS value,
           'one session of ' || printf('%.1f', (end_time - start_time) / 3600.0) || ' h with '
           || CAST(heartbeats AS VARCHAR) || ' heartbeats, the longest gap inside it '
           || printf('%.1f', longest_s) || ' s, ' || printf('%.1f', 100.0 * editor_share)
           || ' percent of them filled in by an editor' AS detail
    FROM stats
    WHERE end_time - start_time >= {{min_hours}} * 3600.0 AND editor_share <= {{max_editor_share}}
    """,
    sessions=True,
)

FLAGS = [UNBROKEN_AGENT_SESSION]
check_unique([flag.id for flag in FLAGS])
