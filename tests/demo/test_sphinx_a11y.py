"""The Sphinx extension that gives a table of contents' captions a heading level and a code block
the keyboard."""

from unittest.mock import Mock

from heartline.demo.sphinx_a11y import AFTER_THE_THEME, make_accessible, setup

CAPTION = '<p class="caption" role="heading"><span class="caption-text">User guide</span></p>'
CODE = '<div class="highlight"><pre><span></span>uv sync\n</pre></div>'


def test_a_caption_in_the_body_and_in_the_sidebar_gets_the_level_under_the_title():
    context = {"body": CAPTION, "furo_navigation_tree": CAPTION + CAPTION}
    make_accessible(Mock(), "index", "page.html", context, None)
    assert context["body"].count('role="heading" aria-level="2"') == 1
    assert context["furo_navigation_tree"].count('role="heading" aria-level="2"') == 2


def test_every_code_block_of_the_body_can_be_reached_by_the_keyboard():
    context = {"body": CODE + CODE, "furo_navigation_tree": CODE}
    make_accessible(Mock(), "install", "page.html", context, None)
    assert context["body"].count('<pre tabindex="0">') == 2
    assert "<pre>" in context["furo_navigation_tree"]  # a sidebar holds no code


def test_a_page_with_nothing_to_change_is_left_as_it_is():
    context = {"body": "<h1>Install</h1>", "title": CAPTION + CODE}
    make_accessible(Mock(), "install", "page.html", context, None)
    assert context == {"body": "<h1>Install</h1>", "title": CAPTION + CODE}


def test_it_runs_after_the_theme_builds_the_sidebar():
    app = Mock()
    meta = setup(app)
    app.connect.assert_called_once_with(
        "html-page-context", make_accessible, priority=AFTER_THE_THEME
    )
    assert AFTER_THE_THEME > 500  # Sphinx's default priority, which Furo's handler has
    assert meta["parallel_read_safe"]
    assert meta["parallel_write_safe"]
