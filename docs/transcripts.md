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

## The predictor core (T030)

`heartline.transcripts.predict.predict_transcript(path, lines)` turns the decoded lines of one transcript into the heartbeats wakatime-cli's Claude parser emits, a port of `parseTranscriptWithPrefix`, `claudeHeartbeats` and the helpers under them. `counting.py` holds the counting it leans on (lines, prompt lengths with their tag blocks, Go's idea of a space).

- **What a line makes**, in this order, from rules sections 5 to 9: an **app heartbeat** (entity `Claude <transcript name>`, not a write, no line changes) when the line is a user prompt of non-zero length (tag blocks taken off, a subagent's lines count 0) or its tool result carries text; a **file heartbeat** when the result is an object that names a file (`filePath`, else `file.filePath`) that is not a task output file, with `ai_line_changes` and `is_write` by the first rule that applies (a patch, the strings, the original file, the content; a Read counts 0 and is not a write); and one **write per file** of a bash edit diff that has a path and hunks. A `delete` result is an unsaved entity.
- **Tokens.** Each line adds to the running totals, a repeated message id replaces its earlier share (streaming) and a top-level usage replaces the totals. The first heartbeat a line makes takes the growth since the last heartbeat (app before file before diff files), clipped at 0. A result that is an object or an array and makes nothing still takes it, so it is not charged to a later heartbeat. A blank string result and a line with no time do not.
- **Context carried from line to line**: the Claude version, the model and effort, the session id (the file name until a line names one), the `cwd` (from a line, else the folder of the first file result, and a file heartbeat carries it only once a line has given one), and whether a text block ever mentioned the IDE.
- **What it does not make** (all in later items): the relabel of app heartbeats as file heartbeats and the merge of neighbours (T031), the user agent and the model token (backlog T030a), the subscription plan, and anything the first-sync assumption leaves out (section above). Its output is `Predicted` values, which carry the version, model, effort and IDE flag the user agent will be built from.

Each rule has a golden in `tests/transcripts/test_predict.py` and `test_counting.py` with its arithmetic in a comment, and the synthetic session's seven heartbeats are the end-to-end case, worked out by hand from the rules. Writing them found nothing wrong in the rules except one sentence about negative output counts, which the rules page now corrects.

## The user agent (T030a)

`heartline.transcripts.useragent` builds what wakatime-cli puts in a Claude heartbeat's `user_agent`, from which Hackatime derives `editor`, `operating_system` and `ai_model`. `claude_user_agent(model, effort, claude_version, plugin)` is `Claude.userAgent`: the **model token** in front of the hook's `--plugin` string (`claude-code/<version> claude-code-wakatime/<plugin version>`, the version being the first one in the transcript's first 20 lines, and the plugin version 4.1.0 as vendored). The token is `aiModelUserAgentToken`: `claude-opus-4-5` is `opus/4-5`, the effort is added as a suffix (`opus/4-5-high`) unless the name ends with it, and a name with no digit has no token. `render_user_agent` adds the CLI's own header, `wakatime/<cli version> (<os>-<core>-<platform>) <go version>`, and fills an empty product version with `unknown`; the machine's pieces are not in a transcript, so the caller gives them. Parsed by `heartline.ingest.useragent`, the rendered string gives the editor `claude-code`, the OS from the header and an `ai_model` equal to the token. An IDE session is given the same string, which is an assumption (the IDE path reads human heartbeats' user agents, of which sync-only mode has none, and a function that was not read).

## The fixture

`tests/fixtures/claude-transcripts/` holds a synthetic tree: a main session (every line type the rules name, a streamed message logged twice), a subagent file and a file of empty, malformed and oddly shaped lines. **Nothing in it is a real transcript**, and the shapes of the tool results are those the parser expects, not captured from Claude Code, which is unverified (rules section 12.2). Its README says what each line is.

## What is next

T031 (the relabel and merge, with the batching as an input, and the remaining edge cases), T032 (`heartline transcripts predict`), then T033 and T034 (run labels and the check against observed heartbeats).
