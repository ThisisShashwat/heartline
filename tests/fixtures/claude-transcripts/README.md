# Claude Code transcripts (synthetic)

Everything here is made up. No file is a real Claude Code transcript, and none was copied from one. The lines are shaped from what wakatime-cli's Claude parser reads (`claudeLogLine`, `claudeMessage`, `toolUseResult` in `pkg/ai/claude.go`, wakatime-cli v2.28.4, vendored in `vendor-src/`) as set out in [docs/claude-parser-rules.md](../../../docs/claude-parser-rules.md). The shapes of the tool results (Read, Edit, Write, Bash, an MCP array, an Agent result) are **the shapes the parser expects, not captured from Claude Code**: that is unverified (rules section 12.2, item 1). A real transcript from `~/.claude/projects` is the check.

```
projects/
  -home-demo-app/
    0a1b2c3d-...-000000000001.jsonl              the main session, 15 lines (below)
    0a1b2c3d-...-000000000001.jsonl.wakatime     the plugin's state file (`lastHeartbeatAt`), not a transcript
    0a1b2c3d-...-000000000001/subagents/
      agent-a1b2c3.jsonl                         a subagent transcript, 4 lines, all sidechain
  -home-demo-odd/
    00000000-...-0000000000aa.jsonl              lines that are empty, malformed or oddly shaped
```

## The main session

| Line | What it is |
|---|---|
| 1 | A user prompt, `content` a string. |
| 2, 4, 6, 8, 9 | Assistant lines with `usage` and a `tool_use` block. Lines 8 and 9 are the same message id (`msg_04`) logged twice as it streamed, the second with more output tokens. |
| 3 | A Read result: `toolUseResult.file.{filePath, content}`. |
| 5 | An Edit result: `filePath`, `oldString`, `newString`, `originalFile`, `structuredPatch` with one hunk (1 line becomes 6). |
| 7 | A Write result: `type: "create"`, `filePath`, `content`, an empty `structuredPatch`, `originalFile: null`. |
| 10 | A Bash result: `stdout`, `stderr`. |
| 11 | A `toolUseResult` that is a string (what a failed tool call logs). |
| 12 | A `toolUseResult` that is an array of text items (an MCP tool). |
| 13 | An Agent result: only keys of the "agentic only" kind (`agentId`, `agentType`, `status`, `prompt`, `totalDurationMs`) and `content`. |
| 14 | A line of type `summary`, with no timestamp. |
| 15 | A line of type `system` with keys the reader does not model (`newThing`). |

Timestamps run from 2023-11-14T09:00:00Z, with milliseconds on some so the fraction is exercised.

## The subagent file

Four lines with `isSidechain: true` and an `agentId`. The tool result line has **no `toolUseResult`**, as the rules say is the usual case for a subagent (the 97.5 percent figure in hackatime-tracking.md is a simulation that is not in this repo). That the lines carry the parent's `sessionId` is an assumption: whether a subagent's lines do is Claude Code's choice (rules section 12.2, item 4).

## The odd lines

| Line | What it is | The reader should |
|---|---|---|
| 1 | Well formed. | Keep it. |
| 2 | Empty. | Skip it, and count it. |
| 3 | `this line is not json` | Count it as malformed. |
| 4 | `timestamp` is the number 12345. | Keep the line without a time. |
| 5 | `[1, 2, 3]`, valid JSON but not an object. | Count it as malformed. |
| 6 | `content` is the number 42, and the time has an offset (`+05:30`). | Keep the line, with no content blocks and the time converted. |
| 7 | `timestamp` is `"yesterday"`, `usage.input_tokens` is `"many"` and `usage.output_tokens` is 7. | Keep the line without a time, and the usage with only the output tokens. |
| 8 | `message` is a string, `cwd` a list, `isSidechain` a string, plus a key nobody models. | Keep the line with its time, and without the three fields that have the wrong shape. |
