-- Sessions: maximal runs of heartbeats whose consecutive gaps are at most a threshold
-- (backlog T023, decisions.md "Sessions are 15 minutes apart").
--
-- Heartbeats are ordered by (time, seq) and each is compared with the one before it. A heartbeat
-- starts a session when it is the first or when its gap to the one before is above the threshold.
-- The session number is the count of starts up to and including the heartbeat, less one, so
-- sessions are numbered from 0 in time order. A gap of exactly the threshold joins, and equal
-- times have a gap of 0 and never split, so the partition does not depend on how ties are ordered.
-- The gap is measured between the heartbeats that are left after the scope and the window, as the
-- engines measure it.
--
-- The running count is a sum over an explicit ROWS frame and not `count(*) FILTER (WHERE starts)
-- OVER (ORDER BY time, seq)`, which means the same here (every row has its own (time, seq), so no
-- row has a peer) but took 3.7 s against 0.45 s on 100,000 heartbeats (run 013; `heartline
-- sessions` and `/api/sessions` evaluate this query six times). The CAST keeps the column BIGINT,
-- which a sum of integers would not.
--
-- Filled in by str.format (so the braces in this comment are doubled):
-- {{scoped}} is a SELECT over the subject's heartbeats, narrowed by scope and window.
-- {{threshold}} is the threshold as a DOUBLE literal.

WITH paired AS (
    SELECT
        seq,
        time,
        time - lag(time) OVER ordered AS gap_s
    FROM ({scoped})
    WINDOW ordered AS (ORDER BY time, seq)
),
marked AS (
    SELECT *, gap_s IS NULL OR gap_s > {threshold} AS starts
    FROM paired
)
SELECT
    seq,
    time,
    gap_s,
    starts,
    CAST(
        sum(CASE WHEN starts THEN 1 ELSE 0 END)
            OVER (ORDER BY time, seq ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
        AS BIGINT
    ) - 1 AS session
FROM marked
ORDER BY time, seq
