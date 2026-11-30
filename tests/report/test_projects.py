"""The `projects` part of the report: projects under both attributions, languages, categories.

Five heartbeats on 14 November 2023 (UTC), all `coding`:
  09:00:00 alpha Python,  09:00:30 alpha Python,  09:01:00 beta Go,  09:01:30 beta Go,
  09:30:00 alpha Python.
Hackatime credits the whole subject 0 + 30 + 30 + 30 + 120 = 210 s (the last gap is 1,710 s,
capped at 120). By project, grouped (each project's own gaps): alpha has gaps of 30 s and 1,770 s,
so 30 + 120 = 150 s over 3 heartbeats, and beta has one gap of 30 s: 30 s over 2. The two add up to
180 s and the split lost 30 s: the gap from alpha to beta, which belongs to neither. By language
the groups are the same two (Python 150 s, Go 30 s), and by category there is one group, `coding`.
"""

import json
from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.model import as_dict
from heartline.store.connect import connect
from jsondoc import unwrap

runner = CliRunner(env={"COLUMNS": "200"})


def epoch(clock):
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, 14, hour, minute, second, tzinfo=UTC).timestamp()


def beat(clock, project, language):
    return {
        **{"time": epoch(clock), "entity": f"/{project}/main", "type": "file"},
        **{"category": "coding", "project": project, "language": language},
    }


BEATS = [
    beat("09:00:00", "alpha", "Python"),
    beat("09:00:30", "alpha", "Python"),
    beat("09:01:00", "beta", "Go"),
    beat("09:01:30", "beta", "Go"),
    beat("09:30:00", "alpha", "Python"),
]


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("projects")
    export = folder / "beats.json"
    export.write_text(json.dumps(BEATS), encoding="utf-8")
    path = folder / "projects.duckdb"
    result = runner.invoke(app, ["import", str(export), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def projects_of(db, *names, params=None):
    with connect(db, read_only=True) as con:
        report = build_report(con, None, params or EngineParams(), projects=names)
    return as_dict(report)["projects"]


def printed(db, *args):
    options = ["--engine", "hackatime", "--json", "--db", str(db)]
    result = runner.invoke(app, ["breakdown", *args, *options])
    assert result.exit_code == 0, result.output
    return unwrap(result.output)


def test_projects_grouped_are_worked_out_by_hand(db):
    grouped = projects_of(db)["project"]["group"]
    assert [(r["value"], r["heartbeats"], r["credited_s"]) for r in grouped["rows"]] == [
        ("alpha", 3, 150.0),
        ("beta", 2, 30.0),
    ]
    assert (grouped["total_s"], grouped["grouped_s"], grouped["lost_s"]) == (210.0, 180.0, 30.0)


def test_languages_and_categories_by_hand(db):
    part = projects_of(db)
    assert [(r["value"], r["credited_s"]) for r in part["language"]["rows"]] == [
        ("Python", 150.0),
        ("Go", 30.0),
    ]
    assert [(r["value"], r["heartbeats"], r["credited_s"]) for r in part["category"]["rows"]] == [
        ("coding", 5, 210.0)
    ]


@pytest.mark.parametrize("attribution", ["group", "owner"])
def test_a_project_table_equals_the_breakdown_command(db, attribution):
    table = projects_of(db)["project"][attribution]
    assert table == printed(db, "--by", "project", "--attribution", attribution)


def test_language_and_category_equal_the_breakdown_command(db):
    part = projects_of(db)
    assert part["language"] == printed(db, "--by", "language")
    assert part["category"] == printed(db, "--by", "category")


def test_the_scope_and_window_reach_every_table(db):
    params = EngineParams(scope="coding_only", window=(epoch("09:01:00"), float("inf")))
    part = projects_of(db, params=params)
    options = ["--scope", "coding_only", "--since", str(epoch("09:01:00"))]
    assert part["project"]["group"] == printed(
        db, "--by", "project", "--attribution", "group", *options
    )
    assert part["language"] == printed(db, "--by", "language", *options)


def test_a_named_project_goes_first_in_both_attributions_and_the_rest_keep_their_order(db):
    part = projects_of(db, "beta")
    assert part["named"] == ["beta"]
    assert part["unmatched"] == []
    for attribution in ("group", "owner"):
        assert [r["value"] for r in part["project"][attribution]["rows"]] == ["beta", "alpha"]
    plain = projects_of(db)
    assert part["project"]["group"]["total_s"] == plain["project"]["group"]["total_s"]
    assert [r["value"] for r in plain["project"]["group"]["rows"]] == ["alpha", "beta"]


def test_names_come_in_the_order_given_and_once_and_a_name_with_no_project_is_unmatched(db):
    part = projects_of(db, "beta", "nope", "alpha", "beta")
    assert part["named"] == ["beta", "nope", "alpha"]
    assert part["unmatched"] == ["nope"]
    assert [r["value"] for r in part["project"]["group"]["rows"]] == ["beta", "alpha"]


def test_a_name_with_no_project_is_listed_once_however_often_it_is_named(db):
    part = projects_of(db, "nope", "beta", "nope")
    assert (part["named"], part["unmatched"]) == (["nope", "beta"], ["nope"])


def test_a_name_is_matched_exactly(db):
    part = projects_of(db, "Beta", "alph")
    assert part["unmatched"] == ["Beta", "alph"]
    assert [r["value"] for r in part["project"]["group"]["rows"]] == ["alpha", "beta"]
