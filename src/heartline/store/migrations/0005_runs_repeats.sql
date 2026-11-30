-- Later start or end events of a run that the reader ignored because the run already had one of
-- that kind (the first is kept), so that `runs validate` can warn about them long after `runs
-- load` (backlog item of run 032). Runs saved before this migration have none recorded.

ALTER TABLE runs ADD COLUMN repeats INTEGER DEFAULT 0;
