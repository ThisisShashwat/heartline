import gzip
import io
import zipfile
from pathlib import Path

import pytest

from heartline.ingest.container import open_dump
from heartline.ingest.formats.wakatime_cli import ACCEPTED, SOURCE_FORMAT, parse_row, read
from heartline.ingest.rows import Rejected
from heartline.model.heartbeat import Heartbeat

FIXTURE = Path(__file__).parents[2] / "fixtures" / "wakatime-cli-json" / "heartbeats.json"
SECONDS = 1_700_000_000.0


def read_file(path) -> list[Heartbeat | Rejected]:
    with open_dump(path) as stream:
        return list(read(stream))


@pytest.fixture(scope="module")
def results():
    return read_file(FIXTURE)


def readable(result) -> dict:
    """A result as plain data for the golden: nulls left out, rejects with their reason and row."""
    if isinstance(result, Heartbeat):
        return result.model_dump(exclude_none=True)
    return {"rejected_row": result.index, "reason": result.reason, "raw": result.raw}


def test_golden_of_the_fixture(results, snapshot):
    assert [readable(r) for r in results] == snapshot


def test_the_fixture_has_five_heartbeats_and_five_rejects(results):
    heartbeats = [r for r in results if isinstance(r, Heartbeat)]
    rejects = [r for r in results if isinstance(r, Rejected)]
    assert (len(heartbeats), [r.index for r in rejects]) == (5, [5, 6, 7, 8, 9])


def test_every_heartbeat_is_tagged_with_the_format(results):
    formats = {r.source_format for r in results if isinstance(r, Heartbeat)}
    assert formats == {SOURCE_FORMAT}


def test_the_fractional_time_is_kept_exactly(results):
    assert [r.time for r in results[:5]] == [
        SECONDS + 0.5,
        1_700_000_030.123456,
        SECONDS + 80.75,
        SECONDS + 110,
        SECONDS + 140.5,
    ]


def test_an_integer_time_becomes_a_float(results):
    assert type(results[3].time) is float


def test_keys_the_struct_leaves_out_are_null_not_defaulted(results):
    minimal = results[3]
    assert minimal.category is None
    assert minimal.is_write is None
    assert minimal.project is None


def test_an_empty_user_agent_is_null(results):
    assert results[3].user_agent is None


def test_a_zero_that_was_sent_is_kept(results):
    assert results[4].ai_line_changes == 0
    assert results[4].human_line_changes == 3


def test_the_cached_token_count_is_kept(results):
    assert results[1].ai_cached_input_tokens == 8000


def test_every_accepted_key_is_a_canonical_column():
    assert not ACCEPTED - Heartbeat.model_fields.keys()


def test_the_columns_the_cli_json_cannot_carry():
    """Section 3: no id, `created_at`, `machine`, `origin`, line additions, or the derived three."""
    missing = Heartbeat.model_fields.keys() - ACCEPTED - {"source_format"}
    assert missing == {
        "source_row_id",
        "created_at",
        "origin",
        "machine",
        "line_additions",
        "line_deletions",
        "editor",
        "operating_system",
        "ai_model",
    }


GOOD = {"entity": "/a.py", "type": "file", "time": 1_700_000_000.5}


class TestRejects:
    def reject_of(self, **changes) -> Rejected:
        result = parse_row(4, {**GOOD, **changes})
        assert isinstance(result, Rejected)
        return result

    def test_the_good_row_is_valid(self):
        assert isinstance(parse_row(0, GOOD), Heartbeat)

    def test_a_time_without_an_offset(self):
        assert "no UTC offset" in self.reject_of(time="2023-11-14T22:13:20").reason

    def test_a_key_the_struct_does_not_have_is_named(self):
        assert self.reject_of(editor="vscode").reason == "unknown field: editor"

    def test_keys_the_server_adds_are_unknown_too(self):
        for name in ("created_at", "machine", "id", "source_row_id", "ai_model"):
            assert self.reject_of(**{name: "x"}).reason == f"unknown field: {name}"

    def test_every_problem_is_listed(self):
        reason = self.reject_of(lineno=2**31, dependencies="flask").reason
        assert "lineno: Input should be less than or equal to 2147483647" in reason
        assert "dependencies: Input should be a valid list" in reason

    def test_a_missing_time(self):
        row = {key: value for key, value in GOOD.items() if key != "time"}
        assert parse_row(0, row) == Rejected(0, "time: Field required", row)

    @pytest.mark.parametrize("raw", [[1_700_000_000.5], 42, "x", None])
    def test_an_element_that_is_not_an_object(self, raw):
        assert parse_row(2, raw) == Rejected(2, "row is not a JSON object", raw)


MODEL_FIRST = (
    "wakatime/v2.28.4 (linux-6.8.0-amd64) go1.25.0 opus/4-5 claude-code/2.1.5 "
    "claude-code-wakatime/4.1.0"
)


class TestDerivedFromTheUserAgent:
    def row(self, user_agent, category="coding") -> Heartbeat:
        result = parse_row(0, {**GOOD, "category": category, "user_agent": user_agent})
        assert isinstance(result, Heartbeat)
        return result

    def test_the_fixture_rows_get_an_editor_and_an_operating_system(self, results):
        # Rows 0, 1, 2 and 4 have a user agent that parses (the hand traces are in
        # tests/ingest/test_useragent.py). Row 3 has an empty one.
        assert [(r.editor, r.operating_system) for r in results[:5]] == [
            ("vscode", "windows"),
            ("claude-code", "linux"),
            ("claude-code", "linux"),
            (None, None),
            ("vscode", "macos"),
        ]

    def test_the_ai_model_is_taken_for_ai_coding_only(self):
        ai = self.row(MODEL_FIRST, "ai coding")
        assert (ai.editor, ai.operating_system, ai.ai_model) == ("claude-code", "linux", "opus/4-5")
        human = self.row(MODEL_FIRST, "coding")
        assert (human.editor, human.ai_model) == ("opus", None)

    def test_a_user_agent_that_does_not_parse_leaves_all_three_null(self):
        beat = self.row("hello world")
        assert (beat.editor, beat.operating_system, beat.ai_model) == (None, None, None)
        assert beat.user_agent == "hello world"

    def test_a_row_without_a_user_agent_has_nothing_derived(self):
        beat = parse_row(0, GOOD)
        assert (beat.editor, beat.operating_system, beat.ai_model) == (None, None, None)

    def test_a_user_agent_that_is_not_text_is_rejected_and_not_a_crash(self):
        result = parse_row(0, {**GOOD, "user_agent": 5})
        assert isinstance(result, Rejected)
        assert "user_agent" in result.reason

    def test_nul_bytes_do_not_change_what_is_derived(self):
        clean = self.row(MODEL_FIRST, "ai coding")
        dirty = self.row(MODEL_FIRST.replace("opus", "op\0us"), "ai coding\0")
        assert (dirty.editor, dirty.operating_system, dirty.ai_model) == (
            clean.editor,
            clean.operating_system,
            clean.ai_model,
        )


class TestStream:
    def test_an_empty_array_gives_nothing(self):
        assert list(read(io.BytesIO(b"[]"))) == []

    def test_an_object_where_an_array_is_expected_gives_nothing(self):
        assert list(read(io.BytesIO(b'{"heartbeats": [{"time": 1700000000.5}]}'))) == []

    def test_a_bad_element_does_not_stop_the_ones_after_it(self):
        results = list(read(io.BytesIO(b'[{"time": 1700000000.5}, 7, {"time": 1700000001.5}]')))
        assert [type(r) for r in results] == [Heartbeat, Rejected, Heartbeat]


@pytest.mark.parametrize("wrap", ["gzip", "zip"])
def test_a_wrapped_file_reads_the_same_as_the_plain_one(tmp_path, results, wrap):
    content = FIXTURE.read_bytes()
    path = tmp_path / "queue"
    if wrap == "gzip":
        path.write_bytes(gzip.compress(content))
    else:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("heartbeats.json", content)
    assert read_file(path) == results
