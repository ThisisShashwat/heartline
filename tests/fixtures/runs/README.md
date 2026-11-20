# runs.jsonl (synthetic)

Everything here is made up. `runs.jsonl` has the keys of the real `runs.jsonl` (`event`, `run_id`, `at`, `task`, `model`, `mode`, `claude`, `wakatime_cli` on a start; `event`, `run_id`, `at`, `session_id`, `exit_code`, `is_error` on an end) and the times of 14 November 2023, and it adds what a log kept for weeks can contain.

| Line | What it is | What the reader does |
|---|---|---|
| 1 and 2 | Run `001-first`, 09:00 to 10:00, with an unknown key on each line. | A run with its end; the keys nobody uses are ignored. |
| 3 | Empty. | Not counted. |
| 4 | `this line is not json` | Skipped. |
| 5 and 6 | Run `002-second`, 10:30 to 11:00, `exit_code` 1 and `is_error` true. | A run that ended in error. |
| 7 | An event named `heartbeat`. | Skipped: not a start or an end. |
| 8 | An end for a run that has no start. | Skipped. |
| 9 | Run `003-crashed` starts at 12:00 and never ends. | An incomplete run: no end event, no session, no exit code, `end_source` none. A transcript can give it an end (`tests/transcripts/test_runends.py`). |
| 10 and 11 | Run `004-fourth`, 14:00 to 14:10, mode `prompted`. | The run after a crashed one, which bounds it. |
| 12 | A second start for run 001. | Skipped: the first one stays. |
| 13 | A start whose time is `yesterday`. | Skipped. |
| 14 | An object with no `event`. | Skipped. |

So the file has four runs and six skipped lines. `run_id` here is not derived from `at`, as it is in the real file.
