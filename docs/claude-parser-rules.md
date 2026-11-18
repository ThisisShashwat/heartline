# Claude Code transcripts to heartbeats: the rules

Written by T028 (run 006) from the verbatim sources in `vendor-src/` (see its README for pins): wakatime-cli `v2.28.4` (`pkg/ai/claude.go`, `pkg/ai/ai.go`, `cmd/heartbeat/ai_sync.go`) and claude-code-wakatime `v4.1.0` (`src/*.ts`, `hooks/hooks.json`). Everything below was read, none of it was run: there is no Go toolchain here and no real transcript in the repo, so each rule is the code's, applied to the transcript shapes the code expects. Where the code relies on something outside these files, the rule is marked **unverified** and the file is named in section 12.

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

- **Entry** (`cmd/heartbeat/ai_sync.go`, `RunAISyncActivity` 19): loads the parameters, calls `applyAIParsing` with an empty list of heartbeats, returns success without sending when nothing was found, and otherwise hands the heartbeats to `sendPreparedHeartbeats`. Those two functions are not vendored (section 12). Because the list is empty, no human heartbeat takes part in this mode.
- **Which files** (`claude.go`, `transcriptPaths` 384): for each config directory, every `*.jsonl` anywhere under `<dir>/projects`, which includes `<session>/subagents/agent-*.jsonl`, whose file modification time is at or after the cutoff `After`. Config directories are `CLAUDE_CONFIG_DIR` (comma separated, cleaned, deduplicated) or `~/.claude`, plus the `.claude` of each WSL home (`claudeConfigDirs` 503). A symlinked `projects` directory is resolved first.
- **How much of a file** (`parseTranscriptWithPrefix` 610; `ai.go:56`): lines are scanned with a 10 MiB limit (`maxTranscriptLineSize`). A file larger than 10 MiB is read from its last 10 MiB, and the first, partial line is thrown away. A single line longer than 10 MiB makes the scanner fail and **the whole transcript yields nothing** for that run (`Parse` logs a warning and goes on).
- **Bad lines:** an empty line is skipped. A line that is not valid JSON is skipped with a warning. Each field is decoded on its own (`claudeDecodeField` 297), so a field with an unexpected shape is lost and the rest of the line still counts.
- **The cutoff** (`ai.go`: `WithAISync` 177, `parseAIHeartbeats` 303, `getLastParsedAt` 559): the CLI keeps `ai_logs_last_parsed_at` in its internal config and a checkpoint per parser. A line is turned into heartbeats only when its timestamp is at or after the cutoff for its session (`timestampAtOrAfterCutoff` 708, `sessionAfter`). After a sync the watermark moves to the latest heartbeat time. When no watermark exists, `getLastParsedAt` falls back to 24 February 2025 UTC. **Unverified:** the checkpoint code (`parseCheckpointSource`, `loadSyncCheckpoints`, `discoveryAfter`, `sessionAfter`, `getSyncLastParsedAt`, `AcquireSyncLock`) is not vendored, so what the checkpoint skips or deduplicates, and whether `--sync-ai-activity` uses `getLastParsedAt` or `getSyncLastParsedAt`, is not known.
- **One sync at a time** (`WithAISync` 187): a second CLI process that cannot take the sync lock skips its sync (it is not queued). Its lines are picked up by the next one.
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

- **What is counted** (`claudeTokenCounts` 782, `messageTokenCounts` 816): for a line with `message.usage`, input is `input_tokens + cache_creation_input_tokens`, cached input is `cache_read_input_tokens`, output is `output_tokens` (or `total_tokens` if there is no `output_tokens`). Negative values count 0. For a line with only a top-level `usage` the same fields **replace** the running values instead of adding to them.
- **Streaming duplicates:** when a line's `message.id` equals the previous usage-bearing line's id, that message's earlier contribution is replaced by the new one (the running total moves by the difference). Only the immediately previous message is remembered, so interleaved ids are counted twice.
- **Attribution:** the parser keeps running totals (`Current*`) and the totals at the last heartbeat (`Last*`). When a line yields heartbeats and the totals have grown (`hasTokenDelta` 1064: input, cached input or output delta above 0, each clipped at 0), the **first** heartbeat of the line takes them: the app heartbeat if there is one, else the file heartbeat, else the first bash edit diff heartbeat (`claudeHeartbeats` 878 to 943). Then the totals are marked as taken (`advanceTokens` 1071). Tokens spent on assistant lines therefore land on the next line that yields a heartbeat, which is usually the tool result that follows.
- **Dropped tokens:** the totals are also advanced, with nothing recorded, for a line before the cutoff (710) and for a line with an object or array `toolUseResult` that yielded nothing (`shouldAdvanceTokensForNoopToolResult` 774). A line with a missing timestamp, with no `toolUseResult` (an assistant line), or with a blank string result neither yields nor advances, so its tokens wait for the next line that does.
- **Fields:** `NewWithAITokens` (`pkg/heartbeat`, not vendored) turns the totals into `ai_input_tokens`, `ai_output_tokens` and `ai_cached_input_tokens`. That they are the differences since the last heartbeat is inferred from `advanceTokens` and from `mergeHeartbeatCounts` (`ai.go:1461`), which adds them. **Unverified.** Hackatime does not store `ai_cached_input_tokens`.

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

## 12. What this reading could not see

Open requests are in the worklog ("Open requests for the scheduler"). Unverified, with the file that would settle each:

1. **Tool result shapes.** The code expects Claude Code's `toolUseResult` for Read (`file.filePath`), Edit and Write (`filePath`, `structuredPatch`, `originalFile`, `content`, `type`), Bash (`stdout`, `stderr`, `bashEditDiff`) and Agent (`agentId`). Those shapes are Claude Code's, which is closed. They are stated here as the parser reads them. A real transcript (a worker's own, in `~/.claude/projects`) is the check.
2. **The sync pipeline.** `applyAIParsing`, `sendPreparedHeartbeats`, `shouldUseProjectConfig` (`cmd/heartbeat`): whether `WithAISync`, and so `replaceAppHeartbeats`, is what `--sync-ai-activity` runs, and what else (sanitising, the offline queue, batching) happens before sending. That `replaceAppHeartbeats` applies in this mode is inferred from `WithAISync` being the only caller read.
3. **Heartbeat construction.** `heartbeat.New`, `heartbeat.NewWithAITokens`, `AITokens` and `PointerTo` (`pkg/heartbeat`): how the token totals become fields and whether a pointer to 0 line changes is sent as 0.
4. **Checkpoints and the lock** (`pkg/ai`): `parseCheckpointSource`, `loadSyncCheckpoints`, `discoveryAfter`, `sessionAfter`, `getSyncLastParsedAt`, `AcquireSyncLock`, `SyncLockTimeout`, `wslHomes`, `translateWSLHeartbeats`.
5. **`sessionId` in subagent transcripts.** The parser takes `ai_session` from the line, and whether a subagent's lines carry the parent's `sessionId` is Claude Code's choice (backlog T034 checks `ai_session` against `runs.jsonl`).
6. **The 97.5 percent figure** in hackatime-tracking.md (subagent tool results without `toolUseResult`) is from a simulation over local transcripts that is not in this repo.
7. **What the server does with the result:** Hackatime's ingest of these fields (`HeartbeatIngest`, `app/services`) is not vendored here; architecture.md section 2 has its summary.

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
| Bash and Grep: app heartbeat, relabelled to the last file entity (`ai.go:1388`) | `appLineChanges`, `toolUseResult.appLineChanges`, `replaceAppHeartbeats` | **Verified, corrected**: any result with text (strings and arrays too, so failed calls count), not only Bash and Grep; Grep in file-list mode and Glob make nothing; the relabel is per session and can fold the heartbeat into a neighbour (sections 5, 7.3, 11). |
| User prompt: app heartbeat with `ai_prompt_length` | `claudePromptLength`, `claudeAppHeartbeat` | **Verified, corrected**: tag blocks are stripped and a prompt that is only tags counts 0; in a session with files it is then relabelled as a `file` heartbeat (sections 6, 11). |
| Subagent prompt: length 0 (`claude.go:1356`) | `claudePromptLength` | **Verified.** |
| Tool calls inside a subagent: almost none, because `toolUseResult` is required | `claudeFileHeartbeat` 993, `appLineChanges` 1280 | **Code verified.** The 97.5 percent and 91 percent rates are from a simulation (12.6). |
| The parent's Agent tool result: none (`isAgenticOnly`, `claude.go:1307`) | `isAgenticOnly` | **Verified**, with the key list of 7.3. |
| Hackatime counts `ai coding` by default; excluded only with `no_ai_coding=true` | not in these files | Traced in architecture.md 7.2 (T016b). |
| Claude Desktop runs the hooks like the CLI; `entrypoint` is ignored | `claudeLogLine` 99 has no `entrypoint` field | **Verified** that the parser ignores it. That the Desktop app runs the hooks is not in these files. |
| Signature depends on the parser version | `runs.jsonl` stores the wakatime-cli version | Not code; a decision of the dataset. |

## 14. What the transcript predictor has to do (T029 to T032)

The rules above, as a checklist for `transcripts/`. Anything marked "assume" depends on section 12.

- **Reader (T029):** one JSON object per line, empty lines skipped, bad lines counted, fields decoded independently. Walk `projects/**/*.jsonl` including `subagents/`. Keep `timestamp`, `sessionId`, `version`, `cwd`, `type`, `isSidechain`, `message.{id, role, model, effort, usage, content}` and `toolUseResult` in all three of its shapes (object, string, array). Ignore the rest.
- **Per transcript state (T030):** section 4's table, with `sessionID` defaulting to the file stem, and the token bookkeeping of section 8.
- **File heartbeats (T030):** section 7.1 in order, with `countStringLines` (one plus the newlines), the task output file filter, and `bashEditDiff` files (7.2).
- **Prompts and app heartbeats (T030, T031):** section 6 for the length, 7.3 for whether a result makes an app heartbeat, `isAgenticOnly`'s key list, strings and arrays counted. Sidechain lines are prompt length 0 (T031).
- **The relabel (T031):** section 11, per session, over the concatenation of the transcripts in walk order, with the merge rule and the 60 s window. Assume it applies in sync-only mode.
- **Out of scope for a prediction, say so in its output:** the cutoff and checkpoints (assume the first sync reads everything), the 10 MiB tail, the plugin's 60 s gate (it changes when a sync happens, not what a sync finds), exclusions, and the server's own dedupe.
- **Tests:** one golden per rule, built from synthetic transcripts that follow these shapes, and say in the fixture README that the tool result shapes are as the parser reads them, not captured.
