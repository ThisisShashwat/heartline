-- Hackatime duration_seconds as a credit table (architecture.md sections 2 and 7.2).
-- Ungrouped it is R1. With group columns it is R2: the same rule inside each group.
-- Ported from `duration_seconds` and `with_capped_duration` in Hackatime's
-- app/models/concerns/heartbeatable.rb at commit 64955ee0023d0b95538f6d305b00cd0cd9188874.
-- Copyright (c) 2026 Hack Club, MIT License (vendor-src/hackatime/LICENSE).
-- Both forms are checked against the vendored queries (reference/hackatime_ungrouped.sql and
-- reference/hackatime_grouped.sql) on every generated input by tests/durations/test_reference.py.
-- The upstream grouped query takes one group value. This one takes several and partitions by the
-- tuple, and it also takes the pseudo-group `day` (the local day, as `daily_durations` groups).
--
-- Every gap between consecutive heartbeats of a group, ordered by (time, seq), earns
-- LEAST(gap, timeout). The first heartbeat of a group has no gap and earns 0. The row that earns
-- the credit is the later one. A gap that crosses groups belongs to no group and is credited to
-- nobody, while a gap inside a group can span another group's heartbeats, so grouped totals can
-- sum to more or to less than the ungrouped total. A NULL group value is a group of its own.
-- `seq` stands in for Hackatime's `heartbeats.id`. Like `duration_seconds`, the query first keeps
-- only valid timestamps, whatever the scope.
--
-- Filled in by str.format (so the braces in this comment are doubled):
-- {{scoped}} is a SELECT over the subject's heartbeats, narrowed by scope and window.
-- {{valid}} is the valid-timestamp predicate.
-- {{group_values}} is empty, or each group's expression AS its quoted name, each with a comma.
-- {{groups}} is empty, or the quoted group names each followed by a comma.
-- {{partition}} is empty, or PARTITION BY and the group expressions.
-- {{timeout}} is the timeout as a DOUBLE literal.

WITH paired AS (
    SELECT
        {group_values}
        seq,
        seq AS owner_seq,
        lag(seq) OVER ordered AS prev_seq,
        time,
        time - lag(time) OVER ordered AS gap_s
    FROM ({scoped})
    WHERE {valid}
    WINDOW ordered AS ({partition} ORDER BY time, seq)
)
SELECT
    {groups}
    seq,
    owner_seq,
    prev_seq,
    time,
    gap_s,
    CASE WHEN gap_s IS NULL THEN 0.0 ELSE least(gap_s, {timeout}) END AS credit_s,
    CASE
        WHEN gap_s IS NULL THEN 'first'
        WHEN gap_s <= {timeout} THEN 'joined'
        ELSE 'capped'
    END AS outcome
FROM paired
