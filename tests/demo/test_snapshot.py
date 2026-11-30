"""The demo snapshot (T098): every request the dashboard makes is a key, the answers are the API's,
and nothing in it is real."""

import json
import re
from pathlib import Path

import pytest

from heartline.demo.database import OBSERVED, PREDICTED, build_database
from heartline.demo.snapshot import (
    COLUMNS,
    EVIDENCE_LIMIT,
    FILE,
    META,
    POINT_LIMIT,
    TOLERANCES,
    TZ,
    build_snapshot,
    key,
    script,
    write_snapshot,
)
from heartline.store.connect import connect

SRC = Path(__file__).parents[2] / "web" / "src"


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    """One subject of each profile, a day long, with the invented runs: the demo, made small."""
    folder = tmp_path_factory.mktemp("demo")
    path = folder / "demo.duckdb"
    return path, build_database(path, folder, seeds=(1,), days=1)


@pytest.fixture(scope="module")
def snapshot(database):
    return build_snapshot(database[0])


# --- the key -----------------------------------------------------------------------------------


def test_a_key_is_the_path_and_the_sorted_pairs():
    assert key("/api/health", {}) == "/api/health"
    assert key("/api/summary", {"subject": "a"}) == "/api/summary?subject=a"
    assert (
        key("/api/x", {"tz": "UTC", "subject": "a", "limit": 5})
        == "/api/x?limit=5&subject=a&tz=UTC"
    )


def test_a_list_is_a_pair_for_each_item_and_none_is_left_out():
    params = {"group_by": ["day", "project"], "sort": None, "engine": ["hackatime"]}
    assert key("/api/durations", params) == (
        "/api/durations?engine=hackatime&group_by=day&group_by=project"
    )


def test_a_whole_number_has_no_point_and_a_boolean_is_lower_case():
    assert (
        key("/api/x", {"a": 900.0, "b": 0.5, "c": True, "d": 7}) == "/api/x?a=900&b=0.5&c=true&d=7"
    )


# --- the front end's side ----------------------------------------------------------------------


def front_end(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8")


def test_the_constants_are_the_front_ends():
    assert f"POINT_LIMIT = {POINT_LIMIT:_}" in front_end("timeline/model.ts")
    assert f"EVIDENCE_LIMIT = {EVIDENCE_LIMIT}" in front_end("session/model.ts")
    columns = ", ".join(f'"{name}"' for name in COLUMNS)
    assert f"COLUMNS = [{columns}] as const" in front_end("overview/Breakdown.tsx")
    tolerances = ", ".join(map(str, TOLERANCES))
    assert f"TOLERANCES = [{tolerances}] as const" in front_end("runs/model.ts")


def sources() -> list[Path]:
    return [
        path
        for path in SRC.rglob("*.ts*")
        if ".test." not in path.name and path.name not in {"schema.d.ts", "testing.ts"}
    ]


def test_every_path_the_dashboard_gets_has_an_answer(snapshot):
    asked = {
        path
        for source in sources()
        for path in re.findall(r'\.GET\(\s*"(/api/[a-z/]+)"', source.read_text(encoding="utf-8"))
    }
    assert asked, "no request found in web/src: the pattern is stale"
    kept = {name.split("?")[0] for name in snapshot if name != META}
    assert asked <= kept, sorted(asked - kept)


# --- what it holds -----------------------------------------------------------------------------


def test_it_says_in_its_own_metadata_that_it_is_synthetic(snapshot):
    meta = snapshot[META]
    assert meta["synthetic"] is True
    assert "not any person's time" in meta["note"]
    assert meta["tz"] == TZ
    assert meta["requests"] == len(snapshot) - 1


def test_nothing_in_it_came_from_a_real_file(database):
    path, subjects = database
    with connect(path, read_only=True) as con:
        formats = {
            r[0] for r in con.execute("SELECT DISTINCT source_format FROM heartbeats").fetchall()
        }
        entities = con.execute("SELECT DISTINCT entity FROM heartbeats").fetchall()
    names = {row[0] for row in entities if row[0]}
    assert formats == {"synthetic"}
    assert all(
        re.fullmatch(r"(human|autonomous|prompted)-\d|run-(observed|predicted)", s)
        for s in subjects
    )
    assert all("synthetic" in name for name in names)


def test_every_view_of_a_subject_has_its_requests(snapshot, database):
    for subject in database[1]:
        for expected in (
            key("/api/summary", {"subject": subject}),
            key("/api/durations", {"subject": subject, "tz": TZ, "group_by": ["day"]}),
            key("/api/sessions", {"subject": subject}),
            key("/api/heartbeats", {"subject": subject, "limit": POINT_LIMIT}),
        ):
            assert expected in snapshot, expected
        by_day = snapshot[
            key("/api/durations", {"subject": subject, "tz": TZ, "group_by": ["day"]})
        ]
        for engine in (e["engine"] for e in by_day["engines"]):
            for column in COLUMNS:
                wanted = {"subject": subject, "tz": TZ, "engine": [engine], "group_by": [column]}
                assert key("/api/durations", wanted) in snapshot


def test_every_session_has_its_flags_and_its_features(snapshot, database):
    checked = 0
    for subject in database[1]:
        found = snapshot[key("/api/sessions", {"subject": subject})]
        for session in found["sessions"]:
            base = {
                "subject": subject,
                "session": session["session"],
                "threshold": found["threshold_s"],
            }
            assert key("/api/flags", {**base, "limit": EVIDENCE_LIMIT}) in snapshot
            assert key("/api/features", {**base, "tz": TZ}) in snapshot
            checked += 1
    assert checked > 5


def test_the_cohort_is_there_in_every_order_a_click_asks_for(snapshot):
    table = snapshot[key("/api/cohort", {"tz": TZ})]
    for column in table["columns"]:
        assert key("/api/cohort", {"tz": TZ, "sort": column["name"]}) in snapshot
    assert key("/api/cohort/outliers", {"tz": TZ}) in snapshot
    assert key("/api/cohort/flags", {"tz": TZ}) in snapshot


def test_the_runs_are_there_at_each_tolerance(snapshot):
    for tolerance in TOLERANCES:
        wanted = {"observed": OBSERVED, "predicted": PREDICTED, "tolerance": tolerance}
        answer = snapshot[key("/api/runs/validation", wanted)]
        assert len(answer["runs"]) == 3


def test_the_snapshot_is_one_script_that_sets_the_global(snapshot):
    text = script(snapshot)
    assert text.startswith("window.HEARTLINE_DEMO={")
    assert text.endswith("};\n")
    assert json.loads(text.removeprefix("window.HEARTLINE_DEMO=").removesuffix(";\n")) == snapshot


def test_it_is_written_to_demo_data_js(database, tmp_path):
    target = write_snapshot(database[0], tmp_path)
    assert target == tmp_path / FILE
    assert target.read_text(encoding="utf-8").startswith("window.HEARTLINE_DEMO=")
