import duckdb
import pytest

from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate


@pytest.fixture
def con():
    """A migrated in-memory database for one test."""
    connection = duckdb.connect()
    migrate(connection)
    yield connection
    connection.close()


@pytest.fixture
def store(con):
    """`store(rows)` puts heartbeats under the subject `me`."""
    import_id = create_import(con, "me", "hackatime-export")

    def put(rows):
        insert_batch(con, import_id, "me", rows)

    return put
