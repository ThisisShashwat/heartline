-- Insert the staged rows that the subject does not have yet (architecture.md section 3, rule 5).
-- {columns} is the Heartbeat column list and {key_parts} the dedupe key fields as text. Both are
-- filled in by store/insert.py. A key that appears twice in the batch keeps its first row (lowest
-- seq). Rows go in ordered by (time, seq) so each batch is sorted by time on disk.
-- $time_low and $time_high are the batch's earliest and latest time. `time` is part of the key, so
-- a stored row outside that range cannot be a duplicate, and the range lets DuckDB skip the row
-- groups of the stored side that lie outside it (zone maps).
INSERT INTO heartbeats (seq, subject, import_id, dedupe_key, {columns})
WITH keyed AS (
    SELECT *, dedupe_key([CAST($subject AS VARCHAR), {key_parts}]) AS row_key
    FROM batch_stage
),
first_seen AS (
    SELECT * FROM keyed
    QUALIFY row_number() OVER (PARTITION BY row_key ORDER BY seq) = 1
)
SELECT seq, $subject, $import_id, row_key, {columns}
FROM first_seen
WHERE NOT EXISTS (
    SELECT 1 FROM heartbeats stored
    WHERE stored.subject = $subject AND stored.dedupe_key = first_seen.row_key
      AND stored.time BETWEEN $time_low AND $time_high
)
ORDER BY time, seq
