"""Source features: how a session's heartbeats arrived and whether an editor spoke (backlog T104).

wakatime-cli's AI sync sends a transcript's heartbeats at most once a minute per session
(docs/claude-parser-rules.md section 2), stamped with each line's own time, so they reach the
server a minute or more after it; a heartbeat typed in an editor arrives within seconds and carries
the editor's own `lineno` and `cursorpos`. The lag is `created_at - time`, a difference and never
a time of its own, so a table moved by whole weeks keeps it (`subject_relation` moves both).

These say which tool sent the rows. They do not say whether anyone was attending: a person who
prompts Claude Code by hand has the same lag and the same empty editor fields as an agent that
nobody watches (docs/phase3.md section 2). A source with no `created_at` has no lag and every lag
feature is NULL. An export cuts both times to whole seconds, so a lag is right to within a second.
"""

from heartline.features.registry import Feature, check_unique

LIVE_S = 60.0  # the plugin's sync gate: a heartbeat stored sooner than this was not an AI sync's
PROMPT = "ai_prompt_length > 0"
LAG = "created_at - time"
EDITOR_FIELD = "lineno IS NOT NULL OR cursorpos IS NOT NULL OR human_line_changes IS NOT NULL"

FEATURES = check_unique(
    [
        Feature(
            "lag_min_s",
            1,
            "DOUBLE",
            "The shortest `created_at - time` in seconds among the session's heartbeats that "
            "have a `created_at`, NULL when none has one.",
            f"min({LAG})",
        ),
        Feature(
            "lag_median_s",
            1,
            "DOUBLE",
            "The median `created_at - time` in seconds among the session's heartbeats that have "
            "a `created_at`, NULL when none has one.",
            f"median({LAG})",
        ),
        Feature(
            "live_heartbeat_share",
            1,
            "DOUBLE",
            f"The share of the session's heartbeats with a `created_at` that were stored less "
            f"than {LIVE_S:g} seconds after their own time (one stored before its time counts), "
            "NULL when none has a `created_at`.",
            f"count(*) FILTER (WHERE {LAG} < {LIVE_S}) / nullif(count(created_at), 0)",
        ),
        Feature(
            "live_prompt_share",
            1,
            "DOUBLE",
            f"The share of the session's prompt heartbeats with a `created_at` that were stored "
            f"less than {LIVE_S:g} seconds after their own time, NULL when none of them has one.",
            f"count(*) FILTER (WHERE {PROMPT} AND {LAG} < {LIVE_S}) "
            f"/ nullif(count(*) FILTER (WHERE {PROMPT} AND created_at IS NOT NULL), 0)",
        ),
        Feature(
            "editor_field_share",
            1,
            "DOUBLE",
            "The share of the session's heartbeats that carry a `lineno`, a `cursorpos` or a "
            "`human_line_changes`, the fields an editor fills in and an agent plugin does not.",
            f"count(*) FILTER (WHERE {EDITOR_FIELD}) / count(*)",
        ),
    ]
)
