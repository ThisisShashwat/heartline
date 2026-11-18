"""Entity features: how a session moves between files, projects and file types.

A switch is a heartbeat whose entity differs from the one before it in the same session, and both
have to be known (a heartbeat with no entity neither starts nor ends a switch). The first heartbeat
of a session has nothing before it, so the gap between sessions is never a switch. Heartbeats at the
same instant are ordered by `seq`, which is the order they were stored in.

The extension is the text after the last `.` of the last path component of a `file` entity, in lower
case, as Go's `filepath.Ext` finds it (so `.gitignore` is `gitignore` and `/a.b/Makefile` has none).
"""

from heartline.features.registry import SESSION, Feature, InputColumn, check_unique

SWITCH = "entity <> prev_entity"  # NULL, so not a switch, when either entity is unknown

COLUMNS = [
    InputColumn("prev_entity", f"lag(entity) OVER ({SESSION})"),
    InputColumn("prev_project", f"lag(project) OVER ({SESSION})"),
    InputColumn(
        "entity_seen_before",
        "count(*) OVER (PARTITION BY session, entity ORDER BY time, seq "
        "ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) > 0",
    ),
    InputColumn(
        "extension",
        r"CASE WHEN type = 'file' "
        r"THEN nullif(lower(regexp_extract(entity, '\.([^./\\]+)$', 1)), '') END",
    ),
]

FEATURES = check_unique(
    [
        Feature(
            "distinct_entities",
            1,
            "BIGINT",
            "The number of different entities among the session's heartbeats, ignoring those with "
            "none.",
            "count(DISTINCT entity)",
        ),
        Feature(
            "entity_switches_per_min",
            1,
            "DOUBLE",
            "The entity switches per minute of the session's wall time, NULL for a session that "
            "is one instant.",
            f"count(*) FILTER (WHERE {SWITCH}) * 60.0 / nullif(max(time) - min(time), 0)",
        ),
        Feature(
            "revisit_rate",
            1,
            "DOUBLE",
            "The share of the session's entity switches that go to an entity the session had "
            "already visited, NULL when it has no switch.",
            f"count(*) FILTER (WHERE {SWITCH} AND entity_seen_before) "
            f"/ nullif(count(*) FILTER (WHERE {SWITCH}), 0)",
        ),
        Feature(
            "extension_entropy",
            1,
            "DOUBLE",
            "The Shannon entropy in bits of the file extensions of the session's file "
            "heartbeats, 0 for one extension and NULL when none has one.",
            "CASE WHEN count(extension) = 0 THEN NULL ELSE entropy(extension) END",
        ),
        Feature(
            "project_switches",
            1,
            "BIGINT",
            "The number of times the project changes from one heartbeat of the session to the "
            "next, both having one.",
            "count(*) FILTER (WHERE project <> prev_project)",
        ),
    ]
)
