"""Reading what a command printed with `--json`: a document that names its schema (T090).

`unwrap` checks that the schema string is there and looks like `heartline.<name>/<major>`, and
returns the document without it, or the list under `rows` for a command whose output is a list.
"""

import json
import re

SCHEMA = re.compile(r"^heartline\.[a-z][a-z.-]*/[1-9][0-9]*$")


def unwrap(text: str, rows: str | None = None, name: str | None = None):
    """The JSON in `text` without its `schema` key, or `document[rows]`. With `name` the schema must
    be `heartline.<name>/1`."""
    document = json.loads(text)
    schema = document.pop("schema")
    assert SCHEMA.match(schema), schema
    if name is not None:
        assert schema == f"heartline.{name}/1", schema
    return document[rows] if rows else document
