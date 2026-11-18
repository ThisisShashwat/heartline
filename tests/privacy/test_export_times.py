"""`Redaction.shift_weeks` and `whole_seconds` on the heartbeat export (backlog T057).

The times are 1,700,000,000 s (Tuesday 2023-11-14 22:13:20 UTC) plus fractions. Every figure is
worked out in the test that uses it.
"""

import itertools
import json
from pathlib import Path

import duckdb
import pytest

from factories import heartbeat
from heartline.privacy.export import Redaction, export_heartbeats

SALT = bytes(range(32))
START = 1_700_000_000.0
WEEK = 7 * 24 * 3600


def redaction(**options) -> Redaction:
    return Redaction(SALT, **options)


def rows_of(path: Path) -> list[dict]:
    with duckdb.connect() as con:
        cursor = con.execute(f"SELECT * FROM read_parquet('{path.as_posix()}') ORDER BY time, seq")
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def times_of(path: Path) -> list[tuple]:
    return [(row["time"], row["created_at"]) for row in rows_of(path)]


def without_times(path: Path) -> list[dict]:
    return [
        {k: v for k, v in row.items() if k not in ("time", "created_at")} for row in rows_of(path)
    ]


@pytest.fixture
def timed(store):
    """Three heartbeats 30.25 s then 29.5 s apart, a `created_at` on two of them."""
    store(
        [
            heartbeat(time=START + 0.75, created_at=START + 5.25, entity="/a.py"),
            heartbeat(time=START + 31.0, created_at=None, entity="/b.py"),
            heartbeat(time=START + 60.5, created_at=START + 62.5, entity="/c.py"),
        ]
    )


class TestAShift:
    def test_it_moves_every_time_by_whole_weeks_and_leaves_nothing_else(self, con, timed, tmp_path):
        export_heartbeats(con, "me", tmp_path / "plain.parquet", redaction())
        export_heartbeats(con, "me", tmp_path / "later.parquet", redaction(shift_weeks=2))
        assert times_of(tmp_path / "later.parquet") == [
            (START + 0.75 + 2 * WEEK, START + 5.25 + 2 * WEEK),  # exact: same binade, whole shift
            (START + 31.0 + 2 * WEEK, None),  # NULL stays NULL
            (START + 60.5 + 2 * WEEK, START + 62.5 + 2 * WEEK),
        ]
        assert without_times(tmp_path / "later.parquet") == without_times(
            tmp_path / "plain.parquet"
        )

    def test_a_negative_shift_moves_back(self, con, timed, tmp_path):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction(shift_weeks=-3))
        assert times_of(tmp_path / "out.parquet")[1] == (START + 31.0 - 3 * WEEK, None)

    def test_the_weekday_and_the_gaps_survive(self, con, timed, tmp_path):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction(shift_weeks=17))
        times = [t for t, _ in times_of(tmp_path / "out.parquet")]
        assert [t % WEEK for t in times] == [(START + s) % WEEK for s in (0.75, 31.0, 60.5)]
        assert [b - a for a, b in itertools.pairwise(times)] == [30.25, 29.5]

    def test_the_last_shift_that_stays_in_the_band_is_allowed_and_one_more_week_is_not(
        self, con, timed, tmp_path
    ):
        # 496 weeks is 299,980,800 s, so the last time, 1,700,000,060.5, becomes 1,999,980,860.5
        # (under the band's end of 2,000,000,000). 497 weeks gives 2,000,585,660.5: over it.
        export_heartbeats(con, "me", tmp_path / "ok.parquet", redaction(shift_weeks=496))
        with pytest.raises(ValueError, match="moves 3 heartbeats outside"):
            export_heartbeats(con, "me", tmp_path / "no.parquet", redaction(shift_weeks=497))
        assert not (tmp_path / "no.parquet").exists()
        assert not (tmp_path / "no.parquet.report.json").exists()

    def test_and_the_same_at_the_start_of_the_band(self, con, timed, tmp_path):
        # The first time is 1,700,000,000.75. 1,157 weeks back is 1,000,246,400.75 (at least 1e9),
        # 1,158 weeks back is 999,641,600.75.
        export_heartbeats(con, "me", tmp_path / "ok.parquet", redaction(shift_weeks=-1157))
        with pytest.raises(ValueError, match="outside the times heartline reads"):
            export_heartbeats(con, "me", tmp_path / "no.parquet", redaction(shift_weeks=-1158))

    def test_the_band_includes_its_start_and_excludes_its_end(self, con, store, tmp_path):
        # The band is [1,000,000,000, 2,000,000,000): one week back from 1,000,604,800 lands on
        # the start and is kept, one week on from 1,999,395,200 lands on the end and is refused.
        store([heartbeat(time=1_000_604_800.0, entity="/a.py")])
        export_heartbeats(con, "me", tmp_path / "ok.parquet", redaction(shift_weeks=-1))
        assert times_of(tmp_path / "ok.parquet") == [(1_000_000_000.0, None)]
        store([heartbeat(time=1_999_395_200.0, entity="/b.py")])
        with pytest.raises(ValueError, match="moves 1 heartbeats outside"):
            export_heartbeats(con, "me", tmp_path / "no.parquet", redaction(shift_weeks=1))

    def test_a_created_at_out_of_the_band_alone_refuses_the_shift(self, con, store, tmp_path):
        # 400 weeks back is 241,920,000 s: the time lands at 1,658,080,000 (fine) and created_at
        # at 958,080,000 (below 1e9).
        store([heartbeat(time=1_900_000_000.0, created_at=1_200_000_000.0, entity="/a.py")])
        with pytest.raises(ValueError, match="moves 1 heartbeats outside"):
            export_heartbeats(con, "me", tmp_path / "out.parquet", redaction(shift_weeks=-400))

    @pytest.mark.parametrize("weeks", [1.5, True, "2"])
    def test_it_is_a_whole_number_of_weeks(self, weeks):
        with pytest.raises(ValueError, match="whole number of weeks"):
            redaction(shift_weeks=weeks)


class TestWholeSeconds:
    def test_every_time_is_cut_down(self, con, timed, tmp_path):
        export_heartbeats(con, "me", tmp_path / "out.parquet", redaction(whole_seconds=True))
        assert times_of(tmp_path / "out.parquet") == [
            (START, START + 5.0),  # 0.75 -> 0 and 5.25 -> 5
            (START + 31.0, None),  # a whole second stays as it is
            (START + 60.0, START + 62.0),  # 60.5 -> 60 and 62.5 -> 62
        ]

    def test_a_shift_and_a_cut_together(self, con, timed, tmp_path):
        both = redaction(shift_weeks=1, whole_seconds=True)
        export_heartbeats(con, "me", tmp_path / "out.parquet", both)
        assert times_of(tmp_path / "out.parquet")[0] == (START + WEEK, START + 5.0 + WEEK)

    def test_times_that_are_whole_already_are_not_counted_as_changed(self, con, store, tmp_path):
        store([heartbeat(time=START + 10, entity="/a.py"), heartbeat(time=START + 20)])
        done = export_heartbeats(con, "me", tmp_path / "out.parquet", redaction(whole_seconds=True))
        report = json.loads(done.report_path.read_text(encoding="utf-8"))
        assert report["columns"]["time"]["changed"] == 0


class TestTheReport:
    def test_it_says_the_times_changed_and_never_by_how_much(self, con, timed, tmp_path):
        done = export_heartbeats(
            con, "me", tmp_path / "out.parquet", redaction(shift_weeks=417, whole_seconds=True)
        )
        text = done.report_path.read_text(encoding="utf-8")
        report = json.loads(text)
        assert report["options"]["times"] == {"shifted": True, "whole_seconds": True}
        assert "shift_weeks" not in text
        assert str(417 * WEEK) not in text
        # All 3 times differ from what is stored, and so do the 2 created_at values that exist.
        assert report["columns"]["time"] == {
            "treatment": "shifted and truncated",
            "values": 3,
            "distinct": 3,
            "changed": 3,
        }
        assert report["columns"]["created_at"] == {
            "treatment": "shifted and truncated",
            "values": 2,
            "distinct": 2,
            "changed": 2,
        }

    def test_each_option_alone_is_named(self, con, timed, tmp_path):
        shifted = export_heartbeats(con, "me", tmp_path / "a.parquet", redaction(shift_weeks=1))
        cut = export_heartbeats(con, "me", tmp_path / "b.parquet", redaction(whole_seconds=True))
        treatments = [
            json.loads(done.report_path.read_text(encoding="utf-8"))["columns"]["time"]["treatment"]
            for done in (shifted, cut)
        ]
        assert treatments == ["shifted", "truncated"]

    def test_without_options_the_times_are_kept(self, con, timed, tmp_path):
        done = export_heartbeats(con, "me", tmp_path / "out.parquet", redaction())
        report = json.loads(done.report_path.read_text(encoding="utf-8"))
        assert report["options"]["times"] == {"shifted": False, "whole_seconds": False}
        assert report["columns"]["time"]["treatment"] == "kept"
        assert report["columns"]["created_at"]["changed"] == 0
