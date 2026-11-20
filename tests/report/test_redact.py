"""The redacted report (T072): built from the export read back, then scanned.

The subject is `alice-smith`, whose work is a project called `secret-thing` in
`/home/alice/secret-thing`, on the machine `alice-laptop`, on the branch `feature-x`. What is held:

- no real name is in the redacted report in any of its three forms (the model, the Markdown, the
  HTML), where the raw report has them all;
- every number of the redacted report is the raw one, except in the part that describes the file
  that was read (`source`: it read one export and not the three files the person imported);
- **what a recipient of the shared export makes of it (`import`, then a report) is the redacted
  report**, to the last byte of both renderings;
- a shift moves the dates and not the credit, and a window, an as-of time and a project named in
  the stored subject's terms reach the export's;
- one hit in the report's own scan stops everything and names the field, never the value.

The dataset (credits by Hackatime's rule per project, worked out by hand):
  secret-thing  day 1: 41 beats 60 s apart (40 gaps, 2,400 s), day 2: 11 beats 45 s apart (450 s),
                and the gap between the two days, which the 120 s cap credits as 120 s: 2,970 s
  side-quest    day 1: 41 beats 30 s apart (1,200 s)
  tiny-one      day 5: 3 beats 10 s apart (20 s)
No two projects tie, so the order of a table does not depend on the names.
"""

from contextlib import closing
from datetime import date, timedelta

import duckdb
import pytest

from factories import heartbeat
from heartline.durations.base import EngineParams
from heartline.ingest.runner import import_file
from heartline.privacy.export import WEEK_S, Redaction, export_heartbeats
from heartline.privacy.scan import LeakFound
from heartline.report import redact
from heartline.report.build import build_report
from heartline.report.html import render_html
from heartline.report.markdown import render_markdown
from heartline.report.model import Evidence, Report, as_dict
from heartline.report.redact import redacted_report
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

SALT = bytes(range(32))
SUBJECT = "alice-smith"
BASE = 1_700_006_400.0  # 2023-11-15 00:00:00 UTC, a Wednesday
DAY_S = 86_400
REAL_NAMES = [
    "secret-thing",
    "side-quest",
    "tiny-one",
    SUBJECT,
    "alice-laptop",
    "feature-x",
    "alice",
]


def run(project, start, step, count, **fixed):
    """`count` heartbeats `step` seconds apart from `start`, in a folder named after the project."""
    return [
        heartbeat(
            time=start + n * step,
            entity=f"/home/alice/{project}/src/file{n % 3}.py",
            project=project,
            machine="alice-laptop",
            branch="feature-x",
            language="Python",
            **fixed,
        )
        for n in range(count)
    ]


def stored_rows():
    return [
        *run("secret-thing", BASE + 9 * 3600, 60, 41),
        *run("side-quest", BASE + 11 * 3600, 30, 41),
        *run("secret-thing", BASE + DAY_S + 9 * 3600, 45, 11),
        *run("tiny-one", BASE + 4 * DAY_S + 9 * 3600, 10, 3),
    ]


def stored(rows=None, subject=SUBJECT):
    con = duckdb.connect()
    migrate(con)
    insert_batch(
        con, create_import(con, subject, "hackatime-export"), subject, rows or stored_rows()
    )
    return con


@pytest.fixture(scope="module")
def con():
    with closing(stored()) as connection:
        yield connection


@pytest.fixture(scope="module")
def raw(con):
    return build_report(con, None, EngineParams())


@pytest.fixture(scope="module")
def done(con):
    return redacted_report(con, None, Redaction(SALT), EngineParams())


def numbers(node, path=()):
    """The number leaves of a JSON value with the path to each, for what `source` does not say."""
    if isinstance(node, dict):
        for key, value in node.items():
            if path or key != "source":
                yield from numbers(value, (*path, key))
    elif isinstance(node, list):
        yield (*path, "length"), len(node)
        for n, item in enumerate(node):
            yield from numbers(item, (*path, n))
    elif isinstance(node, int | float):
        yield path, node


def recipient_report(con, redaction, tmp_path, **options):
    """What someone sent the export makes of it: import it, then ask for a report."""
    out = tmp_path / "shared.parquet"
    exported = export_heartbeats(con, None, out, redaction)
    with closing(duckdb.connect()) as theirs:
        migrate(theirs)
        import_file(theirs, out, exported.subject)
        return build_report(theirs, exported.subject, EngineParams(), **options)


def test_the_dataset_credits_what_the_docstring_says(raw):
    by_name = {r.value: r.credited_s for r in raw.projects.project["group"].rows}
    assert by_name == {"secret-thing": 2970.0, "side-quest": 1200.0, "tiny-one": 20.0}


def forms(report):
    """The report in each form it leaves in, as one lower case text."""
    return (str(as_dict(report)) + render_markdown(report) + render_html(report)).lower()


def test_the_raw_report_names_what_the_data_names(raw):
    text = forms(raw)
    assert all(name in text for name in ("alice-smith", "secret-thing", "side-quest", "tiny-one"))


def test_the_redacted_report_names_none_of_it_in_the_model_the_markdown_or_the_html(done):
    assert [name for name in REAL_NAMES if name in forms(done.report)] == []


def test_the_subject_is_the_pseudonym_the_export_gives(done):
    assert done.report.subject.startswith("subject-")


def test_every_number_but_the_sources_is_the_raw_one(raw, done):
    assert dict(numbers(as_dict(done.report))) == dict(numbers(as_dict(raw)))


def test_the_source_describes_the_one_export_that_was_read(raw, done):
    assert (raw.source.rows, raw.source.imports) == (96, 1)
    assert (done.report.source.rows, done.report.source.imports) == (96, 1)
    assert done.report.source.rows_read == 96


def test_a_recipient_of_the_export_makes_the_same_report(con, done, tmp_path):
    theirs = recipient_report(con, Redaction(SALT), tmp_path)
    assert theirs == done.report
    assert render_markdown(theirs, None) == render_markdown(done.report, None)
    assert render_html(theirs, None) == render_html(done.report, None)


def test_the_report_of_a_shift_moves_the_dates_and_not_the_credit(con, raw, tmp_path):
    shifted = redacted_report(con, None, Redaction(SALT, shift_weeks=2), EngineParams()).report
    assert shifted.window.first == raw.window.first + 2 * WEEK_S
    assert shifted.window.last == raw.window.last + 2 * WEEK_S
    assert dict(numbers(as_dict(shifted)["hours"])) == dict(numbers(as_dict(raw)["hours"]))
    assert as_dict(shifted)["gaps"]["bins"] == as_dict(raw)["gaps"]["bins"]
    fortnight = timedelta(days=14)
    assert [d.day for d in shifted.days.days] == [
        str(date.fromisoformat(d.day) + fortnight) for d in raw.days.days
    ]
    assert [(c.hour, c.credited_s) for c in shifted.rhythm.cells] == [
        (c.hour, c.credited_s) for c in raw.rhythm.cells
    ]
    assert shifted.days.streak == raw.days.streak
    assert (shifted.sessions.count, shifted.sessions.wall_s) == (
        raw.sessions.count,
        raw.sessions.wall_s,
    )
    assert recipient_report(con, Redaction(SALT, shift_weeks=2), tmp_path) == shifted


def test_a_window_and_an_as_of_time_are_read_in_the_stored_times_whatever_the_shift(con):
    window = (BASE + DAY_S, BASE + 3 * DAY_S)  # the whole of day 2 and nothing else
    as_of = BASE + DAY_S + 12 * 3600
    ask = {"as_of": as_of, "params": EngineParams(window=window)}
    plain = build_report(con, None, ask["params"], as_of=as_of)
    for weeks in (0, 3, -1):
        redaction = Redaction(SALT, shift_weeks=weeks)
        report = redacted_report(con, None, redaction, ask["params"], as_of=as_of).report
        assert dict(numbers(as_dict(report)["hours"])) == dict(numbers(as_dict(plain)["hours"]))
        assert report.days.streak == plain.days.streak
        assert report.window.since == window[0] + weeks * WEEK_S
        assert report.window.until == window[1] + weeks * WEEK_S
        moved = timedelta(days=7 * weeks)
        assert report.days.as_of_day == str(date.fromisoformat(plain.days.as_of_day) + moved)


def test_an_open_ended_window_stays_open_when_it_is_shifted(con):
    params = EngineParams(window=(BASE + DAY_S, float("inf")))
    report = redacted_report(con, None, Redaction(SALT, shift_weeks=1), params).report
    assert report.window.until is None
    assert report.window.since == BASE + DAY_S + WEEK_S


def test_a_named_project_is_found_by_its_real_name_and_shown_first_by_its_pseudonym(con):
    named = redacted_report(
        con, None, Redaction(SALT), EngineParams(), projects=("tiny-one", "no-such-thing")
    ).report
    first = named.projects.project["group"].rows[0]
    assert (first.credited_s, first.heartbeats) == (20.0, 3)  # tiny-one, ahead of the 2,970 s one
    assert first.value == named.projects.named[0]
    assert len(named.projects.unmatched) == 1
    assert "no-such-thing" not in forms(named)
    assert "tiny-one" not in forms(named)


def test_what_the_export_refuses_the_report_refuses(con):
    with pytest.raises(ValueError, match="no heartbeats for subject 'nobody'"):
        redacted_report(con, "nobody", Redaction(SALT), EngineParams())
    with pytest.raises(ValueError, match="--shift-weeks"):
        redacted_report(con, None, Redaction(SALT, shift_weeks=-10_000), EngineParams())


def test_the_temporary_export_is_gone_when_the_report_is_made(con, monkeypatch):
    made = []

    def spy(*args, **kwargs):
        made.append(args[2])
        return export_heartbeats(*args, **kwargs)

    monkeypatch.setattr(redact, "export_heartbeats", spy)
    redacted_report(con, None, Redaction(SALT), EngineParams())
    assert [path.exists() for path in made] == [False]
    assert [path.parent.exists() for path in made] == [False]


def plant(monkeypatch, text):
    """Make the builder put `text` in a flag's evidence, as a rule that quoted a name would."""
    real = redact.build_report

    def planted(*args, **kwargs):
        report = real(*args, **kwargs)
        evidence = Evidence(seq=1, start_time=1.0, end_time=2.0, value=1.0, detail=text)
        first, *rest = report.flags.flags
        first = first.model_copy(update={"evidence": [evidence], "evidence_count": 1})
        flags = report.flags.model_copy(update={"flags": [first, *rest]})
        return report.model_copy(update={"flags": flags})

    monkeypatch.setattr(redact, "build_report", planted)


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("quoted secret-thing in a sentence", "a stored value"),
        ("on the machine alice-laptop", "a stored value"),
        ("branch FEATURE-X", "a stored value"),
        ("under /home/alice/secret-thing/src", "a home folder"),
        ("send it to someone@example.org", "an email address"),
    ],
)
def test_a_name_in_a_flags_detail_stops_the_report_and_is_not_repeated(
    con, monkeypatch, text, kind
):
    plant(monkeypatch, text)
    with pytest.raises(LeakFound) as caught:
        redacted_report(con, None, Redaction(SALT), EngineParams())
    assert f"column detail: 1 value(s) hold {kind}" in str(caught.value)
    assert "secret-thing" not in str(caught.value)
    assert "someone@example.org" not in str(caught.value)


def test_a_name_in_the_subject_label_a_caller_chose_is_not_a_leak(con):
    redaction = Redaction(SALT, subject_label="reviewer-one")
    assert redacted_report(con, None, redaction, EngineParams()).report.subject == ("reviewer-one")


def test_the_scan_says_what_it_checked(done):
    summary = done.scan.summary()
    assert summary["hits"] == 0
    assert summary["values_checked"] > 0
    assert summary["literals"] > 0


def test_a_name_that_is_a_word_of_the_reports_own_sentences_is_no_reason_to_refuse():
    """A flag's detail reads "0 of 41 heartbeats that say are writes", so a project called
    `heartbeats` would be found in it by a scan of every string. The word is one of the report's
    fixed sentences too, which is what makes it safe to leave out of the literals."""
    rows = [
        heartbeat(
            time=BASE + 60 * n,
            entity=f"/home/alice/heartbeats/reports/file{n}.py",
            project="heartbeats",
            machine="sessions",
            branch="gaps",
            language="Python",
        )
        for n in range(30)
    ]
    with closing(stored(rows, subject="evidence")) as db:
        out = redacted_report(db, None, Redaction(SALT), EngineParams())
    assert out.scan.hits == ()
    assert any("heartbeats" in text for _, _, text in redact.strings(out.report))


def test_the_strings_the_scan_sees_are_those_of_the_data_by_field(raw):
    columns, rows = redact.text_table(raw)
    assert columns == ["detail", "project_after", "project_before", "subject", "value"]
    seen = sorted({text for row in rows for text in row if text is not None})
    assert "alice-smith" in seen
    assert {"secret-thing", "side-quest", "tiny-one", "Python", "coding"} <= set(seen)
    assert not any("cannot" in text for text in seen)  # the report's fixed sentences are not there


def test_the_fixed_strings_are_not_scanned_and_every_other_string_field_is(raw):
    fixed = {text for scanned, _, text in redact.strings(raw) if not scanned}
    scanned = {text for scanned, _, text in redact.strings(raw) if scanned}
    assert set(raw.limits) <= fixed
    assert raw.flags.note in fixed
    assert fixed.isdisjoint(scanned)
    assert "secret-thing" in scanned


def test_every_field_that_holds_text_is_decided():
    """A string field added to the report model is scanned until someone says it is fixed. This
    list is the decision: it fails when a field appears or goes, so that nobody adds one unseen."""
    decided = {
        *(f"{owner}.{name}" for owner, names in redact.FIXED.items() for name in names),
        *DATA_FIELDS,
    }
    assert text_fields(Report) == decided


DATA_FIELDS = {
    "Breakdown.subject",
    "Comparison.subject",
    "Count.value",
    "Days.subject",
    "Evidence.detail",
    "EngineHours.subject",
    "Flags.subject",
    "Gaps.subject",
    "Group.group",
    "LongGap.project_after",
    "LongGap.project_before",
    "Projects.named",
    "Projects.unmatched",
    "Rejection.reason",
    "Report.subject",
    "Rhythm.subject",
    "Row.value",
    "Share.value",
    "Source.synthetic_notes",
}


def text_fields(model, seen=None):
    """`Owner.field` for each field of `model`, and of the models under it, that holds a string."""
    seen = set() if seen is None else seen
    found = set()
    if model in seen:
        return found
    seen.add(model)
    for name, field in model.model_fields.items():
        for leaf in leaves(field.annotation):
            if leaf is str:
                found.add(f"{model.__name__}.{name}")
            elif isinstance(leaf, type) and hasattr(leaf, "model_fields"):
                found |= text_fields(leaf, seen)
    return found


def leaves(annotation):
    """The types a field's annotation is made of: through unions, lists and the values of a dict."""
    args = getattr(annotation, "__args__", None)
    if args is None:
        return [annotation]
    if getattr(annotation, "__origin__", None) is dict:
        args = args[1:]
    return [leaf for arg in args for leaf in leaves(arg)]


def test_the_window_of_a_report_without_one_is_left_alone():
    params = EngineParams()
    assert redact.in_export(params, Redaction(SALT, shift_weeks=5)) is params


def test_a_window_moves_by_whole_weeks_and_by_nothing_when_there_is_no_shift():
    params = EngineParams(window=(100.0, 200.0))
    assert redact.in_export(params, Redaction(SALT)) is params
    assert redact.in_export(params, Redaction(SALT, shift_weeks=-1)).window == (
        100.0 - WEEK_S,
        200.0 - WEEK_S,
    )


def test_a_project_the_export_keeps_as_it_is_is_asked_for_as_it_is():
    assert redact.pseudonyms_of(("<<LAST_PROJECT>>",), Redaction(SALT)) == ("<<LAST_PROJECT>>",)
