import duckdb
import pytest

from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.migrate import migrate


@pytest.fixture
def migrated(tmp_path):
    """A connection to a fresh, fully migrated database."""
    con = connect(tmp_path / "store.duckdb")
    migrate(con)
    yield con
    con.close()


@pytest.fixture(scope="module")
def shared():
    """One migrated in-memory database for a whole module, for modules with many small tests.

    Opening and migrating a database costs about 0.1 s. A module that uses this fixture clears the
    rows it needs between tests, and Hypothesis tests use it because they cannot take a
    function-scoped fixture.
    """
    con = duckdb.connect()
    migrate(con)
    yield con
    con.close()


@pytest.fixture
def import_id(migrated):
    return create_import(migrated, "me", "hackatime-export")
