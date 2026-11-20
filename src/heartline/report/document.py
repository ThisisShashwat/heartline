"""The report as a document: what it says, before it is Markdown or HTML (backlog T071).

`prose.build_document` turns a `Report` into these blocks once, and each rendering only decides how
a block looks. So the two renderings carry the same sentences and the same table cells, and a
string from the data can reach a page in exactly two ways: as `Data`, or as a table cell, and
every renderer escapes both. The index of a folder of reports (T081, `report.index`) is a `Document`
too, and has one more kind of cell, a `Link` to a file beside it.
"""

import re
from dataclasses import dataclass

SAFE_HREF = re.compile(r"[a-z0-9][a-z0-9.-]*")


@dataclass(frozen=True)
class Data:
    """Text from the data (a project, a reason): a renderer escapes it, whatever it contains."""

    value: object


@dataclass(frozen=True)
class Code:
    """A name of the tool's own, such as a setting or a scope, set in monospace."""

    value: str


Run = str | Data | Code  # our own words, a string from the data, or a name of the tool's own
Runs = tuple[Run, ...]  # a line of text


@dataclass(frozen=True)
class Paragraph:
    runs: Runs


@dataclass(frozen=True)
class Bullets:
    items: tuple[Runs, ...]


@dataclass(frozen=True)
class Link:
    """A table cell that links to a file in the same folder. `text` is from the data and is
    escaped; `href` is a file name of lower case letters, digits, `.` and `-` that starts with a
    letter or a digit (so never a path, a scheme, a query or a fragment), which the renderers write
    as it is. A name from the data is never the `href`."""

    text: object
    href: str

    def __post_init__(self):
        if not SAFE_HREF.fullmatch(self.href):
            raise ValueError(
                "a link goes to a file name of lower case letters, digits, '.' and '-', "
                f"not {self.href!r}"
            )

    def __str__(self) -> str:
        return str(self.text)


@dataclass(frozen=True)
class Table:
    """Cells are plain values, never markup: None is empty, a `Link` is a link, and a renderer
    escapes the rest. `caption` says what the table shows, for the renderings that have a place
    for it."""

    caption: str
    header: tuple[str, ...]
    rows: tuple[tuple[object, ...], ...]


@dataclass(frozen=True)
class Sub:
    """A titled group inside a section: one pair of engines, one flag, one breakdown."""

    title: str
    blocks: tuple["Block", ...]


Block = Paragraph | Bullets | Table | Sub


@dataclass(frozen=True)
class Section:
    id: str  # the anchor the contents link to; fixed words, never data
    title: str
    blocks: tuple[Block, ...]


@dataclass(frozen=True)
class Banner:
    """A boxed notice in front of the summary: what the report is and what to do with it."""

    lead: str
    runs: Runs


@dataclass(frozen=True)
class Document:
    title: str  # the heading and the page's title: `Report for <subject>`, or the index's
    banners: tuple[Banner, ...]
    summary: Runs
    sections: tuple[Section, ...]
