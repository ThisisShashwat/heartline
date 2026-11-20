"""Redaction changes names, not behaviour (architecture.md sections 8 and 9, backlog T057).

A redacted export, read back as heartbeats, must give the same credits under every engine, the same
sessions and the same feature vectors as the stored data it came from, and a shift of whole weeks
must change nothing but the absolute times. The properties run on generated heartbeats: paths with
a few levels and extensions (one of them not a plain one), apps, domains, projects (a missing one
and Hackatime's placeholder too), categories, writes and prompts.

What redaction does cost is in the goldens at the end, worked out by hand: two URLs of one host
become one entity, two home directories become one, and a shift across a daylight saving change
moves the local hour.
"""

import itertools
import tempfile
from pathlib import Path

import duckdb
import pytest
from hypothesis import given
from hypothesis import strategies as st

from budget import examples
from factories import ZONES, dyadic_gaps, dyadic_times, heartbeat
from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.durations.report import subject_relation
from heartline.features.assemble import feature_table
from heartline.features.groups import all_features
from heartline.ingest.runner import import_file
from heartline.privacy.export import WEEK_S, Redaction, export_heartbeats
from heartline.privacy.pseudonymize import Pseudonymizer
from heartline.sessions.sessionize import sessionize
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

SALT = bytes(range(32))
THRESHOLD_S = 900.0
SUBJECT = "me"
PSEUDONYMS = Pseudonymizer(SALT)

WORDS = ("alpha", "beta", "gamma", "delta")
EXTENSIONS = ("py", "ts", "go", "md", "final-acme")  # the last is not a plain extension
ROOTS = ("/work", "/srv/app", "C:\\work")
PROJECTS = (None, "alpha-billing", "beta-tools", "<<LAST_PROJECT>>")
CATEGORIES = ("coding", "ai coding", "browsing", None)
APPS = ("Slack", "Terminal")
HOSTS = ("example.com", "docs.example.org")


@st.composite
def entities(draw) -> tuple[str, str]:
    """An entity and its type. No two different ones here may become one pseudonym: `/work/a.py`
    and `C:\\work\\a.py` stay apart (the drive becomes `~drive`), each host is its own."""
    kind = draw(st.sampled_from(["file", "file", "file", "app", "domain"]))
    if kind == "app":
        return draw(st.sampled_from(APPS)), "app"
    if kind == "domain":
        return draw(st.sampled_from(HOSTS)), "domain"
    root = draw(st.sampled_from(ROOTS))
    folders = draw(st.lists(st.sampled_from(WORDS), max_size=3))
    name = f"{draw(st.sampled_from(WORDS))}.{draw(st.sampled_from(EXTENSIONS))}"
    return ("\\" if root.startswith("C:") else "/").join([root, *folders, name]), kind


@st.composite
def stored_heartbeats(draw):
    gaps = draw(st.lists(dyadic_gaps(), min_size=1, max_size=14))
    rows = []
    for time in itertools.accumulate(gaps, initial=draw(dyadic_times())):
        entity, kind = draw(entities())
        rows.append(
            heartbeat(
                time=time,
                entity=entity,
                type=kind,
                project=draw(st.sampled_from(PROJECTS)),
                category=draw(st.sampled_from(CATEGORIES)),
                is_write=draw(st.sampled_from((None, True, False))),
                ai_prompt_length=draw(st.sampled_from((None, 0, 40, 200))),
                ai_line_changes=draw(st.sampled_from((None, 0, 6))),
                human_line_changes=draw(st.sampled_from((None, 0, 3))),
            )
        )
    return rows


def stored(rows) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    migrate(con)
    insert_batch(con, create_import(con, SUBJECT, "hackatime-export"), SUBJECT, rows)
    return con


def redacted_copy(con, directory: Path, **options) -> duckdb.DuckDBPyConnection:
    """The redacted export of the stored subject, read back as heartbeats in a database of its own
    (the two dropped columns come back as NULL and a dummy key). The subject keeps its name, so
    the two databases answer to one name."""
    path = directory / "out.parquet"
    export_heartbeats(con, SUBJECT, path, Redaction(SALT, subject_label=SUBJECT, **options))
    back = duckdb.connect()
    migrate(back)
    back.execute(
        "INSERT INTO heartbeats BY NAME SELECT *, 'key-' || seq AS dedupe_key FROM read_parquet(?)",
        [path.as_posix()],
    )
    return back


def per_heartbeat_credit(con, engine) -> list[tuple]:
    with subject_relation(con, SUBJECT) as relation:
        table = engine.credits(con, relation, EngineParams())
        return table.project("seq, credit_s").order("seq").fetchall()


def credit_by_project(con, engine) -> dict:
    with subject_relation(con, SUBJECT) as relation:
        table = engine.credits(con, relation, EngineParams(group_by=("project",)))
        return dict(table.aggregate("project, sum(credit_s)", "project").fetchall())


def session_rows(con) -> list[tuple]:
    with subject_relation(con, SUBJECT) as relation:
        found = sessionize(con, relation, EngineParams(), THRESHOLD_S)
        return found.project("seq, gap_s, starts, session").order("seq").fetchall()


def feature_rows(con, tz: str = "UTC") -> list[dict]:
    with subject_relation(con, SUBJECT) as relation:
        table = feature_table(
            con, relation, SUBJECT, EngineParams(tz=tz), all_features(), THRESHOLD_S
        )
        return [dict(zip(table.columns, row, strict=True)) for row in table.fetchall()]


def matches(got, want) -> bool:
    """Equal, with a tolerance for a float (a feature computed twice may differ in the last bit)."""
    if isinstance(want, float) and got is not None:
        return got == pytest.approx(want, rel=1e-9, abs=1e-9)
    return got == want


def assert_features_match(actual: list[dict], expected: list[dict], skip=()):
    assert len(actual) == len(expected)
    for got, want in zip(actual, expected, strict=True):
        assert got.keys() == want.keys()
        wrong = {
            k: (got[k], want[k]) for k in want if k not in skip and not matches(got[k], want[k])
        }
        assert not wrong, f"(redacted, stored) differ for {wrong}"


# An example builds two databases, writes and reads a file and computes the 33 features two or
# three times: measured at 0.5 to 1.5 s on this machine (run 017), so the number of examples is
# capped under every Hypothesis profile. The tests of the properties here would otherwise be the
# slowest in the suite.
EXAMPLES = examples(25)


class TestRedactionChangesNames:
    @EXAMPLES
    @given(rows=stored_heartbeats(), tz=st.sampled_from(ZONES))
    def test_credits_sessions_and_features_are_what_they_were(self, rows, tz):
        with tempfile.TemporaryDirectory() as folder:
            con = stored(rows)
            back = redacted_copy(con, Path(folder))
            try:
                # What changed is the names and only the names.
                names = ("entity", "project", "dedupe_key", "source_row_id")
                keep = ", ".join(c for c in all_columns(con) if c not in names)
                query = f"SELECT {keep} FROM heartbeats ORDER BY seq"
                assert back.execute(query).fetchall() == con.execute(query).fetchall()
                for engine in ENGINES.values():
                    assert per_heartbeat_credit(back, engine) == per_heartbeat_credit(con, engine)
                    expected = {
                        PSEUDONYMS.whole("project", project): seconds
                        for project, seconds in credit_by_project(con, engine).items()
                    }
                    assert credit_by_project(back, engine) == expected
                assert session_rows(back) == session_rows(con)
                assert_features_match(feature_rows(back, tz), feature_rows(con, tz))
            finally:
                back.close()
                con.close()


def all_columns(con) -> list[str]:
    return [row[0] for row in con.execute("DESCRIBE heartbeats").fetchall()]


class TestAShiftOfWholeWeeks:
    @EXAMPLES
    @given(
        rows=stored_heartbeats(),
        weeks=st.integers(-100, 100).filter(bool),
        tz=st.sampled_from(["UTC", "Asia/Kolkata"]),
    )
    def test_nothing_changes_but_the_absolute_times(self, rows, weeks, tz):
        with tempfile.TemporaryDirectory() as folder:
            con = stored(rows)
            back = redacted_copy(con, Path(folder), shift_weeks=weeks)
            try:
                for engine in ENGINES.values():
                    assert per_heartbeat_credit(back, engine) == per_heartbeat_credit(con, engine)
                assert session_rows(back) == session_rows(con)
                moved, original = feature_rows(back, tz), feature_rows(con, tz)
                assert_features_match(moved, original, skip=("start_time", "end_time"))
                for after, before in zip(moved, original, strict=True):
                    assert after["start_time"] == before["start_time"] + weeks * WEEK_S
                    assert after["end_time"] == before["end_time"] + weeks * WEEK_S
            finally:
                back.close()
                con.close()


class TestACutToWholeSeconds:
    @EXAMPLES
    @given(rows=stored_heartbeats())
    def test_hackatime_credit_moves_by_less_than_a_second_a_gap(self, rows):
        # Each time moves down by less than a second, so a gap moves by less than one, and a
        # credit is the gap capped at 120 s, which cannot move by more than the gap.
        with tempfile.TemporaryDirectory() as folder:
            con = stored(rows)
            back = redacted_copy(con, Path(folder), whole_seconds=True)
            try:
                hackatime = ENGINES["hackatime"]
                before = sum(c for _, c in per_heartbeat_credit(con, hackatime))
                after = sum(c for _, c in per_heartbeat_credit(back, hackatime))
                assert abs(after - before) < max(1, len(rows) - 1)
            finally:
                back.close()
                con.close()

    def test_the_credit_of_three_heartbeats_by_hand(self, tmp_path):
        # Times 0.75, 31.0 and 60.5 s after 1,700,000,000: gaps 30.25 and 29.5, both credited
        # under every engine, 59.75 s. Cut to 0, 31 and 60 the gaps are 31 and 29: 60 s.
        times = (0.75, 31.0, 60.5)
        con = stored(
            [heartbeat(time=1_700_000_000 + t, entity=f"/f{n}.py") for n, t in enumerate(times)]
        )
        back = redacted_copy(con, tmp_path, whole_seconds=True)
        try:
            hackatime = ENGINES["hackatime"]
            assert sum(c for _, c in per_heartbeat_credit(con, hackatime)) == 59.75
            assert sum(c for _, c in per_heartbeat_credit(back, hackatime)) == 60.0
        finally:
            back.close()
            con.close()


class TestWhatRedactionCosts:
    def test_two_urls_of_one_host_become_one_entity(self, tmp_path):
        # A url keeps its host and nothing else (architecture.md section 9), so the two pages are
        # one entity afterwards: 2 distinct entities become 1 and the one switch between them is
        # gone (entity_switches_per_min 1 switch in 1 minute becomes 0).
        con = stored(
            [
                heartbeat(time=1_700_000_000, entity="https://example.com/a?x=1", type="url"),
                heartbeat(time=1_700_000_060, entity="https://example.com/b", type="url"),
            ]
        )
        back = redacted_copy(con, tmp_path)
        try:
            (before,), (after,) = feature_rows(con), feature_rows(back)
            assert (before["distinct_entities"], after["distinct_entities"]) == (2, 1)
            assert before["entity_switches_per_min"] == 1.0
            assert after["entity_switches_per_min"] == 0.0
        finally:
            back.close()
            con.close()

    def test_two_users_home_directories_become_one(self, tmp_path):
        # `/home/<user>` becomes `~`, because the user name is the most identifying part of a
        # path, so the same file under two users is one file afterwards.
        con = stored(
            [
                heartbeat(time=1_700_000_000, entity="/home/alice/a.py"),
                heartbeat(time=1_700_000_060, entity="/home/bob/a.py"),
            ]
        )
        back = redacted_copy(con, tmp_path)
        try:
            (before,), (after,) = feature_rows(con), feature_rows(back)
            assert (before["distinct_entities"], after["distinct_entities"]) == (2, 1)
        finally:
            back.close()
            con.close()

    def test_a_shift_across_a_daylight_saving_change_moves_the_local_hour(self, tmp_path):
        # 14:00 UTC on Saturday 2023-11-04 is 10:00 in New York (EDT, UTC-4). New York went back
        # to EST (UTC-5) at 06:00 UTC on the 5th, so the same UTC time a week on, Saturday the
        # 11th, is 09:00. The weekday stays Saturday (6).
        saturday = 1_699_106_400
        con = stored([heartbeat(time=saturday, entity="/a.py")])
        back = redacted_copy(con, tmp_path, shift_weeks=1)
        try:
            (before,) = feature_rows(con, "America/New_York")
            (after,) = feature_rows(back, "America/New_York")
            assert (before["start_hour_local"], after["start_hour_local"]) == (10.0, 9.0)
            assert (before["start_weekday_local"], after["start_weekday_local"]) == (6, 6)
            (utc_before,), (utc_after,) = feature_rows(con), feature_rows(back)
            assert utc_before["start_hour_local"] == utc_after["start_hour_local"] == 14.0
        finally:
            back.close()
            con.close()


def imported_copy(con, directory: Path, suffix: str, **options) -> duckdb.DuckDBPyConnection:
    """The redacted export of the stored subject in a file of its own, read back by `heartline
    import` (T068) and not by SQL, into a database of its own under the same subject name."""
    path = directory / f"out{suffix}"
    export_heartbeats(con, SUBJECT, path, Redaction(SALT, subject_label=SUBJECT, **options))
    back = duckdb.connect()
    migrate(back)
    summary = import_file(back, path, SUBJECT)
    assert (summary.source_format, summary.duplicate, summary.rejected) == (
        "heartline-export",
        0,
        0,
    )
    return back


def credits_in_order(con, engine) -> list[float]:
    return [credit for _, credit in per_heartbeat_credit(con, engine)]


def sessions_without_seq(con) -> list[tuple]:
    return [row[1:] for row in session_rows(con)]


class TestThroughImport:
    """What a recipient of a shared export gets from `heartline import`: the properties above, on
    the `.parquet` and the `.json` file alike. The `seq` values of the two databases differ (the
    import numbers the rows again), so credits and sessions are compared in order."""

    @EXAMPLES
    @given(
        rows=stored_heartbeats(),
        tz=st.sampled_from(ZONES),
        suffix=st.sampled_from([".parquet", ".json"]),
    )
    def test_credits_sessions_and_features_are_what_they_were(self, rows, tz, suffix):
        with tempfile.TemporaryDirectory() as folder:
            con = stored(rows)
            back = imported_copy(con, Path(folder), suffix)
            try:
                count = "SELECT count(*) FROM heartbeats"
                assert back.execute(count).fetchone() == con.execute(count).fetchone()
                for engine in ENGINES.values():
                    assert credits_in_order(back, engine) == credits_in_order(con, engine)
                assert sessions_without_seq(back) == sessions_without_seq(con)
                assert_features_match(feature_rows(back, tz), feature_rows(con, tz))
            finally:
                back.close()
                con.close()

    @EXAMPLES
    @given(
        rows=stored_heartbeats(),
        weeks=st.integers(-100, 100).filter(bool),
        suffix=st.sampled_from([".parquet", ".json"]),
    )
    def test_a_shifted_export_changes_nothing_but_the_absolute_times(self, rows, weeks, suffix):
        with tempfile.TemporaryDirectory() as folder:
            con = stored(rows)
            back = imported_copy(con, Path(folder), suffix, shift_weeks=weeks)
            try:
                for engine in ENGINES.values():
                    assert credits_in_order(back, engine) == credits_in_order(con, engine)
                assert sessions_without_seq(back) == sessions_without_seq(con)
                moved, original = feature_rows(back), feature_rows(con)
                assert_features_match(moved, original, skip=("start_time", "end_time"))
                for after, before in zip(moved, original, strict=True):
                    assert after["start_time"] == before["start_time"] + weeks * WEEK_S
            finally:
                back.close()
                con.close()

    def test_a_time_that_is_not_a_dyadic_fraction_comes_back_to_the_last_bit(self, tmp_path):
        # 1,704,116,694.123456 has no short binary form, which is what a real export's times look
        # like. A JSON writer that printed fewer than 17 digits would move it.
        times = (1_704_116_694.123456, 1_704_116_694.123457, 1_704_116_755.9999999)
        con = stored([heartbeat(time=t, entity=f"/f{n}.py") for n, t in enumerate(times)])
        for suffix in (".parquet", ".json"):
            (tmp_path / suffix[1:]).mkdir()
            back = imported_copy(con, tmp_path / suffix[1:], suffix)
            try:
                rows = back.execute("SELECT time FROM heartbeats ORDER BY time").fetchall()
                assert [t for (t,) in rows] == list(times), suffix
            finally:
                back.close()
        con.close()
