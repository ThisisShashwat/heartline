"""The report's two renderers and the leak scan of a redacted report, on text from the data
(docs/robustness.md).

The HTML page keeps the tags and attributes of its template whatever a project, a path or a reason
says (`tests/report/test_html.py`). The same is held here for the Markdown: whatever the text is,
the headings, the tables and the number of lines are those of the template, so a name cannot
start a heading, end a row or open a list. The scan is held to what it is for: a stored name in
any string it scans stops the report, and a string with no name in it does not.
"""

import json
import re
import tempfile
from contextlib import closing
from pathlib import Path

import duckdb
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from heartline.durations.base import EngineParams
from heartline.ingest.runner import import_file
from heartline.privacy.export import Redaction, export_heartbeats
from heartline.privacy.scan import LeakFound
from heartline.report.build import build_report
from heartline.report.html import render_html
from heartline.report.markdown import render_markdown
from heartline.report.model import Evidence, Report
from heartline.report.redact import scan_report
from heartline.store.migrate import migrate
from report.building import imported, report_of
from report.hostile import NAMES, decorate, with_text
from report.named import REAL_NAMES, SALT, SUBJECT, stored

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"


@pytest.fixture(scope="module")
def decorated(tmp_path_factory):
    rows = json.loads(DAY.read_text(encoding="utf-8"))
    db = imported(tmp_path_factory.mktemp("robust-report"), "day", rows)
    return decorate(report_of(db, projects=("demo", "nope")))


def skeleton(text: str) -> tuple[list[int], int, int]:
    """The level of each heading (their text may quote the subject), the number of table rows and
    the number of lines of a Markdown text."""
    lines = text.split("\n")
    levels = [len(m[1]) for line in lines if (m := re.match(r"(#{1,6}) ", line))]
    return levels, sum(line.startswith("|") for line in lines), len(lines)


@settings(max_examples=200)
@given(name=NAMES)
def test_whatever_the_names_are_the_markdown_has_the_headings_rows_and_lines_of_its_template(
    decorated, name
):
    base = render_markdown(Report.model_validate(decorated))
    text = render_markdown(Report.model_validate(with_text(decorated, name)))
    assert skeleton(text) == skeleton(base)


@settings(max_examples=100)
@given(name=st.text(max_size=60))
def test_any_text_in_the_report_renders_in_both_forms(decorated, name):
    report = Report.model_validate(with_text(decorated, name))
    assert render_markdown(report)
    assert render_html(report)


# --- the scan of a redacted report ------------------------------------------------------------

REDACTION = Redaction(SALT)
JUNK = st.text(alphabet="xyz 01-", max_size=8)  # no name, address or token can be made of these


@pytest.fixture(scope="module")
def readback():
    """The stored database, the redacted export of its subject read back, and a report of it."""
    with closing(stored()) as con, tempfile.TemporaryDirectory() as folder:
        exported = export_heartbeats(con, SUBJECT, Path(folder) / "out.parquet", REDACTION)
        with closing(duckdb.connect()) as memory:
            migrate(memory)
            import_file(memory, exported.path, exported.subject)
            yield con, memory, build_report(memory, exported.subject, EngineParams())


def planted(report: Report, text: str) -> Report:
    """The report with `text` as the detail of its first flag's one evidence row, which the scan
    reads as it reads any string the data can reach."""
    evidence = Evidence(seq=1, start_time=1.0, end_time=2.0, value=1.0, detail=text)
    first, *rest = report.flags.flags
    first = first.model_copy(update={"evidence": [evidence], "evidence_count": 1})
    return report.model_copy(
        update={"flags": report.flags.model_copy(update={"flags": [first, *rest]})}
    )


@settings(max_examples=100)
@given(
    before=JUNK,
    name=st.sampled_from([n for n in REAL_NAMES if len(n) >= 4]),
    after=JUNK,
    shout=st.booleans(),
)
def test_a_stored_name_inside_any_scanned_string_stops_the_report(
    readback, before, name, after, shout
):
    con, memory, report = readback
    text = before + (name.upper() if shout else name) + after
    with pytest.raises(LeakFound):
        scan_report(con, SUBJECT, memory, planted(report, text), REDACTION)


@settings(max_examples=100)
@given(text=JUNK)
def test_a_string_with_no_name_in_it_does_not(readback, text):
    con, memory, report = readback
    assume(not any(name in text.lower() for name in REAL_NAMES))
    assert scan_report(con, SUBJECT, memory, planted(report, text), REDACTION).clean
