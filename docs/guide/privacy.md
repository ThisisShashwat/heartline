# Sharing data safely

heartbeats name your projects, your files, your machines and the hours you work. This page is the short
version of [privacy.md](../privacy.md): the steps to take when a file has to leave your machine, and
what to check before it does. Read the long page once, because it also says what redaction does **not**
hide.

## Export a redacted file

An export needs the secret salt that keys the pseudonyms, which `heartline privacy init` makes once
(the [features page](features.md) ran it; it never replaces a salt that exists, so a second run is an
error).

`privacy export` writes one subject's heartbeats as Parquet or JSON (the extension of the file decides)
with every identifying column pseudonymised or dropped:

```text
$ heartline privacy export shared.parquet --subject demo --subject-label person-7 --shift-weeks 52 --whole-seconds
```

- **`--subject-label`** is what the file calls the subject. Use a code like `person-7` and not a name.
- **`--shift-weeks N`** moves every time by whole weeks, so the weekday and the gaps stay and the date
  does not. The report says the times were shifted, never by how many.
- **`--whole-seconds`** cuts the times to a whole second.
- The file is written with `shared.parquet.report.json` beside it. The report counts what changed in
  each column and names no original value.

The salt is created by `privacy init` and found again beside the database (`heartline.salt`), or by
`--salt-file` or `HEARTLINE_SALT_FILE`.

## Scan before you send

An export is checked for leaks before it is written, and one that fails is not written at all. You can
also check any Parquet or JSON file yourself, for example one that travelled through something else
first:

```text
$ heartline privacy scan shared.parquet --subject demo
```

It exits with status 0 when the file is clean and 1 when it found something, and it names the column
and the kind of leak and never the value.

## What the person you send it to does

They import it like any other file, under a subject of their own (here into a second database, so it
stays out of `demo`'s way):

```text
$ heartline import shared.parquet --subject received --db received.duckdb
```

`import` finds it by its first bytes and stores it as the format `heartline-export`. Every row keeps the
format it was read from, so a redacted export of Hackatime rows still behaves like Hackatime rows. The
credit of each engine, the sessions and the features come out the same as on your data, with the
pseudonyms in place of the names, and the times shifted if you asked for that.

## Before you send it

1. Read the report beside the file. `scan.hits` should be 0.
2. Send the file and its report. Nothing else.
3. **Never send** `heartline.salt`, a `--raw` export, the DuckDB file or a screenshot of the dashboard
   of real data. The salt is the one secret: with it, anyone can test a guess about a project name.

**Pseudonymised is not anonymous.** The hours you work, how often you save and which file types you touch
all stay, and someone who knows you can recognise the pattern. [privacy.md](../privacy.md) lists what
stays identifying.

Next: [the reviewer's report](report.md), which can be redacted the same way.
