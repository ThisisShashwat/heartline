-- WakaTime duration rule as a credit table (architecture.md sections 2 and 7.2).
-- WakaTime's server code is closed. This follows its documentation and FAQ: heartbeats within the
-- keystroke timeout of each other join into one duration, and a longer gap is not counted at all.
-- So a gap earns the whole gap when it is within the timeout and 0 when it is not (`dropped`),
-- which is the opposite of Hackatime, whose long gap still earns the timeout.
-- The first heartbeat of a group earns 0. The row that earns the credit is the later one.
--
-- Filled in by str.format (so the braces in this comment are doubled): {{scoped}},
-- {{group_values}}, {{groups}}, {{partition}} and {{timeout}} as in hackatime_credits.sql, and
-- {{within}}, the comparison that decides whether a gap equal to the timeout still counts
-- (BOUNDARY in wakatime.py).

WITH paired AS (
    SELECT
        {group_values}
        seq,
        seq AS owner_seq,
        lag(seq) OVER ordered AS prev_seq,
        time,
        time - lag(time) OVER ordered AS gap_s
    FROM ({scoped})
    WINDOW ordered AS ({partition} ORDER BY time, seq)
)
SELECT
    {groups}
    seq,
    owner_seq,
    prev_seq,
    time,
    gap_s,
    CASE WHEN gap_s IS NOT NULL AND gap_s {within} {timeout} THEN gap_s ELSE 0.0 END AS credit_s,
    CASE
        WHEN gap_s IS NULL THEN 'first'
        WHEN gap_s {within} {timeout} THEN 'joined'
        ELSE 'dropped'
    END AS outcome
FROM paired
