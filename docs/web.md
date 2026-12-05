# The web API

`heartline serve` runs a local HTTP API over the database, read-only. It is the back end of the dashboard (`web/`, T048 on). This page is the API as it stands: T046 wrote the skeleton and the database endpoints, T047 the heartbeats, sessions and durations, T047a the flags and the runs, run 012 the runs validation report, run 014 the features of a session, T082 the three cohort endpoints.

## Running it

```text
heartline serve [--host 127.0.0.1] [--port 8000] [--db heartline.duckdb]
```

- **It listens on the loopback address by default.** Any other `--host` (`0.0.0.0`, a LAN address, a name) prints a warning on stderr and still runs: other machines can reach it, it has no authentication, and it shows the raw heartbeats (file paths, project names, times). `localhost`, `127.0.0.1`, `::1` and the rest of `127.0.0.0/8` are loopback.
- **The database is opened read-only**, so another process can read the file at the same time and none can import into it while the server runs. A missing file or one that is not a heartline database is an `error:` line and exit status 1 before the server starts.
- **A port that is taken is an `error:` line too** (`error: port 8000 is in use on 127.0.0.1, pass --port with another number`, exit status 1, nothing printed before it). The command binds the port once and lets go (`port_is_taken` in `commands/serve.py`), with `socket.create_server`, which sets `SO_REUSEADDR` where asyncio does (POSIX, not Windows), so the probe and uvicorn's own bind agree. uvicorn's helper `Config.bind_socket` sets it on Windows as well, where it lets a second server onto a taken port, which is why the probe does not use it. Only "address in use" is refused: a host that does not resolve or an address the machine has not got is left to uvicorn's own message, and a port taken between the probe and the start is still uvicorn's error (exit status 3).
- `--db`, and the root option `--db` and `HEARTLINE_DB`, work as for every command ([cli.md](cli.md)). `--subject`, `--tz` and `--json` mean nothing to it.
- The dashboard is at `/`, the API under `/api`, the machine-readable schema at `/openapi.json` and the interactive documentation at `/docs` (both are FastAPI's own). The dashboard is the build of `web/` that sits in the package (`src/heartline/web/static`, below). Where that build is missing, which is a checkout that never ran `npm --prefix web run build`, `serve` prints a note on stderr and serves the API alone: `/` is then a 404.

## Endpoints

Times are epoch seconds, as a float, as in the `--json` output of the commands. A subject is the label an import gave its rows.

| endpoint | answer |
|---|---|
| `GET /api/health` | `status` (`ok`), `heartline_version`, `duckdb_version` and the database's `schema_version` |
| `GET /api/subjects` | every subject that has heartbeats, in name order, as `subjects`: `subject`, `heartbeats`, `first`, `last` |
| `GET /api/summary?subject=NAME` | what `heartline inspect stats` shows for that subject, or for every subject when `subject` is left out, and how many imports it has and how many rows they rejected. An unknown subject is a 404 whose `detail` names it |
| `GET /api/heartbeats` | one subject's heartbeats in a window: every one as `points`, or past `limit` as at most `limit` time `buckets` (below) |
| `GET /api/sessions` | what `heartline sessions` shows: each session's span, heartbeats, the credit of the gaps inside it under each engine and that over its wall time, write ratio, project and language mix, and per engine the credit inside and between sessions |
| `GET /api/durations` | what `heartline durations` shows for each engine asked for: credited time in total and per `group_by` group, the server's whole-second total, the lost seconds, the engine's trust label and timeout |
| `GET /api/features` | every registered feature of **one session** (`session`, required): `name`, `version`, `dtype`, the one-sentence `definition` and the `value` (null where the feature is undefined for that session, as its definition says), in the order docs/features.md lists them, with the registry's `feature_version`. It is computed over the whole subject and then cut to the session, so the value is the one `heartline features export` writes (a test reads the Parquet file back and compares every feature of every session). A `session` the subject does not have is a 400 |
| `GET /api/flags` | what `heartline flags --json` prints, as the same mapping (a test compares the two): the fixed sentence that flags are evidence and not verdicts, and each flag asked for with its description, what else could explain it, the settings it used, how much evidence it found and the first `limit` rows of it. A flag with nothing is listed too. The API has no `heartline.toml`, so the thresholds are the flags' own defaults. With `session` only the evidence that starts inside that session is counted and shown, and `evidence_span` says which time that is (null otherwise): the flags are still judged over the whole window, since a flag can judge a source by its share over all its rows (docs/flags.md). Asking for a window instead would not do that, and the `limit` would hide a late session's rows behind earlier ones |
| `GET /api/runs` | what `heartline runs --json` prints: each saved run (`heartline runs load`) with its label, task, model, status and the window it owns, and, for an `observed` and a `predicted` subject named, the heartbeats in the window and the time each engine credits there. No saved runs is `{"runs": []}`. A run with no end event has the status `incomplete`: it owns the time until the next run starts unless its end came from its transcript (`end_source` is `transcript`, `end` that transcript's last line; `heartline runs load --transcripts`), and the last such run with no end at all has a `window_end` of null |
| `GET /api/runs/validation` | what `heartline runs validate --json` prints, as the same mapping (a test compares the two): for each saved run, the predicted heartbeats against the observed `ai coding` ones of its window (`matching`: `predicted`, `observed`, `matched`, `precision`, `recall`), what `ai_session` says about the window's heartbeats (`session`: how many have the run's session id, another or none, the unattributed share and whether the key `holds`), and per engine the credit of each side with `lost_s`, the seconds of gaps it did not credit, by outcome (`capped` for Hackatime, `dropped` for WakaTime and so on, `first` and `joined` with nothing lost). `precision` and `recall` are null for an empty side, `session` is null for a run with no session id (no end event and no transcript to name it), `end_source` says where the run's end came from (`event`, `transcript` or null), `holds` is null when no heartbeat has an `ai_session` at all, which is no evidence either way. `observed` and `predicted` are both required. No saved runs is `{"runs": []}` |
| `GET /api/cohort` | the cohort table: **a row for every subject that has heartbeats**, in name order or the order of `sort`. `columns` lists each column with its type and one-sentence definition and `rows` has an object per subject keyed by column name: `subject`, `label` (null when no file said what labels it), `heartbeats`, `first_time`, `last_time`, `active_days`, `sessions`, each engine's credit (`credited_s_hackatime` and so on) and, for every flag, `flag_<id>_sessions` (the sessions that hold at least one piece of its evidence) and `flag_<id>_credited_s` (the Hackatime credit inside them). **It is `heartline cohort table --json` without the features' medians and 90th percentiles**: they are most of what a subject costs and the dashboard shows none of them. A subject the scope and window leave nothing of is a row of zeros and nulls, not a missing row. `note` is the fixed sentence that a flag is evidence for a reviewer and never a verdict, and no column combines two flags (docs/cohort.md). The API has no `heartline.toml`, so the flags have their default settings. The first time a window is asked for each subject costs 0.4 to 0.8 s at 5,000 heartbeats and 2.4 s at 500,000 (T083, architecture.md section 5: 157 s for 200 subjects of 5,000, 47 s for 20 of 500,000, one subject at a time; the app reads `min(4, cores)` at once, T083a: 40 to 90 s for the first), and the app keeps the last four tables, so `sort` and `/api/cohort/outliers` over the same window cost nothing more |
| `GET /api/cohort/outliers` | what `heartline cohort outliers --json` prints, over the same table: for each numeric column asked for (all of them when `column` is left out) the number of subjects with a value, the median, the 10th and 90th percentile and the median absolute deviation, and its `outliers` (subject, value and robust z, the most distant first). A column says in `note` why it has none to report: fewer than 8 subjects have a value, which says nothing about what is usual, or its MAD is 0. `note` at the top is the fixed sentence that an outlier is unusual compared with this cohort and says nothing about why. `z_limit` (default 3.5) is how far from the median, in robust z, a subject has to be. A database of none or one subject is a 400 that says why: a cohort of one has no rest |
| `GET /api/cohort/flags` | what `heartline cohort flags --json` prints, as the same mapping (a test compares the two): each flag asked for with its description, what else could explain it and the settings it used, and for every subject and flag the pieces of evidence, the sessions that hold some and the Hackatime credit inside them. `sort` is exactly one flag id (the subjects with the most sessions of its evidence first) or exactly one column of this answer; by subject name when left out. There is no rank and no column that combines two flags |

### The query parameters

The three heartbeat endpoints share these, as in the commands:

| parameter | meaning |
|---|---|
| `subject` | whose heartbeats; the only stored subject when left out |
| `since`, `until` | the window `[since, until)` in epoch seconds, open on the side left out (the commands also take dates, the API does not) |
| `tz` | IANA zone, default `UTC`: what a `day` group is read in |
| `scope` | which heartbeats count: `all`, `coding_only`, `no_ai_coding` and the others `heartline durations --help` lists |

`/api/heartbeats` adds `limit` (4 to 100,000, default 5,000). `/api/sessions` adds `engine` (repeatable, every engine when left out), `timeout` and `threshold` (seconds, default 900). `/api/durations` adds `engine`, `timeout` and `group_by` (repeatable: a heartbeat column or `day`). `/api/features` adds `session` (required, from 0: the number `/api/sessions` gives the session at the same `threshold`, `scope` and window) and `threshold` (seconds, default 900); `tz` is what the time-of-day features are read in. `/api/flags` adds `flag` (repeatable id, every flag when left out), `threshold` (the session threshold, seconds, default 900), `limit` (evidence rows per flag, 1 to 1,000, default 5) and `session` (a session's number, from 0, as `/api/sessions` numbers it at the same `threshold`, `scope` and window; a session the subject lacks is a 400). `/api/runs` does not take the window parameters, since a run decides its own: it has `observed` and `predicted` (subject names), `engine` (repeatable, **Hackatime alone when left out**), `timeout`, `tz` and `scope`. `/api/runs/validation` has `observed` and `predicted` (both required), `tolerance` (seconds, above 0, default 60: how far apart in time a predicted and an observed heartbeat may be to pair), `engine` (repeatable, Hackatime alone when left out) and `tz`, which changes nothing in the answer, since every time in it is epoch seconds (the command's `--tz` only picks the zone its table prints in), but is checked, so an unknown zone is a 400 here as it is there. A parameter an endpoint does not have is a 422, not ignored: a misspelt `since` that was dropped would look exactly like a window that was applied.

The three cohort endpoints read every subject, so they have **no `subject`** (giving one is a 422) and take the window, the zone (what an active day is counted in), the `scope` and the session `threshold` (seconds, default 900) of the other endpoints. `/api/cohort` adds `sort` (one column of the table, largest first with a subject that has no value last, or one flag id; by subject name when left out; the table has no feature columns, so a feature is not a sort and is a 400 that lists what can be given). `/api/cohort/outliers` adds `column` (repeatable numeric column, every one when left out) and `z_limit` (default 3.5). `/api/cohort/flags` adds `flag` (repeatable id, every flag when left out) and `sort`.

### Downsampling

A dashboard cannot draw a million points, so `/api/heartbeats` thins a big window. With at most `limit` heartbeats in it they are all in `points` and `bucket_s` is null. With more, `points` is empty and `buckets` has the non-empty time buckets in time order, each with `start`, `end` (not included), `heartbeats`, `ai_coding` (how many have the category `ai coding`) and `writes`, and **never more than `limit`** of them (a Hypothesis test holds it). The width `bucket_s` is the smallest 1, 2 or 5 times a power of ten that fits (at least a microsecond), and the buckets start at multiples of it, so zooming or panning does not move a boundary that is still in view. `total`, `first` and `last` describe the whole window either way.

### Errors

| status | when |
|---|---|
| 400 | a value that is wrong by what the data holds: an unknown engine, zone, scope or subject, a `group_by` column that cannot be grouped, two subjects stored and none named, a `sort` or `column` the cohort table does not have, an outlier `z_limit` that is not a positive number, `/api/cohort/outliers` over a database of none or one subject. `detail` is the sentence the command line prints after `error:` |
| 404 | `/api/summary` for a subject with no heartbeats; any path that does not exist |
| 422 | a value of the wrong kind or range: `limit` outside 4 to 100,000, a threshold or timeout that is not positive, a parameter the endpoint does not have |

### Examples

```text
GET /api/subjects
{
  "schema": "heartline.api.subjects/1",
  "subjects": [
    {
      "subject": "demo",
      "heartbeats": 11,
      "first": 1699952400.0,
      "last": 1699966050.0
    }
  ]
}
```

```text
GET /api/summary?subject=demo
{
  "schema": "heartline.api.summary/1",
  "subject": "demo",
  "heartbeats": 11,
  "first": 1699952400.0,
  "last": 1699966050.0,
  "imports": 1,
  "rejects": 0,
  "counts": {
    "category": [
      {
        "value": "coding",
        "heartbeats": 11
      }
    ],
    "type": [
      {
        "value": "file",
        "heartbeats": 11
      }
    ],
    "source_format": [
      {
        "value": "wakatime-cli-json",
        "heartbeats": 11
      }
    ],
    "editor": [
      {
        "value": null,
        "heartbeats": 11
      }
    ]
  }
}
```

The synthetic day has 11 heartbeats over 13,650 s, so a limit of 4 thins them to two buckets of 20,000 s, the first holding the first nine heartbeats (seven of them writes) and the second the last two:

```text
GET /api/heartbeats?subject=demo&limit=4
{
  "schema": "heartline.api.heartbeats/1",
  "subject": "demo",
  "total": 11,
  "first": 1699952400.0,
  "last": 1699966050.0,
  "limit": 4,
  "bucket_s": 20000.0,
  "points": [],
  "buckets": [
    {
      "start": 1699940000.0,
      "end": 1699960000.0,
      "heartbeats": 9,
      "ai_coding": 0,
      "writes": 7
    },
    {
      "start": 1699960000.0,
      "end": 1699980000.0,
      "heartbeats": 2,
      "ai_coding": 0,
      "writes": 2
    }
  ]
}
```

Hackatime's credit of the day, grouped by local day in Kolkata (the same total as `heartline durations`, 750 of the 13,650 s of gaps, the rest lost to the 120 s cap):

```text
GET /api/durations?subject=demo&engine=hackatime&group_by=day&tz=Asia/Kolkata
{
  "schema": "heartline.api.durations/1",
  "subject": "demo",
  "tz": "Asia/Kolkata",
  "engines": [
    {
      "engine": "hackatime",
      "fidelity": "reference-sql",
      "description": "Every gap between consecutive heartbeats earns the lesser of the gap and the timeout, so a long gap still earns the timeout. The totals, grouped or not, match Hackatime's own queries, copied from its source, on every input tested.",
      "grouping": "Gaps are measured inside each group, so the groups do not add up to the total.",
      "timeout_s": 120.0,
      "total": {
        "heartbeats": 11,
        "credited_s": 750.0,
        "server_s": 750,
        "lost_s": 12900.0
      },
      "group_by": [
        "day"
      ],
      "groups": [
        {
          "heartbeats": 11,
          "credited_s": 750.0,
          "server_s": 750,
          "lost_s": 12900.0,
          "group": {
            "day": "2023-11-14"
          }
        }
      ]
    }
  ]
}
```

Where each flag found evidence, over a cohort of the one subject `demo` and one flag (the synthetic day has no heartbeat ahead of its `created_at`, so every count is 0; a cohort of more subjects is `tests/web/test_cohort.py`, whose figures are worked out by hand in its docstring):

```text
GET /api/cohort/flags?flag=future_time
{
  "schema": "heartline.cohort-flags/1",
  "note": "Flags are evidence for a human reviewer, not verdicts.",
  "sort": null,
  "flags": [
    {
      "id": "future_time",
      "role": "evidence",
      "unit": "heartbeat",
      "description": "Heartbeats whose time is later than the moment they were received: created_at when the row has one, else the moment the file that holds it was imported.",
      "caveat": "A device clock set ahead, or a local time sent as if it were UTC, does the same, so look at whether the excess is a round number of hours (a zone) or arbitrary.",
      "look_next": "Compare `time` with `created_at` on each listed heartbeat: an excess of whole hours points to a zone, and any other excess to a clock.",
      "settings": {
        "tolerance_s": 300.0
      }
    }
  ],
  "columns": [
    {
      "name": "subject",
      "dtype": "VARCHAR",
      "definition": "The subject, as it was imported."
    },
    {
      "name": "label",
      "dtype": "VARCHAR",
      "definition": "What labels the subject (CSV or file header), NULL when nothing does."
    },
    {
      "name": "flag_future_time_rows",
      "dtype": "BIGINT",
      "definition": "The pieces of evidence of future_time."
    },
    {
      "name": "flag_future_time_sessions",
      "dtype": "BIGINT",
      "definition": "The sessions that have at least one piece of evidence of future_time."
    },
    {
      "name": "flag_future_time_credited_s",
      "dtype": "DOUBLE",
      "definition": "The seconds the hackatime engine credits inside those sessions."
    }
  ],
  "subjects": [
    {
      "subject": "demo",
      "label": null,
      "flags": {
        "future_time": {
          "rows": 0,
          "sessions": 0,
          "credited_s": 0.0
        }
      }
    }
  ]
}
```

The examples are the synthetic day of [durations.md](durations.md), and `tests/web/test_doc.py` compares them with what the API answers. `counts` has a list per column, the most common value first, and a `value` of `null` is the heartbeats that have none (the synthetic day has no editor).

`heartbeats` is what the sessions, gaps and durations output call them. `heartline inspect stats --json` calls the same number `rows`, because `inspect` talks about stored rows; the API follows the dashboard's word.

## The dashboard front end

`web/` at the repo root (not in the Python package) is a Vite and React app in TypeScript. T048 is the scaffold and the toolchain around it, T049 the overview page, T050 the timeline. T051 is the session detail, T052 the runs view, T053 has the package serve the build, T049a is the look at it in a real browser and T082 is the cohort view.

```text
cd web
npm install          # once
npm run dev          # Vite on :5173, /api proxied to `heartline serve` on 127.0.0.1:8000
npm test             # vitest run: jsdom component tests and unit tests, headless, no server
npm run build        # tsc --noEmit, then vite build into ../src/heartline/web/static (not committed)
npm run generate     # web/src/api/schema.d.ts from web/openapi.json
npm run measure      # timings of the timeline on 100,000 heartbeats (not part of npm test)
npm run e2e:install  # once: Chromium for the browser tests, into web/node_modules (see "In a real browser")
npm run e2e          # the browser tests: needs `npm run build` first; `-- --project=pages` or `perf`
```

- **Versions** (checked on npm on 2026-11-18, pinned exactly in `web/package.json`): Vite 8.3.8, React 19.3.1, TypeScript 5.9.3, Vitest 5.1.1, jsdom 31.0.1, `@testing-library/react` 16.3.3, `openapi-typescript` 7.13.0, `openapi-fetch` 0.17.0, ECharts 6.1.0 (which needs `zrender` 6.1.0 and `tslib` and has no peer dependencies). **TypeScript is 5.9.3 and not 7**: `openapi-typescript` needs the compiler's JavaScript API, which TypeScript 7 does not have (decisions.md has the details, and `npm audit`'s one known dev-time finding).
- **The types come from the API.** `web/openapi.json` is the schema `heartline serve` answers at `/openapi.json`, written by `uv run python scripts/dump_openapi.py`; `npm run generate` makes `web/src/api/schema.d.ts` from it, and `src/api/client.ts` wraps it in `openapi-fetch`, so `api.GET("/api/summary", { params: { query: { subject } } })` is checked against the API. Both files are committed. **After changing an endpoint or a model, run the script and then `npm run generate`**: a test on each side fails when either copy is stale (`tests/web/test_openapi_file.py`, `web/src/api/schema.test.ts`). To generate from a server that is running, `npx openapi-typescript http://127.0.0.1:8000/openapi.json -o src/api/schema.d.ts`.
- **Tests fake `fetch`.** `src/testing.ts` has `fakeApi(answer)`, a client whose requests go to a function, and `json(body, status)`; a component test renders with it, so no server or database is needed. Logic goes in plain functions beside the components (`src/health.ts`) so it is tested without rendering.
- **The overview page (T049)** is `src/overview/`. It lists `/api/subjects` for the picker (the first subject, or an instruction to run `heartline import` when none is stored) and, for the subject chosen, asks `/api/summary`, `/api/durations?group_by=day` (every engine: this one answer has each engine's total and its credit per day) and `/api/durations?engine=<engine shown>&group_by=<column>` (the split). It shows the counts and the first and last heartbeat, a table of what each engine credits with its trust label and what it does, one column per calendar day, and the split table. Changing the subject re-asks for everything, changing the engine redraws the days and re-asks only the split, changing the split column re-asks only the split, and an answer that arrives after the choice changed is dropped. Days are read in the **browser's time zone** (`Intl.DateTimeFormat().resolvedOptions().timeZone`, passed as `tz`).
- **What it takes care to show honestly.** A day with no credit between two that have some is drawn as a faint short tick and not left out, since a quiet day is a fact. The split rows are the engine's own groups, which do not add up to its total, so its `grouping` sentence is printed under the table. A heartbeat with no value in the column is the row `(none)`. Each day's column has a tooltip on hover or keyboard focus and the daily numbers are in a table view under it. The colours are the reference palette's blue (light and dark steps, following the OS setting or `data-theme`), one series, so there is no legend; columns are at most 24 px wide, 2 px apart, round at the free end. The palette was not re-validated because no colour of its own was added.
- **Layout of the code.** View models are plain functions in `overview/model.ts` (formatted numbers, bars with their heights, rows with their widths, the facts of the summary) and `format.ts`, tested without rendering; the components are thin. `useLoad` runs a request and says where it stands, `Async` shows its note or its reason, `api/errors.ts:unwrap` turns an `openapi-fetch` result into the data or an error whose message is the API's own reason (a 400's `detail`, a 422's parameter and problem, an unreachable server).
- **The timeline (T050)** is `src/timeline/`, under the overview's days. It asks `/api/sessions` once (the sessions, and every engine's timeout) and `/api/heartbeats?limit=5000` for the window in view. A window with at most 5,000 heartbeats is drawn one by one: each heartbeat is a thin tick in the lower lane, each session a band in the upper lane and each **gap inside a session that is longer than the chosen engine's timeout** an orange block between its two heartbeats. **A gap is drawn only inside a session (T050c)**: longer than the timeout and at most the session threshold (`threshold_s` of `/api/sessions`, 15 minutes), because a longer one ends a session and lies between two. On a subject of 30 days every night is such a gap, and drawing them made the lane a wall of orange. A gap of exactly the threshold is drawn (a session holds it). WakaTime's timeout is the threshold, so under it no gap is drawn at all; the sessions' bands and the credit columns say what it loses. A bigger window comes back as time buckets and is drawn as a strip, darker for more heartbeats, with no gaps (a bucket does not know the gaps inside it; the legend says to zoom in). Dragging, the wheel, the slider under the chart and the buttons Zoom in, Zoom out and Show everything all move one zoom range; once it has rested for 250 ms the window it shows is asked for (a side at the edge of the axis is left out, since the API's window is `[since, until)`). The engine toggle is the overview's engine control (one state): it changes which gaps are marked and asks for nothing. While a window loads the drawing before stays, dimmed; an answer for a window the viewer has left is dropped; a failed request keeps the drawing and says why. A summary line, a legend in words and a table of the first 100 sessions (with the engine's credit) are the chart's twins, and each session, gap and bucket has a tooltip. **A gap of exactly the engine's timeout is not marked**: right for Hackatime and for WakaTime's assumed boundary, wrong for Wakapi, whose boundary is strict.
- **A chosen session (T050b, T051)** is `src/session/`. Clicking a session band on the chart (`Chart`'s `onSelect`, from a `click` on the `sessions` series; the other series are not targets) or pressing **Details** on its row of the table view (the keyboard's way in, and the only practical one for a session a pixel wide) chooses it: the band is outlined and a panel under the legend shows (1) its metrics from the `/api/sessions` answer the page already has (span in the page's zone, wall time, heartbeats, the share of writes **and how many heartbeats it is a share of**, every engine's credit with its share of the wall time, the project and language mix), (2) its **flags**, from `GET /api/flags?session=N&limit=20`, **in the report's two groups** ("Signs that nobody was attending" for `role` evidence, then "What produced these heartbeats" for `context`; T118; `src/flagGroups.ts` keeps the titles and a test holds them to `report.prose.GROUPS`), each group with its sentence and how many of its flags have evidence in this session: each flag with or without evidence, its description, **what else could explain it beside the evidence**, **the unit it counts in** and **what to look at next** (`unit`, `look_next`), the evidence rows with their time, value and detail, and how many the limit left out, with the API's sentence that flags are evidence and not verdicts, and (3) its **features**, from `GET /api/features?session=N&tz=`: name, value and the one-sentence definition, a feature with no value written `undefined` (the definition says why) and not 0. Both are asked for when the session is chosen and again only when another is, not when the engine or the zoom changes; an answer for a session the viewer has left is dropped, and a failed request says why beside the part that did load. The session number is the one `/api/sessions` gives at the same threshold, which the page passes on. View models are `session/model.ts`; the numbers are worked out by hand in its test.
- **The runs view (T052)** is `src/runs/`, the second view of the page (a two-button navigation in `App`; both views stay mounted and the other is `hidden`, so going to the runs and back keeps the overview's subject and zoom and asks for nothing again). The viewer picks an **observed** and a **predicted** subject (from `/api/subjects`; nothing is guessed, and nothing is asked for until both are chosen) and a pairing tolerance of 10, 30 or 60 s (the three T034b wants the precision and recall at), and the page asks `GET /api/runs/validation` for the pair. It shows three tables: **by label** (runs per label with the observed and predicted credit in their windows: what the dataset holds), **observed against predicted** per run (heartbeats each side, how many pair, precision, recall, the credit of each side with what the engine lost and why) and **does the ai_session key attribute the window** (the window's heartbeats by whether they carry the run's session id, another or none, the unattributed share and a verdict). Engines: the answer's Hackatime credit, since the endpoint's default is Hackatime alone and the page does not ask for more (the view models take whichever engine the answer has). What it does not claim: `n/a` is an empty side (precision of nothing predicted), "cannot be checked" is a run with no end event and so no session id, and "no evidence either way" is a window where no heartbeat has an `ai_session`, which is not the key failing. No saved runs is a sentence saying to run `heartline runs load`. View models are `runs/model.ts`, with the figures of three runs worked out by hand in its test. **There is no real observed export in the repository (T034b), so this view has only been run on synthetic runs.**
- **The cohort view (T082)** is `src/cohort/`, the third view of the page. **It is not mounted, so it asks for nothing, until the viewer first opens it** (`App` keeps a flag), and from then on it stays mounted and the other views' `hidden` rule applies to it too. It asks `GET /api/cohort?tz=<browser zone>[&sort=<column>]`, and on each click of a column head asks again with the new `sort`: the server keeps the table it built (`tables.py`), so the click costs the ordering and not a read of every subject, and the rows before stay on the page, dimmed (`aria-busy`), until the new order arrives; an answer for a click the viewer has already replaced is dropped. Every head holds a button; `aria-sort` is on the head of the column the rows are in the order of and on no other (`model.ts: ariaSort`, tested for one head at a time), `descending` for a number (largest first) and `ascending` for text, and a second click on the sorted column returns to the name order. A subject's name is a button, `Open the overview of NAME`, that tells `App` to show the overview of that subject (`Overview`'s `requested` prop, a new object each time so asking again for a subject the viewer picked away from still counts). Under the table: the definitions of every column (`<details>`), **who stands out** (`/api/cohort/outliers`, asked only when there are two subjects or more; one sentence per outlier, the reasons a column has no test grouped under one count, and with every column untested the page says so and opens the reasons) and **where each flag found evidence** (`/api/cohort/flags`, behind a button because it reads every subject again; in the same two groups, each flag with its description, what else could explain it, its unit, what to look at next and the subjects that have evidence). Cells do not break after a hyphen or a space (`nowrap`), so the table is wider than a phone and scrolls inside its own box with the subject column kept in view. Its figures are worked out by hand in `cohort/model.test.ts`.
- **Why the flags come with a span and not a window.** The first idea was to ask `/api/flags` for the session's `since` and `until`. It is wrong: `whole_second_times` judges a source by its share over all its rows and needs 20 of them, so a session's own rows would silently give "no evidence" where the whole subject gives some (tests/flags/test_span.py has both). The API's `session` parameter evaluates every flag over the whole window and narrows only the evidence (docs/flags.md), and `evidence_span` in the answer says so.
- **How it is built.** `timeline/model.ts` is plain functions (the view an answer holds, the padded axis, the window of a zoom range, the gaps, tooltip words, table rows); `option.ts` builds the ECharts option from them (a pure function of the data and the theme, with the zoom range left out on purpose so new data keeps the viewer's zoom); `Chart.tsx` is the thin host around `echarts.init` with only the canvas renderer registered; `Timeline.tsx` ties them to the API. The chart's colours are read from the page's CSS roles by `useTheme` (a canvas cannot use `var(--series-1)`), blue for heartbeats and orange for gaps, both validated on both surfaces. The page loads it lazily as its own chunk (the app is 239 kB, the ECharts chunk 548 kB, 185 kB gzipped).
- **How the timeline is tested.** The tests run the real ECharts with its SVG renderer in jsdom (the app uses canvas; tests register the SVG renderer themselves) and read the shapes back: with a 784 px plot over a 1,320 s axis every x and width is worked out by hand in the test's comment, as are the zoom windows that the page then asks for. `useRefresh` and the debounce are tested through the page.
- **Measured: a window of 100,000 heartbeats** (`npm run measure`, `tests/benchmarks/test_web.py`; this noisy machine, two runs, so a range). **Server** (in process): the page's own request, `limit=5000`, comes back as 3,160 buckets in 55 ms and 0.21 MB; every heartbeat as a point (`limit=100000`) takes 1.0 to 1.1 s and 16.2 MB; `/api/sessions` took **16.1 s** and, after the sessionizer's running count was rewritten (decisions.md), takes 0.55 s. **Browser JavaScript before the paint**, for 100,000 ticks: `JSON.parse` of the 16.2 MB answer 72 to 163 ms, the gaps 3 to 5 ms, the option 4 to 7 ms, ECharts' `setOption` (data, layout, shapes) 112 to 137 ms, so roughly 0.2 to 0.3 s of main-thread work; for the 3,160 buckets the page asks for, the option 1 ms and `setOption` 45 to 56 ms. **The canvas paint was not measured in run 013**, which had no browser: ECharts' no-DOM (server-side) mode times everything but the paint, and the SVG string it makes (340 ms for 100,000 ticks, 78 to 94 ms for the buckets) is not the paint. Run 016 measured it in Chromium (the next bullets): in large mode the 100,000 ticks are one path of 100,000 rectangles, which a canvas draws in one call, and it did paint quickly.
- **In a real browser (T049a).** The component tests render in jsdom with a faked `fetch` and an SVG chart, so they cannot see CSS, a canvas or a real mouse. `web/e2e/` (Playwright 1.65.1, Chromium 159 headless) runs the built dashboard from the wheel's directory over a synthetic database: `serve.py main` has `demo` (the synthetic day), `busy` (30 days from a fixed seed, with one session on an exact 30 s cadence so `metronomic_cadence` has evidence) and the fixture's four runs under `obs` and `pred`; `serve.py perf` has 100,000 generated heartbeats. `dashboard.spec.ts` (11 tests): the page in the light and the dark theme (the body background, and that the chart's blue ticks, orange gaps and session bands are on the canvas in each theme's colours, read back from its pixels), the overview against `/api/summary`, the day labels under their columns, **a real mouse click on each of the three session bands of the synthetic day, one of them two pixels wide**, a session's flags with the explanation beside the evidence, zooming (the request the page makes), the runs view and that going to it and back asks for no subjects again, and at 390 px that the overview, the runs and a session's detail do not scroll the page sideways. `cohort.spec.ts` (8 tests, T082) runs the cohort view over the same database (`busy` and the three small subjects): the rows in the name order and then in the order of `first_time` (`busy, pred, obs, demo`, which is neither the name order nor the heartbeats' order, and is compared with what `/api/cohort?sort=first_time` answers), one head with `aria-sort` at a time, a button in each of the 30 heads, why a cohort of four has no outlier, that the flag evidence is not asked for before the button and that `busy`'s metronomic session is in it, that a row opens the subject's overview, that the cohort is asked for once however the views are switched, both themes, and at 390 px that the page does not scroll sideways while the table scrolls inside its box. The screenshots were looked at: the first showed times and durations broken after a hyphen or a space, and the sort arrow on a line of its own, both fixed. Every test fails on a script error or a `console.error`. The screenshots (`web/e2e-output/shots/`, gitignored) were looked at, in both themes and at a phone's width, and what was wrong was fixed: tables made the page scroll sideways at 390 px (each is in a `.table-scroll` box now), the first and last day's labels were at the edges of the page, a runs window broke after a hyphen. **`tests/web/test_browser.py` runs all of it under `uv run pytest`** (it builds the dashboard first, about 40 s; the perf project is `slow`) and skips, saying why, with no `npm`, no Playwright install or no Chromium. **Chromium is installed into `web/node_modules`** (`npm run e2e:install`, `PLAYWRIGHT_BROWSERS_PATH=0`, the default in the config, the script and the test) because Python from the Microsoft Store cannot see Playwright's per-user cache, so with the default location the test skipped forever on this machine (decisions.md).
- **Measured in the browser: 100,000 heartbeats** (`perf.spec.ts`, `npm run e2e -- --project=perf`, one run, headless Chromium with software canvas, no GPU, Windows 10: a ceiling and not a person's machine; the test fails only past generous limits and prints the numbers). The page's own request (`limit=5000`, 3,160 time buckets, 205 kB): the response ended 1.3 s after navigation, **the buckets were on the canvas 14 ms later**, the longest task after the response was 167 ms (2 long tasks, 233 ms blocked) and the longest gap between animation frames 217 ms. Every heartbeat as a tick (`limit=100000` forced on the request, 15.5 MB): the response ended at 2.0 s, **the ticks were on the canvas 159 ms later**, 3 long tasks of at most 204 ms (373 ms blocked), the longest frame 233 ms. "On the canvas" is the first animation frame in which the lower lane of any of the chart's canvases holds a blue pixel (the page records it from before its own scripts run). Reading the canvas back every frame costs something itself, so the figures are if anything a little high. So the answer to run 013's question is: the canvas paint of 100,000 ticks does not freeze the page here (no task over a quarter of a second), and the 3,160 buckets the page actually asks for paint almost at once. Not measured: a slow machine, a GPU, and scrolling or dragging the chart while it holds 100,000 ticks (the zoom and the drag are not timed).
- **The built app calls `/api` on the origin that served it**, which is why FastAPI can serve it and why the dev server proxies `/api`.
- **Where the build goes, and how it ships (T053).** `npm run build` writes `index.html` and `assets/` (the app, its stylesheet and the lazy `Timeline` chunk, about 800 kB in all) straight into `src/heartline/web/static`, which is gitignored: Vite's `build.outDir` replaces a copy step (decisions.md). `create_app(db, frontend=...)` (`web/frontend.py`) mounts that directory at `/` after the routes, so `/api`, `/docs` and `/openapi.json` win and an unknown `/api/...` is still a JSON 404; a path that is not a file is a 404, not the page, because the dashboard has no client-side routes. The build backend (`uv_build`) packs everything under `src/heartline`, so `uv build` puts the dashboard in the wheel and the sdist with no setting for it: **build the dashboard before `uv build`**, or the package has the API alone. `tests/web/test_frontend.py` builds the dashboard when it is missing (it needs `npm`), builds a wheel, checks the wheel holds the page, every asset the page loads and the `Timeline` chunk, and gets `/` from an app serving the unpacked wheel.

## The demo build (T099)

`npm run build:demo` builds the same app in Vite's mode `demo` (`vite.config.ts`) into `build/demo/dashboard`, gitignored, for the static demo ([demo.md](demo.md)). In that mode `main.tsx` reads `window.HEARTLINE_DEMO`, which the script `demo-data.js` beside `index.html` sets, in place of calling `/api`: `createDemoApi` (`web/src/demo/answer.ts`) is the same typed client over a `fetch` that looks each request up in the snapshot by its key. Every view then has the banner "Demo data, synthetic: this is not a real person's time" (`DemoBanner`, in `App` when it is given the snapshot's `_meta`), with a link to the demo's home page one folder up.

- **The build is one classic script.** A page opened from `file://` cannot load a module script, a dynamic `import()` or a `crossorigin` stylesheet, so the demo's bundle is an IIFE with the timeline inlined (825 kB, 273 kB gzipped), its stylesheet is injected by the script, `type="module"` becomes `defer`, and `base` is `./` so the folder works from any sub-path.
- **The zone is the snapshot's** (`_meta.tz`, UTC), not the browser's, because the snapshot's keys carry it.
- **A zoomed window is cut, not asked for.** The timeline's `since` and `until` can be any number, so the client cuts them from the whole window's answer: points the way the API does (from `since` up to, and not including, `until`), buckets whole, so **a subject with more than 5,000 heartbeats stays in buckets of the whole window's width when zoomed**, where the real API would turn to points below 5,000. That is the one difference from a server that shows in what is drawn.
- **A request the snapshot lacks** is a 404 with a sentence (`The demo has no answer for ...`, which names the one pair of subjects the runs view has) and a `console.error`, so a browser test of the demo fails on any request that was left out.

`web/src/demo/answer.test.ts` holds the key, the window cut and the client; `web/e2e/demo.spec.ts` (the `static` project, no server) opens the built folder from `file://` and goes through every view.

## Accessibility (T093)

The aim is WCAG 2.2 level A and AA, measured by axe-core (`@axe-core/playwright` 4.14.1) and checked with the keyboard. What is held, and where:

- **No axe violation, in both colour schemes.** `web/e2e/a11y.ts` opens the overview (with the session table and one session's detail open, which is the longest page), the runs view (with a pair of subjects chosen) and the cohort view, once emulating a light scheme and once a dark one, and fails on any violation of the tags `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa` and `wcag22aa`. Contrast is axe's own measurement. The same three views are checked at 1,280 and at 390 px, where a table is wider than its box. The same tests run over the dashboard the app serves (`a11y.spec.ts`, Playwright project `pages`) and over the built demo opened from `file://` (`a11y.static.spec.ts`, project `static`, which `tests/demo/test_site.py` runs). The reviewer report, the report with hostile names in it and the cohort index are checked in both schemes with every figure's data open (`web/e2e/report-check.mjs`, held by `tests/report/test_browser.py`). **The list of exceptions is empty** (`EXCEPTIONS` in `a11y.ts`).
- **What axe found and was fixed.** Series 1's blue is 4.3 to 1 on the surface, enough for a mark and not for words, so link text has its own darker blue in the light theme (`--link`, 5.5 to 1) and the error colour its own lighter red in the dark one (`--critical`); a table wider than its box could not be scrolled by a keyboard (`scrollable-region-focusable`), so `src/scrollable.ts` makes a box that overflows a tab stop with a role and a name, and a box that fits none of those. Each was a failing test before the fix.
- **The keyboard.** The first stop is a link, "Skip to the view", that puts the keyboard past the demo banner and the navigation into the view. The tab order follows the page, and every stop shows a ring: one rule for everything a key can reach, in the text colour, which also takes over from the outline that marks the chosen view and the chosen session while one has focus (a test holds that the ring differs from the resting outline). **Details** on a session's row opens its detail and puts the keyboard on its heading, since the detail is above the table and a keyboard user would otherwise have to tab backwards to find it. The views and the table's details are reached with Tab and Enter alone; the tests do exactly that.
- **Names.** Every control has a label (axe's `label`, `select-name` and `button-name`), the timeline is `role="img"` with a label that says what it holds and the summary line, and **every table has a name, with the twins of a chart named after it**: "Timeline of sessions and heartbeats" and its table "Timeline of sessions and heartbeats, as a table", "Credited time per day" and "Credited time per day, as a table".
- **What axe cannot see, and what is not built.** The timeline is drawn on a canvas, so axe checks its box and name and not its pixels: the colours of the bands, ticks and gap blocks are read back from the canvas by `dashboard.spec.ts`, and meaning never rests on colour alone (the legend names each mark and the table twin has every session). **The daily bars are one stop of the keyboard (T093a)**: they were one Tab stop each, about thirty for a month, and are now a roving tabindex (`overview/DailyBars.tsx`: the focused day has `tabindex=0`, the others `-1`; the left and right arrows, Home and End move the stop and the focus, `dayAfterKey` in `overview/model.ts` is the rule and is tested for the ends and for any other key; the list says so in a sentence its `aria-describedby` points to). The tooltip shows on the focused day as before. `a11y.ts` tabs into the chart, moves with the arrow and checks the tooltip, that one Tab leaves the chart and that Shift+Tab returns to the day the arrows left it on. The print style of the report was looked at once (see the worklog of run 035); the dashboard has none.
- **Looking at it.** `a11y.spec.ts` writes screenshots of every view at 1,280 and 390 px (`web/e2e-output/shots/look-*.png` and `a11y-*.png`, gitignored). Run by hand over the demo with `HEARTLINE_DEMO_DIR=build/demo npm --prefix web run e2e -- --project=static`.

## How it is built

`src/heartline/web/` sits between `commands` and the feature packages in the layering (architecture.md section 4), so a route can use `sessions`, `durations`, `flags` and the rest and `commands` can start it.

- `app.py` `create_app(db)`: opens the database read-only when the app starts and closes it when it stops (FastAPI's lifespan), and refuses to start on a file that is not a heartline database. The operation id of a route is its function name, so the TypeScript client T048 generates has `summary` and not `summary_api_summary_get`.
- `deps.py` `Cursor`: a route takes a DuckDB cursor on the app's one connection. FastAPI runs a plain `def` route in a thread pool, a connection object is not safe to share between threads and a cursor on it is. A cursor also has temporary views of its own, which the engines make for a subject.
- `models.py`: the pydantic models of the answers, which are the OpenAPI schema.
- `routes/database.py`: the three endpoints above, each calling a function in `store`.
- `routes/cohort.py` and `tables.py` (T082): the three cohort endpoints over `cohort/`, and `TableCache`, the last four cohort tables the app built, by window, zone, scope and threshold. A table is kept because the app's read-only connection means no one can change what it was built from, and the dashboard asks for one table three times. One lock covers a build, so the requests of a page load that arrive together share it; a build that raises keeps nothing.

## Testing it

`tests/web/` uses FastAPI's `TestClient` (which needs `httpx2`, see below) against a temporary database, `test_frontend.py` covers the served dashboard and the wheel (above), `test_browser.py` runs the dashboard in Chromium (above), and one test starts the real server, uvicorn on a loopback port the system picks, and calls it over HTTP. `tests/commands/test_serve.py` replaces `uvicorn.run` and checks the host, the port, the warning and the refusals. `tests/benchmarks/test_web.py` (`slow`, run with `uv run pytest -m slow -s tests/benchmarks/test_web.py`) times the timeline's three requests on 100,000 generated heartbeats.

Two things the tests needed that are worth knowing:

- **`tests/conftest.py` allows connections to the loopback address.** It refused every connection, but asyncio on Windows builds the wake-up socket pair of its event loop by connecting to `127.0.0.1`, so no async test could run. A connection to anywhere else is still refused, and `tests/test_infrastructure.py` tests both.
- **The test client library is `httpx2`, not `httpx`.** Starlette 1.10 (what FastAPI 0.163.2 uses) imports `httpx2` first and warns that `httpx` is deprecated for its test client. The backlog and architecture.md named `httpx`. `httpx2` is a dev-only dependency.
