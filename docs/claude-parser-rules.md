# Claude Code transcripts to heartbeats: the rules

Written by T028 (run 006) from the verbatim sources in `vendor-src/` (see its README for pins): wakatime-cli `v2.28.4` (`pkg/ai/claude.go`, `pkg/ai/ai.go`, `cmd/heartbeat/ai_sync.go`) and claude-code-wakatime `v4.1.0` (`src/*.ts`, `hooks/hooks.json`). Run 007 added `cmd/heartbeat/heartbeat.go`, `pkg/heartbeat/heartbeat.go`, `pkg/ai/checkpoints.go`, `pkg/ai/sync_lock.go`, `pkg/ai/transcript_clock.go` and, from Hackatime, `app/services/heartbeat_ingest.rb`, `app/models/heartbeat.rb` and `config/routes.rb`, which settled most of section 12. Everything below was read, none of it was run: there is no Go toolchain here and no real transcript in the repo, so each rule is the code's, applied to the transcript shapes the code expects. Where the code relies on something outside these files, the rule is marked **unverified** and the file is named in section 12.

Line numbers are for the vendored files. Cite by function name when they drift. [hackatime-tracking.md](hackatime-tracking.md) is the summary this page checks, section 11 traces each of its rules, and section 13 says what the predictor (backlog T029 to T032) has to implement.

## 1. The pipeline in one paragraph

A Claude Code hook runs the plugin, which at most once a minute per session runs `wakatime-cli --sync-ai-activity`. That command walks Claude's transcript files, turns lines into heartbeats stamped with each line's own time, rewrites some of them, and sends them. No heartbeat is made by the hook itself. The server (Hackatime) then does its own duration arithmetic (architecture.md 7.2).

## 2. The plugin: hooks and the 60 second gate

- **Hooks** (`hooks/hooks.json`): `SessionEnd`, `PreToolUse`, `PostToolUse`, `UserPromptSubmit`, `PreCompact`, `SubagentStop`, each `async: true` and each running the same `scripts/run`. Not hooked: `Stop`, `SessionStart`, `Notification`, `PermissionRequest`.
- **What a run does** (`src/index.ts`, `main`, `sendHeartbeat`): reads the hook's JSON from stdin (`parseInput`), makes sure the CLI is installed (`deps.checkAndInstallCli`), and if `shouldSendHeartbeat` allows, runs `wakatime-cli --sync-ai-activity --plugin "claude-code/<claude version> claude-code-wakatime/<plugin version>"` with `--project-folder <cwd of the hook input>` when there is one. The Claude version is the first `version` found in the first 20 lines of the transcript (`getClaudeVersion`, `utils.ts:48`).
- **The gate** (`utils.ts`: `shouldSendHeartbeat` 30, `updateState` 41, `getStateFile` 23): the state is a JSON file `<transcript path>.wakatime` holding `lastHeartbeatAt` (epoch seconds). A run sends when the file is missing or unreadable, or when at least 60 s have passed since `lastHeartbeatAt`. A file that exists without `lastHeartbeatAt` counts as "just sent" and blocks. **`updateState` runs after `sendHeartbeat`, which returns `true` whatever the CLI did**, so a failed sync still starts a new 60 s window.
- **Which transcript's state** (`getStateTranscriptPath` 126, `getParentStateTranscriptPath` 136, `getFallbackStateId` 222): a `SubagentStop` event with `agent_transcript_path`, an input with `parentSessionId` or `parent_session_id`, or a transcript path that has a `subagents` directory in it all use the **parent** transcript's state file. So the subagents of a session share its one 60 s budget. With no usable transcript path the state lives in `~/.wakatime/claude-code/<session id or parent-<uuid>>.wakatime`.
- **What the gate does not do:** it limits how often the CLI is *started*, not what it finds. Each run parses everything newer than the CLI's own cutoff (section 3), so a sync that comes late still emits heartbeats at their transcript times.

## 3. The CLI: finding transcripts and what it reads

- **Entry** (`cmd/heartbeat/ai_sync.go`, `RunAISyncActivity` 19): loads the parameters, calls `applyAIParsing` (`heartbeat.go:225`, which wraps an identity handler in `ai.WithAISync`) with an empty list of heartbeats, returns success without sending when nothing was found, and otherwise hands the heartbeats to `sendPreparedHeartbeats` (`heartbeat.go:261`). Because the list is empty, no human heartbeat takes part in this mode. What those two functions do is in section 12.
- **Which files** (`claude.go`, `transcriptPaths` 384): for each config directory, every `*.jsonl` anywhere under `<dir>/projects`, which includes `<session>/subagents/agent-*.jsonl`, whose file modification time is at or after the cutoff `After`. Config directories are `CLAUDE_CONFIG_DIR` (comma separated, cleaned, deduplicated) or `~/.claude`, plus the `.claude` of each WSL home (`claudeConfigDirs` 503). A symlinked `projects` directory is resolved first.
- **How much of a file** (`parseTranscriptWithPrefix` 610; `ai.go:56`): lines are scanned with a 10 MiB limit (`maxTranscriptLineSize`). A file larger than 10 MiB is read from its last 10 MiB, and the first, partial line is thrown away. A single line longer than 10 MiB makes the scanner fail and **the whole transcript yields nothing** for that run (`Parse` logs a warning and goes on).
- **Bad lines:** an empty line is skipped. A line that is not valid JSON is skipped with a warning. Each field is decoded on its own (`claudeDecodeField` 297), so a field with an unexpected shape is lost and the rest of the line still counts.
- **The cutoff** (`ai.go`: `WithAISync` 177, `parseAIHeartbeats` 303, `getLastParsedAt` 559): the CLI keeps `ai_logs_last_parsed_at` in its internal config and a checkpoint per parser. A line is turned into heartbeats only when its timestamp is at or after the cutoff for its session (`timestampAtOrAfterCutoff` 708, `sessionAfter`). After a sync the watermark moves to the latest heartbeat time. When no watermark exists, `getLastParsedAt` falls back to 24 February 2025 UTC, so a first sync reads everything. The per-session cutoffs, the skipped unchanged files and the exact watermark rules are in section 12 (read in run 007).
- **One sync at a time** (`WithAISync` 187): a second CLI process that cannot take the sync lock within 100 ms skips its sync (it is not queued). Its lines are picked up by the next one.
- **Exclusions** (`ai.go`: `WithFiltering` 1532, `entityExclusions.excludes` 1596): an `ai coding` heartbeat whose file entity matches the AI `exclude` patterns of the config or of a `.wakatime` project file next to it, or any with `sync disabled`, is dropped before sending.

## 4. State kept while reading one transcript

`parseTranscriptWithPrefix` walks the lines in file order and carries (lines 648 to 662, 681 to 703):

| State | Starts as | Updated by |
|---|---|---|
| `claudeVersion` | empty | each line's `version` when non-empty |
| `model`, `complexity` | empty | each line's `message.model` and `message.effort` when non-empty |
| `sessionID` | the file name without `.jsonl` (`sessionIDFromPath` 1445) | each line's `sessionId` when non-empty |
| `cwd`, `cwdFromTranscript` | empty, false | a line's `cwd`; before any line has one, the directory of the line's file path (`projectPath` 1166) |
| `ideSession` | false | becomes true for good when a text block of any line contains `<ide_` (`claudeHasIDEContext` 1427) |
| `tokens`, `lastMsg` | zero | section 8 |
| `sessionEntity` | `Claude <file name without extension>` (`appHeartbeatEntity`, `ai.go:1347`) | never |

A line with no usable `timestamp` updates all of this and then produces nothing (`continue` at 705), so its tokens carry over.

## 5. Which lines produce a heartbeat

For a line at or after the cutoff, `claudeHeartbeats` (864) can make up to three kinds of heartbeat, in this order, and the same line can make more than one:

1. **An app heartbeat** (`claudeAppHeartbeat` 948) when the line is a prompt with a non-zero length (section 6) **or** its `toolUseResult` has non-zero "app line count" (section 7.3). The entity is `sessionEntity`, the type is `app`.
2. **A file heartbeat** (`claudeFileHeartbeat` 982) when `toolUseResult` is an **object** with a file path (`filePath`, else `file.filePath`) that is not a Claude task output file (section 9).
3. **One file heartbeat per file of `toolUseResult.bashEditDiff.files`** that has a path and at least one hunk and is not a task output file (lines 912 to 943).

Everything else yields nothing. In particular:

- An assistant line (model output, with or without a `tool_use` block) yields nothing, whatever it costs in tokens. Time spent thinking or generating only shows up as the gap before the next line that yields a heartbeat.
- A `tool_result` line with no `toolUseResult` field yields nothing (`ToolUseResult == nil` in both `appLineChanges` and `claudeFileHeartbeat`), and its content blocks are of type `tool_result`, not `text`, so it is not a prompt.
- A `toolUseResult` that is a **string** yields an app heartbeat when it is not blank (`appLineChanges` 1284), so a failed or rejected tool call (which Claude logs as a string) still produces a heartbeat. An **array** result (MCP tools, for instance) yields an app heartbeat when its text blocks count lines.
- An object result with no file path yields an app heartbeat only if it carries text in `content`, `stdout`, `stderr`, `result`, `codeText` or `file.content`, and is not "agentic only" (7.3).

## 6. Prompts

A line is a prompt when `type == "user"`, `message.role` is `user` (case-insensitive) and it is **not** sidechain (`claudePromptLength` 1355). A sidechain line, which is every line of a subagent transcript, has length 0 (line 1356), so a subagent's own prompt makes no heartbeat.

The length is the sum over the message's content blocks of type `text` (a plain string content counts as one text block, `claudeMessageContentList.UnmarshalJSON` 223) of `claudePromptTextLength` (1381):

1. Blank or whitespace only text counts 0.
2. Text that does not start with `<` (after trimming) counts `utf8.RuneCountInString` of the **untrimmed** text.
3. Text that starts with `<` has its leading XML-like blocks removed, repeatedly: a self-closing `<tag/>`, or `<tag ...>` up to the matching `</tag>`, each followed by trimming. The rest, trimmed, counts as in 2. A closing tag with no opener, an empty tag name, or an opener with no closer makes the whole block count 0. So a line that is only `<command-name>...</command-name>` or `<system-reminder>...</system-reminder>` has length 0 and makes no heartbeat on its own.

The length is in characters (Unicode scalar values), not tokens or bytes. It is stored in `ai_prompt_length` on the app heartbeat (`claudeAppHeartbeat` 977). There is no filter on `isMeta`, `promptId` or the presence of a tool result in the same message.

## 7. Line changes

`ai_line_changes` is set on file heartbeats only; an app heartbeat has it nil (`newHeartbeat(nil, ...)` at 967), and `human_line_changes` is never set by this parser.

### 7.1 File heartbeats (`lineChanges` 1216, `isWrite` 1256)

`ai_line_changes` is the first of these that applies:

1. A non-empty `structuredPatch`: the sum of `newLines - oldLines` over its hunks (`claudePatchLineChanges` 1247). Can be negative.
2. A non-nil `newString`: `lines(newString) - lines(oldString)` when `oldString` is present, else `lines(newString)`, where `lines(x)` is one plus the number of `\n` in `x` (`countStringLines`, `ai.go:1363`). So an empty string counts 1 and a text ending in a newline counts one more than its visible lines.
3. A non-empty `originalFile`: 0 (a read or a verify, not a write).
4. Otherwise the top level `content` (the Write tool's text): `lines(content)`, with the same counting, when that is non-zero.
5. Otherwise 0. A Read result keeps its text under `file.content`, which is deliberately not counted, so a Read has `ai_line_changes = 0` (a pointer to 0, so a 0 is sent).

`is_write` is a separate test, in this order (`isWrite` 1256): true when `structuredPatch` is non-empty; true when `type` is `create`, `update` or `delete`; true when `newString` or `oldString` is present; false when `originalFile` is non-empty; otherwise true exactly when the top level `content` counts lines. So an `update` result is a write even if its `originalFile` is set and its line change is 0. A `delete` result also sets `IsUnsavedEntity` (line 1026).

### 7.2 Bash edits (`bashEditDiff`)

Each file with at least one hunk gets its own file heartbeat with `ai_line_changes` the sum of `newLines - oldLines` over its hunks, `is_write` true and the line's timestamp. The first heartbeat of the line that has no tokens yet takes the tokens (section 8).

### 7.3 App heartbeats: the line count only decides whether there is one

`appLineChanges` (1279) is non-zero when: the result is a non-blank string (`lines` of it); or an array (its text items' lines); or an object that is not agentic-only, has no file path, and has text in any of `content`, `stdout`, `stderr`, `result`, `codeText`, `file.content`. **A present but empty string counts as one line** (`countStringLines("") == 1`), so a Bash result with `stdout` and `stderr` keys always counts at least 2, whatever it printed. A result object with none of those keys (for example a Glob or a Grep in file-list mode) counts 0 and makes no heartbeat.

`isAgenticOnly` (1307) is true for an object that has none of `type`, `file`, `filePath`, `originalFile`, `oldString`, `newString`, `structuredPatch`, `stdout`, `stderr`, `result`, `codeText` and has at least one of the keys `agentId`, `agentType`, `matches`, `query`, `results`, `statusChange`, `task`, `taskId`, `total_deferred_tools`, `updatedFields`, `verificationNudgeNeeded`. Those are the results of the Agent and Task tools, web search, tool search and task bookkeeping. They count 0. This is why **the parent's Agent tool result makes no heartbeat**.

## 8. Tokens

- **What is counted** (`claudeTokenCounts` 782, `messageTokenCounts` 816): for a line with `message.usage`, input is `input_tokens + cache_creation_input_tokens`, cached input is `cache_read_input_tokens`, output is `output_tokens` (or `total_tokens` if there is no `output_tokens`). A negative input or cached count counts 0 (`claudeTokenValue` 856), **but an output count is not clipped** (`messageTokenCounts` 827 to 834 and 806 to 811 take it as it is), so the running output total can fall; only the growth since the last heartbeat is clipped at 0 (`NewWithAITokens`, 12.1), which T030 pins with a golden (run 007). For a line with only a top-level `usage` the same fields **replace** the running values instead of adding to them, each only when the line has it (input when either input count is there, cached when `cache_read_input_tokens` is, output when an output count or the total is).
- **Streaming duplicates:** when a line's `message.id` equals the previous usage-bearing line's id, that message's earlier contribution is replaced by the new one (the running total moves by the difference). Only the immediately previous message is remembered, so interleaved ids are counted twice.
- **Attribution:** the parser keeps running totals (`Current*`) and the totals at the last heartbeat (`Last*`). When a line yields heartbeats and the totals have grown (`hasTokenDelta` 1064: input, cached input or output delta above 0, each clipped at 0), the **first** heartbeat of the line takes them: the app heartbeat if there is one, else the file heartbeat, else the first bash edit diff heartbeat (`claudeHeartbeats` 878 to 943). Then the totals are marked as taken (`advanceTokens` 1071). Tokens spent on assistant lines therefore land on the next line that yields a heartbeat, which is usually the tool result that follows.
- **Dropped tokens:** the totals are also advanced, with nothing recorded, for a line before the cutoff (710) and for a line with an object or array `toolUseResult` that yielded nothing (`shouldAdvanceTokensForNoopToolResult` 774). A line with a missing timestamp, with no `toolUseResult` (an assistant line), or with a blank string result neither yields nor advances, so its tokens wait for the next line that does.
- **Fields:** `NewWithAITokens` (`pkg/heartbeat/heartbeat.go:118`) turns the totals into `ai_input_tokens`, `ai_output_tokens` and `ai_cached_input_tokens`: each is `Current - Last`, clipped at 0. Only the heartbeat given tokens is built with it (`newHeartbeat`, `claude.go:1100`); the others are built with `New` and get `ai_session` set afterwards (1149), so every heartbeat has `ai_session`. `mergeHeartbeatCounts` (`ai.go:1461`) adds the counts when two heartbeats fold into one. Hackatime does not store `ai_cached_input_tokens` (section 12).

## 9. Entity, category, timestamp and the rest of a heartbeat

| Field | Value | Where |
|---|---|---|
| `category` | always `ai coding` | `newHeartbeat` 1089 (lines 1106 and 1130) |
| `entity` (file) | `toolUseResult.filePath`, else `toolUseResult.file.filePath`, as written (not cleaned) | `getFilePath` 1154 |
| `entity` (app) | `Claude <transcript file name without extension>`, so `Claude agent-a1b2c3` for a subagent file | `appHeartbeatEntity` (`ai.go:1347`) |
| `type` | `file` or `app` | 1019, 971 |
| `time` | the line's `timestamp` as epoch seconds with the nanoseconds as the fraction (`unix + nsec / 1e9`) | `heartbeatTimestamp` (`ai.go:716`) |
| `is_write` | false for app; section 7.1 for file; true for bash edits | |
| `ai_session` | the `sessionId` last seen in the transcript, else the file name without `.jsonl` (section 4) | `sessionID` |
| `ai_prompt_length` | section 6, on app heartbeats | 977 |
| `ai_line_changes` | section 7, on file heartbeats | |
| tokens | section 8 | |
| `ai_subscription_plan` | from `.claude.json` `oauthAccount.subscriptionType`, else `organizationType`, lowercased, `claude_` or `claude ` removed, and only `pro` or `max` (with a `pro_` or `max_` prefix too) kept, else empty. Looked up in `<config dir>/.claude.json` (the home's `.claude.json` for the default directory) and its backups, and set on every heartbeat of the run | `Parse` 365, `claudeNormalizeSubscriptionPlan` 746 |
| project path | the transcript's `cwd` as a project path override, only when a line gave one (`cwdFromTranscript`); app heartbeats always carry `cwd`, which may be the file path's directory | `projectPath` 1166 |
| user agent | section 10 | |
| not set | `language`, `project`, `branch`, `lineno`, `cursorpos`, `lines`, `human_line_changes`, `machine`; the server fills `editor`, `operating_system` and `ai_model` from the user agent | |

**Task output files are ignored** (`isClaudeTaskOutputFilePath` 1204, pattern at 24): a file path matching `claude-<digits>/<dirs>/tasks/<id>.output` (after turning backslashes into slashes) makes no file heartbeat, no bash edit heartbeat, and gives no `cwd`.

## 10. The user agent and the model

`userAgent` (1031) builds the product chain Hackatime later parses (`ingest/useragent.py`). The model token comes from `aiModelUserAgentToken` (`ai.go:822`): the model name with spaces turned into dashes, the `effort` appended as `-<effort>` unless the name ends with it, then split at the first digit into `product/version`, so `claude-opus-4-5` becomes `opus/4-5` and `claude-sonnet-4-5-high` becomes `sonnet/4-5-high`. A name with no digit gives no token.

- **Not an IDE session:** if the plugin's `--plugin` string starts with `claude-code`, the model token is put in front of its products (`userAgentWithPrependedAgent`, `ai.go:1007`); otherwise the user agent is `<model token> claude-code/<version>` (`unknown` for a missing version).
- **An IDE session** (`ideSession`): `aiUserAgentWithModelAndEditor` (not read here) uses the user agent of a human heartbeat on the same file, which in `--sync-ai-activity` mode does not exist, so the plugin string is the fallback.

## 11. The rewriting step: app heartbeats become file heartbeats

`replaceAppHeartbeats` (`ai.go:1388`) runs on the heartbeats of the whole sync, all transcripts and all parsers concatenated (not sorted by time), **per `ai_session`**:

1. For each session it first remembers the **first** file heartbeat's entity anywhere in the batch.
2. Walking the list, an app heartbeat takes the entity of the **last file heartbeat seen so far in its session**, or the session's first one if none has been seen yet, and becomes a `file` heartbeat with that entity (and the same unsaved flag).
3. If the changed heartbeat is the same as the next one in the list, or as the last one kept (`sameHeartbeat` 1442: same `ai_session`, same first user-agent token which is the model, same category, entity, type and unsaved flag, and times less than 60 s apart), its counts are **added into that neighbour** and it disappears (`mergeHeartbeatCounts` 1461: line changes, prompt length, the three token counts, subscription plan and project fields). The first heartbeat of the list is never merged away. When merged into the next one, the combined heartbeat has the **later** time.
4. A session with no file heartbeat at all keeps its app heartbeats as they are.

So in a session that touches files, a user prompt is sent as a `file` heartbeat on whatever file was last touched, carrying `ai_prompt_length`, and a prompt followed within a minute by a tool result on the same file is folded into it. Only sessions without any file heartbeat keep `type = app` heartbeats, and **those are exactly what Wakapi drops** (`ExcludeFromDurations`, architecture.md 7.2).

**The batch is one sync, and that makes the relabel depend on when syncs ran.** `replaceAppHeartbeats` is called once per `WithAISync` (`ai.go:242`) on what that run parsed, and a run parses only lines newer than each session's cutoff (section 12). The plugin starts a sync at most once a minute per session (section 2), so a live session is relabelled in batches of about a minute, not as one transcript. A prompt that opens a batch takes the entity of the session's first file heartbeat *of that batch*, and a batch with no file heartbeat for the session leaves its prompts and tool-text results as `app` heartbeats, even though an earlier batch touched files. The same transcript read in one go (a first sync, or `--sync-ai-activity` run by hand after the session) is one batch and relabels more. The predictor has to take the batching as an input (section 14). **Two details the port (T031) pinned:** `sameHeartbeat` compares the leading product of the user agent, which is the model token, and a heartbeat made before any assistant line has named the model has none, so its user agent leads with `claude-code/<version>`: a session's first prompt, made at the top of the transcript, never folds into the heartbeats after it. And a rewritten app heartbeat is folded into the *next* heartbeat of the list first and into the last one kept only if that fails, so when both neighbours qualify the later one takes the counts and keeps its own time.

## 12. What happens after the parser, and what is still unseen

Run 006 left seven open questions here. Run 007 read the files that answer four of them (the sync pipeline, heartbeat construction, checkpoints and the lock, and the server's ingest), and one more in part. Run 008 read Hackatime's receiving controller and schema, which settles item 6 (the last two bullets of "What Hackatime does with the payload"), the WSL files, which settle item 3, and `cmd/handler`, which settles part of item 2 (the last two groups of bullets of 12.1). 12.1 is what those files settle, 12.2 what is still unverified and the file that would settle it.

### 12.1 Settled (run 007)

**The sync pipeline** (`cmd/heartbeat/ai_sync.go`, `cmd/heartbeat/heartbeat.go`, `ai.go`):

- `--sync-ai-activity` does run `WithAISync`, so **`replaceAppHeartbeats` applies**: `RunAISyncActivity` calls `applyAIParsing` (`heartbeat.go:225`), which is `ai.WithAISync(...)` around a handler that returns its input, with no human heartbeats. Inside `WithAISync` (`ai.go:177` to 299) the order is: sync disabled, pass through; take the lock or skip (100 ms); read the watermark; parse every parser; write the new watermark; release the lock; `replaceAppHeartbeats` (242); drop excluded entities; then, only when there are human heartbeats, the merge below.
- **The same code runs for every ordinary heartbeat.** `heartbeat.Run` calls `SendHeartbeats` (`heartbeat.go:84`), which calls `applyAIParsing` with the editor plugin's real heartbeats. So any editor on the machine that runs wakatime-cli also syncs Claude's transcripts, and its own heartbeats are rewritten (`ai.go:266` to 296): a human heartbeat on the same entity within 5 s of an AI one is dropped (unless it is after the first human edit), one within 2 minutes of the AI window and with no human line changes becomes `ai coding`, and so does one before the first human edit and within 30 minutes of the window. The predictor models `--sync-ai-activity`, where none of this applies. For the detector it means human editor time near an agent run can carry the category `ai coding`.
- **After the relabel** `sendPreparedHeartbeats` (`heartbeat.go:261`): renders each user agent (`wakatime/<cli version> (<os>-<core>-<platform>) <go version> <plugin string>`, the plugin string being the parser's `userAgent`); if the rate limit says wait, the whole batch goes to the offline queue and the call returns success; heartbeats beyond `offline.SendLimit` go to the queue; the sender has a length validator, the offline queue (unless disabled) and backoff; then the preprocessors of `initHandleOptions` (206: formatting, entity modifier, filtering, AI filtering, remote detection, API key, file stats, language, dependency, category and project detection, project filtering, sanitisation, remote cleanup). `shouldUseProjectConfig` (387) is true when at least one heartbeat is a `file` heartbeat that is not an unsaved entity; then the handler gets the parameter loader and applies per project configuration, otherwise the global parameters.
- **The watermark is written before the send** (`ai.go:236`, then 240 and 298). Heartbeats that are rate limited or over the limit reach the server later with their transcript times, so `created_at` can be far after `time`. If the send fails and the offline queue is disabled, nothing reads those lines again, because the watermark has passed them. The code of the queue itself is not vendored (12.2).

**Heartbeat construction** (`pkg/heartbeat/heartbeat.go`):

- `NewWithAITokens` (118): each token count is `Current - Last` clipped at 0, so the counts on a heartbeat are the growth since the last heartbeat, as section 8 inferred. The `Heartbeat` struct (22 to 57) fixes how a value reaches the payload: `ai_line_changes`, `human_line_changes` and `is_write` are pointers with `omitempty`, so nil is left out and **a pointer to 0 or false is sent** (a Read heartbeat sends `ai_line_changes: 0` and `is_write: false`); `ai_input_tokens`, `ai_output_tokens`, `ai_cached_input_tokens` and `ai_prompt_length` are plain numbers with `omitempty`, so **a zero is left out of the payload, not sent as 0**; `ai_session` and `ai_subscription_plan` are strings with `omitempty`. `time` is a float.

**Checkpoints, the cutoff and the lock** (`pkg/ai/checkpoints.go`, `sync_lock.go`, `ai.go`):

- **Lock** (`sync_lock.go`): a named mutex, `wakatime-ai-sync-<hex of the fnv-32a hash of the internal config path>`, so one per profile, with a 100 ms timeout (`SyncLockTimeout`). Busy means the sync is skipped and the human heartbeats pass through; it is not queued.
- **Watermark** (`getSyncLastParsedAt`, `checkpoints.go:351`, which `WithAISync` uses): reads `internal.ai_logs_last_parsed_at` fresh from the internal config file and falls back to `getLastParsedAt` (`ai.go:559`): unset gives 24 February 2025 00:00 UTC, a time in the future gives now, an unparsable value (with a warning) gives **two minutes ago**. So a first sync reads every transcript modified since February 2025 in full, as the predictor assumes, and a corrupted watermark would read only the last two minutes. The new watermark is the latest heartbeat time and never moves back (`ai.go:229` to 238).
- **Checkpoint file** (`loadSyncCheckpoints` 77): `<internal config path without extension>-ai-parsing.json`, version 1, holding `global` and `previous_global` and, per parser, a `cutoff`, `sessions[<ai_session>]` (`cutoff` and `boundary`) and `sources[<path>]` (`size` and `modified`). A watermark rewound by hand (earlier than `global` and not equal to `previous_global`) throws all of it away and backfills. An unreadable file is discarded with a warning; an unsupported version is an error.
- **Per session cutoff** (`sessionAfter` 177, used at `claude.go:709`): a session met for the first time starts at the global watermark and then keeps its own cutoff. A line is read when its time is at or after that cutoff less 1 µs (`checkpointReadAfter` 169). Which files are opened is decided by modification time against `discoveryAfter` (154): the earliest of the watermark and every session's cutoff, less 1 µs.
- **After parsing**, `parserCheckpoint.filter` (202) runs on the parser's output, per `ai_session` (`ai.go:416`): heartbeats before the session's cutoff are dropped and the cutoff moves to the latest heartbeat time. Heartbeats at exactly the cutoff are matched by (time, entity, type, category, is_write, prompt length, line changes) with the token counts seen then, and a repeat is dropped unless its token counts grew, in which case only the growth is sent, **stamped with the time of the sync** (`time.Now()`), with no line changes and no prompt length (`checkpoints.go:231` to 247). That is the one place a heartbeat gets a time that is not in a transcript. It needs two lines with the same timestamp and a usage count that grew, and the predictor does not model it.
- **Unchanged files are skipped** (`parseCheckpointSource` 380, called for Claude at `claude.go:370`): a transcript whose size and modification time equal the recorded ones is not read. The record is taken before the read, so a file appended to during it is read again next time.
- **Consequences for the predictor.** Each sync parses a whole file but emits only lines past the session cutoff; older lines still advance the token totals with nothing recorded (`claude.go:709` to 712), so token deltas match a one-pass read. What does not match is the relabel: each sync is its own batch (section 11).
- `transcript_clock.go` is not called by anything vendored. Its job is a fallback time for lines with no timestamp, for parsers other than Claude; the Claude parser skips such a line (`claude.go:705`).

**What Hackatime does with the payload** (`app/services/heartbeat_ingest.rb`, `app/models/heartbeat.rb`, `config/routes.rb`):

- The CLI's heartbeats go to `POST /api/hackatime/v1/users/:id/heartbeats` (`hackatime#push_heartbeats`, `routes.rb:356`). The controller (`app/controllers/api/hackatime/v1/hackatime_controller.rb`, read in run 008) does call `HeartbeatIngest` with `mode: :direct` (`handle_heartbeat`, 214 to 225), passing the request's IP (`CF-Connecting-IP`), `X-Machine-Name`, user agent and `CF-JA4` as the request context. The bulk form (`heartbeats.bulk`) takes at most `MAX_BULK_HEARTBEATS = 100` heartbeats per request (14, 63), and the single-heartbeat form uses only the first heartbeat of what it is given (`heartbeat_params`, 264 to 276), so a batch of AI heartbeats reaches the server in requests of at most 100. Only the keys of `HEARTBEAT_KEYS` (7 to 12) are permitted: `ai_input_tokens`, `ai_line_changes`, `ai_model`, `ai_output_tokens`, `ai_prompt_length`, `ai_session`, `ai_subscription_plan`, `human_line_changes`, `is_write`, `created_at`, `plugin` and the usual fields, **not `ai_cached_input_tokens`**.
- `ingest_direct` strips NUL bytes, puts `time` through the epoch window (T003 has it), removes control characters from the project, keeps the category as sent (`ai coding`; blank becomes `coding`), takes `user_agent` from the heartbeat, else its `plugin` field, else the request's, and fills `editor`, `operating_system` and `ai_model` from the parsed user agent when the heartbeat has none, so **the model comes from the token of section 10**. `machine` is the request's before the heartbeat's. Only keys that are columns of `heartbeats` survive (`slice(*Heartbeat.column_names)`). Nothing at ingest treats `ai coding` specially; the duration rules do (architecture.md 7.2).
- **Dedupe key** (`Heartbeat.generate_fields_hash`, `heartbeat.rb:41`): MD5 of the JSON of `user_id branch category dependencies editor entity language machine operating_system project type user_agent line_additions line_deletions lineno lines cursorpos project_root_count time is_write`, plus, when not nil, `ai_model ai_session ai_subscription_plan ai_input_tokens ai_output_tokens ai_prompt_length ai_line_changes human_line_changes`. Resending a heartbeat unchanged adds no row; a resend with different AI fields adds one. **`ai_cached_input_tokens` is in neither list**, and the controller does not permit it, the ingest does not copy it and `db/schema.rb` (`heartbeats`, 349 to 356) has no such column: **Hackatime does not keep it** (verified in run 008).
- **The AI columns are plain nullable columns with no default** (`schema.rb` 350 to 356 and 366: `ai_input_tokens` and `ai_output_tokens` bigint, `ai_line_changes`, `ai_prompt_length` and `human_line_changes` integer, `ai_model`, `ai_session` and `ai_subscription_plan` string), and `normalize_direct_heartbeat` (`heartbeat_ingest.rb` 102 to 131) keeps the permitted keys as they came, merges in the user, `source_type`, IP, JA4, `ai_model`, editor, OS and machine, and slices to `Heartbeat.column_names`, so an AI field the heartbeat does not carry stays absent (the import path assigns the same fields one by one at 241 to 247, with the same result). A zero that wakatime-cli left out of the payload (12.1, heartbeat construction) is therefore stored as **NULL**, and a pointer to 0 (`ai_line_changes: 0` on a Read) as 0. A prompt is a heartbeat with `ai_prompt_length` above 0, and the T036 features count it that way.
- **The listing path** is `/api/v1/my/heartbeats` (`namespace :api`, `:v1`, `:my`, `get "heartbeats"`, `routes.rb:245` to 272), next to `/api/v1/my/heartbeats/most_recent`.

**WSL** (`pkg/ai/wsl.go`, `wsl_windows.go`, `wsl_stub.go`, read in run 008):

- **Discovery is Windows only.** `discoverWSLHomes` returns nothing unless `WAKATIME_WSL` differs from `off` and `%SystemRoot%` is absolute; it runs `System32\wsl.exe --list --quiet --running` with a 3 second timeout and keeps the distributions that are **running** (probing a stopped share would boot it), skipping names that end in `.`, contain a path character or control character, or start with `docker-desktop`. Output in UTF-16 is decoded (`parseWSLDistros`). For each distribution the homes are the directories under `\\wsl$\<distro>\home` and `\\wsl$\<distro>\root`. On other systems `wslHomes` is empty (`wsl_stub.go`).
- **Use.** `WithAISync` finds the homes once per sync and puts them in the context (`ai.go:310`), and the Claude parser adds `<home>\.claude` to the directories it walks (`claude.go:509`). So a Windows machine with a running WSL distribution has that distribution's transcripts read in the same sync as its own.
- **Entity rewrite.** When the transcript path is a `\\wsl$\` or `\\wsl.localhost\` UNC path, `translateWSLHeartbeats` (`claude.go:743`) rewrites each `file` heartbeat's entity, and the project path and its override, from the Linux path (`/home/u/x.py`) to `\\wsl$\<distro>\home\u\x.py` (only paths that start with one `/`). Entities of such sessions are Windows UNC paths in the data, not Linux ones, and they carry the distribution name. **heartline does not model this**: a predicted entity is the path the transcript names, and WSL sessions would show as unmatched entities in `runs validate`. The workers of this repository run natively on Windows, so none of their transcripts is a WSL one.

**What `cmd/handler` does** (`handler.go`, `option.go`, run 008):

- `handler.New` runs the preprocessors **one heartbeat at a time**, in the order of `Config.Opts` (the chain is built from the last option to the first, so the first runs first), ending in a no-op sender. For a saved `file` heartbeat it looks for a `.wakatime` file upward from the entity's directory, and when it finds one that file's parameters replace the global ones for that heartbeat. If no heartbeat comes out, the next handler is not called.
- `option.go` only wires each preprocessor to a function of another package: `heartbeat.WithFormatting`, `WithCategory`, `WithEntityModifier`, `WithSanitization`; `filter.WithFiltering`; `remote.WithDetection` and `WithCleanup`; `apikey.WithReplacing`; `filestats.WithDetection`; `language.WithDetection`; `deps.WithDetection`; `project.WithDetection` and `WithFiltering`; `fileexperts.WithValidation`; `ai.WithFiltering`.
- **`ai.WithFiltering` is the one that is vendored** (`ai.go` from 1532): it drops `ai coding` heartbeats only. A `file` heartbeat is dropped when its entity, formatted and entity-modified, matches one of the user's AI exclude patterns (global, or a `.wakatime` in its directory), or when AI sync is disabled; any other `ai coding` heartbeat is dropped only when sync is disabled. The patterns are user configuration with no default in these files, so on an ordinary machine nothing is dropped here.

### 12.2 Still unverified

1. **Tool result shapes.** The code expects Claude Code's `toolUseResult` for Read (`file.filePath`), Edit and Write (`filePath`, `structuredPatch`, `originalFile`, `content`, `type`), Bash (`stdout`, `stderr`, `bashEditDiff`) and Agent (`agentId`). Those shapes are Claude Code's, which is closed. They are stated here as the parser reads them. A real transcript (a worker's own, in `~/.claude/projects`) is the check.
2. **What the preprocessors do to an AI heartbeat** (partly settled in run 008, see 12.1: the wiring, the order and `ai.WithFiltering` are read). Still open: the bodies of `heartbeat.WithFormatting`, `WithCategory`, `WithEntityModifier` and `WithSanitization` (in `pkg/heartbeat`, in files other than `heartbeat.go`), `filter.WithFiltering` and `WithLengthValidator` (`pkg/filter`), `language.WithDetection`, `project.WithDetection` and `WithFiltering`, `deps.WithDetection`, `remote`, the offline queue and `SendLimit` (`pkg/offline`), the rate limit and its default (`pkg/ratelimit`, `params.Offline.RateLimit`), `ini.InternalFilePath` (`pkg/ini`) and the defaults of `pkg/params`. Whether any of them rewrites or drops an AI heartbeat other than as 12.1 says is not known. The parser leaves `project`, `language` and `branch` unset, and these are the likely fillers (a `file` heartbeat's project and language are detected from its path, an `app` heartbeat has no path).
3. *(Settled in run 008 and moved to 12.1: WSL.)*
4. **`sessionId` in subagent transcripts.** The parser takes `ai_session` from the line, and whether a subagent's lines carry the parent's `sessionId` is Claude Code's choice (backlog T034 checks `ai_session` against `runs.jsonl`). It matters more now: the checkpoint keeps a cutoff per `ai_session`.
5. **The 97.5 percent figure** in hackatime-tracking.md (subagent tool results without `toolUseResult`) is from a simulation over local transcripts that is not in this repo.
6. *(Settled in run 008 and moved to 12.1: Hackatime's receiving controller and schema.)*

## 13. Tracing the rules in hackatime-tracking.md

| Rule in hackatime-tracking.md | Code | Status |
|---|---|---|
| Six hooks, all async; Stop, SessionStart, Notification not hooked | `hooks/hooks.json` | **Verified.** `PermissionRequest` is not hooked either. |
| No hook sends a heartbeat; each runs `--sync-ai-activity --project-folder`, at most once per 60 s per session | `src/index.ts` `sendHeartbeat`, `src/utils.ts` `shouldSendHeartbeat` | **Verified, with corrections**: it also passes `--plugin`; the 60 s is per transcript state file and subagents share their parent's; the window restarts even when the CLI fails; a state file without `lastHeartbeatAt` blocks (section 2). |
| The CLI walks every `*.jsonl` under `~/.claude/projects`, including `subagents/` | `claude.go` `transcriptPaths` | **Verified, with additions**: `CLAUDE_CONFIG_DIR`, WSL homes, modification time cutoff, 10 MiB tail and line limit (section 3). |
| Heartbeats are backdated to each line's own timestamp | `heartbeatTimestamp` (`ai.go:716`), used at `claude.go` 939, 974, 1022 | **Verified.** |
| Category `ai coding` | `newHeartbeat` 1106, 1130 | **Verified.** |
| Thinking or generating with no tool call: none | `claudeHeartbeats`, `claudeTokenCounts` | **Verified**, and its tokens are carried to the next heartbeat (section 8). |
| Read: file heartbeat at the tool result time | `claudeFileHeartbeat`, `getFilePath` (`file.filePath`) | **Verified** for the code; `ai_line_changes` is 0 and `is_write` false (7.1). Shape of a Read result unverified (12.1). |
| Edit and Write: file heartbeat with `is_write`, `ai_line_changes`, tokens | `lineChanges`, `isWrite`, `claudeHeartbeats` | **Verified**, with the counting rules of 7.1. |
| Bash and Grep: app heartbeat, relabelled to the last file entity (`ai.go:1388`) | `appLineChanges`, `toolUseResult.appLineChanges`, `replaceAppHeartbeats` | **Verified, corrected**: any result with text (strings and arrays too, so failed calls count), not only Bash and Grep; Grep in file-list mode and Glob make nothing; the relabel is per session and can fold the heartbeat into a neighbour, and it does apply in `--sync-ai-activity` mode, once per sync batch (sections 5, 7.3, 11, 12.1). |
| User prompt: app heartbeat with `ai_prompt_length` | `claudePromptLength`, `claudeAppHeartbeat` | **Verified, corrected**: tag blocks are stripped and a prompt that is only tags counts 0; in a session with files it is then relabelled as a `file` heartbeat (sections 6, 11). |
| Subagent prompt: length 0 (`claude.go:1356`) | `claudePromptLength` | **Verified.** |
| Tool calls inside a subagent: almost none, because `toolUseResult` is required | `claudeFileHeartbeat` 993, `appLineChanges` 1280 | **Code verified.** The 97.5 percent and 91 percent rates are from a simulation (12.6). |
| The parent's Agent tool result: none (`isAgenticOnly`, `claude.go:1307`) | `isAgenticOnly` | **Verified**, with the key list of 7.3. |
| Hackatime counts `ai coding` by default; excluded only with `no_ai_coding=true` | not in these files | Traced in architecture.md 7.2 (T016b). |
| Claude Desktop runs the hooks like the CLI; `entrypoint` is ignored | `claudeLogLine` 99 has no `entrypoint` field | **Verified** that the parser ignores it. That the Desktop app runs the hooks is not in these files. |
| Signature depends on the parser version | `runs.jsonl` stores the wakatime-cli version | Not code; a decision of the dataset. |

## 14. What the transcript predictor has to do (T029 to T032)

The rules above, as a checklist for `transcripts/`. Anything marked "assume" depends on 12.2.

- **Reader (T029):** one JSON object per line, empty lines skipped, bad lines counted, fields decoded independently. Walk `projects/**/*.jsonl` including `subagents/`. Keep `timestamp`, `sessionId`, `version`, `cwd`, `type`, `isSidechain`, `message.{id, role, model, effort, usage, content}` and `toolUseResult` in all three of its shapes (object, string, array). Ignore the rest.
- **Per transcript state (T030):** section 4's table, with `sessionID` defaulting to the file stem, and the token bookkeeping of section 8.
- **File heartbeats (T030):** section 7.1 in order, with `countStringLines` (one plus the newlines), the task output file filter, and `bashEditDiff` files (7.2).
- **Prompts and app heartbeats (T030, T031):** section 6 for the length, 7.3 for whether a result makes an app heartbeat, `isAgenticOnly`'s key list, strings and arrays counted. Sidechain lines are prompt length 0 (T031).
- **The relabel (T031):** section 11, per session, over the concatenation of the transcripts in walk order, with the merge rule and the 60 s window. It applies in sync-only mode (12.1). It runs **per sync batch**, so the predictor takes the batching as an input. Default to one batch for the whole input (a first sync, which relabels the most), and say in the output that a live session, synced about once a minute, relabels less: a prompt in a batch with no file heartbeat of its session stays `app`. A second mode that splits the heartbeats into batches at given sync times is how a later item can compare with a real run.
- **Heartbeat payload (T030 to T032):** the fields the predictor stores follow the payload rules of 12.1: a zero token count, a zero prompt length and a nil line change are absent (NULL on import), while a pointer to 0 line changes (Read) and `is_write: false` are present.
- **Out of scope for a prediction, say so in its output:** the cutoff, the per session checkpoints and the checkpoint's token growth stamped with the sync time (assume the first sync reads everything), the 10 MiB tail, the plugin's 60 s gate (it changes when a sync happens, which is the batching above, not what a sync finds), exclusions, the preprocessors between the relabel and the request (12.2), and the server's own dedupe.
- **Tests:** one golden per rule, built from synthetic transcripts that follow these shapes, and say in the fixture README that the tool result shapes are as the parser reads them, not captured.
