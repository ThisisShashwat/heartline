"""The `flags` part of the report: every flag with its settings and evidence (T069).

Five heartbeats, with times in seconds after T0 = 1,700,000,000 and the `created_at` the server
stamped on each:
  h1 time 0,     created_at 1     h2 time 60,   created_at 61
  h3 time 1,360, created_at 60    h4 time 1,420, created_at 60    h5 time 1,480, created_at 60
`future_time` (tolerance 300 s) flags a time more than 300 s after its `created_at`: h3 is 1,300 s
after, h4 1,360 s and h5 1,420 s, so there are three pieces of evidence and no other flag fires. A
tolerance of 2,000 s flags none. With a window from T0 + 1,400 only h4 and h5 are looked at.
"""

import re
from contextlib import closing

import pytest
from typer.testing import CliRunner

from factories import heartbeat
from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.rules import all_flags, get_flag
from heartline.report.build import build_report
from heartline.report.html import render_html
from heartline.report.markdown import render_markdown
from heartline.report.model import Report, as_dict
from heartline.report.prose import CONTEXT_GROUP, EVIDENCE_GROUP
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate
from jsondoc import unwrap
from report.building import report_of
from report.htmltree import parse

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


def test_each_flag_carries_its_unit_and_where_to_look_next_from_the_registry(db):
    registered = {flag.id: flag for flag in all_flags()}
    for flag in flags_of(db)["flags"]:
        assert (flag["unit"], flag["look_next"]) == (
            registered[flag["id"]].unit,
            registered[flag["id"]].look_next,
        )


def under_the_flags(markdown):
    """The group headings of the Flags section and, under each, the flag headings."""
    found, group, inside = {}, None, False
    for line in markdown.splitlines():
        if line.startswith("## "):
            inside = line == "## Flags"
        elif inside and line.startswith("### "):
            group = found.setdefault(line[4:], [])
        elif inside and line.startswith("#### "):
            group.append(line[5:])
    return found


def test_the_markdown_groups_the_flags_by_role_signs_first(db):
    text = render_markdown(report_of(db))
    roles = {
        role: [f.id for f in all_flags() if f.role == role] for role in ("evidence", "context")
    }
    assert list(under_the_flags(text).items()) == [
        (EVIDENCE_GROUP, roles["evidence"]),
        (CONTEXT_GROUP, roles["context"]),
    ]
    assert EVIDENCE_GROUP == "Signs that nobody was attending"
    assert CONTEXT_GROUP == "What produced these heartbeats"


def flag_section(markdown, flag_id):
    """The text of one flag's part of the Markdown, up to the next heading."""
    after = markdown.split(f"#### {flag_id}\n", 1)[1]
    return re.split(r"^#{2,4} ", after, flags=re.MULTILINE)[0]


def test_a_flag_shows_what_it_found_the_innocent_case_where_to_look_and_the_rows(db):
    text = flag_section(render_markdown(report_of(db)), "future_time").replace("\\", "")
    future = get_flag("future_time")
    assert future.description in text
    assert f"Innocent explanations: {future.caveat}" in text
    assert "What to look at next: Compare time with created_at on each listed heartbeat" in text
    assert "Settings: `tolerance_s` = 300. Evidence: 3 heartbeats." in text
    assert text.count("time is 1300.0 s after created_at") == 1


def test_evidence_is_counted_in_the_unit_of_its_flag(db):
    text = render_markdown(report_of(db))
    assert "`min_hours` = 24. Evidence: 0 sessions." in flag_section(text, "continuous_coverage")
    assert "Evidence: 0 Claude sessions." in flag_section(text, "sparse_prompts")
    assert "Evidence: 0 days." in flag_section(text, "round_the_clock_days")


def test_a_report_written_before_the_two_keys_still_reads_and_says_none_was_given(db):
    """`unit` and `look_next` are optional keys, so `heartline.report/1` keeps its version."""
    data = as_dict(report_of(db))
    for flag in data["flags"]["flags"]:
        del flag["unit"], flag["look_next"]
    old = Report.model_validate(data)
    assert {flag.unit for flag in old.flags.flags} == {"heartbeat"}
    assert "What to look at next: not given." in render_markdown(old)
    assert "What to look at next: not given." in render_html(old)


def test_the_page_has_the_same_two_groups_each_holding_its_flags(db):
    root = parse(render_html(report_of(db)))
    groups = [n for n in root.walk() if "group" in (n.attrs.get("class") or "").split()]
    titles = [g.find("strong")[0].text() for g in groups]
    assert titles == [EVIDENCE_GROUP, CONTEXT_GROUP]
    for group, role in zip(groups, ("evidence", "context"), strict=True):
        inside = [n.text() for n in group.find("strong")[1:]]
        assert inside == [f.id for f in all_flags() if f.role == role]


def test_a_look_next_with_markup_in_it_is_text_in_both_renderings(db):
    report = report_of(db)
    first, *rest = report.flags.flags
    hostile = first.model_copy(update={"look_next": "Open `a|b` <script>alert(1)</script> `x"})
    flags = report.flags.model_copy(update={"flags": [hostile, *rest]})
    report = report.model_copy(update={"flags": flags})
    assert "<script>" not in render_markdown(report)
    assert "<script>" not in render_html(report)
    assert "Open a\\|b \\<script\\>alert(1)\\</script\\> x" in render_markdown(report)
    assert "Open a|b &lt;script&gt;alert(1)&lt;/script&gt; x" in render_html(report)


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
