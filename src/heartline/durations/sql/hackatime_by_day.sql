-- Hackatime `durations_by_day` for one subject: non-AI seconds in total, AI seconds per day (R3).
-- Ported from `durations_by_day` and `AI_DAY_COLUMNS` in Hackatime's
-- app/models/concerns/heartbeatable.rb at commit 64955ee0023d0b95538f6d305b00cd0cd9188874.
-- Copyright (c) 2026 Hack Club, MIT License (vendor-src/hackatime/LICENSE).
-- Held to reference/hackatime_by_day.sql on every generated input by tests/durations/test_reference.py.
--
-- Differences from the query, all forced by the data and not by a rule: there is no `user_id`
-- (a relation is one subject's heartbeats), so there is no PARTITION BY or GROUP BY and an empty
-- relation gives one row of zeros where the query gives no row; `seq` stands in for `id`; and the
-- aggregate is not cast to integer, which `durations_by_day` does not do either.
--
-- A gap belongs to the heartbeat that ends it. `ai` is NULL when the category is NULL, so such a
-- heartbeat is in neither FILTER and its gap is in no column: that is how the query behaves.
--
-- Filled in by str.format (so the braces in this comment are doubled): {{relation}} is the quoted
-- relation, {{range_begin}}, {{range_end}} and {{timeout}} are DOUBLE literals, {{valid}} is the
-- valid-timestamp predicate.

SELECT COALESCE(SUM(duration) FILTER (WHERE NOT ai), 0),
       COALESCE(SUM(duration) FILTER (WHERE ai AND day = 0), 0), COALESCE(SUM(duration) FILTER (WHERE ai AND day = 1), 0),
       COALESCE(SUM(duration) FILTER (WHERE ai AND day = 2), 0), COALESCE(SUM(duration) FILTER (WHERE ai AND day = 3), 0),
       COALESCE(SUM(duration) FILTER (WHERE ai AND day = 4), 0), COALESCE(SUM(duration) FILTER (WHERE ai AND day = 5), 0),
       COALESCE(SUM(duration) FILTER (WHERE ai AND day = 6), 0)
FROM (
    SELECT category = 'ai coding' AS ai,
           FLOOR((time - {range_begin}) / 86400)::integer AS day,
           LEAST(COALESCE(time - LAG(time) OVER (ORDER BY time, seq), 0), {timeout}) AS duration
    FROM {relation}
    WHERE time BETWEEN {range_begin} AND {range_end} AND ({valid})
) AS gaps
