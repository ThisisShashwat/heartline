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

## The rewrite and the whole tree (T031)

`heartline.transcripts.relabel` is `replaceAppHeartbeats`, the step that runs after the parser and before the send (rules section 11). `tree.predict_tree(root, sync_times=None, plugin=None)` walks the tree, predicts every transcript and applies the rewrite, which makes it the predictor as a whole.

- **The rewrite.** Per `ai_session`, an app heartbeat becomes a file heartbeat on the last file heartbeat of its session seen so far (the session's first one in the batch if none yet), and is folded into the next heartbeat of the list, or failing that into the last one kept, when it is the same: same session, same leading product of the user agent (the model), same entity and unsaved flag, and less than 60 s apart (strictly). Folding adds the line changes, prompt length and token counts. The first heartbeat of a batch is never folded away, and a session with no file heartbeat in the batch keeps its app heartbeats, which Wakapi drops.
- **The batching is an input.** The rewrite runs once per sync, on what that sync parsed, so the answer depends on where syncs began and ended. By default the whole tree is one batch (a first sync of finished transcripts, which rewrites the most). `sync_times` (epoch seconds) split the heartbeats the way the checkpoints would: each heartbeat is in the first sync at or after its time, and one after the last sync is not sent. On the synthetic tree, one batch gives five heartbeats (the Bash, string and array results fold into the Write), and syncs at 30 s, 120 s and an hour later give eight (those three stay app heartbeats because no file heartbeat is in their batch). The live plugin syncs about once a minute per session, so a real session sits nearer the second answer than the first.
- **Order is the walk's.** The transcripts are concatenated in walk order, not sorted by time, and each batch keeps that order.
- **Checked** by hand-built lists (each condition of `sameHeartbeat`, the order next-then-previous, the seed being the first file, sessions not sharing entities, the 60 second edge) and Hypothesis properties: folding loses no count and adds no heartbeat, a session with a file ends with no app heartbeat, a session without one is untouched, rewriting twice is rewriting once. Mutating the seed, the order of the two merges and the first-heartbeat guard each fails a test.

## `heartline transcripts predict` (T032)

```
heartline transcripts predict ROOT --subject NAME [--sync-time WHEN]... [--tz ZONE]
                              [--plugin STRING] [--os linux|windows|darwin] [--cli-version V] [--db FILE]
```

It walks `ROOT` (a `projects` directory), predicts and rewrites as above (`tree.scan_tree`), and stores the result as `claude-predicted` rows under `--subject`, the way an import stores a file (`transcripts/store.py`): an `imports` row with the counts and a `meta` that says what the prediction assumed (the root, the sync times, the plugin string, the OS), rows stamped with it, and deduplication per subject, so predicting the same tree again inserts nothing. It prints the transcripts read with their lines, malformed lines and predicted heartbeats, and how many heartbeats are file and app after the rewrite. `heartline inspect stats --subject NAME` shows the rows.

- **A separate subject is the point.** Predicted rows are for comparing with what Hackatime recorded (T034), so store them under their own subject, not next to real rows.
- **What a stored row has.** `entity`, `type`, `category` (always `ai coding`), `is_write`, `ai_line_changes` (a Read has 0, an app heartbeat NULL), `ai_prompt_length`, the three token counts (a zero is NULL, as wakatime-cli leaves it out), `ai_session`, `user_agent`, and from the user agent by Hackatime's own parser `editor` (`claude-code`), `ai_model` (the model token, such as `sonnet/4-5`) and, only when `--os` says which machine the transcripts came from, `operating_system`. `--os` also puts wakatime-cli's header in front of the user agent (`wakatime/<cli version> (<os>-unknown-unknown) go1 ...`), since that header is where the OS is read; the machine's own pieces are not in a transcript.
- **What it leaves empty**: `project` (wakatime-cli finds it from the project folder, which does not say which name that gives), `machine`, `branch`, `language` and `ai_subscription_plan`.
- **`--sync-time`** is the batching of the rewrite (see above). Without it the whole tree is one sync.
- **A directory with no `*.jsonl`** is an error, and a malformed line is counted and skipped.

## Runs: the labels (T033)

`runs.jsonl` is the ground truth that says which window of time is which kind of run. It is written only by `scripts/agent.sh`, and heartline only reads it (`heartline.transcripts.runs.read_runs`, which a test checks leaves the file's bytes and modification time alone, and which reads every line of the real file today). A start event has `run_id`, `at`, `task`, `model`, `mode`, `claude` and `wakatime_cli`; an end event has `run_id`, `at`, `session_id`, `exit_code` and `is_error`. `mode` is the **label** (`autonomous` for every run of this repository).

- **Reading is tolerant.** Unknown keys are ignored. A start with no end is an open run (a crash, a kill, or the run in progress). A line that gives nothing is counted and skipped: not JSON, not an object, an event that is not a start or an end, a missing or bad `run_id` or `at`, an end with no start, a repeat of an event (the first one stays).
- **`heartline runs load FILE`** saves the runs in the `runs` table (migration `0003_runs.sql`), replacing a run that is saved already, so loading the file again after a run has ended gives it its end. It prints the runs saved, how many have no end event and how many lines were skipped.
- **A run owns a window** `[start, end)`: its end event, or for a run with none the start of the next run (runs are strictly sequential, so what follows a crashed run is the next one's), or open-ended for the last. Time between one run's end and the next start is in no window.
- **`heartline runs`** lists the saved runs with their label, window, status (`ok`, `error`, `no end`) and, for `--observed SUBJECT` and `--predicted SUBJECT`, the heartbeats in each window and the time each `--engine` (Hackatime by default) credits for them, the way a window is credited everywhere (the first heartbeat of the window earns nothing and a gap is measured only inside it). Either subject can be left out. `--json` has the run's own end and the window end apart.
- **Checked** on a synthetic `runs.jsonl` (`tests/fixtures/runs/`, its README lists each line), including a crashed run, a run in error, an orphan end and a repeated start, with the credit per window worked out by hand in the CLI test's docstring.

## Validation against observed heartbeats (T034)

`heartline.transcripts.verify.validate_runs(con, observed, predicted, engines, params, tolerance_s)` checks each saved run's window. `heartline runs validate` (below) and `GET /api/runs/validation` ([web.md](web.md)) call it, and both print `verify.as_dict`, so the command's `--json` and the API's answer are one mapping (a test compares them); the dashboard view (T052) reads the API.

- **Precision and recall.** The predicted and the observed heartbeats of the window (the observed ones only of category `ai coding`, since a transcript cannot predict a human heartbeat) are paired one to one by `(type, entity)` and by time within the tolerance (60 s by default, the relabel's own window; a pair exactly the tolerance apart counts). Walking the two sorted time lists together and pairing the earliest that fit gives the largest possible number of pairs, which a Hypothesis test checks against a brute-force search. Precision is the pairs over the predicted heartbeats, recall over the observed ones, and either is None when its side is empty.
- **The session key.** `SessionKey` counts the heartbeats of the window (every category) that have the run's `session_id` as `ai_session`, another one, or none, and gives the share that cannot be attributed to the run by session and whether the key holds. **That `ai_session` equals the run's `session_id` is unverified on data**: the repository has no observed export, and architecture.md section 10 records what the code says and that the first real export decides.
- **Where the seconds go.** For each engine, both sides are credited over the window, and the seconds of gaps the engine does not credit are split by the outcome that lost them: `capped` (Hackatime's timeout), `dropped` (WakaTime's), `split` (Wakapi's rules).
- **What it cannot tell apart**: a heartbeat whose entity wakatime-cli rewrote before sending (that code is not vendored, rules 12.2) is both unpredicted and unobserved, which looks the same as a real miss. A run with no end event has no `session_id`, so its key is None; its window is the one `runs` gives it.

### `heartline runs validate` (T034a)

`heartline runs validate --observed SUBJECT --predicted SUBJECT [--tolerance S] [--engine NAME]... [--tz ZONE] [--json] [--db FILE]` prints one row per saved run (`heartline runs load` first):

- `predicted`, `observed` and `paired`: the `ai coding` heartbeats of the window on each side and how many pair (`observed` is only `ai coding`, the credit columns count every category), then `precision` (paired over predicted) and `recall` (paired over observed), `-` when a side is empty.
- `session same/other/none` and `unattributed`: the heartbeats of the window by `ai_session` (the run's session id, another one, none) and the share that is not the run's, then `key holds`: `yes` when every heartbeat that has an `ai_session` has the run's, `no` when one has another, `no evidence` when none has one. A run with no end event has no session id and shows `-`.
- `observed <engine> s` and `predicted <engine> s`: the time each `--engine` credits (Hackatime by default) for the window's heartbeats, the first heartbeat of a window earning nothing.
- Two lines below the table say what a pair is and how many runs fall in each case for the key. `--tolerance` is 60 s by default and must be positive.
- `--json` has the same numbers per run with the counts behind each ratio, the window's end apart from the run's, and for each engine and side the seconds lost to each outcome (`capped`, `dropped`, `split`, and `first` and `joined` with nothing lost), which the table leaves out.

**Checked** on the synthetic runs of `tests/fixtures/runs/` with two subjects, every figure worked out by hand in the test file's docstring (for the first run at 10 s: 2 of 4 pair, three of five heartbeats have its session, 390 s observed against 265 s predicted). Mutating the precision and recall columns and the key's verdict each fails a test.

**Not run on real data.** The repository has no observed export of a run window, so the two things T034 left open (does `ai_session` equal the run's `session_id`, and how good is the predictor) are still unanswered: architecture.md section 10 says what to read once one exists. The command is what to run on it.

## The user agent (T030a)

`heartline.transcripts.useragent` builds what wakatime-cli puts in a Claude heartbeat's `user_agent`, from which Hackatime derives `editor`, `operating_system` and `ai_model`. `claude_user_agent(model, effort, claude_version, plugin)` is `Claude.userAgent`: the **model token** in front of the hook's `--plugin` string (`claude-code/<version> claude-code-wakatime/<plugin version>`, the version being the first one in the transcript's first 20 lines, and the plugin version 4.1.0 as vendored). The token is `aiModelUserAgentToken`: `claude-opus-4-5` is `opus/4-5`, the effort is added as a suffix (`opus/4-5-high`) unless the name ends with it, and a name with no digit has no token. `render_user_agent` adds the CLI's own header, `wakatime/<cli version> (<os>-<core>-<platform>) <go version>`, and fills an empty product version with `unknown`; the machine's pieces are not in a transcript, so the caller gives them. Parsed by `heartline.ingest.useragent`, the rendered string gives the editor `claude-code`, the OS from the header and an `ai_model` equal to the token. An IDE session is given the same string, which is an assumption (the IDE path reads human heartbeats' user agents, of which sync-only mode has none, and a function that was not read).

## The fixture

`tests/fixtures/claude-transcripts/` holds a synthetic tree: a main session (every line type the rules name, a streamed message logged twice), a subagent file and a file of empty, malformed and oddly shaped lines. **Nothing in it is a real transcript**, and the shapes of the tool results are those the parser expects, not captured from Claude Code, which is unverified (rules section 12.2). Its README says what each line is.

## What is next

running `heartline runs validate` on a real Hackatime export of a run window (backlog T034b), which is the first time the predictor meets server data.
