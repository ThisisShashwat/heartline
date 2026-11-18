"""The feature export through the redactor (backlog T057).

Two sessions of subject `me` at 09:00 UTC on 14 November 2023: three heartbeats 30 s and 60 s apart,
then one an hour later. Under `--runs` the first is inside the run `20231114T085955Z` and the second
inside `20231114T095955Z`. Every figure is worked out where it is used.
"""

import json
from pathlib import Path

import duckdb
import pytest

from factories import heartbeat
from features.evaluation import NINE
from heartline.durations.base import EngineParams
from heartline.features.assemble import META_COLUMNS
from heartline.features.export import export_features
from heartline.features.labels import LABEL_COLUMNS, RunWindow
from heartline.privacy.export import WEEK_S, Redaction
from heartline.privacy.pseudonymize import Pseudonymizer
from heartline.privacy.scan import LeakFound
from heartline.privacy.sessions import RUN, SUBJECT, TIMES, redact_sessions

SALT = bytes(range(32))
FIRST_RUN, SECOND_RUN = "20231114T085955Z", "20231114T095955Z"
WINDOWS = [
    RunWindow(FIRST_RUN, "autonomous", "v2.28.4", NINE - 5, NINE + 1800),
    RunWindow(SECOND_RUN, "human-prompted", "v2.28.4", NINE + 3000, NINE + 4000),
]


@pytest.fixture
def stored(store):
    store(
        [
            heartbeat(time=NINE + 0.5, entity="/f0.py", project="acme-billing"),
            heartbeat(time=NINE + 30.5, entity="/f1.py", project="acme-billing"),
            heartbeat(time=NINE + 90.5, entity="/f2.go", project="acme-billing"),
            heartbeat(time=NINE + 3600, entity="/f3.py", project="acme-billing"),
        ]
    )


def written(con, path: Path, redaction: Redaction | None = None, windows=None):
    """Export the features of `me` to `path`, raw or through `redact_sessions`, as the command
    does, and give back the rows (a dict each) and what the redaction reports."""
    held = []

    def rewrite(connection, subject, query):
        done = redact_sessions(connection, subject, query, redaction)
        held.append(done)
        return f"SELECT * FROM {done.table} ORDER BY {done.order}"

    export_features(
        con,
        "me",
        path,
        EngineParams(),
        windows=windows,
        rewrite=None if redaction is None else rewrite,
    )
    with duckdb.connect() as reader:
        found = reader.execute(f"SELECT * FROM read_parquet('{path.as_posix()}')")
        names = [column[0] for column in found.description]
        rows = [dict(zip(names, row, strict=True)) for row in found.fetchall()]
    return rows, (held[0] if held else None)


def without(rows: list[dict], *names: str) -> list[dict]:
    return [{k: v for k, v in row.items() if k not in names} for row in rows]


def redaction(**options) -> Redaction:
    return Redaction(SALT, **options)


class TestTheTableIsTheSameLessFourColumns:
    def test_the_features_the_labels_and_the_order_are_what_the_raw_export_has(
        self, con, stored, tmp_path
    ):
        raw, _ = written(con, tmp_path / "raw.parquet", windows=WINDOWS)
        redacted, _ = written(con, tmp_path / "redacted.parquet", redaction(), WINDOWS)
        assert len(raw) == len(redacted) == 2
        assert without(redacted, SUBJECT, RUN) == without(raw, SUBJECT, RUN)
        assert [r["label"] for r in redacted] == ["autonomous", "human-prompted"]

    def test_the_subject_is_its_pseudonym_or_the_label(self, con, stored, tmp_path):
        rows, held = written(con, tmp_path / "a.parquet", redaction())
        assert {r[SUBJECT] for r in rows} == {Pseudonymizer(SALT).whole("subject", "me")}
        assert held.subject == rows[0][SUBJECT]
        labelled, _ = written(con, tmp_path / "b.parquet", redaction(subject_label="person-7"))
        assert {r[SUBJECT] for r in labelled} == {"person-7"}

    def test_a_run_id_becomes_a_pseudonym_that_names_the_same_run(self, con, stored, tmp_path):
        # Never kept: a run id is a start time, and a shift that left it would give the shift away.
        rows, _ = written(con, tmp_path / "out.parquet", redaction(), WINDOWS)
        expected = [Pseudonymizer(SALT).whole(RUN, run) for run in (FIRST_RUN, SECOND_RUN)]
        assert [r[RUN] for r in rows] == expected
        assert all(run.startswith("run-") for run in expected)
        assert len(set(expected)) == 2
        assert [r["wakatime_cli"] for r in rows] == ["v2.28.4", "v2.28.4"]

    def test_a_table_with_no_runs_has_no_run_column_to_treat(self, con, stored, tmp_path):
        rows, held = written(con, tmp_path / "out.parquet", redaction())
        assert RUN not in rows[0]
        assert set(held.columns) == {SUBJECT, *TIMES}

    def test_the_names_are_the_ones_the_features_package_writes(self):
        assert SUBJECT in META_COLUMNS
        assert set(TIMES) <= set(META_COLUMNS)
        assert RUN in LABEL_COLUMNS


class TestTheTimes:
    def test_a_shift_moves_the_two_times_and_no_feature(self, con, stored, tmp_path):
        raw, _ = written(con, tmp_path / "raw.parquet")
        shifted, _ = written(con, tmp_path / "later.parquet", redaction(shift_weeks=2))
        for after, before in zip(shifted, raw, strict=True):
            assert after["start_time"] == before["start_time"] + 2 * WEEK_S
            assert after["end_time"] == before["end_time"] + 2 * WEEK_S
        assert without(shifted, *TIMES, SUBJECT) == without(raw, *TIMES, SUBJECT)

    def test_a_cut_takes_the_fraction_off_the_two_times(self, con, stored, tmp_path):
        # Session 0 starts at 09:00:00.5 and ends at 09:01:30.5: 09:00:00 and 09:01:30 cut.
        cut, _ = written(con, tmp_path / "out.parquet", redaction(whole_seconds=True))
        assert (cut[0]["start_time"], cut[0]["end_time"]) == (NINE, NINE + 90)
        assert (cut[1]["start_time"], cut[1]["end_time"]) == (NINE + 3600, NINE + 3600)

    def test_a_shift_out_of_the_band_is_refused_before_anything_is_written(
        self, con, stored, tmp_path
    ):
        with pytest.raises(ValueError, match="moves 2 heartbeats outside"):
            written(con, tmp_path / "out.parquet", redaction(shift_weeks=5000))
        assert not (tmp_path / "out.parquet").exists()


class TestTheGateAndTheReport:
    def test_a_run_label_that_is_a_stored_name_stops_the_export(self, con, stored, tmp_path):
        windows = [RunWindow(FIRST_RUN, "acme-billing", "v2.28.4", NINE - 5, NINE + 1800)]
        with pytest.raises(LeakFound, match=r"column label: 1 value\(s\) hold a stored value"):
            written(con, tmp_path / "out.parquet", redaction(), windows)
        assert not (tmp_path / "out.parquet").exists()

    def test_an_email_address_in_a_run_s_cli_version_stops_it_too(self, con, stored, tmp_path):
        windows = [RunWindow(FIRST_RUN, "autonomous", "dev@example.com", NINE - 5, NINE + 1800)]
        with pytest.raises(LeakFound, match=r"column wakatime_cli: 1 value\(s\) hold an email"):
            written(con, tmp_path / "out.parquet", redaction(), windows)
        assert not (tmp_path / "out.parquet").exists()

    def test_a_label_the_caller_chose_is_not_a_leak_even_when_it_is_a_stored_name(
        self, con, stored, tmp_path
    ):
        rows, held = written(con, tmp_path / "out.parquet", redaction(subject_label="acme-billing"))
        assert {r[SUBJECT] for r in rows} == {"acme-billing"}
        assert held.scan.clean

    def test_the_report_counts_the_treated_columns_and_names_the_rest(self, con, stored, tmp_path):
        rows, held = written(
            con, tmp_path / "out.parquet", redaction(shift_weeks=1, whole_seconds=True), WINDOWS
        )
        report = held.report(len(rows), redaction(shift_weeks=1, whole_seconds=True), "parquet")
        assert report["kind"] == "features"
        assert report["rows"] == 2
        assert report["subject"] == rows[0][SUBJECT]
        assert report["options"] == {
            "subject_label": None,
            "times": {"shifted": True, "whole_seconds": True},
        }
        assert report["columns"] == {
            "subject": {"treatment": "pseudonymised", "values": 2, "distinct": 1},
            "start_time": {"treatment": "shifted and truncated", "values": 2, "distinct": 2},
            "end_time": {"treatment": "shifted and truncated", "values": 2, "distinct": 2},
            "run_id": {"treatment": "pseudonymised", "values": 2, "distinct": 2},
        }
        assert {"session_id", "label", "wakatime_cli", "heartbeats"} <= set(report["kept"])
        assert not {SUBJECT, RUN, *TIMES} & set(report["kept"])
        assert report["scan"]["hits"] == 0

    def test_the_report_holds_no_original_value_and_no_shift(self, con, stored, tmp_path):
        rows, held = written(
            con, tmp_path / "out.parquet", redaction(shift_weeks=417), windows=WINDOWS
        )
        text = json.dumps(held.report(len(rows), redaction(shift_weeks=417), "parquet"))
        for secret in (FIRST_RUN, SECOND_RUN, "acme-billing", str(417 * WEEK_S), "shift_weeks"):
            assert secret not in text

    def test_it_can_run_twice_on_one_connection(self, con, stored, tmp_path):
        first, _ = written(con, tmp_path / "a.parquet", redaction(), WINDOWS)
        second, _ = written(con, tmp_path / "b.parquet", redaction(), WINDOWS)
        assert first == second
