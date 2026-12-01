"""`heartline cohort`: the three commands over the cohort library (T080a).

The numbers are the library's, which `tests/cohort` holds to the per-subject builders, so what is
tested here is that the commands connect to it. On three real subjects of one day each, `--json` is
the library's own output and the listing shows its numbers. With a library call replaced by a table
worked out by hand, every option arrives where it should and the printing is exactly what the
figures say. What a user gets wrong is an `error:` line before any subject is read.
"""

import json
from dataclasses import replace
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from closeness import close
from heartline.cli import app
from heartline.cohort.columns import cohort_columns
from heartline.cohort.evidence import EvidenceTable, FlagInfo, SubjectEvidence, build_evidence_table
from heartline.cohort.evidence import as_dict as evidence_dict
from heartline.cohort.outliers import as_dict as outliers_dict
from heartline.cohort.outliers import find_outliers
from heartline.cohort.subject import FlagCount
from heartline.cohort.table import CohortTable, build_cohort_table
from heartline.cohort.write import render_json
from heartline.durations.base import EngineParams
from heartline.store.connect import connect
from jsondoc import unwrap
from synthetic_cohort import LABELS, SUBJECTS, import_synthetic

runner = CliRunner(env={"COLUMNS": "200"})


def invoke(*args, db: Path):
    return runner.invoke(app, [*args, "--db", str(db)])


def fails_with(result, *words):
    """An `error:` line with `words` in it and exit status 1, never a traceback."""
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert result.exit_code == 1, result.output
    assert result.output.startswith("error:"), result.output
    for word in words:
        assert word in result.output


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    return import_synthetic(tmp_path_factory.mktemp("cohort-cmd") / "small.duckdb")


@pytest.fixture(scope="module")
def one(tmp_path_factory):
    return import_synthetic(tmp_path_factory.mktemp("cohort-one") / "one.duckdb", SUBJECTS[:1])


@pytest.fixture(scope="module")
def library(small):
    """The cohort table and the evidence table of the same database, default options."""
    with connect(small, read_only=True) as con:
        return build_cohort_table(con, EngineParams()), build_evidence_table(con, EngineParams())


def cells(output: str, name: str) -> list[str]:
    """The cells of the Rich table row whose first cell is `name`."""
    for line in output.splitlines():
        parts = [part.strip() for part in line.split("│")[1:-1]]
        if line.startswith("│") and parts[0] == name:
            return parts
    raise AssertionError(f"no row for {name!r} in\n{output}")


def handmade(counts: list[int]) -> CohortTable:
    """Subjects `s1`, `s2`, ... with the number in `counts` in every numeric column, so a robust z
    comes from the list alone. Odd subjects are labelled `human`, even ones are not."""
    columns = tuple(cohort_columns([], []))
    rows = []
    for number, count in enumerate(counts, start=1):
        values = {"subject": f"s{number}", "label": "human" if number % 2 else None}
        values |= {c.name: float(count) if c.dtype == "DOUBLE" else count for c in columns[2:]}
        rows.append(tuple(values[c.name] for c in columns))
    return CohortTable(columns, tuple(rows), EngineParams(), 900.0, "fingerprint")


@pytest.fixture
def table_calls(monkeypatch):
    """Replaces the library's table with `handmade([1, 2, 3])`, and records what it was asked."""
    calls = []

    def fake(con, params, features=None, labels=None, threshold_s=900.0, overrides=None, workers=1):
        calls.append(
            {
                "params": params,
                "labels": labels,
                "threshold_s": threshold_s,
                "overrides": overrides,
                "workers": workers,
            }
        )
        return handmade([1, 2, 3])

    monkeypatch.setattr("heartline.commands.cohort.build_cohort_table", fake)
    return calls


class TestTable:
    def test_json_is_the_library_table(self, small, library):
        result = invoke("cohort", "table", "--json", db=small)
        assert result.exit_code == 0, result.output
        assert close(json.loads(result.output), json.loads(render_json(library[0])))

    def test_json_with_workers_is_the_same_table(self, small, library):
        result = invoke("cohort", "table", "--json", "--workers", "3", db=small)
        assert result.exit_code == 0, result.output
        assert close(json.loads(result.output), json.loads(render_json(library[0])))

    def test_the_listing_has_the_librarys_numbers_in_name_order(self, small, library):
        table = library[0]
        result = invoke("cohort", "table", db=small)
        assert result.exit_code == 0, result.output
        lines = result.output.splitlines()
        assert lines[0].startswith("3 subjects, a session ends after 900 s")
        order = [next(i for i, line in enumerate(lines) if name in line) for name in SUBJECTS]
        assert order == sorted(order)
        for index, subject in enumerate(table.values("subject")):
            row = cells(result.output, subject)
            numbers = [table.values(name)[index] for name in ("heartbeats", "active_days")]
            numbers.append(table.values("sessions")[index])
            assert row[2:5] == [str(v) for v in numbers]
            credit = table.values("credited_s_hackatime")[index]
            assert row[5] == f"{credit:.1f}"

    def test_the_credit_of_each_engine_is_a_column(self, small):
        output = invoke("cohort", "table", db=small).output
        for engine in ("hackatime", "wakatime", "wakapi"):
            assert f"{engine} s" in output

    def test_the_notes_say_where_the_other_columns_are(self, small, library):
        output = invoke("cohort", "table", db=small).output
        assert f"{len(library[0].columns)} columns in all" in output
        assert "--json or --out FILE" in output

    def test_limit_shows_the_first_subjects_and_says_how_many_are_left(self, small):
        output = invoke("cohort", "table", "--limit", "2", db=small).output
        assert "autonomous-1" in output
        assert "human-1" in output
        assert "prompted-1" not in output
        assert "and 1 more subject, see --limit" in output

    def test_a_database_with_no_subject_says_so(self, tmp_path):
        db = tmp_path / "empty.duckdb"
        assert runner.invoke(app, ["db", "init", "--db", str(db)]).exit_code == 0
        result = invoke("cohort", "table", db=db)
        assert result.exit_code == 0, result.output
        assert result.output.strip() == "no subject has heartbeats in this database."


class TestOptionsReachTheLibrary:
    def test_the_defaults(self, small, table_calls):
        assert invoke("cohort", "table", db=small).exit_code == 0
        (call,) = table_calls
        params = call["params"]
        assert (params.tz, params.window, params.scope) == ("UTC", None, "all")
        assert (call["labels"], call["threshold_s"], call["overrides"]) == (None, 900.0, {})
        assert call["workers"] == 1

    def test_workers_reach_the_table_and_the_evidence(self, small, table_calls, evidence_calls):
        assert invoke("cohort", "table", "--workers", "4", db=small).exit_code == 0
        assert invoke("cohort", "outliers", "--workers", "3", db=small).exit_code == 0
        assert invoke("cohort", "flags", "--workers", "2", db=small).exit_code == 0
        assert [call["workers"] for call in table_calls] == [4, 3]
        assert [call["workers"] for call in evidence_calls] == [2]

    @pytest.mark.parametrize("workers", ["0", "-2", "1.5", "many"])
    def test_workers_that_are_not_a_whole_number_of_at_least_one_are_a_usage_error(
        self, small, table_calls, evidence_calls, workers
    ):
        for command in ("table", "outliers", "flags"):
            assert invoke("cohort", command, "--workers", workers, db=small).exit_code == 2
        assert table_calls == []
        assert evidence_calls == []

    def test_zone_scope_and_window(self, small, table_calls):
        args = ["--tz", "Asia/Kolkata", "--scope", "coding_only"]
        args += ["--since", "2024-01-02", "--until", "2024-01-04"]
        assert invoke("cohort", "table", *args, db=small).exit_code == 0
        params = table_calls[0]["params"]
        assert (params.tz, params.scope) == ("Asia/Kolkata", "coding_only")
        # Midnight of the 2nd and of the 4th in Kolkata, which is 5 h 30 min ahead of UTC.
        assert params.window == (1704133800.0, 1704306600.0)

    def test_the_threshold_and_the_config(self, small, table_calls, tmp_path):
        config = tmp_path / "t.toml"
        config.write_text("[sessions]\nthreshold_s = 450\n[flags.future_time]\ntolerance_s = 30\n")
        assert invoke("cohort", "table", "--config", str(config), db=small).exit_code == 0
        assert invoke("cohort", "table", "--config", str(config), "--threshold", "60", db=small)
        assert [c["threshold_s"] for c in table_calls] == [450.0, 60.0]
        assert table_calls[0]["overrides"] == {"future_time": {"tolerance_s": 30.0}}

    def test_a_labels_file_adds_to_the_labels_of_the_headers(self, small, table_calls, tmp_path):
        labels = tmp_path / "labels.csv"
        labels.write_text("subject,label\nhuman-1,human\n", encoding="utf-8")
        assert invoke("cohort", "table", "--labels", str(labels), db=small).exit_code == 0
        assert table_calls[0]["labels"] == LABELS

    def test_the_root_options_reach_it_too(self, small, table_calls):
        result = runner.invoke(app, ["--db", str(small), "--tz", "Asia/Kolkata", "cohort", "table"])
        assert result.exit_code == 0, result.output
        assert table_calls[0]["params"].tz == "Asia/Kolkata"


class TestWritingTheTable:
    def test_a_json_file_is_the_library_table(self, small, library, tmp_path):
        out = tmp_path / "cohort.json"
        result = invoke("cohort", "table", "--out", str(out), db=small)
        assert result.exit_code == 0, result.output
        assert close(
            json.loads(out.read_text(encoding="utf-8")), json.loads(render_json(library[0]))
        )
        columns = len(library[0].columns)
        assert result.output.splitlines()[0] == f"wrote 3 subjects with {columns} columns to {out}"
        assert "raw" in result.output

    def test_a_parquet_file_reads_back(self, small, library, tmp_path):
        out = tmp_path / "cohort.parquet"
        assert invoke("cohort", "table", "--out", str(out), db=small).exit_code == 0
        query = (
            f"SELECT subject, sessions, credited_s_hackatime FROM read_parquet('{out.as_posix()}')"
        )
        found = duckdb.sql(query).fetchall()
        table = library[0]
        expected = list(
            zip(
                table.values("subject"),
                table.values("sessions"),
                table.values("credited_s_hackatime"),
                strict=True,
            )
        )
        assert close([list(row) for row in found], [list(row) for row in expected])

    def test_json_and_out_print_the_json_and_write_the_file(self, small, table_calls, tmp_path):
        out = tmp_path / "cohort.json"
        result = invoke("cohort", "table", "--json", "--out", str(out), db=small)
        assert result.exit_code == 0, result.output
        assert unwrap(result.output)["rows"][0]["subject"] == "s1"
        assert out.read_text(encoding="utf-8") == result.output

    def test_a_file_that_exists_is_refused_before_any_subject_is_read(
        self, small, table_calls, tmp_path
    ):
        out = tmp_path / "cohort.json"
        out.write_text("mine", encoding="utf-8")
        fails_with(invoke("cohort", "table", "--out", str(out), db=small), str(out), "--overwrite")
        assert out.read_text(encoding="utf-8") == "mine"
        assert table_calls == []

    def test_overwrite_replaces_it(self, small, table_calls, tmp_path):
        out = tmp_path / "cohort.json"
        out.write_text("mine", encoding="utf-8")
        result = invoke("cohort", "table", "--out", str(out), "--overwrite", db=small)
        assert result.exit_code == 0, result.output
        assert json.loads(out.read_text(encoding="utf-8"))["rows"]

    @pytest.mark.parametrize("name", ["cohort", "cohort.csv", "cohort.json.bak"])
    def test_a_name_that_is_not_json_or_parquet_is_refused(
        self, small, table_calls, tmp_path, name
    ):
        result = invoke("cohort", "table", "--out", str(tmp_path / name), db=small)
        fails_with(result, name, ".json or .parquet")
        assert table_calls == []

    def test_a_missing_folder_is_refused(self, small, table_calls, tmp_path):
        out = tmp_path / "nowhere" / "cohort.json"
        fails_with(invoke("cohort", "table", "--out", str(out), db=small), "nowhere")
        assert table_calls == []


class TestWhatTheTableRefuses:
    """All of these fail before the first subject is read, so they take no time."""

    def test_a_labels_file_that_names_nobody_stored(self, small, tmp_path):
        labels = tmp_path / "labels.csv"
        labels.write_text("subject,label\nnobody,human\n", encoding="utf-8")
        fails_with(invoke("cohort", "table", "--labels", str(labels), db=small), "nobody")

    def test_a_labels_file_that_disagrees_with_a_header(self, small, tmp_path):
        labels = tmp_path / "labels.csv"
        labels.write_text("subject,label\nhuman-1,autonomous\n", encoding="utf-8")
        fails_with(
            invoke("cohort", "table", "--labels", str(labels), db=small), "human-1", "header"
        )

    def test_a_labels_file_that_is_not_there(self, small, tmp_path):
        missing = tmp_path / "none.csv"
        fails_with(invoke("cohort", "table", "--labels", str(missing), db=small), "none.csv")

    def test_a_threshold_that_is_not_positive(self, small):
        fails_with(invoke("cohort", "table", "--threshold", "0", db=small), "threshold")

    def test_a_config_with_a_flag_that_does_not_exist(self, small, tmp_path):
        config = tmp_path / "t.toml"
        config.write_text("[flags.nope]\nx = 1\n", encoding="utf-8")
        fails_with(invoke("cohort", "table", "--config", str(config), db=small), "nope")

    def test_a_limit_of_zero_is_a_usage_error(self, small):
        assert invoke("cohort", "table", "--limit", "0", db=small).exit_code == 2

    def test_no_command_takes_a_subject(self, small):
        for command in ("table", "outliers", "flags"):
            assert invoke("cohort", command, "--subject", "human-1", db=small).exit_code == 2


class TestOutliers:
    def test_json_is_the_librarys(self, small, library):
        result = invoke("cohort", "outliers", "--json", db=small)
        assert result.exit_code == 0, result.output
        expected = json.loads(json.dumps(outliers_dict(find_outliers(library[0]))))
        assert close(unwrap(result.output), expected)

    def test_three_subjects_get_the_spread_and_no_outlier(self, small, library):
        output = invoke("cohort", "outliers", db=small).output
        lines = output.splitlines()
        assert lines[0] == "3 subjects, outliers beyond a robust z of 3.5"
        assert (
            lines[1]
            == "An outlier is unusual compared with this cohort and says nothing about why."
        )
        assert "Fewer than 8 subjects say nothing about what is usual" in output
        table = library[0]
        row = cells(output, "heartbeats")
        values = table.values("heartbeats")
        assert row[1] == "3"
        assert row[2] == f"{sorted(values)[1]:g}"

    def test_nine_subjects_have_the_outlier_worked_out_in_the_docs(
        self, small, table_calls, monkeypatch
    ):
        # Every numeric column holds 1, 2, 3, 4, 5, 6, 7, 8, 100: median 5, MAD 2, so the last
        # subject's robust z is (100 - 5) / (1.4826 * 2) = 32.04 and nobody else's is beyond 3.5.
        monkeypatch.setattr(
            "heartline.commands.cohort.build_cohort_table",
            lambda *args, **kwargs: handmade([1, 2, 3, 4, 5, 6, 7, 8, 100]),
        )
        output = invoke("cohort", "outliers", "--column", "sessions", db=small).output
        assert cells(output, "sessions") == ["sessions", "s9", "human", "100", "+32.04", "5"]
        assert output.splitlines()[0] == "9 subjects, outliers beyond a robust z of 3.5"
        assert "Fewer than 8" not in output
        # --column asked for the spread of the column as well: 9 subjects, median 5, p10 1.8,
        # p90 26.4 and MAD 2.
        rows = [line for line in output.splitlines() if line.strip("│ ").startswith("sessions")]
        assert [part.strip() for part in rows[1].strip("│ ").split("│")] == [
            "sessions",
            "9",
            "5",
            "1.8",
            "26.4",
            "2",
        ]

    def test_a_column_that_cannot_be_tested_is_counted_not_listed(self, small, monkeypatch):
        # Eight subjects with the same number everywhere: the MAD is 0 in every numeric column.
        monkeypatch.setattr(
            "heartline.commands.cohort.build_cohort_table",
            lambda *args, **kwargs: handmade([7] * 8),
        )
        output = invoke("cohort", "outliers", db=small).output
        assert "no subject is beyond that in any column." in output
        assert "8 columns have no outlier test" in output

    def test_the_limit_and_the_columns_reach_the_library(self, small, table_calls):
        result = invoke("cohort", "outliers", "--z-limit", "2", "--column", "sessions", db=small)
        assert result.exit_code == 0, result.output
        assert result.output.splitlines()[0] == "3 subjects, outliers beyond a robust z of 2"
        assert cells(result.output, "sessions")[1] == "3"
        assert "heartbeats" not in result.output

    def test_a_cohort_of_one_is_refused_and_says_why(self, one):
        fails_with(
            invoke("cohort", "outliers", db=one),
            "unusual compared with the rest of a cohort",
            "autonomous-1",
            "no rest",
        )

    def test_a_database_with_no_subject_is_refused(self, tmp_path):
        db = tmp_path / "empty.duckdb"
        assert runner.invoke(app, ["db", "init", "--db", str(db)]).exit_code == 0
        fails_with(invoke("cohort", "outliers", db=db), "no subject")

    @pytest.mark.parametrize("limit", ["0", "-1", "inf", "nan"])
    def test_a_limit_that_is_not_positive_is_refused_before_any_subject_is_read(
        self, small, table_calls, limit
    ):
        fails_with(invoke("cohort", "outliers", "--z-limit", limit, db=small), "positive")
        assert table_calls == []

    @pytest.mark.parametrize("name", ["nope", "label", "subject"])
    def test_a_column_that_is_not_numeric_is_refused_before_any_subject_is_read(
        self, small, table_calls, name
    ):
        fails_with(invoke("cohort", "outliers", "--column", name, db=small), name, "numeric")
        assert table_calls == []


def evidence_by_hand() -> EvidenceTable:
    """Three subjects and two flags. `s1` has evidence of `a` (3 pieces in 2 sessions holding 120.5
    s) and none of `b`, `s2` has none, `s3` has 1 piece of `a` (1 session, 30 s) and 5 of `b` (4
    sessions, 600.25 s)."""
    infos = (
        FlagInfo("a", "what a shows", "a could be a holiday", {"x": 1.0}),
        FlagInfo("b", "what b shows", "b could be a script", {}),
    )
    none = FlagCount(0, 0, 0.0)
    subjects = (
        SubjectEvidence("s1", "human", {"a": FlagCount(3, 2, 120.5), "b": none}),
        SubjectEvidence("s2", None, {"a": none, "b": none}),
        SubjectEvidence("s3", "human", {"a": FlagCount(1, 1, 30.0), "b": FlagCount(5, 4, 600.25)}),
    )
    return EvidenceTable(infos, (), subjects, None)


@pytest.fixture
def evidence_calls(monkeypatch):
    calls = []

    def fake(
        con,
        params,
        flag_ids=None,
        labels=None,
        threshold_s=900.0,
        overrides=None,
        sort=None,
        workers=1,
    ):
        calls.append(
            {"flags": flag_ids, "sort": sort, "threshold_s": threshold_s, "workers": workers}
        )
        return replace(evidence_by_hand(), sort=sort)

    monkeypatch.setattr("heartline.commands.cohort.build_evidence_table", fake)
    return calls


class TestFlags:
    def test_json_is_the_librarys(self, small, library):
        result = invoke("cohort", "flags", "--json", db=small)
        assert result.exit_code == 0, result.output
        expected = json.loads(json.dumps(evidence_dict(library[1])))
        assert close(unwrap(result.output), expected)

    def test_json_with_workers_is_the_same_evidence(self, small, library):
        result = invoke("cohort", "flags", "--json", "--workers", "3", db=small)
        assert result.exit_code == 0, result.output
        expected = json.loads(json.dumps(evidence_dict(library[1])))
        assert close(unwrap(result.output), expected)

    def test_the_listing_shows_the_flags_with_evidence_by_subject(self, small, evidence_calls):
        output = invoke("cohort", "flags", db=small).output
        lines = output.splitlines()
        assert lines[0] == "3 subjects, 2 flags checked, in order of subject"
        assert lines[1] == "Flags are evidence for a human reviewer, not verdicts."
        assert cells(output, "s1") == ["s1", "human", "a", "evidence", "3", "2", "120.5"]
        assert cells(output, "s3") == ["s3", "human", "a", "evidence", "1", "1", "30.0"]
        # A subject's second flag has its subject and label left blank.
        assert cells(output, "") == ["", "", "b", "evidence", "5", "4", "600.2"]
        assert "s2" not in output.replace("s2 ", "")
        assert "1 subject has no evidence of these flags." in output

    def test_each_flag_with_evidence_says_what_else_could_explain_it(self, small, evidence_calls):
        output = invoke("cohort", "flags", db=small).output
        assert "a (heartbeat): could also be: a could be a holiday" in output
        assert "b (heartbeat): could also be: b could be a script" in output

    def test_the_notes_come_in_the_two_groups_with_the_signs_of_nobody_attending_first(
        self, small, monkeypatch
    ):
        by_hand = evidence_by_hand()
        context = replace(by_hand.flags[1], role="context", unit="session")
        monkeypatch.setattr(
            "heartline.commands.cohort.build_evidence_table",
            lambda *args: replace(by_hand, flags=(by_hand.flags[0], context)),
        )
        output = invoke("cohort", "flags", db=small).output
        lines = output.splitlines()
        evidence = lines.index("Signs that nobody was attending (role evidence):")
        produced = lines.index("What produced these heartbeats (role context):")
        assert evidence < produced
        assert "a (heartbeat): could also be: a could be a holiday" in lines[evidence + 1]
        assert "b (session): could also be: b could be a script" in lines[produced + 1]
        assert cells(output, "") == ["", "", "b", "context", "5", "4", "600.2"]

    def test_limit_keeps_the_first_subjects_with_evidence(self, small, evidence_calls):
        output = invoke("cohort", "flags", "--limit", "1", db=small).output
        assert "s1" in output
        assert "s3" not in output
        assert "and 1 more subject with evidence, see --limit" in output
        assert "b could be a script" not in output

    def test_sort_and_flags_reach_the_library(self, small, evidence_calls):
        args = ["--flag", "a", "--flag", "b", "--sort", "a", "--threshold", "600"]
        assert invoke("cohort", "flags", *args, db=small).exit_code == 0
        assert evidence_calls == [
            {"flags": ["a", "b"], "sort": "a", "threshold_s": 600.0, "workers": 1}
        ]

    @pytest.mark.parametrize(
        ("sort", "said"),
        [
            ("a", "the most sessions with evidence of a first"),
            ("flag_a_credited_s", "flag_a_credited_s, largest first"),
            ("label", "in order of label"),
        ],
    )
    def test_the_order_is_named(self, small, evidence_calls, sort, said):
        output = invoke("cohort", "flags", "--sort", sort, db=small).output
        assert output.splitlines()[0] == f"3 subjects, 2 flags checked, {said}"

    def test_a_cohort_with_no_evidence_says_so(self, small, monkeypatch):
        quiet = evidence_by_hand()
        quiet = EvidenceTable(
            quiet.flags,
            quiet.columns,
            tuple(
                SubjectEvidence(s.subject, s.label, {k: FlagCount(0, 0, 0.0) for k in s.counts})
                for s in quiet.subjects
            ),
            None,
        )
        monkeypatch.setattr(
            "heartline.commands.cohort.build_evidence_table", lambda *args, **kwargs: quiet
        )
        output = invoke("cohort", "flags", db=small).output
        assert "3 subjects have no evidence of these flags." in output
        assert "could also be" not in output


class TestWhatFlagsRefuses:
    """All of these fail before the first subject is read."""

    def test_a_flag_that_does_not_exist(self, small):
        fails_with(invoke("cohort", "flags", "--flag", "nope", db=small), "nope")

    def test_a_sort_that_does_not_exist_lists_what_can_be_given(self, small):
        result = invoke("cohort", "flags", "--sort", "nope", db=small)
        fails_with(result, "nope", "one flag id", "late_arrival", "flag_late_arrival_sessions")

    def test_two_names_in_one_sort_are_refused(self, small):
        result = invoke("cohort", "flags", "--sort", "late_arrival,future_time", db=small)
        fails_with(result, "late_arrival,future_time", "one flag id")

    def test_a_sort_by_a_flag_that_was_not_asked_for_is_refused(self, small):
        args = ["--flag", "future_time", "--sort", "late_arrival"]
        fails_with(invoke("cohort", "flags", *args, db=small), "late_arrival")
