"""The lines of a Claude Code transcript, as wakatime-cli's Claude parser decodes them.

Field names and shapes are those of `claudeLogLine`, `claudeMessage`, `claudeUsage`,
`toolUseResult` and their helpers in pkg/ai/claude.go (wakatime-cli v2.28.4, vendor-src/), and
docs/claude-parser-rules.md section 14 says which fields the predictor keeps. Only those fields
are modelled; any other key of a line is ignored. The shapes are as the parser reads them and not
as Claude Code writes them, which is closed (rules section 12.2, item 1).

`toolUseResult` has three shapes, an object, a string or an array, and `ToolUseResult` holds
whichever one the line had. A string is what Claude logs for a failed or rejected tool call.
"""

import re
from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    model_validator,
)

from heartline.transcripts.lenient import Lenient

# RFC 3339, which is what Go's `time.Time` reads: a `T`, an optional fraction, and `Z` or an offset.
RFC3339 = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})", re.ASCII
)
NANOSECOND_DIGITS = 9


def parse_timestamp(value: Any) -> float:
    """Epoch seconds as the parser stamps a heartbeat: whole seconds plus nanoseconds over 1e9.

    Raises ValueError for anything that is not an RFC 3339 string, as Go's decoder does, and the
    caller leaves the line without a time.
    """
    found = RFC3339.fullmatch(value) if isinstance(value, str) else None
    if not found:
        raise ValueError("not an RFC 3339 time")
    *parts, fraction, zone = found.groups()
    try:
        moment = datetime(*map(int, parts), tzinfo=UTC)
    except ValueError:  # a day or an hour that does not exist
        raise ValueError("not an RFC 3339 time") from None
    offset = 0 if zone == "Z" else _offset_seconds(zone)
    nanoseconds = int((fraction or "").ljust(NANOSECOND_DIGITS, "0")[:NANOSECOND_DIGITS])
    return int(moment.timestamp()) - offset + nanoseconds / 1e9


def _offset_seconds(zone: str) -> int:
    sign = -1 if zone[0] == "-" else 1
    hours, minutes = int(zone[1:3]), int(zone[4:6])
    return sign * (hours * 3600 + minutes * 60)


def content_value(value: Any) -> str | list | None:
    """`contentValue`: a string or an array, and anything else is as if the key was not there."""
    return value if isinstance(value, str | list) else None


# A value that is a string or an array (`content`, `stdout`, `stderr`, `result`, `codeText`).
ContentValue = Annotated[str | list[Any] | None, BeforeValidator(content_value)]


class Usage(Lenient):
    input_tokens: StrictInt | None = None
    cache_creation_input_tokens: StrictInt | None = None
    cache_read_input_tokens: StrictInt | None = None
    output_tokens: StrictInt | None = None
    total_tokens: StrictInt | None = None


class Content(BaseModel):
    """One block of a message: its `type` and, for a text block, its `text`."""

    type: str = ""
    text: str = ""


def content_list(value: Any) -> list[Content]:
    """`claudeMessageContentList`: a list of blocks (a bare string in it is a text block, an entry
    that is neither a string nor an object is dropped), or one string, which is one text block."""
    if value is None:
        return []
    if isinstance(value, str):
        return [Content(type="text", text=value)]
    if isinstance(value, list):
        return [block for item in value if (block := _block(item)) is not None]
    raise ValueError("unsupported message content type")


def _block(item: Any) -> Content | None:
    if isinstance(item, str):
        return Content(type="text", text=item)
    if isinstance(item, dict):
        kind, text = item.get("type"), item.get("text")
        return Content(
            type=kind if isinstance(kind, str) else "", text=text if isinstance(text, str) else ""
        )
    return None


class Message(Lenient):
    id: StrictStr | None = None
    role: StrictStr | None = None
    model: StrictStr | None = None
    effort: StrictStr | None = None
    usage: Usage | None = None
    content: Annotated[list[Content], BeforeValidator(content_list)] = Field(default_factory=list)


class Hunk(Lenient):
    """One hunk of a patch: the lines it adds to the file and the lines it removes."""

    new_lines: StrictInt = Field(0, alias="newLines")
    old_lines: StrictInt = Field(0, alias="oldLines")


class BashEditFile(Lenient):
    file_path: StrictStr = Field("", alias="filePath")
    hunks: list[Hunk] = Field(default_factory=list)


class BashEditDiff(Lenient):
    files: list[BashEditFile] = Field(default_factory=list)


class ResultFile(Lenient):
    content: ContentValue = None
    file_path: StrictStr | None = Field(None, alias="filePath")


class ToolResultObject(Lenient):
    """A `toolUseResult` that is an object. `present_keys` is every key it had, whether modelled or
    not, which `isAgenticOnly` needs (rules section 7.3)."""

    type: StrictStr | None = None
    file: ResultFile | None = None
    content: ContentValue = None
    stdout: ContentValue = None
    stderr: ContentValue = None
    result: ContentValue = None
    code_text: ContentValue = Field(None, alias="codeText")
    file_path: StrictStr | None = Field(None, alias="filePath")
    original_file: StrictStr | None = Field(None, alias="originalFile")
    old_string: StrictStr | None = Field(None, alias="oldString")
    new_string: StrictStr | None = Field(None, alias="newString")
    structured_patch: list[Hunk] | None = Field(None, alias="structuredPatch")
    bash_edit_diff: BashEditDiff | None = Field(None, alias="bashEditDiff")
    present_keys: frozenset[str] = Field(default=frozenset(), exclude=True)


class ToolUseResult(BaseModel):
    """Whichever shape the line's `toolUseResult` had: one of the three is set, the others None."""

    object: ToolResultObject | None = None
    string: str | None = None
    array: list[Any] | None = None

    @model_validator(mode="before")
    @classmethod
    def _by_shape(cls, value: Any) -> Any:
        if isinstance(value, cls):
            return value
        if isinstance(value, dict):
            return {"object": value}
        if isinstance(value, str):
            return {"string": value}
        if isinstance(value, list):
            return {"array": value}
        raise ValueError("a toolUseResult is an object, a string or an array")


class LogLine(Lenient):
    """One line of a transcript. `line_number` is where the reader found it, counting from 1."""

    timestamp: Annotated[float | None, BeforeValidator(parse_timestamp)] = None
    session_id: StrictStr | None = Field(None, alias="sessionId")
    version: StrictStr | None = None
    tool_use_result: ToolUseResult | None = Field(None, alias="toolUseResult")
    usage: Usage | None = None
    message: Message | None = None
    is_sidechain: StrictBool | None = Field(None, alias="isSidechain")
    prompt_id: StrictStr | None = Field(None, alias="promptId")
    type: StrictStr | None = None
    cwd: StrictStr | None = None
    line_number: int = Field(0, exclude=True)
