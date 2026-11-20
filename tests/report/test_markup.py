"""The one escaping function and the element builder of the HTML report (T071)."""

import pytest

from heartline.report.markup import data, el, esc


@pytest.mark.parametrize(
    ("value", "escaped"),
    [
        ("<script>alert(1)</script>", "&lt;script&gt;alert(1)&lt;/script&gt;"),
        ('"><img src=x onerror=alert(1)>', "&quot;&gt;&lt;img src=x onerror=alert(1)&gt;"),
        ("it's & that", "it&#x27;s &amp; that"),
        ("&lt; already", "&amp;lt; already"),
        ("  keep  the  spaces ", "  keep  the  spaces "),
        (None, ""),
        (12.5, "12.5"),
    ],
)
def test_text_loses_everything_a_browser_would_read_as_markup(value, escaped):
    assert esc(value) == escaped


def test_a_string_from_the_data_is_also_one_line():
    assert data("line\nbreak\t and  more ") == "line break and more"
    assert data("<b>\n") == "&lt;b&gt;"
    assert data(None) == ""


def test_an_element_escapes_its_attribute_values_and_names_its_attributes_for_html():
    built = el("a", "text", href='#x" onclick="y', class_="skip", aria_label="a b", title=None)
    assert built == '<a href="#x&quot; onclick=&quot;y" class="skip" aria-label="a b">text</a>'


def test_children_are_markup_already_and_are_not_escaped_again():
    assert el("p", esc("<b>"), el("code", esc("x"))) == "<p>&lt;b&gt;<code>x</code></p>"
