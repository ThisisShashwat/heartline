import duckdb
import pytest

from heartline.store.migrate import migrate
from robustness.imports import json_sources, parquet_source


@pytest.fixture(scope="module")
def database():
    """One migrated in-memory database for a module. Each import takes a subject of its own."""
    con = duckdb.connect()
    migrate(con)
    yield con
    con.close()


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    """The small file of every format, as bytes, by the name of the format (and `parquet`)."""
    folder = tmp_path_factory.mktemp("sources")
    return {**json_sources(folder), "parquet": parquet_source(folder)}
