"""The synthetic generator and its `human` profile (backlog T059).

The generator is for tests and demos. What these tests hold it to: the file says it is synthetic,
the same seed gives the same bytes, the real import runner reads it cleanly under the format
`synthetic`, the header's total is what the Hackatime engine computes for the rows, and the
profile's day has the shape its docstring says, within wide margins (it is random).
"""

import itertools
import json
from collections import Counter
from datetime import date, datetime, timedelta

import duckdb
import pytest

from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.durations.report import subject_relation
from heartline.ingest.formats.hackatime_export import EXPORT_FIELDS
from heartline.ingest.runner import import_file
from heartline.store.migrate import migrate
from heartline.synth.generator import (
    DEFAULT_START,
    MAX_DAYS,
    NOTE,
    PROFILES,
    export_rows,
    tally,
    write_export,
)

START = date(2024, 1, 1)  # a Monday


@pytest.fixture(scope="module")
def two_weeks(tmp_path_factory):
    path = tmp_path_factory.mktemp("synth") / "human.json"
    written = write_export(path, "human", 14, 0, START)
    return path, written


def loaded(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class TestItSaysItIsSynthetic:
    def test_the_header_carries_the_marker_and_what_made_the_file(self, two_weeks):
        info = loaded(two_weeks[0])["export_info"]
        assert info["synthetic"] == {
            "note": NOTE,
            "generator": "heartline synth",
            "profile": "human",
            "label": "human",
            "seed": 0,
            "days": 14,
            "start_date": "2024-01-01",
        }
        assert NOTE.startswith("SYNTHETIC DATA")
        assert "never present it as real" in NOTE

    def test_no_name_in_the_rows_could_be_a_person_s(self, two_weeks):
        rows = loaded(two_weeks[0])["heartbeats"]
        assert {row["machine"] for row in rows} == {"synthetic-machine"}
        assert all(row["project"].startswith("synthetic-") for row in rows)
        assert all(row["entity"].startswith("/home/synthetic/") for row in rows)

    def test_the_file_is_imported_as_the_format_synthetic(self, con, two_weeks):
        summary = import_file(con, two_weeks[0], "demo")
        assert summary.source_format == "synthetic"
        stored = con.execute("SELECT DISTINCT source_format FROM heartbeats").fetchall()
        assert stored == [("synthetic",)]
        meta = con.execute("SELECT meta FROM imports").fetchone()[0]
        assert json.loads(meta)["export_info"]["synthetic"]["note"] == NOTE

    def test_forcing_the_export_format_still_keeps_the_marker_in_the_import_record(
        self, con, two_weeks
    ):
        summary = import_file(con, two_weeks[0], "demo", format="hackatime-export")
        assert summary.source_format == "hackatime-export"
        meta = con.execute("SELECT meta FROM imports").fetchone()[0]
        assert "SYNTHETIC DATA" in json.loads(meta)["export_info"]["synthetic"]["note"]


class TestItIsDeterministic:
    def test_the_same_arguments_give_the_same_bytes(self, tmp_path):
        a, b = tmp_path / "a.json", tmp_path / "b.json"
        write_export(a, "human", 5, 7, START)
        write_export(b, "human", 5, 7, START)
        assert a.read_bytes() == b.read_bytes()

    @pytest.mark.parametrize(
        "other",
        [{"seed": 8}, {"days": 6}, {"start": date(2024, 2, 5)}],
        ids=["seed", "days", "start"],
    )
    def test_each_argument_changes_the_file(self, tmp_path, other):
        args = {"profile": "human", "days": 5, "seed": 7, "start": START} | other
        write_export(tmp_path / "a.json", "human", 5, 7, START)
        write_export(tmp_path / "b.json", **args)
        assert (tmp_path / "a.json").read_bytes() != (tmp_path / "b.json").read_bytes()

    def test_the_file_has_unix_line_ends_on_every_platform(self, two_weeks):
        assert b"\r" not in two_weeks[0].read_bytes()

    def test_a_golden_of_the_first_rows(self, tmp_path):
        # Pinned so that a change to the generator is a decision and not an accident: seed 0 from
        # Monday 2024-01-01, the first heartbeat of the first worked day.
        rows = list(export_rows("human", 3, 0, START))
        first = rows[0]
        assert (first["id"], first["time"]) == (1, "2024-01-01T08:36:33+00:00")
        assert first["created_at"] == "2024-01-01T08:36:34+00:00"
        assert (first["entity"], first["project"], first["language"]) == (
            "/home/synthetic/synthetic-web/src/billing1.ts",
            "synthetic-web",
            "TypeScript",
        )
        # The count the generator gave when this was written, over the days Monday to Wednesday.
        # It is not derived from anything: it moves when the generator does, which is the point.
        assert len(rows) == 600
        assert rows[-1]["time"] == "2024-01-03T16:42:26+00:00"


class TestItReadsBackCleanly:
    def test_every_row_is_read_stored_and_none_rejected(self, con, two_weeks):
        path, written = two_weeks
        summary = import_file(con, path, "demo")
        assert (summary.inserted, summary.duplicate, summary.rejected) == (written.rows, 0, 0)
        assert summary.warnings == []  # export_info's count agrees with the rows

    def test_the_keys_are_the_exports_fields(self, two_weeks):
        rows = loaded(two_weeks[0])["heartbeats"]
        wanted = [*EXPORT_FIELDS, "time", "created_at", "updated_at"]
        assert all(sorted(row) == sorted(wanted) for row in rows)
        assert all(list(row)[:4] == ["id", "time", "created_at", "updated_at"] for row in rows)

    def test_the_ids_count_from_one_and_the_times_only_go_forward(self, two_weeks):
        rows = loaded(two_weeks[0])["heartbeats"]
        assert [row["id"] for row in rows] == list(range(1, len(rows) + 1))
        times = [datetime.fromisoformat(row["time"]) for row in rows]
        assert all(later > earlier for earlier, later in itertools.pairwise(times))
        assert all(time.microsecond == 0 for time in times)  # whole seconds, like an export

    def test_the_headers_total_is_what_the_hackatime_engine_computes(self, two_weeks):
        # The engine on the stored rows and the generator's own sum agree: 14 days, whole seconds.
        path, written = two_weeks
        con = duckdb.connect()
        migrate(con)
        import_file(con, path, "demo")
        with subject_relation(con, "demo") as relation:
            credits = ENGINES["hackatime"].credits(con, relation, EngineParams())
            ((total,),) = credits.aggregate("sum(credit_s)").fetchall()
        con.close()
        assert (
            total
            == written.total_duration_s
            == loaded(path)["export_info"]["total_duration_seconds"]
        )


class TestTheTally:
    def test_gaps_are_capped_at_120_seconds_and_the_first_heartbeat_adds_nothing(self):
        # Heartbeats at 10, 40 and 400 s: gaps of 30 and 360 s, credited 30 and 120.
        times = (datetime(2024, 1, 1, 0, 0, s).isoformat() + "+00:00" for s in (10, 40))
        later = ["2024-01-01T00:06:40+00:00"]
        assert tally(iter([*times, *later])) == (3, 150)

    def test_none_is_none(self):
        assert tally(iter([])) == (0, 0)


@pytest.fixture(scope="module")
def sixty(tmp_path_factory):
    path = tmp_path_factory.mktemp("sixty") / "human.json"
    write_export(path, "human", 60, 3, START)
    return loaded(path)["heartbeats"]


class TestTheHumanProfile:
    """The bounds are wide around what seeds 3, 11 and 40 gave over 60 days when this was written
    (run 017): a weekday 1.8 to 3.4 times a weekend day, 38 to 39 percent of the gaps within a
    block at most 120 s and 35 to 37 percent in (120, 145] s, 17 to 18 percent writes, 25 percent
    of heartbeats on another file than the one before, 95 to 97 percent between 08:00 and 18:00."""

    def test_weekdays_are_busier_than_weekends(self, sixty):
        # Worked chance 0.88 to 0.92 on a weekday against 0.35 and 0.2 on the weekend: about 3.3
        # times as many heartbeats in expectation, but only 17 weekend days are drawn.
        per_day = Counter(datetime.fromisoformat(row["time"]).date() for row in sixty)
        days = [START + timedelta(days=n) for n in range(60)]
        weekday = [per_day[d] for d in days if d.weekday() < 5]
        weekend = [per_day[d] for d in days if d.weekday() >= 5]
        assert sum(weekday) / len(weekday) > 1.5 * sum(weekend) / len(weekend)

    def test_the_hours_are_working_hours(self, sixty):
        hours = Counter(datetime.fromisoformat(row["time"]).hour for row in sixty)
        daytime = sum(n for hour, n in hours.items() if 8 <= hour < 18)
        night = sum(n for hour, n in hours.items() if hour < 5 or hour >= 23)
        assert daytime > 0.8 * len(sixty)
        assert night < 0.02 * len(sixty)

    def test_a_good_share_of_the_gaps_sit_just_above_the_cap(self, sixty):
        # The plugin's two minute throttle, which the docstring of the profile assumes: a
        # heartbeat when 120 s have passed and the next thing happens, so many gaps are 120 s and
        # a little. Hackatime caps those at 120 s.
        times = [datetime.fromisoformat(row["time"]).timestamp() for row in sixty]
        gaps = [b - a for a, b in itertools.pairwise(times)]
        within_blocks = [g for g in gaps if g < 1800]
        under = sum(g <= 120 for g in within_blocks) / len(within_blocks)
        just_over = sum(120 < g <= 145 for g in within_blocks) / len(within_blocks)
        assert 0.25 < under < 0.6
        assert 0.2 < just_over < 0.55

    def test_a_person_writes_a_minority_of_the_time_and_changes_file_now_and_then(self, sixty):
        writes = sum(row["is_write"] for row in sixty) / len(sixty)
        switches = sum(a["entity"] != b["entity"] for a, b in itertools.pairwise(sixty))
        assert 0.05 < writes < 0.35
        assert 0.05 < switches / len(sixty) < 0.45

    def test_there_are_no_ai_fields(self, sixty):
        ai = [k for k in sixty[0] if k.startswith("ai_") or k == "human_line_changes"]
        assert ai
        assert all(row[k] is None for row in sixty for k in ai)


class TestWhatItRefuses:
    def test_an_unknown_profile(self):
        with pytest.raises(ValueError, match="unknown profile 'robot', expected one of: human"):
            export_rows("robot", 3, 0, START)

    @pytest.mark.parametrize("days", [0, -1, MAX_DAYS + 1])
    def test_days_out_of_range(self, days):
        with pytest.raises(ValueError, match="days must be from 1 to 3650"):
            export_rows("human", days, 0, START)

    @pytest.mark.parametrize(
        ("days", "start"),
        [(3650, date(2030, 1, 1)), (10, date(2001, 9, 8)), (5, date(2033, 5, 16))],
    )
    def test_a_span_outside_the_times_heartline_reads(self, days, start):
        with pytest.raises(ValueError, match="leave the times heartline reads"):
            export_rows("human", days, 0, start)

    def test_nothing_is_written_for_a_refusal(self, tmp_path):
        with pytest.raises(ValueError, match="unknown profile"):
            write_export(tmp_path / "x.json", "robot", 3, 0, START)
        assert not (tmp_path / "x.json").exists()

    def test_the_last_day_that_fits(self):
        # a day and its margin end before 2e9
        rows = list(export_rows("human", 1, 0, date(2033, 5, 16)))
        assert rows


def test_the_default_start_is_a_monday_and_the_profiles_are_these():
    assert DEFAULT_START.weekday() == 0
    assert list(PROFILES) == ["human", "autonomous", "prompted"]
    assert [p.label for p in PROFILES.values()] == ["human", "autonomous", "human-prompted"]
