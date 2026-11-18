"""Predict the heartbeats wakatime-cli makes from one Claude Code transcript (backlog T030).

A port of `parseTranscriptWithPrefix`, `claudeHeartbeats`, `claudeAppHeartbeat`,
`claudeFileHeartbeat`, `claudeTokenCounts` and the helpers under them in wakatime-cli's
pkg/ai/claude.go (v2.28.4, vendor-src/), by the rules of docs/claude-parser-rules.md sections 4 to
9. What it makes is what the parser emits before the rewriting step: no relabel of app heartbeats
as file heartbeats and no merge of neighbours (T031), no user agent or model token (backlog T030a),
no subscription plan. It assumes the first sync reads everything (rules section 14): the cutoff,
the checkpoints and the 10 MiB tail are not modelled.

Where Go sees a field with an unexpected shape as a non-nil empty pointer the reader leaves it
None, which only matters for a malformed `toolUseResult` and is not modelled either.
"""

import ntpath
import posixpath
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from heartline.transcripts.counting import (
    content_value_lines,
    count_string_lines,
    go_strip,
    prompt_text_length,
)
from heartline.transcripts.lines import Hunk, LogLine, ToolResultObject, ToolUseResult
from heartline.transcripts.useragent import claude_user_agent, first_claude_version, plugin_string

CATEGORY = "ai coding"
FILE = "file"
APP = "app"
PARSER_NAME = "Claude"

# `claudeTaskOutputPathPattern`: a sub-agent's task output file, which makes no heartbeat.
TASK_OUTPUT_PATH = re.compile(r"(?:^|/)claude-\d+/(?:[^/]+/)+tasks/[^/]+\.output$")
# The keys of the results of the Agent and Task tools, web search and task bookkeeping.
AGENTIC_KEYS = frozenset(
    {
        "agentId",
        "agentType",
        "matches",
        "query",
        "results",
        "statusChange",
        "task",
        "taskId",
        "total_deferred_tools",
        "updatedFields",
        "verificationNudgeNeeded",
    }
)


@dataclass(frozen=True)
class Predicted:
    """A heartbeat the parser emits, with the transcript context the user agent is built from.

    A zero token count or prompt length is a heartbeat with none: `omitempty` leaves it out of the
    payload. `ai_line_changes` is None on an app heartbeat and a number (0 included) on a file one.
    """

    time: float
    entity: str
    entity_type: str  # `file` or `app`
    is_write: bool
    ai_line_changes: int | None
    ai_prompt_length: int
    ai_input_tokens: int
    ai_cached_input_tokens: int
    ai_output_tokens: int
    ai_session: str
    is_unsaved_entity: bool
    project_path: str  # the folder the parser hands wakatime-cli, "" for none
    claude_version: str
    model: str
    effort: str
    ide_session: bool
    user_agent: str  # as the parser sets it, before wakatime-cli adds its own header (useragent.py)


@dataclass
class Tokens:
    """`heartbeat.AITokens`: the running totals and the totals at the last heartbeat."""

    current_input: int = 0
    current_cached: int = 0
    current_output: int = 0
    last_input: int = 0
    last_cached: int = 0
    last_output: int = 0

    def delta(self) -> tuple[int, int, int]:
        """Input, cached input and output since the last heartbeat, each clipped at 0."""
        return (
            max(self.current_input - self.last_input, 0),
            max(self.current_cached - self.last_cached, 0),
            max(self.current_output - self.last_output, 0),
        )

    def has_delta(self) -> bool:
        return any(count > 0 for count in self.delta())

    def advance(self) -> None:
        self.last_input, self.last_cached, self.last_output = (
            self.current_input,
            self.current_cached,
            self.current_output,
        )


@dataclass
class State:
    """What `parseTranscriptWithPrefix` carries from line to line (rules section 4)."""

    entity: str  # the session entity, for app heartbeats
    session_id: str
    plugin: str  # the `--plugin` string of the sync, which the user agent is built on
    version: str = ""
    model: str = ""
    effort: str = ""
    cwd: str = ""
    cwd_from_transcript: bool = False
    ide_session: bool = False
    tokens: Tokens = field(default_factory=Tokens)
    last_message_id: str = ""  # `claudeLastMessage`: the message whose tokens were counted last
    last_message: tuple[int, int, int] = (0, 0, 0)


def predict_transcript(
    path: Path, lines: Iterable[LogLine], plugin: str | None = None
) -> list[Predicted]:
    """The heartbeats of one transcript, in line order. `lines` are the file's decoded lines.

    `plugin` is the `--plugin` string the hook passed: by default the plugin's own, with the first
    Claude version found in the transcript's first 20 lines (useragent.py).
    """
    lines = list(lines)
    if plugin is None:
        plugin = plugin_string(first_claude_version(lines))
    state = State(app_entity(path), path.stem, plugin)
    predicted: list[Predicted] = []
    for line in lines:
        _carry(state, line)
        if line.timestamp is None:
            continue
        made = _heartbeats(line, state)
        if made or _advances_on_noop(line.tool_use_result):
            state.tokens.advance()
        predicted.extend(made)
    return predicted


def _carry(state: State, line: LogLine) -> None:
    """Update the context from a line, whether or not it yields a heartbeat."""
    state.version = line.version or state.version
    if line.message is not None:
        state.model = line.message.model or state.model
        state.effort = line.message.effort or state.effort
    state.session_id = line.session_id or state.session_id
    if cwd := project_path(line, not state.cwd_from_transcript):
        state.cwd = cwd
        state.cwd_from_transcript = bool(line.cwd)
    state.ide_session = state.ide_session or has_ide_context(line)
    _count_tokens(state, line)


def _advances_on_noop(result: ToolUseResult | None) -> bool:
    """`shouldAdvanceTokensForNoopToolResult`: a result that is an object or an array and made no
    heartbeat still takes the tokens, so they are not charged to a later heartbeat."""
    return result is not None and result.string is None


# --- tokens -----------------------------------------------------------------------------------


def _count_tokens(state: State, line: LogLine) -> None:
    """`claudeTokenCounts`: a message's usage adds to the running totals, or replaces its own
    earlier share when the message id repeats (streaming). A line with only a top-level usage
    replaces the totals."""
    tokens = state.tokens
    if line.message is not None and line.message.usage is not None:
        usage = line.message.usage
        given = (
            _clip(usage.input_tokens) + _clip(usage.cache_creation_input_tokens),
            _clip(usage.cache_read_input_tokens),
            _output_of(usage.output_tokens, usage.total_tokens),
        )
        again = bool(line.message.id) and line.message.id == state.last_message_id
        before = state.last_message if again else (0, 0, 0)
        tokens.current_input += given[0] - before[0]
        tokens.current_cached += given[1] - before[1]
        tokens.current_output += given[2] - before[2]
        state.last_message_id = line.message.id or ""
        state.last_message = given
    elif line.usage is not None:
        usage = line.usage
        if usage.input_tokens is not None or usage.cache_creation_input_tokens is not None:
            tokens.current_input = _clip(usage.input_tokens) + _clip(
                usage.cache_creation_input_tokens
            )
        if usage.cache_read_input_tokens is not None:
            tokens.current_cached = _clip(usage.cache_read_input_tokens)
        if usage.output_tokens is not None or usage.total_tokens is not None:
            tokens.current_output = _output_of(usage.output_tokens, usage.total_tokens)


def _clip(count: int | None) -> int:
    """`claudeTokenValue`: a missing or negative count is 0."""
    return 0 if count is None or count < 0 else count


def _output_of(output: int | None, total: int | None) -> int:
    """The output tokens, or the total when there is no output count. Unlike the input counts a
    negative number is not clipped here, only later in the delta."""
    if output is not None:
        return output
    return 0 if total is None else total


# --- the heartbeats of one line ---------------------------------------------------------------


def _heartbeats(line: LogLine, state: State) -> list[Predicted]:
    """`claudeHeartbeats`: an app heartbeat, a file heartbeat and one per file of a bash edit diff.
    The first of them takes the token growth since the last heartbeat."""
    made: list[Predicted] = []
    delta = state.tokens.delta() if state.tokens.has_delta() else None
    app = _app_heartbeat(line, state, delta)
    if app is not None:
        made.append(app)
        delta = None
    file = _file_heartbeat(line, state, delta)
    if file is not None:
        made.append(file)
        delta = None
    result = line.tool_use_result.object if line.tool_use_result else None
    if result is None or result.bash_edit_diff is None:
        return made
    for edited in result.bash_edit_diff.files:
        if not edited.file_path or not edited.hunks or is_task_output_path(edited.file_path):
            continue
        made.append(
            _predicted(
                line,
                state,
                edited.file_path,
                FILE,
                is_write=True,
                line_changes=patch_line_changes(edited.hunks),
                tokens=delta,
                project=state.cwd if state.cwd_from_transcript else "",
            )
        )
        delta = None
    return made


def _app_heartbeat(
    line: LogLine, state: State, tokens: tuple[int, int, int] | None
) -> Predicted | None:
    changes = app_line_changes(line.tool_use_result)
    length = prompt_length_of(line)
    if changes == 0 and length == 0:
        return None
    return _predicted(
        line,
        state,
        state.entity,
        APP,
        is_write=False,
        prompt=length,
        tokens=tokens,
        project=state.cwd,
    )


def _file_heartbeat(
    line: LogLine, state: State, tokens: tuple[int, int, int] | None
) -> Predicted | None:
    result = line.tool_use_result.object if line.tool_use_result else None
    if result is None:
        return None
    path = file_path_of(result)
    if not path or is_task_output_path(path):
        return None
    return _predicted(
        line,
        state,
        path,
        FILE,
        is_write=is_write(result),
        line_changes=line_changes(result),
        tokens=tokens,
        project=state.cwd if state.cwd_from_transcript else "",
        unsaved=result.type == "delete",
    )


def _predicted(
    line: LogLine,
    state: State,
    entity: str,
    entity_type: str,
    *,
    is_write: bool,
    project: str,
    line_changes: int | None = None,
    prompt: int = 0,
    tokens: tuple[int, int, int] | None = None,
    unsaved: bool = False,
) -> Predicted:
    assert line.timestamp is not None  # a line without a time makes no heartbeat
    given_input, given_cached, given_output = tokens or (0, 0, 0)
    return Predicted(
        time=line.timestamp,
        entity=entity,
        entity_type=entity_type,
        is_write=is_write,
        ai_line_changes=line_changes,
        ai_prompt_length=prompt,
        ai_input_tokens=given_input,
        ai_cached_input_tokens=given_cached,
        ai_output_tokens=given_output,
        ai_session=state.session_id,
        is_unsaved_entity=unsaved,
        project_path=project,
        claude_version=state.version,
        model=state.model,
        effort=state.effort,
        ide_session=state.ide_session,
        user_agent=claude_user_agent(state.model, state.effort, state.version, state.plugin),
    )


# --- what a tool result says ------------------------------------------------------------------


def file_path_of(result: ToolResultObject) -> str:
    """`getFilePath`: `filePath`, even when empty, else `file.filePath`, else nothing."""
    if result.file_path is not None:
        return result.file_path
    if result.file is not None and result.file.file_path is not None:
        return result.file.file_path
    return ""


def is_task_output_path(path: str) -> bool:
    """`isClaudeTaskOutputFilePath`: backslashes are read as slashes."""
    return bool(path) and TASK_OUTPUT_PATH.search(path.replace("\\", "/")) is not None


def patch_line_changes(hunks: list[Hunk]) -> int:
    """`claudePatchLineChanges`: the lines the hunks add less the lines they remove."""
    return sum(hunk.new_lines - hunk.old_lines for hunk in hunks)


def line_changes(result: ToolResultObject) -> int:
    """`lineChanges`, the first of these that applies (rules section 7.1). A Read result keeps its
    text under `file.content`, which is not counted, so it has 0."""
    if result.structured_patch:
        return patch_line_changes(result.structured_patch)
    if result.new_string is not None:
        new = count_string_lines(result.new_string)
        return new if result.old_string is None else new - count_string_lines(result.old_string)
    if result.original_file:
        return 0
    return content_value_lines(result.content)


def is_write(result: ToolResultObject) -> bool:
    """`isWrite`: a patch, a `create`, `update` or `delete` type, or an old or new string; not a
    result that carries the original file; otherwise whether there is top-level content."""
    if result.structured_patch:
        return True
    if result.type in ("create", "update", "delete"):
        return True
    if result.new_string is not None or result.old_string is not None:
        return True
    if result.original_file:
        return False
    return content_value_lines(result.content) != 0


def app_line_changes(result: ToolUseResult | None) -> int:
    """`appLineChanges`: only whether this is 0 matters, since an app heartbeat has no line
    changes. A non-blank string or an array counts its lines, and an object counts the text it
    carries unless it names a file or is agentic only (rules section 7.3)."""
    if result is None:
        return 0
    if result.string is not None and go_strip(result.string):
        return count_string_lines(result.string)
    if result.array is not None:
        return content_value_lines(result.array)
    if result.object is None or is_agentic_only(result.object) or file_path_of(result.object):
        return 0
    return object_text_lines(result.object)


def is_agentic_only(result: ToolResultObject) -> bool:
    """`isAgenticOnly`: none of the keys of a file, a patch or a command result, and one of the
    keys of an Agent, Task, search or bookkeeping result."""
    if any(
        value is not None
        for value in (
            result.type,
            result.file,
            result.file_path,
            result.original_file,
            result.old_string,
            result.new_string,
            result.structured_patch,
            result.stdout,
            result.stderr,
            result.result,
            result.code_text,
        )
    ):
        return False
    return not AGENTIC_KEYS.isdisjoint(result.present_keys)


def object_text_lines(result: ToolResultObject) -> int:
    """The lines of the text a result object carries: content, stdout, stderr, result, codeText
    and file.content. A present but empty string is one line."""
    values = [result.content, result.stdout, result.stderr, result.result, result.code_text]
    if result.file is not None:
        values.append(result.file.content)
    return sum(content_value_lines(value) for value in values)


# --- prompts, context and paths ---------------------------------------------------------------


def prompt_length_of(line: LogLine) -> int:
    """`claudePromptLength`: the characters of a user's text blocks without their leading tag
    blocks. A subagent's lines (sidechain) have none, and neither does a line that is not a
    user message."""
    if line.is_sidechain:
        return 0
    if line.type != "user" or line.message is None:
        return 0
    if (line.message.role or "").casefold() != "user":
        return 0
    return sum(
        prompt_text_length(block.text) for block in line.message.content if block.type == "text"
    )


def has_ide_context(line: LogLine) -> bool:
    """`claudeHasIDEContext`: a text block that mentions `<ide_`."""
    return line.message is not None and any(
        block.type == "text" and "<ide_" in block.text for block in line.message.content
    )


def project_path(line: LogLine, fall_back_to_file_path: bool) -> str:
    """`projectPath`: the line's `cwd`, else (until a line has given one) the folder of the file
    the line's result names, the first file of a bash edit diff if it names none."""
    if line.cwd:
        return line.cwd
    result = line.tool_use_result.object if line.tool_use_result else None
    if not fall_back_to_file_path or result is None:
        return ""
    path = file_path_of(result)
    if not path and result.bash_edit_diff is not None:
        path = next(
            (
                edited.file_path
                for edited in result.bash_edit_diff.files
                if edited.file_path and not is_task_output_path(edited.file_path)
            ),
            "",
        )
    if not path or is_task_output_path(path):
        return ""
    return go_dir(path)


def go_dir(path: str) -> str:
    """`filepath.Dir`, for the path style the path is written in."""
    module = ntpath if re.match(r"[A-Za-z]:[\\/]", path) or "\\" in path else posixpath
    return module.normpath(module.dirname(path)) if module.dirname(path) else "."


def app_entity(path: Path) -> str:
    """`appHeartbeatEntity("Claude", path)`: `Claude <file name without its extension>`, or just
    `Claude` when nothing is left or the name is `claude`."""
    base = path.name
    dot = base.rfind(".")
    stem = base if dot == -1 else base[:dot]  # filepath.Ext starts at the last dot
    if not stem or stem.casefold() == PARSER_NAME.casefold():
        return PARSER_NAME
    return f"{PARSER_NAME} {stem}"
