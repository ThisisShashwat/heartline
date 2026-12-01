"""A Sphinx extension for the demo's documentation, for two rules that axe checks (WCAG 2.2 A and
AA) and that Sphinx and its theme do not meet by themselves:

- The captions of a table of contents are written as `<p class="caption" role="heading">`, and a
  heading role with no level fails `aria-required-attr`. Each gets `aria-level="2"`, the level
  under the page's title, in the page and in Furo's sidebar.
- A code block that is wider than the page scrolls, and a region that scrolls has to be reachable by
  the keyboard (`scrollable-region-focusable`). Each `<pre>` of a page gets `tabindex="0"`.

Both builds use it (`docs/conf.py` and the public build's configuration, `demo.public.CONF`).
"""

from typing import Any

from sphinx.application import Sphinx

from heartline import __version__

CAPTION = 'role="heading"'
LEVELLED = 'role="heading" aria-level="2"'
CODE = "<pre>"
FOCUSABLE = '<pre tabindex="0">'
# The sidebar's tree and the page's body are the two places Sphinx writes a caption into; only the
# body has code blocks.
CAPTIONS_IN = ("body", "furo_navigation_tree")
CODE_IN = ("body",)
# Furo builds the sidebar in a handler of its own (priority 500), which this one must follow.
AFTER_THE_THEME = 900


def replace_in(context: dict[str, Any], parts: tuple[str, ...], old: str, new: str) -> None:
    for part in parts:
        text = context.get(part)
        if isinstance(text, str):
            context[part] = text.replace(old, new)


def make_accessible(
    app: Sphinx, pagename: str, templatename: str, context: dict[str, Any], doctree: Any
) -> None:
    replace_in(context, CAPTIONS_IN, CAPTION, LEVELLED)
    replace_in(context, CODE_IN, CODE, FOCUSABLE)


def setup(app: Sphinx) -> dict[str, Any]:
    app.connect("html-page-context", make_accessible, priority=AFTER_THE_THEME)
    return {"version": __version__, "parallel_read_safe": True, "parallel_write_safe": True}
