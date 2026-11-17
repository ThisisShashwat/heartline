-- Hackatime R1, ungrouped duration_seconds, as a credit table (architecture.md sections 2 and 7.2).
-- Written from the rule in section 2, NOT yet compared with the vendored query: the raw read of
-- heartbeatable.rb is backlog item T014a. Until then the engine is labelled `documented`.
--
-- Every gap between consecutive heartbeats, ordered by (time, seq), earns LEAST(gap, timeout).
-- The first heartbeat has no gap and earns 0. The row that earns the credit is the later one.
-- {scoped} is a SELECT over the subject's heartbeats, already narrowed by the window.

WITH paired AS (
    SELECT
        seq AS owner_seq,
        lag(seq) OVER ordered AS prev_seq,
        time,
        time - lag(time) OVER ordered AS gap_s
    FROM ({scoped})
    WINDOW ordered AS (ORDER BY time, seq)
)
SELECT
    owner_seq,
    prev_seq,
    time,
    gap_s,
    CASE WHEN gap_s IS NULL THEN 0.0 ELSE least(gap_s, $timeout) END AS credit_s,
    CASE
        WHEN gap_s IS NULL THEN 'first'
        WHEN gap_s <= $timeout THEN 'joined'
        ELSE 'capped'
    END AS outcome
FROM paired
