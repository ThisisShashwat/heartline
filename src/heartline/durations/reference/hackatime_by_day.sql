-- Hackatime `Heartbeat.durations_by_day`: non-AI seconds in total and AI seconds per day (R3).
--
-- Vendored from the Hackatime source, not written from a description of it.
--   upstream   https://github.com/hackclub/hackatime
--   commit     64955ee0023d0b95538f6d305b00cd0cd9188874
--   file       app/models/concerns/heartbeatable.rb
--   blob       d033bd276ea351d4552c67167c8cd8a636dff90d
--   methods    `durations_by_day`, with the text of its constant AI_DAY_COLUMNS
--   fetched    2026-11-18, raw, kept byte for byte in vendor-src/hackatime/ (vendor-src/README.md)
--   copyright  Copyright (c) 2026 Hack Club
--   license    MIT, see vendor-src/hackatime/LICENSE
--
-- Substitutions. Everything else is the upstream SQL, and tests/durations/test_provenance.py checks
-- that each upstream fragment is still here after these are applied.
--   1. `#{quoted_table_name}` becomes "heartbeats", which is what Rails renders.
--   2. `#{heartbeat_timeout_duration.to_i}` (120 seconds by default) becomes {timeout}.
--   3. `#{connection.quote(range.begin.to_f)}` becomes {range_begin}, the start of the range as a
--      number. `where(time: range)` for an inclusive range becomes `time BETWEEN {range_begin} AND
--      {range_end}`; an exclusive Ruby range would be `time >= ... AND time < ...`, and the callers
--      that choose are not vendored.
--   4. The Rails relation becomes {relation}: a table or view with `id`, `user_id`, `time` and
--      `category` columns and the rows that relation selects (Heartbeat's default scope).
--   5. `#{AI_DAY_COLUMNS}` is expanded to the constant's text (seven columns, days 0 to 6), and
--      `with_valid_timestamps` is written out as the last condition of the WHERE.
--
-- {relation}, {range_begin}, {range_end} and {timeout} are filled in with str.format. The days
-- check (`days = ceil((range.end - range.begin) / 86400)`, an error above 7) is Ruby and not here.

SELECT user_id, COALESCE(SUM(duration) FILTER (WHERE NOT ai), 0),
       COALESCE(SUM(duration) FILTER (WHERE ai AND day = 0), 0), COALESCE(SUM(duration) FILTER (WHERE ai AND day = 1), 0),
       COALESCE(SUM(duration) FILTER (WHERE ai AND day = 2), 0), COALESCE(SUM(duration) FILTER (WHERE ai AND day = 3), 0),
       COALESCE(SUM(duration) FILTER (WHERE ai AND day = 4), 0), COALESCE(SUM(duration) FILTER (WHERE ai AND day = 5), 0),
       COALESCE(SUM(duration) FILTER (WHERE ai AND day = 6), 0)
FROM (
    SELECT user_id,
           category = 'ai coding' AS ai,
           FLOOR((time - {range_begin}) / 86400)::integer AS day,
           LEAST(COALESCE(time - LAG(time) OVER (PARTITION BY user_id ORDER BY time, "heartbeats".id), 0), {timeout}) AS duration
    FROM {relation} AS "heartbeats"
    WHERE "heartbeats"."time" BETWEEN {range_begin} AND {range_end} AND (time >= 0 AND time <= 253402300799)
) AS gaps GROUP BY user_id
