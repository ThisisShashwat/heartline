"""The transcript reader on the synthetic tree of tests/fixtures/claude-transcripts/.

Its README says what each line is, and that the tool result shapes are as the parser reads them.
"""

import os
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.transcripts.claude import (
    Malformed,
    parse_lines,
    read_lines,
    read_transcript,
    session_id_of,
    walk,
)
from heartline.transcripts.lines import Content, LogLine

ROOT = Path(__file__).parents[1] / "fixtures" / "claude-transcripts" / "projects"
APP = ROOT / "-home-demo-app"
SESSION = "0a1b2c3d-0000-4000-8000-000000000001"
MAIN = APP / f"{SESSION}.jsonl"
SUBAGENT = APP / SESSION / "subagents" / "agent-a1b2c3.jsonl"
ODD = ROOT / "-home-demo-odd" / "00000000-0000-4000-8000-0000000000aa.jsonl"
START = 1_699_952_400  # 2023-11-14T09:00:00Z


def lines_of(path):
    return list(read_transcript(path).lines)


def tool_result(line):
    return line.tool_use_result


# --- walking --------------------------------------------------------------------------------


def test_the_walk_finds_every_jsonl_and_nothing_else():
    assert [path.relative_to(ROOT).as_posix() for path in walk(ROOT)] == [
        f"-home-demo-app/{SESSION}/subagents/agent-a1b2c3.jsonl",
        f"-home-demo-app/{SESSION}.jsonl",
        "-home-demo-odd/00000000-0000-4000-8000-0000000000aa.jsonl",
    ]


def test_a_sessions_directory_comes_before_its_file_as_filepath_walkdir_visits_them():
    # `<session>` sorts before `<session>.jsonl`, so the subagents are walked first. The relabel of
    # the predictor runs over the transcripts in this order.
    paths = list(walk(APP))
    assert paths.index(SUBAGENT) < paths.index(MAIN)


def test_a_state_file_is_not_a_transcript():
    assert not any(path.name.endswith(".wakatime") for path in walk(ROOT))


def test_entries_are_visited_in_lexical_order_at_every_depth(tmp_path):
    for name in ["b/y.jsonl", "b/x.jsonl", "a.jsonl", "a/z.jsonl", "c.txt", "B.jsonl"]:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("")
    # Byte order: "B.jsonl" < "a" < "a.jsonl" < "b", and a directory is entered where it sorts.
    assert [path.relative_to(tmp_path).as_posix() for path in walk(tmp_path)] == [
        "B.jsonl",
        "a/z.jsonl",
        "a.jsonl",
        "b/x.jsonl",
        "b/y.jsonl",
    ]


def test_an_empty_directory_has_no_transcripts(tmp_path):
    assert list(walk(tmp_path)) == []


def test_a_missing_root_and_a_file_for_a_root_are_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        list(walk(tmp_path / "nowhere"))
    (tmp_path / "file.jsonl").write_text("")
    with pytest.raises(NotADirectoryError):
        list(walk(tmp_path / "file.jsonl"))


@pytest.mark.skipif(os.name == "nt", reason="creating a symlink needs a privilege on Windows")
def test_a_symlinked_root_is_followed(tmp_path):
    link = tmp_path / "projects"
    link.symlink_to(ROOT, target_is_directory=True)
    assert len(list(walk(link))) == 3


def test_the_session_id_of_a_path_is_its_file_name_without_the_extension():
    assert session_id_of(MAIN) == SESSION
    assert session_id_of(SUBAGENT) == "agent-a1b2c3"


# --- each kind of line ----------------------------------------------------------------------


def test_the_main_session_has_fifteen_lines_in_order():
    transcript = read_transcript(MAIN)
    assert (len(transcript.lines), len(transcript.malformed), transcript.empty) == (15, 0, 0)
    assert [line.line_number for line in transcript.lines] == list(range(1, 16))
    assert transcript.session_id == SESSION


def test_a_prompt_has_a_string_content_that_is_one_text_block():
    first = lines_of(MAIN)[0]
    assert (first.type, first.is_sidechain, first.session_id) == ("user", False, SESSION)
    assert (first.version, first.cwd, first.prompt_id) == ("2.0.1", "/home/demo/app", "prompt-1")
    assert first.timestamp == START
    assert first.message.role == "user"
    assert first.message.content == [Content(type="text", text="Add a health endpoint to the app")]


def test_an_assistant_line_has_the_model_the_usage_and_its_blocks():
    second = lines_of(MAIN)[1]
    assert (second.type, second.message.id, second.message.model) == (
        "assistant",
        "msg_01",
        "claude-sonnet-4-5",
    )
    usage = second.message.usage
    assert (usage.input_tokens, usage.cache_creation_input_tokens) == (120, 30)
    assert (usage.cache_read_input_tokens, usage.output_tokens, usage.total_tokens) == (
        400,
        60,
        None,
    )
    assert [block.type for block in second.message.content] == ["text", "tool_use"]
    assert second.message.content[0].text == "I will read the app first."
    assert second.timestamp == START + 4.5


def test_a_tool_result_block_has_a_type_and_no_text():
    third = lines_of(MAIN)[2]
    assert third.message.content == [Content(type="tool_result", text="")]


def test_a_read_result_is_an_object_with_a_file():
    result = tool_result(lines_of(MAIN)[2])
    assert (result.string, result.array) == (None, None)
    read = result.object
    assert (read.type, read.file.file_path, read.file.content) == (
        "text",
        "/home/demo/app/app.py",
        "import flask\n",
    )
    assert (read.file_path, read.structured_patch) == (None, None)


def test_an_edit_result_has_the_patch_the_strings_and_the_original():
    edit = tool_result(lines_of(MAIN)[4]).object
    assert edit.file_path == "/home/demo/app/app.py"
    assert edit.old_string == "import flask\n"
    assert edit.new_string.startswith("import flask\n\n\n@app.get('/health')")
    assert edit.original_file == "import flask\n"
    assert [(h.old_lines, h.new_lines) for h in edit.structured_patch] == [(1, 6)]
    assert edit.type is None


def test_a_write_result_is_a_create_with_an_empty_patch_and_a_null_original():
    write = tool_result(lines_of(MAIN)[6]).object
    assert (write.type, write.file_path) == ("create", "/home/demo/app/test_health.py")
    assert write.content == "def test_health():\n    assert True\n"
    assert write.structured_patch == []  # present and empty, which is not the same as absent
    assert write.original_file is None


def test_a_bash_result_has_stdout_and_stderr_and_every_key_it_had():
    bash = tool_result(lines_of(MAIN)[9]).object
    assert (bash.stdout, bash.stderr) == ("1 passed in 0.02s\n", "")  # an empty string is present
    assert bash.present_keys == {"stdout", "stderr", "interrupted", "isImage"}


def test_a_string_result_is_a_string():
    result = tool_result(lines_of(MAIN)[10])
    assert (result.string, result.object, result.array) == (
        "Error: File does not exist.",
        None,
        None,
    )


def test_an_array_result_keeps_its_items():
    result = tool_result(lines_of(MAIN)[11])
    assert result.array == [{"type": "text", "text": "line one\nline two"}]
    assert (result.string, result.object) == (None, None)


def test_an_agent_result_is_an_object_and_its_keys_are_all_there():
    agent = tool_result(lines_of(MAIN)[12]).object
    assert agent.present_keys == {
        "status",
        "agentId",
        "agentType",
        "prompt",
        "content",
        "totalDurationMs",
    }
    assert agent.content == [{"type": "text", "text": "done"}]
    assert (agent.file_path, agent.stdout, agent.type) == (None, None, None)


def test_a_line_that_is_not_a_message_has_a_type_and_perhaps_no_time():
    summary, system = lines_of(MAIN)[13:]
    assert (summary.type, summary.timestamp, summary.message) == ("summary", None, None)
    assert (system.type, system.timestamp) == ("system", START + 120)


def test_a_streamed_message_is_logged_twice_with_the_same_id():
    lines = lines_of(MAIN)
    first, second = lines[7], lines[8]
    assert first.message.id == second.message.id == "msg_04"
    assert (first.message.usage.output_tokens, second.message.usage.output_tokens) == (10, 45)


def test_a_subagent_line_is_a_sidechain_and_its_tool_result_has_no_tool_use_result():
    lines = lines_of(SUBAGENT)
    assert [line.is_sidechain for line in lines] == [True] * 4
    assert [line.type for line in lines] == ["user", "assistant", "user", "assistant"]
    assert lines[0].message.content == [Content(type="text", text="look around")]
    assert lines[2].tool_use_result is None
    assert lines[2].message.content[0].type == "tool_result"


# --- malformed, empty and oddly shaped lines ------------------------------------------------


def test_empty_and_malformed_lines_are_counted_and_the_rest_is_kept():
    transcript = read_transcript(ODD)
    assert transcript.empty == 1
    assert [(m.line_number, m.reason) for m in transcript.malformed] == [
        (3, "Invalid JSON: expected ident at line 1 column 2"),
        (5, "Value error, expected a JSON object"),
    ]
    assert [line.line_number for line in transcript.lines] == [1, 4, 6, 7, 8]


def test_a_time_of_the_wrong_type_loses_only_the_time():
    line = lines_of(ODD)[1]
    assert line.timestamp is None
    assert (line.type, line.message.role, line.message.content[0].text) == (
        "user",
        "user",
        "the time has the wrong type",
    )


def test_a_content_of_the_wrong_type_loses_only_the_content_and_an_offset_is_applied():
    line = lines_of(ODD)[2]
    assert line.message.role == "user"
    assert line.message.content == []
    assert line.timestamp == START + 3600 - (5 * 3600 + 1800) + 30  # 10:00:30+05:30 is 04:30:30Z


def test_a_count_of_the_wrong_type_loses_only_that_count_and_a_bad_time_only_the_time():
    line = lines_of(ODD)[3]
    assert line.timestamp is None
    assert (line.message.id, line.message.usage.input_tokens, line.message.usage.output_tokens) == (
        "msg_x",
        None,
        7,
    )


def test_fields_of_the_wrong_shape_are_dropped_one_by_one_and_unknown_keys_are_ignored():
    line = lines_of(ODD)[4]
    assert line.timestamp == START + 3660  # 10:01:00Z
    assert (line.message, line.cwd, line.is_sidechain) == (None, None, None)
    assert line.type == "user"
    assert not hasattr(line, "extra")


def test_a_crlf_line_ending_is_not_part_of_the_line():
    lines = list(parse_lines([b'{"type":"user"}\r\n', b"\r\n", b'{"type":"system"}']))
    assert [line.type for line in lines] == ["user", "system"]
    assert [line.line_number for line in lines] == [1, 3]


def test_a_line_of_spaces_is_malformed_and_not_empty():
    # Go's scanner only skips a line with no bytes at all; spaces fail the JSON decoder.
    (only,) = parse_lines([b"   \n"])
    assert isinstance(only, Malformed)


def test_read_lines_streams_the_same_lines_as_read_transcript():
    streamed = list(read_lines(ODD))
    whole = read_transcript(ODD)
    assert [item for item in streamed if isinstance(item, LogLine)] == whole.lines
    assert [item for item in streamed if isinstance(item, Malformed)] == whole.malformed


def test_a_file_that_cannot_be_read_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        list(read_lines(tmp_path / "missing.jsonl"))


# --- properties -----------------------------------------------------------------------------


@given(st.lists(st.binary(max_size=200), max_size=30))
def test_no_input_makes_the_reader_raise(raw_lines):
    for item in parse_lines(raw_lines):
        assert isinstance(item, LogLine | Malformed)


JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=20),
    lambda inner: (
        st.lists(inner, max_size=4) | st.dictionaries(st.text(max_size=8), inner, max_size=4)
    ),
    max_leaves=12,
)
KNOWN_KEYS = [
    "timestamp",
    "sessionId",
    "version",
    "toolUseResult",
    "usage",
    "message",
    "isSidechain",
    "promptId",
    "type",
    "cwd",
]


@given(st.dictionaries(st.sampled_from(KNOWN_KEYS) | st.text(max_size=8), JSON_VALUES, max_size=8))
def test_any_json_object_is_a_line_whatever_its_values(fields):
    import json

    (item,) = parse_lines([json.dumps(fields).encode()])
    assert isinstance(item, LogLine)


@given(JSON_VALUES.filter(lambda value: not isinstance(value, dict)))
def test_any_json_value_that_is_not_an_object_is_malformed(value):
    import json

    (item,) = parse_lines([json.dumps(value).encode()])
    assert isinstance(item, Malformed)
