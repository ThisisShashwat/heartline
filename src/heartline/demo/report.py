"""The demo's sample report: the reviewer's report of one synthetic subject (T100).

It is the report `heartline report` writes, as HTML only, with a notice of its own in front that
says the subject is generated and a link back to the demo's home page. The report itself has no
script and fetches nothing (docs/privacy.md, "Reports"); the link is the one thing added, and it
goes to a file beside it.
"""

from pathlib import Path

from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.document import Banner
from heartline.report.html import render_html
from heartline.store.connect import connect

SUBJECT = "autonomous-1"  # the one synthetic subject with a flag that has evidence
HOME = "index.html"
FILE = "report.html"
NOTICE = Banner(
    "Demo data, synthetic.",
    ("This is a sample report of a subject made by heartline synth. It is not a person's time.",),
)
# The report's own policy allows inline style; the padding lines the link up with the report's text.
BACK = (
    f'<p class="demo-back" style="margin: 0; padding: 0.75rem 20px 0">'
    f'<a href="{HOME}">Back to the demo\'s home page</a></p>\n'
)
PAGE = '<div class="page">'


def render_sample(db: Path, subject: str = SUBJECT) -> str:
    """The sample report of `subject` as a page, the link back to the home page above the report."""
    with connect(db, read_only=True) as con:
        page = render_html(build_report(con, subject, EngineParams()), NOTICE)
    if PAGE not in page:
        raise ValueError("the report's page has no div.page to put the link back before")
    return page.replace(PAGE, BACK + PAGE, 1)


def write_sample(db: Path, out: Path) -> Path:
    """Write `report.html` into the folder `out` and return its path."""
    target = out / FILE
    target.write_text(render_sample(db), encoding="utf-8", newline="\n")
    return target
