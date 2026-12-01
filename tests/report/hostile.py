"""Text that a data file can put in a report, and the way to put it in every place at once."""

import copy

from hypothesis import strategies as st

from heartline.report.model import as_dict

HOSTILE = [
    "<script>alert(1)</script>",
    '"><img src=x onerror=alert(1)>',
    "</style><script>alert(1)</script>",
    "</td></tr></table><h1>x</h1>",
    "' onmouseover='alert(1)",
    "a|b",
    "&lt;b&gt; &amp; <b>",
    "line\nbreak\r\n",
]
NAMES = st.one_of(st.sampled_from(HOSTILE), st.text(max_size=40))
TEXT_KEYS = {"subject", "value", "reason", "project_before", "project_after", "detail"}
TEXT_KEYS |= {"explanation", "description", "caveat", "look_next"}
LIST_KEYS = {"synthetic_notes", "named", "unmatched"}


def with_text(node, name):
    """The report's JSON with `name` in every place a string from the data can enter."""
    if isinstance(node, dict):
        return {
            key: name
            if key in TEXT_KEYS and isinstance(value, str)
            else [name for _ in value]
            if key in LIST_KEYS
            else with_text(value, name)
            for key, value in node.items()
        }
    return [with_text(v, name) for v in node] if isinstance(node, list) else node


def decorate(report) -> dict:
    """The report's JSON with an evidence row, a rejected reason and a note, so that every place a
    string can enter has an entry."""
    data = copy.deepcopy(as_dict(report))
    flag = data["flags"]["flags"][0]
    flag["evidence"] = [
        {"seq": 1, "start_time": 1.7e9, "end_time": 1.7e9 + 1, "value": 2.0, "detail": "x"}
    ]
    flag["evidence_count"] = 1
    data["source"]["rejects"] = [{"reason": "x", "rows": 3}]
    data["source"]["synthetic_notes"] = ["x"]
    return data
