-- Hackatime `Heartbeat.attributed_durations_by`: the capped gaps of the ungrouped chain, each
-- credited to the later heartbeat's value of a field (T025).
--
-- Vendored from the Hackatime source, not written from a description of it.
--   upstream   https://github.com/hackclub/hackatime
--   commit     64955ee0023d0b95538f6d305b00cd0cd9188874
--   file       app/models/concerns/heartbeatable.rb
--   blob       d033bd276ea351d4552c67167c8cd8a636dff90d
--   methods    `attributed_durations_by` and `with_capped_duration`
--   fetched    2026-11-18, raw, kept byte for byte in vendor-src/hackatime/ (vendor-src/README.md)
--   copyright  Copyright (c) 2026 Hack Club
--   license    MIT, see vendor-src/hackatime/LICENSE
--
-- Substitutions. Everything else is the upstream SQL, and tests/durations/test_provenance.py checks
-- that each upstream fragment is still here after these are applied.
--   1. `#{field_expr}` (`connection.quote_column_name(field.to_s)`) becomes {field_expr}, the
--      quoted column name, such as "project".
--   2. `#{timeout}` (`heartbeat_timeout_duration.to_i`, 120 seconds by default) becomes {timeout}.
--   3. The Rails relation `scope` becomes {relation}: a table or view with an `id` column and the
--      rows that relation selects. On the server that relation is Heartbeat's default scope
--      (`deleted_at IS NULL` and the exclusion predicate) plus the caller's conditions.
--   4. `scope.with_valid_timestamps` is written out as the WHERE, and `.select(:id, :time, field)`
--      as the columns Rails renders for it.
--   5. `::integer` after the COALESCE is removed, so each bucket's sum keeps its fraction and
--      Python rounds it half to even (architecture.md section 7.3, Rounding).
--
-- Unlike the grouped query, this one has no PARTITION BY: the gap chain is the whole scope's, in
-- (time, id) order, and a gap goes to the bucket of the heartbeat that ends it. A heartbeat whose
-- value is NULL or empty takes its gap with it out of the result (the last WHERE). Unlike
-- `duration_seconds` there is no `where.not(time: nil)`, which the time range makes redundant.
-- {field_expr}, {timeout} and {relation} are filled in with str.format. The file is plain Postgres
-- SQL otherwise.

SELECT bucket, COALESCE(SUM(duration), 0) AS duration
FROM (
    SELECT heartbeat_intervals.*,
           CASE WHEN heartbeat_intervals.duration_start IS NULL OR heartbeat_intervals.duration_end IS NULL THEN 0
                ELSE LEAST(heartbeat_intervals.duration_end - heartbeat_intervals.duration_start, {timeout}) END AS duration
    FROM (
        SELECT
            attribution_heartbeats.{field_expr} AS bucket,
            LAG(attribution_heartbeats.time) OVER (
              ORDER BY attribution_heartbeats.time, attribution_heartbeats.id
            ) AS duration_start,
            attribution_heartbeats.time AS duration_end
        FROM (
            SELECT "heartbeats"."id", "heartbeats"."time", "heartbeats".{field_expr}
            FROM {relation} AS "heartbeats"
            WHERE (time >= 0 AND time <= 253402300799)
        ) attribution_heartbeats
    ) heartbeat_intervals
) attributed_durations
WHERE bucket IS NOT NULL AND bucket <> ''
GROUP BY bucket
