import gzip
import io
import json
import zipfile
from pathlib import Path

import pytest

from heartline.ingest.container import open_dump
from heartline.ingest.formats.wakatime_dump import (
    ACCEPTED,
    SOURCE_FORMAT,
    UserAgent,
    UserAgentFileError,
    load_user_agents,
    parse_row,
    read,
)
from heartline.ingest.rows import Rejected
from heartline.model.heartbeat import Heartbeat

FIXTURES = Path(__file__).parents[2] / "fixtures" / "wakatime-dump"
DUMP = FIXTURES / "dump.json"
USER_AGENTS = FIXTURES / "user-agents.json"
SECONDS = 1_700_000_000.0


def read_file(path, user_agents=None) -> list[Heartbeat | Rejected]:
    with open_dump(path) as stream:
        return list(read(stream, user_agents))


def readable(result) -> dict:
    """A result as plain data for the golden: nulls left out, rejects with their reason and row."""
    if isinstance(result, Heartbeat):
        return result.model_dump(exclude_none=True)
    return {"rejected_row": result.index, "reason": result.reason, "raw": result.raw}


@pytest.fixture(scope="module")
def user_agents():
    return load_user_agents(USER_AGENTS)


@pytest.fixture(scope="module")
def with_lookup(user_agents):
    return read_file(DUMP, user_agents)


@pytest.fixture(scope="module")
def without_lookup():
    return read_file(DUMP)


def test_golden_with_the_user_agents_file(with_lookup, snapshot):
    assert [readable(r) for r in with_lookup] == snapshot


def test_golden_without_the_user_agents_file(without_lookup, snapshot):
    assert [readable(r) for r in without_lookup] == snapshot


@pytest.mark.parametrize("which", ["with_lookup", "without_lookup"])
def test_four_heartbeats_and_five_rejects_either_way(which, request):
    results = request.getfixturevalue(which)
    assert [type(r) for r in results] == [Heartbeat] * 4 + [Rejected] * 5


def test_rows_are_numbered_across_days(with_lookup):
    assert [r.index for r in with_lookup if isinstance(r, Rejected)] == [4, 5, 6, 7, 8]


def test_the_lookup_fills_user_agent_editor_and_os(with_lookup):
    first = with_lookup[0]
    assert first.user_agent.startswith("wakatime/v2.28.4 (windows-10.0.19045-amd64)")
    assert (first.editor, first.operating_system) == ("VS Code", "Windows")


def test_the_lookup_is_per_row(with_lookup):
    assert with_lookup[1].editor == "Claude Code"
    assert with_lookup[1].operating_system == "Linux"


def test_an_unknown_agent_id_leaves_the_three_columns_null(with_lookup):
    unknown = with_lookup[2]
    assert (unknown.user_agent, unknown.editor, unknown.operating_system) == (None, None, None)


def test_a_row_without_an_agent_id_gets_nothing_from_the_lookup(with_lookup):
    no_id = with_lookup[3]
    assert (no_id.user_agent, no_id.editor, no_id.operating_system) == (None, None, None)


def test_without_the_file_the_three_columns_are_null_everywhere(without_lookup):
    for beat in (r for r in without_lookup if isinstance(r, Heartbeat)):
        assert (beat.user_agent, beat.editor, beat.operating_system) == (None, None, None)


def test_the_lookup_changes_nothing_else(with_lookup, without_lookup):
    def strip(result):
        if isinstance(result, Heartbeat):
            return result.model_dump(exclude={"user_agent", "editor", "operating_system"})
        return result

    assert [strip(r) for r in with_lookup] == [strip(r) for r in without_lookup]


def test_ids_become_source_row_id_and_machine(with_lookup):
    first = with_lookup[0]
    assert (first.source_row_id, first.machine) == ("hb-0001", "machine-aaa")


def test_the_format_and_float_time(with_lookup):
    assert {r.source_format for r in with_lookup if isinstance(r, Heartbeat)} == {SOURCE_FORMAT}
    assert [r.time for r in with_lookup[:4]] == [
        SECONDS + 0.25,
        SECONDS + 30.5,
        SECONDS + 80,
        SECONDS + 110.5,
    ]


def test_created_at_is_iso_text_converted(with_lookup):
    assert with_lookup[0].created_at == SECONDS + 1


def test_an_ai_model_in_the_row_is_kept(with_lookup):
    assert with_lookup[1].ai_model == "claude-sonnet-5-5"
    assert with_lookup[1].ai_cached_input_tokens == 8000


def test_every_accepted_key_has_a_home():
    renamed = {"id": "source_row_id", "machine_name_id": "machine", "user_agent_id": None}
    mapped = {renamed.get(key, key) for key in ACCEPTED} - {None}
    assert mapped <= Heartbeat.model_fields.keys()


GOOD = {"time": 1_700_000_000.5, "entity": "/a.py"}


class TestDependencies:
    def deps(self, value):
        result = parse_row(0, {**GOOD, "dependencies": value})
        assert isinstance(result, Heartbeat)
        return result.dependencies

    def test_a_comma_separated_string_becomes_a_list(self):
        assert self.deps("flask, requests,numpy") == ["flask", "requests", "numpy"]

    def test_a_single_name(self):
        assert self.deps("flask") == ["flask"]

    def test_an_empty_string_is_null(self):
        assert self.deps("") is None

    def test_only_commas_and_spaces_is_null(self):
        assert self.deps(" , ,") is None

    def test_a_list_is_kept_as_it_is(self):
        assert self.deps(["numpy", "pandas"]) == ["numpy", "pandas"]

    def test_null_stays_null(self):
        assert self.deps(None) is None

    def test_a_number_is_rejected(self):
        assert isinstance(parse_row(0, {**GOOD, "dependencies": 7}), Rejected)


class TestRejects:
    def test_a_time_without_an_offset(self, with_lookup):
        assert "no UTC offset" in with_lookup[4].reason

    def test_an_unknown_key_is_named(self, with_lookup):
        assert with_lookup[5].reason == "unknown field: editor"

    def test_a_row_reports_every_problem_and_the_lookup_does_not_hide_one(self, with_lookup):
        reason = with_lookup[6].reason
        assert "lineno: Value error, expected a number, not a boolean" in reason
        assert "dependencies: Input should be a valid list" in reason

    def test_a_missing_time(self, with_lookup):
        assert with_lookup[7].reason == "time: Field required"

    def test_a_row_that_is_not_an_object(self, with_lookup):
        assert with_lookup[8] == Rejected(8, "row is not a JSON object", "hb-0009")


ITEM = {"id": "u1", "value": "wakatime/v2 (linux)", "editor": "Vim", "os": "Linux"}


class TestUserAgentsFile:
    def load(self, tmp_path, document):
        path = tmp_path / "agents.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return load_user_agents(path)

    def test_the_fixture_file(self, user_agents):
        assert set(user_agents) == {"ua-1", "ua-2", "ua-3"}
        assert user_agents["ua-3"] == UserAgent(
            "wakatime/v2.28.4 (darwin-23.1.0-arm64) go1.24.0 vscode/1.95.0 vscode-wakatime/25.0.0",
            "VS Code",
            "Mac",
        )

    @pytest.mark.parametrize("shape", ["data list", "bare list", "data object", "bare object"])
    def test_every_shape_the_response_may_have(self, tmp_path, shape):
        document = {
            "data list": {"data": [ITEM]},
            "bare list": [ITEM],
            "data object": {"data": ITEM},
            "bare object": ITEM,
        }[shape]
        assert self.load(tmp_path, document) == {
            "u1": UserAgent("wakatime/v2 (linux)", "Vim", "Linux")
        }

    def test_missing_fields_are_none_and_a_numeric_id_is_text(self, tmp_path):
        assert self.load(tmp_path, [{"id": 5}]) == {"5": UserAgent(None, None, None)}

    def test_extra_keys_are_ignored(self, tmp_path):
        loaded = self.load(tmp_path, [{**ITEM, "ai_model": "x", "is_desktop_app": True}])
        assert loaded["u1"].editor == "Vim"

    @pytest.mark.parametrize("document", [[{"value": "no id"}], "text", 5, {"data": 5}, [1, 2]])
    def test_a_file_of_the_wrong_shape_is_an_error(self, tmp_path, document):
        with pytest.raises(UserAgentFileError, match="expected a list"):
            self.load(tmp_path, document)

    def test_text_that_is_not_json_is_an_error(self, tmp_path):
        path = tmp_path / "agents.json"
        path.write_text("{oops", encoding="utf-8")
        with pytest.raises(UserAgentFileError, match="not valid JSON"):
            load_user_agents(path)

    def test_a_gzipped_file_is_read(self, tmp_path):
        path = tmp_path / "agents.json.gz"
        path.write_bytes(gzip.compress(json.dumps([ITEM]).encode()))
        assert load_user_agents(path)["u1"].os == "Linux"


class TestStream:
    def test_an_empty_dump_gives_nothing(self):
        assert list(read(io.BytesIO(b'{"days": []}'))) == []

    def test_a_day_without_heartbeats_gives_nothing(self):
        assert list(read(io.BytesIO(b'{"days": [{"date": "2023-11-14"}]}'))) == []

    def test_rows_of_later_days_follow_those_of_earlier_ones(self):
        document = {"days": [{"heartbeats": [{"time": 1_700_000_000.5}]}, {"heartbeats": [7]}]}
        results = list(read(io.BytesIO(json.dumps(document).encode())))
        assert [type(r) for r in results] == [Heartbeat, Rejected]
        assert results[1].index == 1


@pytest.mark.parametrize("wrap", ["gzip", "zip"])
def test_a_wrapped_dump_reads_the_same_as_the_plain_file(tmp_path, with_lookup, user_agents, wrap):
    content = DUMP.read_bytes()
    path = tmp_path / "dump"
    if wrap == "gzip":
        path.write_bytes(gzip.compress(content))
    else:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("heartbeats.json", content)
    assert read_file(path, user_agents) == with_lookup
