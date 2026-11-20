"""The report as a document: what it says, before it is Markdown or HTML (backlog T071).

`prose.build_document` turns a `Report` into these blocks once, and each rendering only decides how
a block looks. So the two renderings carry the same sentences and the same table cells, and a
string from the data can reach a page in exactly two ways: as `Data`, or as a table cell, and
every renderer escapes both.
"""

from dataclasses import dataclass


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
class Table:
    """Cells are plain values, never markup: None is empty, and a renderer escapes the rest.
    `caption` says what the table shows, for the renderings that have a place for it."""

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
    subject: str
    banners: tuple[Banner, ...]
    summary: Runs
    sections: tuple[Section, ...]
