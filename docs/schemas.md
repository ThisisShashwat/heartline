# Schemas

Everything heartline prints as JSON names itself: the first key of a `--json` output and of an API answer is `schema`, a string `heartline.<name>/<major>` such as `heartline.days/1`. A program that reads a document can check that string, and a JSON Schema file for each name says what else it holds.

`heartline schema --list` prints every name with its major version and what produces it, and `heartline schema days` (or `heartline schema heartline.days/1`) prints the JSON Schema of one, as it is committed. The files are in `src/heartline/schemas/`, packed in the wheel, so the command needs neither scikit-learn nor the models. To check a saved document against its schema outside heartline, pass the two files to `check-jsonschema --schemafile days.schema.json days.json`.

## The names

A source is a command (`durations compare` is `heartline durations compare --json`), an API route, or `file` for a document that is a file and not a stream (the model file `heartline detect fit` writes). Where a command and a route print the same document they share a name, and a test compares them; the other API answers are `api.<name>`.

<!-- schemas:start -->
| schema | model | produced by |
|---|---|---|
| `heartline.api.cohort/1` | `Cohort` | `GET /api/cohort` |
| `heartline.api.durations/1` | `Durations` | `GET /api/durations` |
| `heartline.api.features/1` | `SessionFeatures` | `GET /api/features` |
| `heartline.api.health/1` | `Health` | `GET /api/health` |
| `heartline.api.heartbeats/1` | `HeartbeatWindow` | `GET /api/heartbeats` |
| `heartline.api.sessions/1` | `Sessions` | `GET /api/sessions` |
| `heartline.api.subjects/1` | `Subjects` | `GET /api/subjects` |
| `heartline.api.summary/1` | `Summary` | `GET /api/summary` |
| `heartline.breakdown/1` | `Breakdown` | `breakdown` |
| `heartline.cohort-flags/1` | `CohortFlags` | `cohort flags`, `GET /api/cohort/flags` |
| `heartline.cohort-outliers/1` | `CohortOutliers` | `cohort outliers`, `GET /api/cohort/outliers` |
| `heartline.cohort-table/1` | `CohortTable` | `cohort table` |
| `heartline.database-info/1` | `DatabaseInfo` | `db info` |
| `heartline.days/1` | `Days` | `days` |
| `heartline.durations/1` | `Durations` | `durations` |
| `heartline.durations-compare/1` | `DurationsCompare` | `durations compare` |
| `heartline.evaluation/1` | `Evaluation` | `detect evaluate` |
| `heartline.flags/1` | `Flags` | `flags`, `GET /api/flags` |
| `heartline.gaps/1` | `Gaps` | `gaps` |
| `heartline.import/1` | `Import` | `import` |
| `heartline.inspect-head/1` | `InspectHead` | `inspect head` |
| `heartline.inspect-rejects/1` | `InspectRejects` | `inspect rejects` |
| `heartline.inspect-stats/1` | `InspectStats` | `inspect stats` |
| `heartline.model/1` | `Model` | `file` |
| `heartline.privacy-scan/1` | `PrivacyScan` | `privacy scan` |
| `heartline.report/1` | `Report` | `report` |
| `heartline.runs/1` | `Runs` | `runs`, `GET /api/runs` |
| `heartline.runs-validation/1` | `RunsValidation` | `runs validate`, `GET /api/runs/validation` |
| `heartline.scores/1` | `ScoreReport` | `detect score` |
| `heartline.sessions/1` | `Sessions` | `sessions` |
| `heartline.subjects-copy/1` | `SubjectsCopy` | `subjects copy` |
| `heartline.verify/1` | `Verify` | `verify` |
<!-- schemas:end -->

A table is held to the registry (`src/heartline/schemas/registry.py`) by a test. The models are `commands/outputs.py` (the commands), `web/models.py` (the API), `report/model.py`, `detect/evaluate.py`, `features/scores.py` and `scoring/model.py`.

Three things about the shapes:

- **A list is an object.** A top-level JSON list cannot carry a key, so `import` puts its files under `files`, `inspect head` and `inspect rejects` their rows under `rows`, `runs` and `runs validate` their runs under `runs`, and `GET /api/subjects` its subjects under `subjects`.
- **Every API route has a schema.** The walk test has no exemption left (T090a wrapped the last bare list).
- **In the API's OpenAPI document `schema` is optional.** Each answer has it, but a consumer that builds an answer, as the dashboard's tests do, should not have to; the JSON Schema files require it, because a document always has it.

## What may change without a new version

**A new optional key keeps the major version; a removed, renamed or retyped key bumps it, and a bump needs a line in the CHANGELOG.** A consumer reads the keys it knows, so what breaks it is a key that is gone, a key whose type changed (a number that is now text, an `anyOf` that lost a member), or a key that was always there and may now be missing. A key that is new, or a choice that gained a member, breaks nobody.

Four tests hold this (`tests/test_schema_files.py`):

1. The files are regenerated from the models and compared with the committed ones, so a model that changes without its file fails (the fix is `uv run python scripts/dump_schemas.py`).
2. The committed file is the baseline: compared with the file in the last commit, a schema that lost or retyped a key, or made an always-present key optional, fails unless the major version in its `schema` string changed. It can only run where git has an earlier version, and it catches the break before the commit that makes it.
3. **The release's frozen copy (T094).** `scripts/dump_schemas.py tests/schema_baseline` at a release copies the files into a folder that the same break test is run against, which unlike the last commit's file does not move with each commit, so a break made in two small steps is still one. The test is skipped, and says why, until a release has been frozen (docs/releasing.md "Publishing").
4. A name whose major is above 1 must appear, as `heartline.<name>/<major>`, in the CHANGELOG.

**Phase 3 used this rule three times, and no major moved.** A flag's `role` (`evidence` or `context`, T108), its `unit` (a heartbeat, a session, a Claude session or a day) and its `look_next` (one sentence on where to look next, T117) are optional keys with a default (`evidence`, `heartbeat` and the empty string) of a flag in `heartline.flags/1`, `heartline.report/1` and, since T118, `heartline.cohort-flags/1` (and so of `GET /api/flags`, `GET /api/cohort/flags` and the report's JSON). A consumer written before them reads the same answer; one that reads them can tell a sign of unattended work from the tool that sent the rows. The report's test and the cohort-flags test build an answer without the keys and check that it still validates.

**One break was accepted without a bump.** `heartline.cohort-table/1` described `window` as a list of two numbers, while `cohort table --json --since DATE` wrote `null` for the end it was not given, so the command failed its own check and printed no document. The schema now allows `null` there. By the rule above that is a retyped key; it was accepted because no document ever held a `null` in that place (the command could not print one) and a new major would have changed the schema string of every other document of the table. `tests/schema_compat.py` lists it in `ACCEPTED` with the reason, and a test fails when the frozen copy of a release no longer disagrees with it.

To bump a major, change the `major` of the entry in the registry, the `schema` literal of its model (a test holds it to the registry's string), regenerate the files, and write the line in the CHANGELOG saying what changed and why.

## Examples

Every document the docs show in a text block (a command's output under `$ heartline ... --json`, an API answer under `GET ...`) is validated against its schema by the same test file, so an example cannot drift from the model.
