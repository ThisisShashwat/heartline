-- The gaps between consecutive heartbeats, with the project either side (backlog T027).
--
-- Heartbeats are ordered by (time, seq), the order every engine and the sessionizer use. A row is
-- the gap that ENDS at a heartbeat: `start` is the time of the heartbeat before it, `time` its own
-- time, `gap_s` the difference. The first heartbeat has no gap and is left out. The gap is measured
-- between the heartbeats that are left after the scope and the window, as the engines measure it.
--
-- Filled in by str.format (so the braces in this comment are doubled):
-- {{scoped}} is a SELECT over the subject's heartbeats, narrowed by scope and window.

WITH paired AS (
    SELECT
        lag(time) OVER ordered AS start,
        time AS "end",
        time - lag(time) OVER ordered AS gap_s,
        lag(project) OVER ordered AS project_before,
        project AS project_after,
        seq
    FROM ({scoped})
    WINDOW ordered AS (ORDER BY time, seq)
)
SELECT start, "end", gap_s, project_before, project_after, seq
FROM paired
WHERE gap_s IS NOT NULL
