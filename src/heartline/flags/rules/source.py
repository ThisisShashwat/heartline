"""Source rules: which tool sent a session's heartbeats, as the heartbeats themselves say (backlog
T108).

These are `context` flags (`Flag.role`): what produced the rows, and no sign that nobody was
attending. A person who prompts Claude Code by hand has the same arrival lag and the same empty
editor fields as an agent that nobody watches, so in the author's real export about half of the
account's ordinary Claude Code sessions of 30 heartbeats or more look the same as the agent fleet's
(docs/signals.md "Arrival and editor fields"). What the flag does say is that no editor
spoke, which is what the rules that count hours and days hold constant.
"""

from heartline.flags.registry import Flag, Param, check_unique
from heartline.flags.rules.coverage import EDITOR_FIELD

AGENT_TOOL_ONLY = Flag(
    "agent_tool_only",
    "Sessions in which every heartbeat that has a created_at was stored at least the given time "
    "after its own time and none carries a field that an editor fills in, with the shortest lag "
    "and the heartbeats.",
    "Every session of a person who prompts Claude Code by hand looks the same, and so does a "
    "recording or an import, so this says which tool sent the rows and nothing about whether "
    "anyone was attending.",
    (
        Param(
            "min_lag_s",
            60.0,
            "The shortest lag that counts, the minute that wakatime-cli's AI sync waits between "
            "two syncs of a session, which an editor's heartbeat does not wait.",
        ),
        Param(
            "min_heartbeats",
            30.0,
            "The fewest heartbeats a session needs, so that a short run is not a pattern.",
            minimum=1.0,
        ),
    ),
    f"""
    WITH stats AS (
        SELECT min(seq) FILTER (WHERE starts) AS seq, min(time) AS start_time,
               max(time) AS end_time, count(*) AS heartbeats, count(created_at) AS received,
               min(created_at - time) AS shortest_s,
               count(*) FILTER (WHERE {EDITOR_FIELD}) AS editor_rows
        FROM {{rows}}
        GROUP BY session
    )
    SELECT seq, start_time, end_time, shortest_s AS value,
           'the shortest lag of the ' || CAST(received AS VARCHAR) || ' heartbeats with a '
           || 'created_at is ' || printf('%.0f', shortest_s) || ' s and none of the '
           || CAST(heartbeats AS VARCHAR) || ' carries an editor field' AS detail
    FROM stats
    WHERE heartbeats >= {{min_heartbeats}} AND received > 0 AND shortest_s >= {{min_lag_s}}
      AND editor_rows = 0
    """,
    sessions=True,
    role="context",
    unit="session",
    look_next=(
        "Open the session and look at `created_at` and `editor` on its heartbeats: they say which "
        "tool sent the rows, and a person prompting the same tool by hand shows the same."
    ),
)

FLAGS = [AGENT_TOOL_ONLY]
check_unique([flag.id for flag in FLAGS])
