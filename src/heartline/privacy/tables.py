"""Small temporary tables from Python values, with no numpy.

DuckDB's Python functions and its Python-object scans need numpy, which heartline does not depend
on. A list of rows goes in as one JSON text instead, which `from_json` turns back into a column of
lists: 200,000 keys load in under a second.
"""

import json
from collections.abc import Callable

import duckdb


def create_table(
    cursor: duckdb.DuckDBPyConnection, name: str, columns: list[str], rows: list[list[str | None]]
) -> None:
    """`CREATE OR REPLACE TEMP TABLE name` with the VARCHAR `columns`, filled from `rows`, each a
    list of as many strings (or None) as there are columns."""
    picks = ", ".join(f"t[{n}] AS {column}" for n, column in enumerate(columns, 1))
    cursor.execute(
        f"CREATE OR REPLACE TEMP TABLE {name} AS SELECT {picks} "
        "FROM (SELECT unnest(from_json(?::JSON, '[[\"VARCHAR\"]]')) AS t)",
        [json.dumps(rows)],
    )


def map_values(
    cursor: duckdb.DuckDBPyConnection,
    name: str,
    keys_sql: str,
    convert: Callable[..., str | None],
    keys: int = 1,
) -> None:
    """A temporary table `hl_map_<name>(k1, .., v)` of the distinct keys `keys_sql` selects and what
    `convert` makes of each. It goes in through one JSON text, which needs no numpy and takes under
    a second for 200,000 keys."""
    pairs = [[*row, convert(*row)] for row in cursor.execute(keys_sql).fetchall()]
    names = [*(f"k{n}" for n in range(1, keys + 1)), "v"]
    create_table(cursor, f"hl_map_{name}", names, pairs)
