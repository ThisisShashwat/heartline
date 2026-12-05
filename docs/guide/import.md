# Import data

Everything starts with `heartline import`: it reads a file of heartbeats, checks every row, and stores
what passes in the database under a **subject**, the label you give that person's (or tool's, or
experiment's) heartbeats. The other commands take `--subject` and read only that subject's rows.

## Try it on generated data

You do not need a real export to follow this guide. `heartline synth` writes a file in the shape of a
Hackatime export, with made-up heartbeats of a person who codes in the day:

```text
$ heartline synth --out demo.json --days 14
```

It says in its output and inside the file that the data is synthetic, and `import` stores it as the
format `synthetic`, so it cannot be mistaken for a real export later. The same arguments always give
the same file (add `--seed N` for a different one). Import it under a subject of its own:

```text
$ heartline import demo.json --subject demo
```

The table names the subject the rows went to (`default` when `--subject` is left out, and `--json` has it
too, as `subject`), and says how many rows were read, inserted, skipped as duplicates and rejected, and the
span of time the inserted ones cover. Give each person's export a subject of its own: two people's files
imported under one subject are one person's hours to every command that reads it. Importing the same file again inserts nothing: a heartbeat the database
has already seen is a duplicate, not an error, and the span is `-` because no row was inserted.

## Look at what is stored

```text
$ heartline inspect stats --subject demo
┌──────┬──────────────────────────────────────────────┐
│ rows │ time range (UTC)                             │
├──────┼──────────────────────────────────────────────┤
│ 1883 │ 2024-01-01 08:36:33Z to 2024-01-12 16:58:57Z │
└──────┴──────────────────────────────────────────────┘
┌───────────┬──────┐
│ category  │ rows │
├───────────┼──────┤
│ coding    │ 1719 │
│ debugging │ 164  │
└───────────┴──────┘
┌──────┬──────┐
│ type │ rows │
├──────┼──────┤
│ file │ 1883 │
└──────┴──────┘
┌───────────────┬──────┐
│ source_format │ rows │
├───────────────┼──────┤
│ synthetic     │ 1883 │
└───────────────┴──────┘
┌────────┬──────┐
│ editor │ rows │
├────────┼──────┤
│ vscode │ 1883 │
└────────┴──────┘
```

shows the row count and time range and the rows per category, type, source format and editor.
`heartline inspect head --subject demo --limit 3` shows the first rows as stored, and
`heartline inspect rejects` the rows an import refused, with the reason for each.

```text
$ heartline inspect head --subject demo --limit 3
time           2024-01-01 08:36:33.000Z
category       coding
type           file
entity         /home/synthetic/synthetic-web/src/billing1.ts
project        synthetic-web
editor         vscode
source_format  synthetic

time           2024-01-01 08:38:38.000Z
category       coding
type           file
entity         /home/synthetic/synthetic-web/src/billing1.ts
project        synthetic-web
editor         vscode
source_format  synthetic

time           2024-01-01 08:40:48.000Z
category       coding
type           file
entity         /home/synthetic/synthetic-web/src/billing1.ts
project        synthetic-web
editor         vscode
source_format  synthetic
```

The page's output was captured at 130 columns, where the table would cut the file name, so each row is
printed as a block with every value whole. In a window of about 140 columns it is a table.

## The formats heartline reads

`import` looks at the file, not its name, and says which format it found. Pass `--format NAME` to
override it. Every format has a section in [formats.md](../formats.md) with its fields, its quirks and
what is not verified. The commands below use the small synthetic fixtures the tests use, in a second
database (`--db formats.duckdb`) so they stay out of `demo`'s way:

| format | what it is | where it comes from |
|---|---|---|
| `hackatime-export` | the file Hackatime emails you after an export | Hackatime's export job |
| `hackatime-api` | a JSON listing with the server's own total | `GET /api/v1/my/heartbeats` |
| `wakatime-dump` | WakaTime's heartbeat data dump | `POST /users/current/data_dumps` with `{"type": "heartbeats"}` |
| `wakatime-cli-json` | an array of heartbeats | `wakatime-cli --print-offline-heartbeats N` |
| `synthetic` | a file from `heartline synth` | this tool |
| `heartline-export` | a `.json` or `.parquet` file from `heartline privacy export` | someone else's heartline, see [privacy](privacy.md) |

```text
$ heartline import export.json --subject alice --db formats.duckdb
$ heartline import listing.json --subject bob --db formats.duckdb
$ heartline import dump.json --subject carol --user-agents user-agents.json --db formats.duckdb
$ heartline import heartbeats.json --subject dave --db formats.duckdb
```

- A file can be a zip with one JSON file in it, a gzip, or plain JSON.
- **`--user-agents`** is for a `wakatime-dump` only. The dump leaves out the user agent of each
  heartbeat, and WakaTime has a separate endpoint that lists them; with that file heartline fills in
  the editor and operating system.
- A subject can hold more than one import. If a new file covers a time range the subject already has
  from a **different format**, `import` stops and says so, because two sources describing the same hours
  would be counted twice. `--allow-overlap` imports it anyway.

## Rejected rows

A row that cannot become a heartbeat (a time that is not a time, a missing entity) is **never** a crash
and never silently dropped. It is stored with its position in the file and every reason it failed:

```text
$ heartline inspect rejects --db formats.duckdb
```

When some rows are rejected, a warning line after the table says how many of the file's rows and which
command lists them, with exit status 0 (`--json` has it in the file's `warnings`):

```text
warning: export.json: 5 of 10 rows were rejected, see `heartline inspect rejects --import-id 1`
```

An import where every row is rejected exits with a non-zero status, so a script notices a file of the
wrong shape. A file with no rows at all imports as a line of zeros and a warning, `the file holds no
heartbeats`, with exit status 0: the export may cover a range with nothing in it, or `--format` may
name a format that the file is not in.

## Claude Code transcripts

Hackatime's Claude Code integration turns a session transcript into heartbeats, and not all of the
session's time reaches Hackatime. `heartline transcripts predict ROOT --subject NAME` reads a directory
of transcripts (the `projects` folder under `~/.claude`) and stores the heartbeats the plugin should
make from them, under a subject of their own, so you can compare them with what Hackatime recorded.
[transcripts.md](../transcripts.md) has the rules it follows and what is not verified.

```text
$ heartline transcripts predict transcripts --subject predicted --db formats.duckdb
```

Next: [what the engines credit](durations.md).
