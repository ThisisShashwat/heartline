"""Write the API's OpenAPI schema to web/openapi.json, which `npm run generate` reads.

    uv run python scripts/dump_openapi.py

The schema is the same as what `heartline serve` answers at /openapi.json. The app is built but
never started, so no database is opened.
"""

import json
import sys
from pathlib import Path

from heartline.web.app import create_app

DEFAULT_OUT = Path(__file__).parents[1] / "web" / "openapi.json"


def main(out: Path) -> None:
    schema = create_app(Path("unused.duckdb")).openapi()
    out.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT)
