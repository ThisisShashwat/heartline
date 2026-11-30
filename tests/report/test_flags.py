"""The `flags` part of the report: every flag with its settings and evidence (T069).

Five heartbeats, with times in seconds after T0 = 1,700,000,000 and the `created_at` the server
stamped on each:
  h1 time 0,     created_at 1     h2 time 60,   created_at 61
  h3 time 1,360, created_at 60    h4 time 1,420, created_at 60    h5 time 1,480, created_at 60
`future_time` (tolerance 300 s) flags a time more than 300 s after its `created_at`: h3 is 1,300 s
after, h4 1,360 s and h5 1,420 s, so there are three pieces of evidence and no other flag fires. A
tolerance of 2,000 s flags none. With a window from T0 + 1,400 only h4 and h5 are looked at.
"""

from contextlib import closing

import pytest
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.flags.registry import NOT_A_VERDICT
from heartline.report.build import build_report
from heartline.report.model import as_dict
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from jsondoc import unwrap

T0 = 1_700_000_000.0
runner = CliRunner(env={"COLUMNS": "200"})


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("flags") / "flags.duckdb"
    beats = [
        *[(0, 1), (60, 61)],
        *[(1360, 60), (1420, 60), (1480, 60)],
    ]
    with closing(connect(path)) as con:
        migrate(con)
        import_id = create_import(con, "me", "hackatime-export")
        rows = [
            heartbeat(time=T0 + time, created_at=T0 + created, entity=f"/f{n}.py")
            for n, (time, created) in enumerate(beats)
        ]
        insert_batch(con, import_id, "me", rows)
    return path


def flags_of(db, params=None, **options):
    with connect(db, read_only=True) as con:
        return as_dict(build_report(con, None, params or EngineParams(), **options))["flags"]


def printed(db, *args):
    result = runner.invoke(app, ["flags", *args, "--json", "--db", str(db)])
    assert result.exit_code == 0, result.output
    return unwrap(result.output)


def counts(part):
    return {flag["id"]: flag["evidence_count"] for flag in part["flags"]}


def test_only_future_time_fires_and_with_its_three_pieces_of_evidence(db):
    part = flags_of(db)
    found = counts(part)
    assert found.pop("future_time") == 3
    assert set(found.values()) == {0}
    future = next(f for f in part["flags"] if f["id"] == "future_time")
    assert future["settings"] == {"tolerance_s": 300.0}
    assert [(e["start_time"] - T0, e["value"]) for e in future["evidence"]] == [
        (1360.0, 1300.0),
        (1420.0, 1360.0),
        (1480.0, 1420.0),
    ]
    assert future["evidence"][0]["detail"] == (
        "time is 1300.0 s after created_at, when the server received it"
    )


def test_every_flag_has_its_innocent_explanations_beside_it(db):
    part = flags_of(db)
    assert all(flag["caveat"] and flag["description"] for flag in part["flags"])
    assert part["note"] == NOT_A_VERDICT


def test_the_part_equals_the_flags_command(db):
    assert flags_of(db) == printed(db)


def test_the_limit_keeps_the_first_evidence_and_counts_all_of_it(db):
    part = flags_of(db, limit=2)
    future = next(f for f in part["flags"] if f["id"] == "future_time")
    assert (future["evidence_count"], len(future["evidence"])) == (3, 2)
    assert part == printed(db, "--limit", "2")


def test_the_window_narrows_what_is_looked_at(db):
    params = EngineParams(window=(T0 + 1400, float("inf")))
    part = flags_of(db, params)
    assert counts(part)["future_time"] == 2
    assert part["window"] == [T0 + 1400, None]
    assert part == printed(db, "--since", str(T0 + 1400))


def test_a_threshold_from_the_config_is_used_and_shown(db, tmp_path):
    config = tmp_path / "heartline.toml"
    config.write_text("[flags.future_time]\ntolerance_s = 2000\n", encoding="utf-8")
    part = flags_of(db, overrides={"future_time": {"tolerance_s": 2000.0}})
    future = next(f for f in part["flags"] if f["id"] == "future_time")
    assert (future["evidence_count"], future["settings"]) == (0, {"tolerance_s": 2000.0})
    assert part == printed(db, "--config", str(config))


def test_the_session_threshold_is_the_one_the_sessions_use(db):
    part = flags_of(db, threshold=600.0)
    assert part["session_threshold_s"] == 600.0
    assert part == printed(db, "--threshold", "600")
    assert flags_of(db)["session_threshold_s"] == 900.0


def test_an_unknown_flag_parameter_is_a_value_error(db):
    with connect(db, read_only=True) as con, pytest.raises(ValueError, match="nope"):
        build_report(con, None, EngineParams(), overrides={"future_time": {"nope": 1.0}})
