"""The decoders behind a transcript line: its time, content blocks and tool result shapes."""

import pytest
from pydantic import ValidationError

from heartline.transcripts.lines import (
    Content,
    LogLine,
    Message,
    ToolResultObject,
    ToolUseResult,
    content_list,
    content_value,
    parse_timestamp,
)

START = 1_699_952_400  # 2023-11-14T09:00:00Z


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2023-11-14T09:00:00Z", START),
        ("2023-11-14T09:00:00.5Z", START + 0.5),
        ("2023-11-14T09:00:00.123456789Z", START + 123_456_789 / 1e9),
        ("2023-11-14T09:00:00.1234567891Z", START + 123_456_789 / 1e9),  # a tenth digit is cut
        ("2023-11-14T09:00:00+00:00", START),
        ("2023-11-14T14:30:00+05:30", START),
        ("2023-11-14T01:00:00-08:00", START),
        ("2023-11-14T09:00:00.25-08:00", START + 8 * 3600 + 0.25),
        ("1970-01-01T00:00:00Z", 0),
        ("2038-01-19T03:14:08Z", 2**31),
    ],
)
def test_a_timestamp_is_whole_seconds_plus_nanoseconds_over_a_billion(text, expected):
    assert parse_timestamp(text) == expected


@pytest.mark.parametrize(
    "value",
    [
        "2023-11-14 09:00:00Z",  # a space for the T
        "2023-11-14T09:00:00",  # no zone
        "2023-11-14T09:00:00+0530",  # an offset without its colon
        "2023-02-30T00:00:00Z",  # a day that does not exist
        "2023-11-14T25:00:00Z",
        "yesterday",
        "",
        12345,
        1699952400.5,
        None,
        ["2023-11-14T09:00:00Z"],
    ],
)
def test_anything_but_an_rfc_3339_string_is_refused(value):
    with pytest.raises(ValueError, match="RFC 3339"):
        parse_timestamp(value)


def test_a_content_that_is_a_string_is_one_text_block():
    assert content_list("hello") == [Content(type="text", text="hello")]


def test_a_content_list_keeps_strings_and_objects_and_drops_the_rest():
    blocks = content_list(
        [
            "bare",
            {"type": "text", "text": "in an object"},
            {"type": "tool_result", "content": "not text"},
            {"type": 5, "text": ["x"]},
            7,
            None,
            ["nested"],
        ]
    )
    assert blocks == [
        Content(type="text", text="bare"),
        Content(type="text", text="in an object"),
        Content(type="tool_result", text=""),
        Content(type="", text=""),
    ]


def test_no_content_is_an_empty_list_and_a_number_is_refused():
    assert content_list(None) == []
    with pytest.raises(ValueError, match="unsupported message content type"):
        content_list(42)


def test_a_content_value_is_a_string_or_an_array_and_anything_else_is_nothing():
    assert content_value("text") == "text"
    assert content_value("") == ""  # present and empty is not None
    assert content_value([1, "a"]) == [1, "a"]
    assert [content_value(x) for x in (None, 5, 1.5, True, {"a": 1})] == [None] * 5


def test_a_tool_use_result_is_whichever_shape_the_line_had():
    assert ToolUseResult.model_validate({"filePath": "/a"}).object.file_path == "/a"
    assert ToolUseResult.model_validate("Error").string == "Error"
    assert ToolUseResult.model_validate([{"text": "x"}]).array == [{"text": "x"}]
    for refused in (5, True, 1.5):
        with pytest.raises(ValidationError):
            ToolUseResult.model_validate(refused)


def test_a_line_with_a_tool_use_result_of_a_refused_shape_loses_only_that_field():
    line = LogLine.model_validate({"type": "user", "toolUseResult": 5, "cwd": "/x"})
    assert (line.tool_use_result, line.type, line.cwd) == (None, "user", "/x")


def test_a_null_tool_use_result_is_none():
    assert LogLine.model_validate({"toolUseResult": None}).tool_use_result is None


def test_names_can_be_given_by_alias_or_by_python_name():
    by_alias = LogLine.model_validate({"sessionId": "s", "isSidechain": True})
    by_name = LogLine(session_id="s", is_sidechain=True)
    assert by_alias == by_name


def test_a_count_must_be_a_json_integer():
    # Go decodes into `*int`: 5.0 and "5" and true are refused, a plain 5 and null are not.
    for refused in (5.0, "5", True):
        message = Message.model_validate({"usage": {"input_tokens": refused, "output_tokens": 3}})
        assert (message.usage.input_tokens, message.usage.output_tokens) == (None, 3)
    kept = Message.model_validate({"usage": {"input_tokens": 5, "output_tokens": None}})
    assert (kept.usage.input_tokens, kept.usage.output_tokens) == (5, None)


def test_a_string_where_the_parser_wants_a_string_must_be_one():
    line = LogLine.model_validate({"type": 7, "cwd": None, "version": "2.0.1"})
    assert (line.type, line.cwd, line.version) == (None, None, "2.0.1")


def test_the_keys_of_a_result_object_are_recorded_even_when_a_field_is_refused():
    result = ToolResultObject.model_validate({"filePath": 5, "agentId": "x", "stdout": {"a": 1}})
    assert result.file_path is None
    assert result.stdout is None  # an object is neither a string nor an array
    assert result.present_keys == {"filePath", "agentId", "stdout"}
