import pytest

from heartline.demo.database import build_database


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    """One subject of each profile, a day long, with the invented runs: the demo, made small."""
    folder = tmp_path_factory.mktemp("demo")
    path = folder / "demo.duckdb"
    return path, build_database(path, folder, seeds=(1,), days=1)
