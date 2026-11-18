"""Counting the way wakatime-cli's Claude parser counts: lines, prompt lengths, tag blocks.

The functions are ports of `countStringLines`, `promptLength`, `claudePromptTextLength` and
`contentValue.lineChanges` (pkg/ai/ai.go and claude.go, wakatime-cli v2.28.4, vendor-src/), and of
the Go standard library calls they lean on. Go's `strings.TrimSpace` and `strings.Fields` use
`unicode.IsSpace`, which is not Python's `str.isspace` (Python also counts U+001C to U+001F), so
the set of spaces is written out here. A length is in characters (Unicode scalar values), as
`utf8.RuneCountInString` counts.
"""

import re
from typing import Any

# `unicode.IsSpace`: tab to carriage return, space, U+0085 and U+00A0, and the rest of the
# White_Space property: U+1680, U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F and U+3000.
# Code points and not characters, so no formatter or editor can turn one into a plain space.
GO_SPACE_CODES = (
    *range(0x09, 0x0E),
    0x20,
    0x85,
    0xA0,
    0x1680,
    *range(0x2000, 0x200B),
    0x2028,
    0x2029,
    0x202F,
    0x205F,
    0x3000,
)
GO_SPACE = "".join(map(chr, GO_SPACE_CODES))
_RUNS_OF_SPACE = re.compile(f"[{re.escape(GO_SPACE)}]+")


def go_strip(text: str) -> str:
    """`strings.TrimSpace`."""
    return text.strip(GO_SPACE)


def go_fields(text: str) -> list[str]:
    """`strings.Fields`: the runs of text between spaces, none of them empty."""
    return [field for field in _RUNS_OF_SPACE.split(text) if field]


def count_string_lines(text: str) -> int:
    """`countStringLines`: one plus the number of newlines, so an empty string is one line and a
    text that ends in a newline counts one more than the lines it shows."""
    return 1 + text.count("\n")


def content_value_lines(value: str | list[Any] | None) -> int:
    """`contentValue.lineChanges`: the lines of a string, or the sum over the items of an array that
    are strings or objects with a string `text`. Nothing (None) is 0 lines."""
    if value is None:
        return 0
    if isinstance(value, str):
        return count_string_lines(value)
    return sum(_item_lines(item) for item in value)


def _item_lines(item: Any) -> int:
    if isinstance(item, str):
        return count_string_lines(item)
    if isinstance(item, dict) and isinstance(item.get("text"), str):
        return count_string_lines(item["text"])
    return 0


def prompt_length(text: str) -> int:
    """`promptLength`: the characters of the text as given, and 0 when it is only spaces."""
    return 0 if not go_strip(text) else len(text)


def prompt_text_length(text: str) -> int:
    """`claudePromptTextLength`: a prompt's length without the tag blocks it starts with.

    Text that does not start with `<` (once trimmed) counts as it is. Otherwise each leading block
    is taken off in turn, a self-closing `<tag/>` or a `<tag ...>` through its `</tag>`, each
    followed by a trim, and what is left counts. A block that cannot be taken off (an empty tag
    name, a closing tag with no opener, an opener with no closer) makes the whole text 0, so a
    line that is only `<system-reminder>...</system-reminder>` has length 0.
    """
    trimmed = go_strip(text)
    if not trimmed:
        return 0
    if not trimmed.startswith("<"):
        return prompt_length(text)
    while trimmed.startswith("<"):
        end_of_open = trimmed.find(">")
        if end_of_open < 2:  # no `>` at all, or `<>`
            return 0
        tag = go_strip(trimmed[1:end_of_open])
        if not tag or tag.startswith("/"):
            return 0
        name = go_fields(tag)[0].removesuffix("/")
        if not name:
            return 0
        if tag.endswith("/"):
            trimmed = go_strip(trimmed[end_of_open + 1 :])
            continue
        closing = f"</{name}>"
        at = trimmed.find(closing)
        if at == -1:
            return 0
        trimmed = go_strip(trimmed[at + len(closing) :])
    return prompt_length(trimmed)
