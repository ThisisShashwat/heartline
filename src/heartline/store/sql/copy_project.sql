-- Copy the rows of a subject that satisfy a condition into another subject (store/subject_copy.py).
-- The file keeps the name it had when the condition was always one project (T097a); `copy_rows`
-- (T110) takes any condition.
-- {columns} is the Heartbeat column list, {row_key} the SQL of the dedupe key (`row_key_sql`),
-- which here is the key the rows have in the target subject, and {where} the caller's condition on
-- the columns of `heartbeats`, written in code and never taken from a user. A row the target
-- already has under that key is left out, so a copy can be run again and adds nothing the second
-- time.
-- Every copied row takes a new `seq`, handed out in the order of the source's `seq`: the engines
-- break a tie in `time` by `seq`, so the copy must keep the order the source had. `nextval` is not
-- promised to run in row order, so the new values are drawn first and paired with the source rows
-- by rank.
-- $time_low and $time_high are the earliest and latest time of the matching rows: `time` is part
-- of the key, so a stored row outside them cannot be a duplicate (as in insert_new.sql).
INSERT INTO heartbeats (seq, subject, import_id, dedupe_key, {columns})
WITH keyed AS (
    SELECT *, {row_key} AS row_key
    FROM heartbeats
    WHERE subject = $source AND ({where})
),
absent AS (
    SELECT *, row_number() OVER (ORDER BY seq) AS rank
    FROM keyed
    WHERE NOT EXISTS (
        SELECT 1 FROM heartbeats stored
        WHERE stored.subject = $subject AND stored.dedupe_key = keyed.row_key
          AND stored.time BETWEEN $time_low AND $time_high
    )
),
fresh AS (
    SELECT seq, row_number() OVER (ORDER BY seq) AS rank
    FROM (SELECT nextval('seq') AS seq FROM absent)
)
SELECT fresh.seq, $subject, $import_id, absent.row_key, {columns}
FROM absent JOIN fresh USING (rank)
ORDER BY absent.time, fresh.seq
