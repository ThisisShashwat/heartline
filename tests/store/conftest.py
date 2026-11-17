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


@pytest.fixture
def import_id(migrated):
    return create_import(migrated, "me", "hackatime-export")
