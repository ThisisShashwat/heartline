from pathlib import Path
from typing import Annotated

import typer

DbOption = Annotated[
    Path,
    typer.Option(
        "--db",
        envvar="HEARTLINE_DB",
        help="DuckDB file to use.",
        show_default="./heartline.duckdb",
    ),
]

DEFAULT_DB = Path("heartline.duckdb")
