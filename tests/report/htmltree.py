"""A small tree over `html.parser`, for tests of the HTML report: elements with their attributes,
children and text, in document order. The report never leaves a non-void element open, so this
does not repair anything: an unbalanced page fails the parse."""

from dataclasses import dataclass, field
from html.parser import HTMLParser

VOID = {"meta", "br", "hr", "img", "input", "link", "base", "col", "area", "source", "wbr"}


@dataclass
class Node:
    tag: str
    attrs: dict[str, str | None] = field(default_factory=dict)
    children: list["Node | str"] = field(default_factory=list)

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def find(self, tag: str) -> list["Node"]:
        return [n for n in self.walk() if n.tag == tag]

    def strings(self):
        """Every piece of text under this element, one at a time, in order."""
        for child in self.children:
            if isinstance(child, Node):
                yield from child.strings()
            else:
                yield child

    def text(self) -> str:
        """The text under this element, in order, with runs of white space made one space."""
        parts = [c if isinstance(c, str) else c.text() for c in self.children]
        return " ".join("".join(parts).split())


class Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        assert tag == self.stack[-1].tag, f"</{tag}> closes <{self.stack[-1].tag}>"
        self.stack.pop()

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse(page: str) -> Node:
    tree = Tree()
    tree.feed(page)
    tree.close()
    assert tree.stack == [tree.root], f"unclosed: {[n.tag for n in tree.stack[1:]]}"
    return tree.root


def tables(root: Node) -> list[tuple[list[str], list[list[str]]]]:
    """Each table as its header cells and its body rows, in document order."""
    found = []
    for table in root.find("table"):
        header = [th.text() for th in table.find("th")]
        rows = [[td.text() for td in tr.find("td")] for tr in table.find("tbody")[0].find("tr")]
        found.append((header, rows))
    return found
