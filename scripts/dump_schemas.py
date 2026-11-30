"""Write the JSON Schema of every registered document to src/heartline/schemas/*.json.

    uv run python scripts/dump_schemas.py

One file per registry entry, `<name>.json`, generated from the model the registry names (a document
is what the model serialises, so `required` holds every key a document always has, `schema`
included). The files are committed and packed in the wheel: `heartline schema` prints them and
needs neither pydantic's models nor scikit-learn. A test regenerates them and fails when a file
differs, so a model change without a schema change fails (docs/schemas.md).
"""

import json
import sys
from pathlib import Path

from heartline.schemas.registry import ENTRIES, Entry, model_class

DEFAULT_OUT = Path(__file__).parents[1] / "src" / "heartline" / "schemas"
DRAFT = "https://json-schema.org/draft/2020-12/schema"


def build(entry: Entry) -> dict:
    """The JSON Schema of `entry`'s document: its model's, titled with the schema string and with
    the `schema` key required and without a default."""
    document = model_class(entry).model_json_schema(by_alias=True, mode="serialization")
    document["title"] = entry.schema
    document["$schema"] = DRAFT
    required = document.setdefault("required", [])
    if "schema" not in required:
        required.insert(0, "schema")
    document["properties"]["schema"].pop("default", None)
    return {"$schema": document.pop("$schema"), **document}


def render(entry: Entry) -> str:
    return json.dumps(build(entry), indent=2) + "\n"


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for entry in ENTRIES:
        (out / f"{entry.name}.json").write_text(render(entry), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT)
