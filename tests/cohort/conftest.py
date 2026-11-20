"""The cohort fixture's twelve subjects, opened once, and their table built once."""

import pytest

from heartline.cohort.table import build_cohort_table
from heartline.durations.base import EngineParams
from heartline.store.connect import connect


@pytest.fixture(scope="session")
def big(cohort):
    """The twelve subjects of the cohort fixture, read only."""
    connection = connect(cohort.path, read_only=True)
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def table(big):
    """Their cohort table with every feature and the default options."""
    return build_cohort_table(big, EngineParams())
