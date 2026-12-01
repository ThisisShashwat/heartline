"""The report as Markdown (backlog T070).

A renderer of the `Document` that `prose` builds: the words and the table cells are already
settled there, and this only decides how they look. A string from the data goes through `_cell`,
which escapes what Markdown or a table would read as markup, so a project called `<script>` or
`a|b` stays a name.
"""

import re

from heartline.report.document import (
    Banner,
    Block,
    Bullets,
    Code,
    Data,
    Document,
    Link,
    Paragraph,
    Run,
    Runs,
    Section,
    Sub,
    Table,
)
from heartline.report.format import text
from heartline.report.model import Report
from heartline.report.prose import RAW, SUMMARY_WORDS, build_document
from heartline.report.prose import summary as summary_runs

__all__ = ["SUMMARY_WORDS", "render_markdown", "summary"]

_ESCAPED = "\\`*_[]<>|&"


def render_markdown(report: Report, banner: Banner | None = RAW) -> str:
    """The whole report, with `banner` in front (`prose.build_document`)."""
    return render_document(build_document(report, banner))


def render_document(document: Document) -> str:
    """Any document: the report, or the index of a folder of reports."""
    parts = [
        f"# {_cell(document.title)}",
        *map(_banner, document.banners),
        _runs(document.summary),
        *map(_section, document.sections),
    ]
    return "\n\n".join(parts) + "\n"


def summary(report: Report) -> str:
    """The summary paragraph on its own, as the report prints it."""
    return _runs(summary_runs(report))


def _section(section: Section) -> str:
    return "\n\n".join([f"## {section.title}", *map(_block, section.blocks)])


def _block(block: Block, depth: int = 3) -> str:
    """`depth` is the number of `#` of a `Sub` here: a group of flags holds the flags, one level
    below it."""
    match block:
        case Paragraph(runs):
            return _runs(runs)
        case Bullets(items):
            return "\n".join(f"- {_runs(item)}" for item in items)
        case Table(_, header, rows):
            return _table(header, rows)
        case Sub(title, blocks):
            return "\n\n".join(
                [f"{'#' * depth} {title}", *(_block(inner, depth + 1) for inner in blocks)]
            )


def _banner(banner: Banner) -> str:
    return f"> **{banner.lead}** {_runs(banner.runs)}"


def _runs(runs: Runs) -> str:
    return "".join(map(_run, runs))


def _run(run: Run) -> str:
    match run:
        case Data(value):
            return _cell(value)
        case Code(value):
            return _code(value)
        case _:
            return run


def _code(value: str) -> str:
    """A code span: its fence is longer than any run of backticks inside, and a backslash is
    literal in it, so nothing is escaped."""
    value = text(value)
    fence = "`" * (max(map(len, re.findall("`+", value)), default=0) + 1)
    pad = " " if value.startswith("`") or value.endswith("`") else ""
    return f"{fence}{pad}{value}{pad}{fence}"


def _table(header: tuple[str, ...], rows: tuple[tuple[object, ...], ...]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_table_cell(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def _table_cell(value: object) -> str:
    """A cell: a link is written `[text](file)`, its text escaped like any other from the data."""
    if isinstance(value, Link):
        return f"[{_cell(value.text)}]({value.href})"
    return _cell(value)


def _cell(value: object) -> str:
    """Text from the data, with what Markdown or a table would read as markup escaped."""
    return "".join("\\" + ch if ch in _ESCAPED else ch for ch in text(value))
