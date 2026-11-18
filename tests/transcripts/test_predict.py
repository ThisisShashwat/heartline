"""The predictor core: heartbeats from one transcript, by the rules of docs/claude-parser-rules.md.

Every expected number is worked out by hand from the rules, with the arithmetic in a comment above
it. The synthetic session of tests/fixtures/claude-transcripts/ is the end-to-end case. The relabel
of app heartbeats and the merge of neighbours (T031) are not in this module and not tested here.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from heartline.transcripts.claude import read_transcript
from heartline.transcripts.lines import LogLine, ToolResultObject
from heartline.transcripts.predict import (
    app_entity,
    go_dir,
    is_task_output_path,
    is_write,
    line_changes,
    predict_transcript,
)

START = datetime(2023, 11, 14, 9, 0, 0, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "claude-transcripts" / "projects"
SESSION = FIXTURES / "-home-demo-app" / "0a1b2c3d-0000-4000-8000-000000000001.jsonl"
PATH = Path("/home/demo/.claude/projects/-x/sess-1.jsonl")
ENTITY = "Claude sess-1"


def ts(second: float) -> str:
    return (START + timedelta(seconds=second)).isoformat().replace("+00:00", "Z")


def prompt(second, text, **extra):
    return {
        "type": "user",
        "timestamp": ts(second),
        "message": {"role": "user", "content": text},
        **extra,
    }


def result(second, value, **extra):
    block = [{"type": "tool_result", "content": "ok"}]
    return {
        "type": "user",
        "timestamp": ts(second),
        "message": {"role": "user", "content": block},
        "toolUseResult": value,
        **extra,
    }


def assistant(second=None, out=0, inp=0, cached=0, created=0, msg_id="m1", **extra):
    usage = {
        "input_tokens": inp,
        "cache_creation_input_tokens": created,
        "cache_read_input_tokens": cached,
        "output_tokens": out,
    }
    line = {"type": "assistant", "message": {"id": msg_id, "role": "assistant", "usage": usage}}
    if second is not None:
        line["timestamp"] = ts(second)
    return {**line, **extra}


def predict(*lines, path=PATH):
    return predict_transcript(path, [LogLine.model_validate(line) for line in lines])


def row(h):
    """(seconds after 09:00:00, type, entity, is_write, line changes, prompt, tokens)"""
    tokens = (h.ai_input_tokens, h.ai_cached_input_tokens, h.ai_output_tokens)
    return (
        h.time - START.timestamp(),
        h.entity_type,
        h.entity,
        h.is_write,
        h.ai_line_changes,
        h.ai_prompt_length,
        tokens,
    )


def rows(*lines, **kwargs):
    return [row(h) for h in predict(*lines, **kwargs)]


# --- the synthetic session, end to end ------------------------------------------------------


def test_the_synthetic_session_makes_these_seven_heartbeats():
    # Line 1, a prompt of `Add a health endpoint to the app` (32 characters): an app heartbeat.
    # Line 2 spends 120 + 30 = 150 input, 400 cached, 60 output and makes nothing.
    # Line 3, a Read: a file heartbeat, 0 line changes, not a write, with those 150, 400 and 60.
    # Line 4 spends 200 input, 450 cached and 90 output. Line 5, an Edit with one hunk of 1 line
    #   to 6: a write, 6 - 1 = 5 line changes, and that growth.
    # Line 6 spends 260 + 10 = 270 input, 500 cached, 70 output. Line 7, a Write of
    #   `def test_health():\n    assert True\n`: 1 + 2 newlines = 3 line changes, a `create`, so a
    #   write, with that growth.
    # Lines 8 and 9 are one message (msg_04) streamed: input 300, cached 520, output 10 and then
    #   45, which replaces the 10, so the growth is 300, 520 and 45. Line 10, a Bash result, has
    #   `1 passed in 0.02s\n` (2 lines) and an empty stderr (1 line): an app heartbeat, with it.
    # Line 11, a string result: an app heartbeat. Line 12, an array result: an app heartbeat.
    # Line 13, an Agent result: nothing. Lines 14 (no time) and 15 (nothing to say): nothing.
    transcript = read_transcript(SESSION)
    found = [row(h) for h in predict_transcript(SESSION, transcript.lines)]
    app = "Claude 0a1b2c3d-0000-4000-8000-000000000001"
    assert found == [
        (0.0, "app", app, False, None, 32, (0, 0, 0)),
        (5.25, "file", "/home/demo/app/app.py", False, 0, 0, (150, 400, 60)),
        (12.0, "file", "/home/demo/app/app.py", True, 5, 0, (200, 450, 90)),
        (21.0, "file", "/home/demo/app/test_health.py", True, 3, 0, (270, 500, 70)),
        (35.0, "app", app, False, None, 0, (300, 520, 45)),
        (40.0, "app", app, False, None, 0, (0, 0, 0)),
        (45.0, "app", app, False, None, 0, (0, 0, 0)),
    ]


def test_a_subagent_transcript_makes_no_heartbeat():
    # Its prompt is a sidechain line, which has no prompt length, and its tool result line has no
    # `toolUseResult`, so nothing in it is a heartbeat, however many tokens it spent.
    subagent = SESSION.parent / SESSION.stem / "subagents" / "agent-a1b2c3.jsonl"
    transcript = read_transcript(subagent)
    assert len(transcript.lines) == 4
    assert predict_transcript(subagent, transcript.lines) == []


def test_every_heartbeat_has_the_session_and_the_context_of_its_transcript():
    heartbeats = predict_transcript(SESSION, read_transcript(SESSION).lines)
    assert {h.ai_session for h in heartbeats} == {"0a1b2c3d-0000-4000-8000-000000000001"}
    # The prompt of line 1 comes before any assistant line has named the model.
    assert [h.model for h in heartbeats] == ["", *["claude-sonnet-4-5"] * 6]
    assert {h.claude_version for h in heartbeats} == {"2.0.1"}


# --- file heartbeats: line changes and is_write ---------------------------------------------


def tool(**fields):
    return ToolResultObject.model_validate(fields)


@pytest.mark.parametrize(
    ("fields", "changes", "write", "why"),
    [
        # A patch of 1 line to 4 adds 3. Two hunks (+2 and -3) give -1.
        ({"structuredPatch": [{"newLines": 4, "oldLines": 1}]}, 3, True, "a patch"),
        (
            {"structuredPatch": [{"newLines": 3, "oldLines": 1}, {"newLines": 0, "oldLines": 3}]},
            -1,
            True,
            "two hunks, 2 + (-3)",
        ),
        # `a\nb` is 2 lines, `x` is 1: 2 - 1 = 1. `a\nb\n` alone is 3 lines.
        ({"newString": "a\nb", "oldString": "x"}, 1, True, "new less old"),
        ({"newString": "a\nb\n"}, 3, True, "a new string alone, its trailing newline counted"),
        (
            {"newString": "", "oldString": "a\nb"},
            -1,
            True,
            "an empty new string is one line: 1 - 2",
        ),
        # An empty patch list does not count as a patch, so the strings decide.
        ({"structuredPatch": [], "newString": "a\nb"}, 2, True, "an empty patch is no patch"),
        ({"oldString": "a"}, 0, True, "an old string alone is a write with no change counted"),
        # The original file with content means a read or a verify, so nothing changed.
        ({"originalFile": "x\ny", "content": "z"}, 0, False, "original file present"),
        ({"originalFile": "x", "type": "update"}, 0, True, "type update wins for is_write"),
        # An original file that is empty is not a read: a create with `a\nb` is 2 lines.
        ({"originalFile": "", "content": "a\nb"}, 2, True, "created over nothing"),
        ({"type": "create", "content": "a\nb\nc"}, 3, True, "a create"),
        ({"content": ""}, 1, True, "an empty content is one line, and so a write"),
        ({"type": "delete"}, 0, True, "a delete with no content"),
        # A Read keeps its text under `file.content`, which is not counted.
        ({"file": {"filePath": "/a", "content": "x\ny\nz"}}, 0, False, "a read"),
        ({"type": "text", "file": {"filePath": "/a", "content": "x"}}, 0, False, "a typed read"),
        ({"content": [{"text": "a\nb"}, "c"]}, 3, True, "an array of 2 + 1 lines"),
    ],
)
def test_line_changes_and_is_write_follow_the_first_rule_that_applies(fields, changes, write, why):
    result_ = tool(**fields)
    assert (line_changes(result_), is_write(result_)) == (changes, write), why


def test_a_file_heartbeat_has_line_changes_even_when_they_are_zero():
    (read,) = predict(result(1, {"file": {"filePath": "/a.py", "content": "x"}}))
    assert (read.ai_line_changes, read.is_write) == (0, False)  # a pointer to 0 is sent as 0


def test_the_path_is_file_path_even_when_empty_else_the_file_s_path():
    assert rows(result(1, {"filePath": "", "file": {"filePath": "/a.py"}})) == []
    assert [r[2] for r in rows(result(1, {"file": {"filePath": "/a.py"}}))] == ["/a.py"]
    assert [
        r[2] for r in rows(result(1, {"filePath": "/b.py", "file": {"filePath": "/a.py"}}))
    ] == ["/b.py"]


def test_a_delete_is_an_unsaved_entity():
    (gone,) = predict(result(1, {"type": "delete", "filePath": "/a.py"}))
    assert (gone.is_unsaved_entity, gone.is_write) == (True, True)
    (kept,) = predict(result(1, {"type": "update", "filePath": "/a.py"}))
    assert kept.is_unsaved_entity is False


@pytest.mark.parametrize(
    "path",
    [
        "/tmp/claude-501/-Users-foo/0a1b/tasks/abc.output",
        "/private/tmp/claude-1000/-home-x/sess/sub/tasks/t1.output",
        "claude-1/x/tasks/y.output",
        "C:\\tmp\\claude-501\\-Users-foo\\sess\\tasks\\abc.output",
    ],
)
def test_a_task_output_file_makes_no_file_heartbeat(path):
    assert is_task_output_path(path)
    assert predict(result(1, {"filePath": path, "content": "x"})) == []


@pytest.mark.parametrize(
    "path",
    [
        "/tmp/claude-501/tasks/abc.output",
        "/tmp/claude-x/s/tasks/abc.output",
        "/a/tasks/b.output",
        "",
    ],
)
def test_paths_that_are_not_task_output_files(path):
    assert not is_task_output_path(path)


# --- app heartbeats: prompts and tool text --------------------------------------------------


def test_a_prompt_is_an_app_heartbeat_with_its_length_and_no_line_changes():
    (h,) = predict(prompt(2, "fix the bug"))
    assert row(h) == (2.0, "app", ENTITY, False, None, 11, (0, 0, 0))
    assert (h.entity_type, h.is_unsaved_entity) == ("app", False)


def test_text_blocks_add_up_and_other_blocks_do_not():
    blocks = [
        {"type": "text", "text": "hello"},
        {"type": "tool_result", "content": "ignored", "text": "also ignored"},
        {"type": "text", "text": "<system-reminder>x</system-reminder>"},
        {"type": "text", "text": " you "},
    ]
    # 5 + 0 + 0 + 5 (a block without tags counts as given, the spaces too).
    line = {"type": "user", "timestamp": ts(1), "message": {"role": "User", "content": blocks}}
    assert [r[5] for r in rows(line)] == [10]  # and `User` is `user` in any case


@pytest.mark.parametrize(
    "line",
    [
        prompt(
            1,
            "",
        ),
        prompt(1, "   \n"),
        prompt(1, "<system-reminder>only a reminder</system-reminder>"),
        prompt(1, "hi", isSidechain=True),
        {"type": "assistant", "timestamp": ts(1), "message": {"role": "user", "content": "hi"}},
        {"type": "user", "timestamp": ts(1), "message": {"role": "assistant", "content": "hi"}},
        {"type": "user", "timestamp": ts(1)},
        prompt(1, "no time", timestamp="yesterday"),
    ],
    ids=[
        "empty",
        "whitespace",
        "only tags",
        "sidechain",
        "not a user line",
        "not a user message",
        "no message",
        "no time",
    ],
)
def test_these_lines_make_no_prompt_heartbeat(line):
    assert predict(line) == []


@pytest.mark.parametrize(
    ("value", "kept", "why"),
    [
        ({"stdout": "out\n", "stderr": ""}, True, "2 + 1 lines"),
        ({"stdout": "", "stderr": ""}, True, "empty strings are a line each: 2 lines"),
        ({"content": ""}, True, "an empty content string is one line"),
        ({"result": "x"}, True, "result"),
        ({"codeText": "x"}, True, "codeText"),
        (
            {"file": {"content": "x"}},
            True,
            "file.content, with no file path to make a file heartbeat",
        ),
        ({"content": [{"type": "text", "text": "a"}]}, True, "a content array"),
        ("a string", True, "a string"),
        ([{"text": "x"}, "y"], True, "an array"),
        ({"filenames": ["a.py"], "numFiles": 1}, False, "no text anywhere (a Glob)"),
        ({"mode": "files_with_matches", "filenames": ["a.py"]}, False, "a Grep in file-list mode"),
        ({"content": None, "stdout": None}, False, "nulls are nothing"),
        (
            {"agentId": "a", "content": [{"text": "done"}]},
            False,
            "agentic only, whatever its content",
        ),
        ({"matches": [], "query": "x"}, False, "a search result"),
        ({"agentId": "a", "stdout": "x"}, True, "agentic keys but a stdout: not agentic only"),
        (
            {"agentId": "a", "type": "text"},
            False,
            "a type makes it not agentic and then it has no text",
        ),
        (
            {"filePath": "/a.py", "stdout": "x"},
            False,
            "a file result is a file heartbeat, not an app one",
        ),
        ("", False, "a blank string"),
        ("  \n", False, "a blank string with spaces"),
        ([], False, "an empty array"),
        ([5, None], False, "an array with nothing to count"),
    ],
)
def test_which_tool_results_make_an_app_heartbeat(value, kept, why):
    app = [r for r in rows(result(1, value)) if r[1] == "app"]
    assert bool(app) == kept, why
    if app:
        assert app[0][2:] == (ENTITY, False, None, 0, (0, 0, 0))


def test_a_line_without_a_time_makes_nothing_even_with_a_prompt():
    assert predict({"type": "user", "message": {"role": "user", "content": "hi"}}) == []


# --- tokens ---------------------------------------------------------------------------------


def test_tokens_spent_on_an_assistant_line_land_on_the_next_heartbeat():
    # 100 + 20 created = 120 input, 300 cached, 50 output, then a Read at 5 s.
    found = rows(
        assistant(1, inp=100, created=20, cached=300, out=50),
        result(5, {"file": {"filePath": "/a"}}),
    )
    assert found == [(5.0, "file", "/a", False, 0, 0, (120, 300, 50))]


def test_tokens_are_taken_once():
    # Message 1 spends 10 out, a read takes them. Message 2 spends 7 more: the next read takes 7.
    found = rows(
        assistant(1, out=10, msg_id="a"),
        result(2, {"file": {"filePath": "/a"}}),
        assistant(3, out=7, msg_id="b"),
        result(4, {"file": {"filePath": "/b"}}),
        result(5, {"file": {"filePath": "/c"}}),
    )
    assert [r[6] for r in found] == [(0, 0, 10), (0, 0, 7), (0, 0, 0)]


def test_the_app_heartbeat_takes_the_tokens_when_a_line_makes_both_kinds():
    # A user line with a prompt (2 characters) and a result that names a file: app and file.
    line = prompt(2, "hi", toolUseResult={"filePath": "/a.py", "type": "update"})
    found = rows(assistant(1, out=9), line)
    assert [(r[1], r[5], r[6]) for r in found] == [("app", 2, (0, 0, 9)), ("file", 0, (0, 0, 0))]


def test_a_bash_edit_diff_makes_a_write_per_file_and_the_first_takes_the_tokens():
    diff = {
        "bashEditDiff": {
            "files": [
                {
                    "filePath": "/a.py",
                    "hunks": [{"newLines": 5, "oldLines": 2}, {"newLines": 1, "oldLines": 0}],
                },
                {"filePath": "/b.py", "hunks": [{"newLines": 0, "oldLines": 4}]},
                {"filePath": "/c.py", "hunks": []},
                {"filePath": "", "hunks": [{"newLines": 1, "oldLines": 0}]},
                {
                    "filePath": "/tmp/claude-1/s/tasks/t.output",
                    "hunks": [{"newLines": 9, "oldLines": 0}],
                },
            ]
        }
    }
    # /a.py: (5 - 2) + (1 - 0) = 4. /b.py: 0 - 4 = -4. The files with no hunks, no path or a task
    # output path are left out. No app heartbeat: the result has no text.
    found = rows(assistant(1, out=8), result(3, diff))
    assert found == [
        (3.0, "file", "/a.py", True, 4, 0, (0, 0, 8)),
        (3.0, "file", "/b.py", True, -4, 0, (0, 0, 0)),
    ]


def test_with_text_in_the_result_the_app_heartbeat_takes_the_tokens_and_the_diff_files_none():
    value = {
        "stdout": "edited\n",
        "bashEditDiff": {
            "files": [{"filePath": "/a.py", "hunks": [{"newLines": 2, "oldLines": 1}]}]
        },
    }
    found = rows(assistant(1, out=8), result(3, value))
    assert [(r[1], r[2], r[6]) for r in found] == [
        ("app", ENTITY, (0, 0, 8)),
        ("file", "/a.py", (0, 0, 0)),
    ]


def test_the_edit_diff_file_comes_after_the_result_s_own_file_heartbeat():
    value = {
        "filePath": "/main.py",
        "content": "x",
        "bashEditDiff": {
            "files": [{"filePath": "/other.py", "hunks": [{"newLines": 1, "oldLines": 0}]}]
        },
    }
    found = rows(assistant(1, out=3), result(2, value))
    assert [(r[2], r[6]) for r in found] == [("/main.py", (0, 0, 3)), ("/other.py", (0, 0, 0))]


def test_a_line_with_no_time_keeps_its_tokens_for_the_next_heartbeat():
    # The assistant line has usage and no timestamp: the tokens are counted and wait.
    found = rows(assistant(None, out=11), result(2, {"file": {"filePath": "/a"}}))
    assert [r[6] for r in found] == [(0, 0, 11)]


def test_an_object_result_that_makes_nothing_still_takes_the_tokens():
    # The Glob result has no text and no file, so no heartbeat, but it advances the totals: the 50
    # output tokens are not charged to the Read after it, which sees only its own 7.
    found = rows(
        assistant(1, out=50, msg_id="a"),
        result(2, {"filenames": ["a.py"]}),
        assistant(3, out=7, msg_id="b"),
        result(4, {"file": {"filePath": "/a"}}),
    )
    assert [r[6] for r in found] == [(0, 0, 7)]


def test_a_blank_string_result_neither_makes_a_heartbeat_nor_takes_the_tokens():
    # The tokens wait for the prompt that follows.
    found = rows(assistant(1, out=50), result(2, "   "), prompt(3, "go"))
    assert [(r[1], r[5], r[6]) for r in found] == [("app", 2, (0, 0, 50))]


def test_a_streamed_message_replaces_its_earlier_share_when_its_id_repeats():
    # Output 10, then 45 for the same id: the total is 45, not 55.
    found = rows(
        assistant(1, out=10, inp=100, msg_id="a"),
        assistant(2, out=45, inp=100, msg_id="a"),
        result(3, {"file": {"filePath": "/a"}}),
    )
    assert [r[6] for r in found] == [(100, 0, 45)]


def test_interleaved_ids_are_counted_twice_because_only_the_last_message_is_remembered():
    # a: 10, b: 20, a again: 10. The last message remembered is b, so the second a is new:
    # 10 + 20 + 10 = 40.
    found = rows(
        assistant(1, out=10, msg_id="a"),
        assistant(2, out=20, msg_id="b"),
        assistant(3, out=10, msg_id="a"),
        result(4, {"file": {"filePath": "/a"}}),
    )
    assert [r[6] for r in found] == [(0, 0, 40)]


def test_a_message_without_an_id_is_never_a_repeat():
    found = rows(
        assistant(1, out=10, msg_id=None),
        assistant(2, out=10, msg_id=None),
        result(3, {"file": {"filePath": "/a"}}),
    )
    assert [r[6] for r in found] == [(0, 0, 20)]


def test_a_top_level_usage_replaces_the_totals_instead_of_adding():
    # 100 + 20 = 120 input, then 150 + 0: the total is 150, not 270. The read sees 150 and 9.
    first = {
        "type": "system",
        "timestamp": ts(1),
        "usage": {"input_tokens": 100, "cache_creation_input_tokens": 20, "output_tokens": 4},
    }
    second = {
        "type": "system",
        "timestamp": ts(2),
        "usage": {"input_tokens": 150, "cache_read_input_tokens": 30, "total_tokens": 9},
    }
    found = rows(first, second, result(3, {"file": {"filePath": "/a"}}))
    assert [r[6] for r in found] == [(150, 30, 9)]


def test_a_negative_output_is_not_clipped_in_the_total_but_the_growth_is():
    # Output -5 then 10 on the next message: the running total is 5, and the growth since 0 is 5.
    # Clipping each message would have made it 10. Input counts below 0 are clipped to 0 first.
    found = rows(
        assistant(1, out=-5, inp=-7, msg_id="a"),
        assistant(2, out=10, inp=3, msg_id="b"),
        result(3, {"file": {"filePath": "/a"}}),
    )
    assert [r[6] for r in found] == [(3, 0, 5)]


def test_the_total_tokens_stand_in_for_a_missing_output_count():
    line = {
        "type": "assistant",
        "timestamp": ts(1),
        "message": {"id": "a", "usage": {"total_tokens": 33}},
    }
    assert [r[6] for r in rows(line, result(2, {"file": {"filePath": "/a"}}))] == [(0, 0, 33)]


def test_a_growth_in_cached_tokens_alone_is_still_a_growth():
    found = rows(assistant(1, cached=40), result(2, {"file": {"filePath": "/a"}}))
    assert [r[6] for r in found] == [(0, 40, 0)]


# --- context: session, project folder, entity -----------------------------------------------


def test_the_session_is_the_file_name_until_a_line_names_one():
    first, second = predict(
        result(1, {"file": {"filePath": "/a"}}),
        result(2, {"file": {"filePath": "/b"}}, sessionId="named"),
    )
    assert (first.ai_session, second.ai_session) == ("sess-1", "named")


def test_the_version_the_model_and_the_effort_carry_forward():
    lines = [
        result(1, {"file": {"filePath": "/a"}}),
        assistant(2, out=1, version="2.0.9")
        | {
            "message": {
                "id": "m",
                "model": "claude-opus-4-5",
                "effort": "high",
                "usage": {"output_tokens": 1},
            }
        },
        result(3, {"file": {"filePath": "/b"}}, version=""),
        result(4, {"file": {"filePath": "/c"}}),
    ]
    first, second, third = predict(*lines)
    assert (first.claude_version, first.model, first.effort) == ("", "", "")
    assert (second.claude_version, second.model, second.effort) == (
        "2.0.9",
        "claude-opus-4-5",
        "high",
    )
    assert (third.claude_version, third.model, third.effort) == ("2.0.9", "claude-opus-4-5", "high")


def test_an_ide_session_stays_an_ide_session_once_a_text_block_mentions_one():
    lines = [
        result(1, {"file": {"filePath": "/a"}}),
        prompt(2, "<ide_opened_file>x</ide_opened_file> look"),
        result(3, {"file": {"filePath": "/b"}}),
    ]
    assert [h.ide_session for h in predict(*lines)] == [False, True, True]


def test_the_project_folder_comes_from_the_cwd_a_line_gives():
    # A file heartbeat carries the folder only when a line gave a cwd; an app heartbeat always
    # carries what the parser has, which is the cwd, or the folder of an earlier file.
    lines = [
        result(
            1, {"file": {"filePath": "/work/app/main.py"}}
        ),  # no cwd yet: the folder is /work/app
        prompt(2, "hi"),
        result(3, {"file": {"filePath": "/work/app/util.py"}}, cwd="/work/app"),
        prompt(4, "again"),
    ]
    first, app_one, second, app_two = predict(*lines)
    assert (first.project_path, app_one.project_path) == ("", "/work/app")
    assert (second.project_path, app_two.project_path) == ("/work/app", "/work/app")


def test_once_a_line_has_given_a_cwd_every_heartbeat_carries_it_and_a_file_never_replaces_it():
    # The cwd came from the transcript, so the file heartbeat carries it too, and the folder of
    # `/elsewhere/x.py` is not looked at any more.
    lines = [
        prompt(1, "a", cwd="/given"),
        result(2, {"file": {"filePath": "/elsewhere/x.py"}}),
        prompt(3, "b"),
    ]
    assert [h.project_path for h in predict(*lines)] == ["/given", "/given", "/given"]


def test_a_bash_edit_file_names_the_folder_when_the_result_names_no_file():
    value = {
        "bashEditDiff": {
            "files": [{"filePath": "/proj/src/a.py", "hunks": [{"newLines": 1, "oldLines": 0}]}]
        }
    }
    (edit, app) = predict(result(1, value), prompt(2, "next"))
    assert (edit.project_path, app.project_path) == ("", "/proj/src")


def test_a_task_output_file_gives_no_folder():
    lines = [result(1, {"filePath": "/tmp/claude-1/s/tasks/t.output"}), prompt(2, "x")]
    assert [h.project_path for h in predict(*lines)] == [""]


# --- names ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "entity"),
    [
        ("0a1b.jsonl", "Claude 0a1b"),
        ("agent-a1b2c3.jsonl", "Claude agent-a1b2c3"),
        ("a.b.jsonl", "Claude a.b"),
        ("claude.jsonl", "Claude"),
        ("CLAUDE.jsonl", "Claude"),
        (".jsonl", "Claude"),
        ("noext", "Claude noext"),
    ],
)
def test_the_app_entity_is_claude_and_the_file_name_without_its_extension(name, entity):
    assert app_entity(Path("/x/y") / name) == entity


@pytest.mark.parametrize(
    ("path", "folder"),
    [
        ("/a/b.py", "/a"),
        ("/b.py", "/"),
        ("b.py", "."),
        ("a//b/c.py", "a/b"),
        ("/a/b/../c.py", "/a"),
        ("a/b/", "a/b"),
        ("C:\\x\\y.py", "C:\\x"),
        ("C:/x/y.py", "C:\\x"),
    ],
)
def test_the_folder_of_a_path_is_filepath_dir(path, folder):
    assert go_dir(path) == folder
