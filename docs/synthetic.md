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

On seed 3 over 60 days: about 7,000 heartbeats, 17 percent of them writes, a quarter on another file than the heartbeat before, 95 to 97 percent between 08:00 and 18:00 UTC, and none of the ten flags of docs/flags.md firing on a 14 day run of seed 0. Those are what the tests check within wide margins (a person's days are random, so a test pins a range, not a number).

## What it is not

It does not model a particular editor, a language's real file structure, a sleep schedule across time zones, holidays, or the way a real person's attention drifts. It is not a calibration set: a detector tuned on it would learn this generator. The other profiles (a tool loop with few prompts and a human who prompts an AI) arrive with T060 and say what they assume in their own docstrings.
