-- Hackatime `Heartbeat.duration_seconds` with a group: one capped-gap total per group (R2).
--
-- Vendored from the Hackatime source, not written from a description of it.
--   upstream   https://github.com/hackclub/hackatime
--   commit     64955ee0023d0b95538f6d305b00cd0cd9188874
--   file       app/models/concerns/heartbeatable.rb
--   blob       d033bd276ea351d4552c67167c8cd8a636dff90d
--   methods    `duration_seconds` (the branch taken when the scope has one group value) and
--              `with_capped_duration`
--   fetched    2026-11-18, raw, kept byte for byte in vendor-src/hackatime/ (vendor-src/README.md)
--   copyright  Copyright (c) 2026 Hack Club
--   license    MIT, see vendor-src/hackatime/LICENSE
--
-- Substitutions. Everything else is the upstream SQL, and tests/durations/test_provenance.py checks
-- that each upstream fragment is still here after these are applied.
--   1. `#{quoted_table_name}` becomes "heartbeats", which is what Rails renders.
--   2. `#{timeout}` (`heartbeat_timeout_duration.to_i`, 120 seconds by default) becomes {timeout}.
--   3. `#{group_expr}` becomes {group_expr}: the quoted column name Rails builds with
--      `quote_column_name`, or, when the group is a SQL function (its text contains a parenthesis),
--      that text as it is. `daily_durations` groups by
--      DATE_TRUNC('day', to_timestamp(time) AT TIME ZONE '<zone>').
--   4. The Rails relation `scope` becomes {relation}: a table or view with an `id` column and the
--      rows that relation selects. On the server that relation is Heartbeat's default scope
--      (`deleted_at IS NULL` and the exclusion predicate) plus the caller's conditions.
--   5. `scope.with_valid_timestamps` and `where.not(time: nil)` are written out as the WHERE.
--   6. `::integer` after the COALESCE is removed, so each group's sum keeps its fraction and Python
--      rounds it half to even (architecture.md section 7.3, Rounding).
--
-- {group_expr}, {timeout} and {relation} are filled in with str.format. The file is plain Postgres
-- SQL otherwise. Upstream raises NotImplementedError for more than one group value.

SELECT grouped_time, COALESCE(SUM(duration), 0) as duration
FROM (
    SELECT heartbeat_intervals.*,
           CASE WHEN heartbeat_intervals.duration_start IS NULL OR heartbeat_intervals.duration_end IS NULL THEN 0
                ELSE LEAST(heartbeat_intervals.duration_end - heartbeat_intervals.duration_start, {timeout}) END AS duration
    FROM (
        SELECT {group_expr} as grouped_time, LAG(time) OVER (PARTITION BY {group_expr} ORDER BY time, "heartbeats".id) as duration_start, time as duration_end
        FROM {relation} AS "heartbeats"
        WHERE (time >= 0 AND time <= 253402300799) AND "heartbeats"."time" IS NOT NULL
    ) heartbeat_intervals
) AS durations GROUP BY grouped_time
