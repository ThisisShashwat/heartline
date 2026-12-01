"""Sphinx configuration for the documentation site.

Build it, from the repository root, with one command (the build fails on any warning, which is what
makes a broken link or an orphan page an error):

    uv run sphinx-build -W --keep-going -b html docs site

The pages are the Markdown files in this folder, read as they are on GitHub. `index.md` is the home
page and holds the table of contents; `README.md` is the same list in reading order, for GitHub.
"""

from heartline import __version__

project = "heartline"
author = "heartline contributors"
release = __version__

# heartline.demo.sphinx_a11y gives the table of contents' captions the heading level axe asks for.
extensions = ["myst_parser", "heartline.demo.sphinx_a11y"]
source_suffix = {".md": "markdown"}
root_doc = "index"

# Heading anchors make `file.md#heading` links checkable, down to the fourth level.
myst_heading_anchors = 4
myst_enable_extensions = ["tasklist", "strikethrough"]

# `nitpicky` also reports a reference that goes nowhere, not only a missing page.
nitpicky = True

html_theme = "furo"
html_title = f"heartline {release}"
