# Synthetic data

`heartline synth` writes heartbeats nobody made. It exists so that tests, demos and screenshots have data to work on without anyone's real time, and so that the feature code can be checked against inputs whose shape is known. **Nothing it writes is a person's activity, and nothing may present it as one.**

```bash
heartline synth --out demo.json --days 30 --seed 7            # the human profile, from 2024-01-01
heartline import demo.json --subject synth-demo --db demo.duckdb
heartline sessions --db demo.duckdb
```

Import it under a subject of its own (`synth-demo`): it is stored with `source_format = synthetic`, so it can be told apart from real rows in any query, report or model, and mixing it into a real subject's rows is an overlap error for a time range they share.

## How the file says what it is

The file has the shape of a Hackatime export (docs/formats.md), and its `export_info` has one entry more than a real export's:

```json
"synthetic": {
  "note": "SYNTHETIC DATA made by `heartline synth` from a seeded random generator. It is not any person's activity. Use it for tests and demos, and never present it as real.",
  "generator": "heartline synth", "profile": "human", "label": "human",
  "seed": 0, "days": 14, "start_date": "2024-01-01"
}
```

`heartline import` reads that entry and stores the file as `synthetic` (`ingest/detect.py` looks for the key inside `export_info`; `ingest/formats/synthetic.py` parses the rows with the export's own parser). If someone forces `--format hackatime-export`, the rows are stored under that name but `imports.meta` still holds the whole `export_info`, note included. Besides the marker, every project is called `synthetic-...`, the machine `synthetic-machine` and every path starts `/home/synthetic/`, so a row read on its own does not look like anyone's either.

`heartline verify` refuses a synthetic file ("not a Hackatime listing or export (it looks like synthetic)"): there is no server. The header's `total_duration_seconds` is Hackatime's rule (each gap to the heartbeat before, capped at 120 s) applied by the generator, and a test holds it to the engine's total on the imported rows.

## Same arguments, same bytes

The profile, the number of days, the seed and the start date decide the file, byte for byte (Unix line ends on every platform, whole-second times, the keys in the export's order). The generator is `random.Random(seed)` and nothing else; it reads no clock. The generator is run twice to write a file, once to count the heartbeats and total their duration for the header, which comes first in the file, so no file is held in memory. A change to a profile changes the files, and a golden test (the first heartbeat and the row count for seed 0) makes that a decision.

`--days` is 1 to 3,650, and the span must stay inside the times heartline reads (epoch seconds from 1,000,000,000 up to but not including 2,000,000,000, which ends on 18 May 2033). `--start` is a date in UTC and defaults to 2024-01-01, a Monday.

## The `human` profile

One person at an editor. **Every number below was invented to look like a person's day and measured from nobody**; they are in `synth/human.py` and `tests/synth/test_doc.py` holds this page to them.

- The person lives in UTC. A day is worked with a chance of 92 percent from Monday to Thursday, 88 percent on Friday, 35 percent on Saturday and 20 percent on Sunday. A worked day has a morning block (starts about 09:30, 2.5 to 3.5 hours), an afternoon block (about 13:30, 3 to 4 hours) and sometimes an evening one (about 20:00, 1 to 2 hours).
- Within a block something happens every 25 s on average, and one time in a hundred a break of a few minutes follows (the median is 6 minutes).
- The editor plugin sends a heartbeat when the person changes file (6 percent of the things they do), saves (4 percent), or when 120 s have passed since the last one. That is how WakaTime-style plugins are documented to throttle. It puts a large share of the gaps just above Hackatime's 120 s cap, which is the point of having a human profile to compare with: over 60 days 38 to 39 percent of the gaps inside a block were 120 s or less and 35 to 37 percent were between 120 and 145 s (seeds 3, 11 and 40).
- Three projects of twelve files each (`synthetic-api` and `synthetic-tools` in Python, `synthetic-web` in TypeScript; ten source files, a Markdown file and a JSON file in each). A save changes a file's length by a few lines. A heartbeat is "debugging" 8 percent of the time and "coding" otherwise, and has no AI field.

On seed 3 over 60 days: about 7,000 heartbeats, 17 percent of them writes, a quarter on another file than the heartbeat before, 95 to 97 percent between 08:00 and 18:00 UTC, and none of the fourteen flags of docs/flags.md firing on a 14 day run of seed 0 (checked again in run 041). Those are what the tests check within wide margins (a person's days are random, so a test pins a range, not a number).

## The `autonomous` profile

An agent in a tool loop, with nobody there. **Synthetic too, and invented**: it is not a real autonomous run (those are what `runs.jsonl` labels), and `synth/autonomous.py` says what it assumes.

- Runs of 2 to 5 hours, one after another, each starting a median 25 minutes after the one before ended (log-normal, so about a quarter of the gaps are under the 15 minutes that would join two runs into one session). Nights and weekends are like any other time.
- A run opens with one prompt of 600 to 3,000 characters and then nothing from a person.
- After that a tool result arrives about every 12 s (log-normal, seldom under 5 s or over 30 s, never a break), and each one is a heartbeat: category `ai coding`, editor `claude-code`, the model, the session (`synthetic-session-N`). Half change the file by 1 to 80 lines, three in ten are on another file, and no human edits anything. About 5,000 heartbeats a day.

## The `prompted` profile

A person working with an agent one prompt at a time, labelled `human-prompted`. Also synthetic and invented (`synth/prompted.py`).

- The hours of the `human` profile: the same days and blocks, in UTC. A block is one session.
- A cycle: the person writes a prompt (a median 90 s), a heartbeat carries its length (10 characters and a median 90 more); the agent then works 3 to 25 tool results, a median 12 s apart as in the `autonomous` profile; the person reads the result (a median 150 s) and, four times in ten, edits a file by hand (1 to 12 lines) before the next prompt. The hand edit is a `coding` heartbeat from `vscode`.

## When each heartbeat is stored

`created_at` is the moment the server stored a heartbeat, and how long after its `time` that is depends on the tool that sent it (`synth/source.py`, T114). **Invented, in the shape phase 3 found in a real account (docs/signals.md "Arrival and editor fields"), and measured from nobody.**

- A row of an editor (every row of the `human` profile, and the hand edits of the `prompted` one) is stored 1 s after its time, as every row was before T114. A real editor's median is 15 to 35 s, so this is the cleanest case, and the arrival features separate a person at an editor from an agent by more than any real account would. It carries the editor's own fields: a `lineno` and a `cursorpos` (the `human` profile writes them for every row, and the hand edits of the `prompted` one carry them too).
- A row of the Claude Code plugin (every row of the `autonomous` profile, and the agent's rows of the `prompted` one) is stored at least 60 s late, because the plugin syncs a session at most once a minute (docs/claude-parser-rules.md section 2). The lag beyond that is log-normal with a median of 60 s, so about two minutes in all, and a sigma of 0.7. It has no `lineno`, `cursorpos` or `human_line_changes`. A real account also has Claude Code rows stored within a minute (22 percent of its prompts), which no profile models.
- The lag comes from a generator of its own (the seed under the key `arrival`), so the profile's random stream is untouched: every time, entity and field of the three profiles is what it was before T114, and only `created_at` and `updated_at` of an agent's rows moved (`tests/synth/test_source.py` compares them). `lineno`, `cursorpos` and the session of each prompted block (`synthetic-session-N`, the Claude session of a conversation) were already there.

**These separate the profiles by construction.** `lag_min_s`, `lag_median_s`, `live_heartbeat_share` and `editor_field_share` (docs/features.md) tell the three profiles apart because the profiles were written to differ in exactly these, so a detector that reads them from this data learns the generator, and the real account's finding is the opposite one: the same arrival and the same empty fields on `heartline` and on the other Claude Code work.

## How the three differ

Each profile is imported and its sessions' features are computed by the real code in `tests/synth/test_profiles.py`, which holds the directions below within wide margins. The numbers are medians over sessions (the night share is a mean), measured over 14 days of seeds 1, 2 and 3 when this was written (run 017):

| | `human` | `autonomous` | `prompted` |
|---|---|---|---|
| prompts in a session | 0 | 1 | 18 to 24 |
| characters in a prompt (mean) | none | 1,640 to 1,820 | 105 to 122 |
| gap p99, seconds | 340 to 410 | 38 | 374 to 397 |
| share of gaps at Hackatime's cap | 0.62 to 0.67 | 0.0 | 0.06 |
| share of a session Hackatime credits | 0.78 to 0.80 | 1.0 | 0.69 |
| spread of the gaps (CV) | 0.61 to 0.67 | 0.54 | 2.34 to 2.38 |
| heartbeats a minute | 0.48 | 4.4 | 1.9 |
| session length, seconds | 5,700 to 7,300 | 14,900 to 15,500 | 9,900 to 11,800 |
| a person's line changes in a session | 0 | 0 | 48 to 55 |
| heartbeats between 22:00 and 06:00 (mean) | 0 to 0.007 | 0.33 to 0.40 | 0 to 0.04 |
| shortest lag from a heartbeat to its storage, seconds (`lag_min_s`) | 1 | 65.5 to 66 | 1 (the hand edits) |
| median lag, seconds (`lag_median_s`) | 1 | 119 to 120 | 117 to 119 |
| share stored within a minute (`live_heartbeat_share`) | 1.0 | 0.0 | 0.025 to 0.027 |
| share with an editor field (`editor_field_share`) | 1.0 | 0.0 | 0.025 to 0.027 |

The directions: an agent left alone has about one prompt a session and a long one, gaps that are tight and never near the cap, so Hackatime credits all of it, and it works at night; a person prompting has many short prompts, bursts with long pauses between them, a hand edit in most sessions and no night; a person typing has no prompts and a throttled cadence that lands many gaps at the cap. These are properties of the generators and say nothing about real people or agents.

## What it is not

It does not model a particular editor, a language's real file structure, a sleep schedule across time zones, holidays, the way a real person's attention drifts or what a real agent run looks like. It is not a calibration set: a detector tuned on it would learn these generators. There is no companion `runs.jsonl` for the labelled feature export (`features export --runs`): a file has one label, in its `export_info`, and nothing here writes run windows.
