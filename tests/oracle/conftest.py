"""A real Postgres for the oracle tests, which skip when there is none.

Set `HEARTLINE_PG_DSN` to a libpq connection string for a database the tests may use, and install
the driver with `uv sync --group oracle`. The tests create one temporary table, which Postgres drops
when the connection closes, and touch nothing else in the database.
"""

import os

import pytest

DSN_VARIABLE = "HEARTLINE_PG_DSN"
RELATION = "oracle_heartbeats"


@pytest.fixture(scope="session")
def pg():
    """One connection with the heartbeats table Hackatime's queries read, for the whole session."""
    dsn = os.environ.get(DSN_VARIABLE)
    if not dsn:
        pytest.skip(f"set {DSN_VARIABLE} to a Postgres database to run the oracle tests")
    psycopg = pytest.importorskip("psycopg", reason="the driver is in `uv sync --group oracle`")
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(
            f"CREATE TEMPORARY TABLE {RELATION} "
            "(id bigint, user_id integer, time double precision, project text, category text)"
        )
        yield connection


@pytest.fixture(scope="session")
def load_pg(pg):
    """`load_pg(rows)` replaces the table's rows with `rows`, `id` being the position plus one.

    That is the `seq` `load_bare` gives the same list in DuckDB, so both sides break ties alike.
    """

    def load(rows):
        pg.execute(f"TRUNCATE {RELATION}")
        with pg.cursor() as cursor:
            cursor.executemany(
                f"INSERT INTO {RELATION} VALUES (%s, 1, %s, %s, %s)",
                [(seq, row.time, row.project, row.category) for seq, row in enumerate(rows, 1)],
            )

    return load
