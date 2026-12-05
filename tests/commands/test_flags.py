"""`heartline flags` through the CLI.

The database holds eight heartbeats of the subject `me`. Seven are at T, T+1, ... T+6 with a
`created_at` 1,000 s before their time, so `future_time` has seven rows, each 1,000 s ahead. The
eighth is at T+100, an `ai coding` heartbeat whose `created_at` is two days after its time, so
`late_arrival` has one row of 172,800 s (48.0 h). Every time is a whole second, but the source has
no fractions, so `whole_second_times` has none. They are one session of seven gaps (six of 1 s
and one of 94 s), too few and too uneven for the session flags, so each has none.
"""

import json

import pytest
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app
from heartline.flags.rules import all_flags
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

runner = CliRunner(env={"COLUMNS": "200"})
T = 1_700_000_000.0  # 2023-11-14 22:13:20 UTC, which is 2023-11-15 03:43:20 in Asia/Kolkata


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("flags") / "flags.duckdb"
    rows = [heartbeat(time=T + n, entity=f"/f{n}", created_at=T + n - 1000) for n in range(7)] + [
        heartbeat(time=T + 100, entity="/late", category="ai coding", created_at=T + 100 + 172_800)
    ]
    con = connect(path)
    migrate(con)
    insert_batch(con, create_import(con, "me", "hackatime-export"), "me", rows)
    con.close()
    return path


def flags(db, *args):
    return runner.invoke(app, ["flags", *args, "--db", str(db)])


def cells(line):
    return [cell.strip() for cell in line.strip("│ ").split("│")]


def table_rows(output):
    return [cells(line) for line in output.splitlines() if line.startswith("│")]


def test_the_summary_says_how_much_evidence_each_flag_has_and_that_it_is_not_a_verdict(db):
    result = flags(db)
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0] == f"subject me, {len(all_flags())} flags checked, 2 with evidence"
    assert lines[1] == "Flags are evidence for a human reviewer, not verdicts."
    named = {"flag", *(flag.id for flag in all_flags())}
    summary = [row for row in table_rows(result.output) if row[0] in named]  # not wrapped lines
    found = {"future_time": "7", "late_arrival": "1"}  # the rest have none
    assert [row[:2] for row in summary] == [
        ["flag", "evidence"],
        *([flag.id, found.get(flag.id, "0")] for flag in all_flags()),
    ]


def test_the_heading_says_how_many_flags_have_evidence(db):
    """On a subject with none the table is a column of zeros, and a reader had to scan it."""
    checked = flags(db, "--flag", "whole_second_times", "--flag", "sparse_prompts")
    assert checked.output.splitlines()[0] == "subject me, 2 flags checked, none with evidence"
    one = flags(db, "--flag", "future_time")
    assert one.output.splitlines()[0] == "subject me, 1 flag checked, 1 with evidence"
    both = flags(db, "--flag", "future_time", "--flag", "late_arrival", "--flag", "sparse_prompts")
    assert both.output.splitlines()[0] == "subject me, 3 flags checked, 2 with evidence"


def test_a_flag_with_evidence_shows_its_caveat_and_the_first_rows(db):
    result = flags(db, "--flag", "future_time", "--limit", "2", "--tz", "Asia/Kolkata")
    assert result.exit_code == 0, result.output
    assert "future_time: 7 evidence rows (tolerance_s=300)" in result.output
    assert "could also be: A device clock set ahead" in result.output
    rows = table_rows(result.output)
    assert rows[-3:] == [
        ["time", "value", "detail"],
        [
            "2023-11-15 03:43:20",
            "1000",
            "time is 1000.0 s after created_at, when the server received it",
        ],
        [
            "2023-11-15 03:43:21",
            "1000",
            "time is 1000.0 s after created_at, when the server received it",
        ],
    ]
    assert "and 5 more, see --limit" in result.output


def test_a_flag_without_evidence_has_no_section(db):
    output = flags(db, "--flag", "whole_second_times").output
    assert "whole_second_times: " not in output
    assert "could also be" not in output


def test_limit_zero_shows_no_rows_but_the_count(db):
    output = flags(db, "--flag", "late_arrival", "--limit", "0").output
    assert "late_arrival: 1 evidence row (min_lag_s=86400)" in output
    assert "and 1 more, see --limit" in output


def test_late_arrival_shows_the_lag_and_the_category(db):
    rows = table_rows(flags(db, "--flag", "late_arrival").output)
    assert rows[-1] == [
        "2023-11-14 22:15:00",
        "172800",
        "created_at is 48.0 h after time (category ai coding)",
    ]


def test_the_window_narrows_the_evidence(db):
    # --until is the 2023-11-14 22:13:23 instant, so T, T+1 and T+2 are in and the rest are out.
    output = flags(db, "--flag", "future_time", "--until", "2023-11-14T22:13:23+00:00").output
    assert "future_time: 3 evidence rows" in output


def test_json_has_every_flag_with_its_settings_and_evidence(db):
    result = flags(db, "--json", "--limit", "1")
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["subject"] == "me"
    assert report["note"] == "Flags are evidence for a human reviewer, not verdicts."
    by_id = {entry["id"]: entry for entry in report["flags"]}
    assert list(by_id) == [flag.id for flag in all_flags()]
    future = by_id["future_time"]
    assert future["settings"] == {"tolerance_s": 300.0}
    assert future["evidence_count"] == 7
    assert future["evidence"] == [
        {
            "seq": future["evidence"][0]["seq"],
            "start_time": T,
            "end_time": T,
            "value": 1000.0,
            "detail": "time is 1000.0 s after created_at, when the server received it",
        }
    ]
    assert by_id["whole_second_times"]["evidence"] == []
    assert by_id["late_arrival"]["caveat"].startswith("wakatime-cli's offline queue")


@pytest.fixture(scope="module")
def day(tmp_path_factory):
    """145 heartbeats 600 s apart: 144 gaps of exactly 600 s over 86,400 s = 24 h, so
    `metronomic_cadence` and `continuous_coverage` each have one session as evidence."""
    path = tmp_path_factory.mktemp("day") / "day.duckdb"
    rows = [heartbeat(time=T + 600 * n, entity=f"/f{n}") for n in range(145)]
    con = connect(path)
    migrate(con)
    insert_batch(con, create_import(con, "me", "hackatime-export"), "me", rows)
    con.close()
    return path


def counts(path, *args):
    """The evidence count of every flag, from the JSON report."""
    result = flags(path, "--json", *args)
    assert result.exit_code == 0, result.output
    return {entry["id"]: entry["evidence_count"] for entry in json.loads(result.output)["flags"]}


def toml(tmp_path, text):
    path = tmp_path / "heartline.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_session_flags_follow_the_threshold(day):
    whole = counts(day)
    assert (whole["metronomic_cadence"], whole["continuous_coverage"]) == (1, 1)
    # a threshold under 600 s ends a session at every gap: 145 sessions of one heartbeat
    split = counts(day, "--threshold", "599")
    assert (split["metronomic_cadence"], split["continuous_coverage"]) == (0, 0)


def test_a_threshold_in_the_config_changes_the_outcome(db, tmp_path):
    # every future_time row is 1,000 s ahead: it has to be more than the tolerance
    assert counts(db)["future_time"] == 7
    kept = toml(tmp_path, "[flags.future_time]\ntolerance_s = 999")
    assert counts(db, "--config", str(kept))["future_time"] == 7
    dropped = toml(tmp_path, "[flags.future_time]\ntolerance_s = 1000")
    assert counts(db, "--config", str(dropped))["future_time"] == 0
    # the Markdown report still says what was checked, though nothing was found
    report = flags(db, "--flag", "future_time", "--markdown", "--config", str(dropped)).output
    assert "## `future_time`: no evidence" in report
    assert "- `tolerance_s` = 1000 (changed, the default is 300)" in report


def test_the_session_threshold_in_the_config_applies_and_the_option_wins_over_it(day, tmp_path):
    config = str(toml(tmp_path, "[sessions]\nthreshold_s = 599"))
    assert counts(day, "--config", config)["continuous_coverage"] == 0
    assert counts(day, "--config", config, "--threshold", "900")["continuous_coverage"] == 1


def test_heartline_toml_in_the_working_directory_is_read_when_it_exists(db, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert counts(db)["future_time"] == 7  # no file yet
    toml(tmp_path, "[flags.future_time]\ntolerance_s = 1000")
    assert counts(db)["future_time"] == 0
    # an explicit file takes the place of it
    other = tmp_path / "other.toml"
    other.write_text("", encoding="utf-8")
    assert counts(db, "--config", str(other))["future_time"] == 7


def test_the_markdown_report_has_the_fixed_sentence_and_the_changed_threshold(db, tmp_path):
    config = toml(tmp_path, "[flags.future_time]\ntolerance_s = 700")
    result = flags(db, "--markdown", "--limit", "1", "--config", str(config))
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[:3] == [
        "# Flag report",
        "",
        "Flags are evidence for a human reviewer, not verdicts.",
    ]
    assert "- `tolerance_s` = 700 (changed, the default is 300)" in lines
    assert "## `future_time`: 7 evidence rows" in lines
    assert "and 6 more, not shown" in lines


def test_json_and_markdown_together_are_refused(db):
    result = flags(db, "--json", "--markdown")
    assert result.exit_code == 1
    assert "error: choose one of --json and --markdown" in result.output


def test_a_bad_config_is_an_error_and_not_a_traceback(db, tmp_path):
    for text, message in (
        ("[flags.nope]\nx = 1", "error: unknown flag 'nope'"),
        ("[flags.future_time]\nnope = 1", "error: flag future_time has no parameter nope"),
        ("[flags.future_time]\ntolerance_s = -1", "tolerance_s must be from 0 to inf, got -1"),
        ("[flags.future_time]\ntolerance_s = 'x'", "must be a number"),
        ("[sessions]\nthreshold_s = 0", "the session threshold must be a positive number"),
        ("[unknown]\nx = 1", "unknown section unknown"),
        ("not toml [", "is not valid TOML"),
    ):
        result = flags(db, "--config", str(toml(tmp_path, text)))
        assert result.exit_code == 1, text
        assert message in result.output, text
        assert "Traceback" not in result.output
    missing = flags(db, "--config", str(tmp_path / "none.toml"))
    assert missing.exit_code == 1
    assert "cannot read" in missing.output


def test_a_wrong_choice_is_an_error_and_not_a_traceback(db):
    for args, message in (
        (["--flag", "nope"], "error: unknown flag 'nope'"),
        (["--scope", "nope"], "error: unknown scope 'nope'"),
        (["--tz", "Nowhere/Land"], "error: unknown time zone 'Nowhere/Land'"),
        (["--subject", "you"], "error: no heartbeats for subject 'you'"),
        (["--threshold", "0"], "error: the session threshold must be a positive number"),
    ):
        result = flags(db, *args)
        assert result.exit_code == 1, args
        assert message in result.output, args
        assert "Traceback" not in result.output


def test_a_missing_database_says_so(tmp_path):
    result = flags(tmp_path / "none.duckdb")
    assert result.exit_code == 1
    assert "no database at" in result.output
