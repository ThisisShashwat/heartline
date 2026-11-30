"""The `hours` part of the report: every engine and every pair of engines (T069).

The data is the synthetic day of docs/examples (11 heartbeats on 14 November 2023, UTC, worked out
in docs/durations.md): Hackatime credits 750 s, WakaTime 1,650 s and Wakapi 450 s, and the pairs of
outcomes between Hackatime and WakaTime are

  capped against joined    3 heartbeats   360 s against 1,500 s   +1,140 s
  capped against dropped   2 heartbeats   240 s against     0 s     -240 s
  joined against joined    5 heartbeats   150 s against   150 s       +0 s
  first against first      1 heartbeat      0 s against     0 s       +0 s

whose sentences are "hackatime credited the timeout instead of the longer gap, wakatime credited
the whole gap", "... wakatime credited nothing for the long gap", "both credited the whole gap" and
"both started a chain". Every part must equal the `--json` of the command that shows it, for the
same options.
"""

from itertools import combinations
from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.commands.options import window
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.model import as_dict
from heartline.store.connect import connect
from jsondoc import unwrap

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
ENGINES = ["hackatime", "wakatime", "wakapi"]
runner = CliRunner(env={"COLUMNS": "200"})

OPTIONS = {
    "none": ([], EngineParams()),
    "scope, zone and window": (
        ["--scope", "coding_only", "--tz", "Asia/Kolkata", "--since", "2023-11-14T09:05:00+00:00"],
        EngineParams(
            scope="coding_only",
            tz="Asia/Kolkata",
            window=window("2023-11-14T09:05:00+00:00", None, "Asia/Kolkata"),
        ),
    ),
}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("hours") / "day.duckdb"
    result = runner.invoke(app, ["import", str(DAY), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def printed(db, *args):
    result = runner.invoke(app, [*args, "--json", "--db", str(db)])
    assert result.exit_code == 0, result.output
    return unwrap(result.output)


def report_of(db, params):
    with connect(db, read_only=True) as con:
        return as_dict(build_report(con, None, params))


@pytest.mark.parametrize("name", OPTIONS)
def test_each_engine_equals_the_durations_command(db, name):
    options, params = OPTIONS[name]
    engines = report_of(db, params)["hours"]["engines"]
    assert [e["engine"] for e in engines] == ENGINES
    for engine in engines:
        assert engine == printed(db, "durations", "--engine", engine["engine"], *options)


@pytest.mark.parametrize("name", OPTIONS)
def test_each_pair_equals_the_compare_command(db, name):
    options, params = OPTIONS[name]
    comparisons = report_of(db, params)["hours"]["comparisons"]
    pairs = list(combinations(ENGINES, 2))
    assert [(c["a"]["engine"], c["b"]["engine"]) for c in comparisons] == pairs
    for comparison, (a, b) in zip(comparisons, pairs, strict=True):
        assert comparison == printed(db, "durations", "compare", a, b, *options)


def test_the_totals_are_the_documented_ones(db):
    hours = report_of(db, EngineParams())["hours"]
    assert [
        (e["engine"], e["total"]["credited_s"], e["total"]["server_s"]) for e in hours["engines"]
    ] == [
        ("hackatime", 750.0, 750),
        ("wakatime", 1650.0, 1650),
        ("wakapi", 450.0, 450),
    ]
    assert [e["fidelity"] for e in hours["engines"]] == [
        "reference-sql",
        "documented",
        "reference-code",
    ]


def test_hackatime_against_wakatime_is_explained_pair_by_pair(db):
    hackatime_wakatime = report_of(db, EngineParams())["hours"]["comparisons"][0]
    assert [
        (p["outcome_a"], p["outcome_b"], p["heartbeats"], p["credit_a_s"], p["credit_b_s"])
        for p in hackatime_wakatime["pairs"]
    ] == [
        ("capped", "joined", 3, 360.0, 1500.0),
        ("capped", "dropped", 2, 240.0, 0.0),
        ("joined", "joined", 5, 150.0, 150.0),
        ("first", "first", 1, 0.0, 0.0),
    ]
    assert [p["difference_s"] for p in hackatime_wakatime["pairs"]] == [1140.0, -240.0, 0.0, 0.0]
    assert [p["explanation"] for p in hackatime_wakatime["pairs"]] == [
        "hackatime credited the timeout instead of the longer gap, wakatime credited the whole gap",
        "hackatime credited the timeout instead of the longer gap, "
        "wakatime credited nothing for the long gap",
        "both credited the whole gap",
        "both started a chain",
    ]


def test_the_differences_of_the_pairs_add_up_to_the_difference_of_the_totals(db):
    for comparison in report_of(db, EngineParams())["hours"]["comparisons"]:
        gap = comparison["b"]["credited_s"] - comparison["a"]["credited_s"]
        assert sum(p["difference_s"] for p in comparison["pairs"]) == pytest.approx(gap)


def test_a_group_by_in_the_params_does_not_change_the_hours(db):
    plain = report_of(db, EngineParams())["hours"]
    grouped = report_of(db, EngineParams(group_by=("project",)))["hours"]
    assert grouped == plain
