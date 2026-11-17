import json

import pytest
from pydantic import ValidationError

from factories import heartbeat
from heartline.model.heartbeat import LIST_FIELDS, Heartbeat

SECONDS = 1_700_000_000.0


def errors_of(**fields) -> list[dict]:
    with pytest.raises(ValidationError) as error:
        Heartbeat(**fields)
    return error.value.errors()


def failing_field(**fields) -> str:
    """The one field that makes an otherwise valid heartbeat fail."""
    [error] = errors_of(**{"source_format": "x", "time": SECONDS, **fields})
    return error["loc"][0]


def test_only_source_format_and_time_are_required():
    beat = Heartbeat(source_format="wakatime-cli-json", time=SECONDS)
    assert beat.time == SECONDS
    assert beat.model_dump(exclude={"source_format", "time"}) == dict.fromkeys(
        Heartbeat.model_fields.keys() - {"source_format", "time"}
    )


def test_missing_time_is_an_error():
    assert errors_of(source_format="wakatime-cli-json")[0]["loc"] == ("time",)


def test_unknown_fields_are_rejected():
    [error] = errors_of(source_format="x", time=SECONDS, projekt="typo")
    assert error["type"] == "extra_forbidden"


def test_store_owned_columns_are_not_model_fields():
    assert not {"seq", "subject", "import_id", "dedupe_key"} & Heartbeat.model_fields.keys()


def test_heartbeats_are_immutable():
    with pytest.raises(ValidationError):
        heartbeat().time = 1.0


class TestStrings:
    def test_nul_bytes_are_stripped(self):
        beat = heartbeat(entity="/src/a\x00pp.py", project="de\x00mo")
        assert (beat.entity, beat.project) == ("/src/app.py", "demo")

    def test_empty_string_becomes_none(self):
        assert heartbeat(branch="", editor="").branch is None

    def test_string_of_only_nul_bytes_becomes_none(self):
        assert heartbeat(machine="\x00\x00").machine is None

    def test_whitespace_is_kept(self):
        assert heartbeat(branch=" ").branch == " "

    def test_empty_source_format_is_an_error(self):
        assert errors_of(source_format="", time=SECONDS)[0]["loc"] == ("source_format",)

    def test_numeric_source_row_id_becomes_text(self):
        assert heartbeat(source_row_id=12345).source_row_id == "12345"

    def test_other_text_fields_do_not_accept_numbers(self):
        assert failing_field(project=12345) == "project"

    def test_dependencies_are_cleaned_item_by_item(self):
        assert heartbeat(dependencies=["num\x00py", "pandas"]).dependencies == ["numpy", "pandas"]

    def test_empty_dependency_list_is_kept(self):
        assert heartbeat(dependencies=[]).dependencies == []


class TestTimes:
    def test_time_is_normalised(self):
        assert heartbeat(time=1_700_000_000_123).time == pytest.approx(1_700_000_000.123)

    def test_iso_time_with_offset_is_accepted(self):
        assert heartbeat(time="2023-11-15T03:43:20+05:30").time == SECONDS

    def test_created_at_is_normalised(self):
        assert heartbeat(created_at="2023-11-14T22:13:20Z").created_at == SECONDS

    def test_empty_created_at_becomes_none(self):
        assert heartbeat(created_at="").created_at is None

    def test_bad_time_reports_the_reason(self):
        [error] = errors_of(source_format="x", time="2023-11-14T22:13:20")
        assert error["loc"] == ("time",)
        assert "no UTC offset" in error["msg"]

    def test_bad_created_at_rejects_the_row(self):
        assert failing_field(created_at=5) == "created_at"

    def test_boolean_is_not_a_time(self):
        assert errors_of(source_format="x", time=True)[0]["loc"] == ("time",)


class TestNumbers:
    def test_int32_bounds(self):
        assert heartbeat(lineno=2**31 - 1, lines=-(2**31)).lines == -(2**31)
        assert failing_field(lineno=2**31) == "lineno"
        assert failing_field(lines=-(2**31) - 1) == "lines"

    def test_int64_bounds(self):
        assert heartbeat(ai_input_tokens=2**63 - 1).ai_input_tokens == 2**63 - 1
        assert failing_field(ai_output_tokens=2**63) == "ai_output_tokens"

    def test_ai_line_changes_can_be_negative(self):
        assert heartbeat(ai_line_changes=-12).ai_line_changes == -12

    def test_zero_is_kept_and_not_confused_with_none(self):
        beat = heartbeat(ai_line_changes=0, ai_prompt_length=0)
        assert (beat.ai_line_changes, beat.ai_prompt_length) == (0, 0)

    def test_fractional_integer_is_an_error(self):
        assert failing_field(lineno=3.5) == "lineno"

    def test_boolean_is_not_a_number(self):
        [error] = errors_of(source_format="x", time=SECONDS, lineno=True)
        assert "not a boolean" in error["msg"]

    def test_is_write_accepts_booleans(self):
        assert heartbeat(is_write=True).is_write is True
        assert heartbeat(is_write=False).is_write is False


class TestCleaningPass:
    def test_every_bad_time_is_reported_under_its_own_field(self):
        errors = errors_of(source_format="x", time="yesterday", created_at="2023-11-14T22:13:20")
        assert [error["loc"] for error in errors] == [("time",), ("created_at",)]

    def test_a_bad_time_does_not_hide_the_other_bad_fields(self):
        errors = errors_of(source_format="x", time="yesterday", lineno=2**31, project=True)
        assert [error["loc"] for error in errors] == [("time",), ("project",), ("lineno",)]

    def test_cleaning_text_does_not_hide_a_bad_time(self):
        assert failing_field(project="de\x00mo", created_at=5) == "created_at"

    def test_boolean_is_not_text(self):
        assert failing_field(project=True) == "project"
        assert failing_field(source_row_id=True) == "source_row_id"

    def test_an_existing_heartbeat_passes_through(self):
        beat = heartbeat()
        assert Heartbeat.model_validate(beat) is beat

    def test_json_input_is_cleaned_too(self):
        row = {"source_format": "x", "time": "2023-11-14T22:13:20Z", "branch": "", "project": "a\0"}
        beat = Heartbeat.model_validate_json(json.dumps(row))
        assert (beat.time, beat.branch, beat.project) == (SECONDS, None, "a")

    def test_list_fields_constant_names_every_list_field(self):
        properties = Heartbeat.model_json_schema()["properties"]
        arrays = {name for name, spec in properties.items() if "array" in str(spec)}
        assert arrays == set(LIST_FIELDS)
