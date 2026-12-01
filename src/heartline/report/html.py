"""The report as one HTML file: no script, no network (backlog T071).

A renderer of the `Document` that `prose` builds, with a figure after the first paragraph of the
three sections that have one. The file holds its own style block and drawings and nothing that is
fetched; a `Content-Security-Policy` meta forbids everything but that style, so a browser would
refuse what a bug let through. Only `h1` and `h2` are headings, a table has a caption, and a
picture has a title, a description and its data as a table in a `<details>` beside it.

Every string reaches the page through `markup.esc`: a name from the data is text, whatever it
contains, and no data value is ever used as a tag, an attribute name or a URL.
"""

import re
from collections.abc import Mapping
from itertools import count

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
from heartline.report.markup import data, el, esc
from heartline.report.model import Report
from heartline.report.prose import RAW, build_document
from heartline.report.style import CSS
from heartline.report.svg import Figure, day_hour_grid, engine_bars, gap_histogram

POLICY = "default-src 'none'; style-src 'unsafe-inline'"
NUMBER = re.compile(r"^(\d+h )?(\d+m )?\d+s$|^[+-]?\d[\d,]*(\.\d+)?(%| s)?$")


def render_html(report: Report, banner: Banner | None = RAW) -> str:
    """The whole report as a page, with `banner` in front (`prose.build_document`)."""
    figures = {
        "hours": engine_bars(report),
        "gaps": gap_histogram(report),
        "rhythm": day_hour_grid(report),
    }
    return render_document(build_document(report, banner), figures)


def render_document(document: Document, figures: Mapping[str, Figure] | None = None) -> str:
    """Any document as a page: the report, with the `figures` that go after the first paragraph of
    the sections they are named for, or the index of a folder of reports."""
    ids = count(1)
    sections = [_section(s, (figures or {}).get(s.id), ids) for s in document.sections]
    return (
        "<!doctype html>\n"
        + el("html", _head(document), _body(document, sections), lang="en")
        + "\n"
    )


def _head(document: Document) -> str:
    return el(
        "head",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">',
        '<meta name="color-scheme" content="light dark">',
        el("title", esc(document.title)),
        el("style", CSS),
    )


def _body(document: Document, sections: list[str]) -> str:
    header = el(
        "header",
        el("h1", esc(document.title)),
        *map(_banner, document.banners),
        el("p", _runs(document.summary), class_="summary", id="summary"),
    )
    contents = el(
        "nav",
        el(
            "ul",
            *(el("li", el("a", esc(s.title), href=f"#{s.id}")) for s in document.sections),
        ),
        aria_label="Sections",
    )
    return el(
        "body",
        el("a", esc("Skip to the sections"), href="#main", class_="skip"),
        el(
            "div",
            header,
            contents,
            el("main", *sections, id="main", tabindex="-1"),
            class_="page",
        ),
    )


def _section(section: Section, figure: Figure | None, ids) -> str:
    blocks = [b for b in section.blocks if figure is None or b != figure.twin]
    shown = [_block(b, ids) for b in blocks]
    if figure is not None:
        shown.insert(1, _figure(figure))
    heading = el("h2", esc(section.title), id=f"{section.id}-h")
    return el("section", heading, *shown, id=section.id, aria_labelledby=f"{section.id}-h")


def _block(block: Block, ids) -> str:
    match block:
        case Paragraph(runs):
            return el("p", _runs(runs))
        case Bullets(items):
            return el("ul", *(el("li", _runs(item)) for item in items))
        case Table():
            return _table(block)
        case Sub(title, blocks):
            label = f"sub-{next(ids)}"
            # a group of flags holds other subs, and a page may break inside it
            grouped = any(isinstance(b, Sub) for b in blocks)
            return el(
                "div",
                el("p", el("strong", esc(title)), class_="sub-title", id=label),
                *(_block(b, ids) for b in blocks),
                class_="sub group" if grouped else "sub",
                role="group",
                aria_labelledby=label,
            )


def _banner(banner: Banner) -> str:
    return el(
        "p",
        el("strong", esc(banner.lead)),
        esc(" "),
        _runs(banner.runs),
        class_="banner",
        role="note",
    )


def _figure(figure: Figure) -> str:
    return el(
        "figure",
        figure.svg,
        el("figcaption", esc(figure.caption)),
        el("details", el("summary", esc("The data of this figure")), _table(figure.twin)),
    )


def _table(table: Table) -> str:
    numeric = [_numeric(table, i) for i in range(len(table.header))]
    head = el(
        "tr",
        *(
            el("th", esc(name), scope="col", class_="num" if right else None)
            for name, right in zip(table.header, numeric, strict=True)
        ),
    )
    rows = [
        el("tr", *(_cell(c, r) for c, r in zip(row, numeric, strict=True))) for row in table.rows
    ]
    grid = el(
        "table",
        el("caption", esc(table.caption)),
        el("thead", head),
        el("tbody", *rows),
    )
    return el("div", grid, class_="scroll", role="region", aria_label=table.caption, tabindex=0)


def _cell(value: object, right: bool) -> str:
    shown = el("a", data(value.text), href=value.href) if isinstance(value, Link) else data(value)
    return el("td", shown, class_="num" if right else None)


def _numeric(table: Table, column: int) -> bool:
    """A column is right-aligned when every cell in it is a number or a duration."""
    cells = [text(row[column]) for row in table.rows if text(row[column])]
    return bool(cells) and all(NUMBER.match(c) for c in cells)


def _runs(runs: Runs) -> str:
    return "".join(map(_run, runs))


def _run(run: Run) -> str:
    match run:
        case Data(value):
            return data(value)
        case Code(value):
            return el("code", esc(value))
        case _:
            return esc(run)
