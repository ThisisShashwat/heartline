-- Hackatime duration_seconds as a credit table (architecture.md sections 2 and 7.2).
-- Ungrouped it is R1. With group columns it is R2: the same rule inside each group.
-- Written from the rule in section 2, NOT yet compared with the vendored queries: the raw read of
-- heartbeatable.rb is backlog T014a (R1) and T016a (R2). Until then the engine is `documented`.
--
-- Every gap between consecutive heartbeats of a group, ordered by (time, seq), earns
-- LEAST(gap, timeout). The first heartbeat of a group has no gap and earns 0. The row that earns
-- the credit is the later one. A gap that crosses groups belongs to no group and is credited to
-- nobody, while a gap inside a group can span another group's heartbeats, so grouped totals can
-- sum to more or to less than the ungrouped total. A NULL group value is a group of its own.
--
-- Filled in by str.format (so the braces in this comment are doubled):
-- {{scoped}} is a SELECT over the subject's heartbeats, narrowed by scope and window.
-- {{groups}} is empty, or the quoted group columns each followed by a comma.
-- {{partition}} is empty, or PARTITION BY and the quoted group columns.
-- {{timeout}} is the timeout as a DOUBLE literal.

WITH paired AS (
    SELECT
        {groups}
        seq AS owner_seq,
        lag(seq) OVER ordered AS prev_seq,
        time,
        time - lag(time) OVER ordered AS gap_s
    FROM ({scoped})
    WINDOW ordered AS ({partition} ORDER BY time, seq)
)
SELECT
    {groups}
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
