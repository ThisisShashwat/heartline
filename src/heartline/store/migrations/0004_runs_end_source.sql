-- Where a run's `ended_at` came from (backlog T095): `event` (the end event of a runs.jsonl),
-- `transcript` (the run has no end event and its end is the last line of its own transcript) or
-- NULL (no end is known: the run owns the time until the next one starts).

ALTER TABLE runs ADD COLUMN end_source VARCHAR;
UPDATE runs SET end_source = 'event' WHERE ended_at IS NOT NULL;
