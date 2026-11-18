# Claude Code transcripts in heartline

The transcript bridge (milestone 4) predicts which heartbeats wakatime-cli would make from a Claude Code transcript, so that under-counting can be explained. This page says where the work stands. The rules it follows are in [claude-parser-rules.md](claude-parser-rules.md), which is the spec; the layering is in [architecture.md](architecture.md) section 4 (`transcripts` sits above `sessions` and imports nothing from heartline yet).

## The reader (T029)

`heartline.transcripts.claude` walks a directory and decodes the lines of every transcript in it. There is no command yet: `heartline transcripts predict` arrives with T032.

- **`walk(root)`** yields every `*.jsonl` anywhere under `root`, `<session>/subagents/agent-*.jsonl` included, in the order Go's `filepath.WalkDir` visits them: the entries of a directory in byte order, a directory entered where it sorts. A session's directory sorts before `<session>.jsonl`, so its subagents come first. The predictor's relabel runs over the transcripts in walk order, so this order is part of the spec. `root` is the `projects` directory (`~/.claude/projects`, or a copy of it). A symlinked root is followed.
- **`read_lines(path)`** yields the lines of one transcript, each a `LogLine` or a `Malformed` (its line number and why). An empty line is skipped. A line that is not a JSON object is malformed: counted by the caller, never fatal. `read_transcript(path)` reads the whole file and returns the lines, the malformed ones and the number of empty lines.
- **Lenient lines.** wakatime-cli decodes each field of a line on its own and ignores a field it cannot decode, because "Claude Code's JSONL schema evolves frequently". The pydantic models do the same (`transcripts/lenient.py`): a field with an unexpected shape is left at its default and the rest of the line is kept, at every level (a message, its usage, a tool result). A count must be a JSON integer, a string must be a string, and a time must be RFC 3339, as Go decodes them. A key nobody models is ignored.
- **What is modelled** is what the parser reads (rules section 14): `timestamp`, `sessionId`, `version`, `cwd`, `type`, `isSidechain`, `promptId`, `message.{id, role, model, effort, usage, content}`, a top-level `usage`, and `toolUseResult` in its three shapes: an object (with the fields the parser reads and the set of keys it had, which `isAgenticOnly` needs), a string (what a failed tool call logs) and an array.
- **The time** is the line's timestamp as the parser stamps a heartbeat: whole epoch seconds plus the nanoseconds over a billion.

What the reader leaves out, on purpose, because a prediction states it assumes it away (rules section 14): the modification time cutoff, the checkpoints, the 10 MiB tail of a large file and a line over 10 MiB (wakatime-cli loses the whole transcript to one), and the plugin's 60 second gate.

## The fixture

`tests/fixtures/claude-transcripts/` holds a synthetic tree: a main session (every line type the rules name, a streamed message logged twice), a subagent file and a file of empty, malformed and oddly shaped lines. **Nothing in it is a real transcript**, and the shapes of the tool results are those the parser expects, not captured from Claude Code, which is unverified (rules section 12.2). Its README says what each line is.

## What is next

T030 (the predictor core), T031 (its edge cases, with the relabel's batching as an input), T032 (`heartline transcripts predict`), then T033 and T034 (run labels and the check against observed heartbeats).
