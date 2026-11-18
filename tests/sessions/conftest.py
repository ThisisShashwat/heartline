import pytest

from heartline.store.imports import create_import
from heartline.store.insert import insert_batch


@pytest.fixture
def store(con):
    """`store(rows)` puts heartbeats under the subject `me`. `con` is in tests/conftest.py."""
    import_id = create_import(con, "me", "hackatime-export")

    def put(rows):
        insert_batch(con, import_id, "me", rows)

    return put
