import duckdb
import pytest

from heartline.store.migrate import migrate


@pytest.fixture
def con():
    """A fresh, fully migrated in-memory database."""
    connection = duckdb.connect()
    migrate(connection)
    yield connection
    connection.close()
