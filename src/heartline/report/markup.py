"""The one way text and attribute values get into the HTML report (backlog T071).

`esc` is the only escaping function: everything that came from the data, and every attribute value,
goes through it before it is part of a page. `el` builds an element from children that are already
markup (made by `esc` and `el`) and attribute values that it escapes itself, so a tag name is only
ever a word written in the code and a value can never become a tag, an attribute or a handler.
"""

import html

from heartline.report.format import text


def esc(value: object) -> str:
    """`value` as text, with `&`, `<`, `>` and both quotes made harmless. None is empty."""
    return html.escape("" if value is None else str(value), quote=True)


def data(value: object) -> str:
    """A string from the data, on one line (a newline in a project name is a space), escaped."""
    return esc(text(value))


def el(name: str, *children: str, **attrs: object) -> str:
    """`<name attr="...">children</name>`. A trailing underscore on an attribute is dropped and the
    others turn `_` into `-`, so `class_` is `class` and `aria_label` is `aria-label`; `None` leaves
    the attribute out."""
    shown = "".join(
        f' {key.rstrip("_").replace("_", "-")}="{esc(value)}"'
        for key, value in attrs.items()
        if value is not None
    )
    return f"<{name}{shown}>{''.join(children)}</{name}>"
