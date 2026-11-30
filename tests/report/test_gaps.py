"""The `gaps` part of the report: the histogram and what each engine does with long gaps (T069).

The data is the synthetic day (docs/examples, worked out in docs/durations.md). Its 11 heartbeats
leave 10 gaps of 30, 30, 30, 300, 30, 1,200, 600, 600, 10,800 and 30 s, which add up to 13,650 s.
Hackatime (120 s) credits 750 s, WakaTime (900 s) 1,650 s and Wakapi (600 s, strict) 450 s, so
they fall short of the gaps' total by 12,900, 12,000 and 13,200 s.

  Hackatime: gaps of at least 120 s are 300, 1,200, 600, 600 and 10,800: 5, and each is credited
             less than in full: 5 gaps short by 12,900 s. The share is 5 of 10 = 0.5.
  WakaTime:  at least 900 s are 1,200 and 10,800: 2, and those 2 are short by 12,000 s: 0.2.
  Wakapi:    at least 600 s are 600, 600, 1,200 and 10,800: 4, short by 13,200 s: 0.4.
The longest gap is 10,800 s, then 1,200 s.
"""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.model import as_dict
from heartline.store.connect import connect
from jsondoc import unwrap

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
runner = CliRunner(env={"COLUMNS": "200"})


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("gaps") / "day.duckdb"
    result = runner.invoke(app, ["import", str(DAY), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def gaps_of(db, params=None, **options):
    with connect(db, read_only=True) as con:
        return as_dict(build_report(con, None, params or EngineParams(), **options))["gaps"]


def printed(db, *args):
    result = runner.invoke(app, ["gaps", *args, "--json", "--db", str(db)])
    assert result.exit_code == 0, result.output
    return unwrap(result.output)


def test_each_engine_falls_short_by_the_gaps_it_does_not_credit_in_full(db):
    engines = {e["engine"]: e for e in gaps_of(db)["engines"]}
    assert [
        (name, e["at_or_above"], e["at_or_above_share"], e["short_of_full"], e["lost_s"])
        for name, e in engines.items()
    ] == [
        ("hackatime", 5, 0.5, 5, 12900.0),
        ("wakatime", 2, 0.2, 2, 12000.0),
        ("wakapi", 4, 0.4, 4, 13200.0),
    ]


def test_ten_gaps_and_the_longest_first(db):
    part = gaps_of(db)
    assert part["gaps"] == 10
    assert [g["gap_s"] for g in part["longest"][:2]] == [10800.0, 1200.0]
    assert sum(b["gaps"] for b in part["bins"]) == 10
    assert sum(b["seconds"] for b in part["bins"]) == 13650.0


def test_the_part_equals_the_gaps_command(db):
    assert gaps_of(db) == printed(db)


def test_the_limit_is_the_number_of_longest_gaps_and_the_command_s_top(db):
    part = gaps_of(db, limit=3)
    assert [g["gap_s"] for g in part["longest"]] == [10800.0, 1200.0, 600.0]
    assert part == printed(db, "--top", "3")


def test_the_scope_and_window_reach_the_gaps(db):
    params = EngineParams(scope="coding_only", window=(1699952790.0, float("inf")))
    part = gaps_of(db, params)
    assert part == printed(db, "--scope", "coding_only", "--since", "1699952790")
    assert part["gaps"] < 10
