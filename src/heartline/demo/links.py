"""The links of a built demo folder: every page's `href` and `src` has to lead to a file inside the
folder (and a `#fragment` to an element of that page), because the folder is served as plain files
from a sub-path and opened from disk, where a link that does not resolve is a dead page for the
visitor. Only a link out (`https://...` on an `<a>`) may leave the folder; a script, a stylesheet or
an image that is fetched from outside would make the demo depend on a server.
"""

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

FETCHED = {
    ("script", "src"),
    ("link", "href"),
    ("img", "src"),
    ("source", "src"),
    ("iframe", "src"),
}
LINKED = FETCHED | {("a", "href"), ("area", "href")}
PASSIVE = {"mailto", "tel", "data", "about"}


class Page(HTMLParser):
    """What a page links to, as (tag, attribute, value), and the ids a fragment can name."""

    def __init__(self) -> None:
        super().__init__()
        self.refs: list[tuple[str, str, str]] = []
        self.anchors: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if value is None:
                continue
            if name == "id" or (name == "name" and tag == "a"):
                self.anchors.add(value)
            if (tag, name) in LINKED:
                self.refs.append((tag, name, value))


def read_page(path: Path) -> Page:
    page = Page()
    page.feed(path.read_text(encoding="utf-8", errors="replace"))
    return page


def target_file(source: Path, path: str) -> Path:
    """The file a relative `path` of a link in `source` names. A folder means its `index.html`."""
    target = (source.parent / unquote(path)).resolve()
    return target / "index.html" if target.is_dir() else target


def check_ref(folder: Path, source: Path, tag: str, attribute: str, value: str, pages: dict) -> str:
    """The problem with one link, or an empty string."""
    parts = urlsplit(value)
    if parts.scheme in {"http", "https"}:
        return f"{value} is fetched from outside" if (tag, attribute) in FETCHED else ""
    if parts.scheme in PASSIVE:
        return ""
    if parts.scheme or value.startswith("/"):
        return f"{value} is absolute"
    target = source if not parts.path else target_file(source, parts.path)
    if not target.is_relative_to(folder):
        return f"{value} leaves the folder"
    if not target.is_file():
        return f"{value} is not in the folder"
    if parts.fragment and target.suffix == ".html":
        if target not in pages:
            pages[target] = read_page(target)
        if unquote(parts.fragment) not in pages[target].anchors:
            return f"{value} names an element the page does not have"
    return ""


def broken_links(folder: Path) -> list[str]:
    """One line a broken link of any page of `folder`, as `page: problem`, in page order."""
    folder = folder.resolve()
    pages: dict[Path, Page] = {}
    problems = []
    for source in sorted(folder.rglob("*.html")):
        if source not in pages:
            pages[source] = read_page(source)
        page = pages[source]
        where = source.relative_to(folder).as_posix()
        for tag, attribute, value in page.refs:
            problem = check_ref(folder, source, tag, attribute, value, pages)
            if problem:
                problems.append(f"{where}: {problem}")
    return problems


def check_links(folder: Path) -> None:
    """Raises ValueError, naming the first broken links, unless every link of `folder` resolves."""
    problems = broken_links(folder)
    if problems:
        shown = "\n".join(problems[:10])
        raise ValueError(f"{len(problems)} broken link(s) in {folder}:\n{shown}")
