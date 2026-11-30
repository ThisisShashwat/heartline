"""The cohort fixture's twelve subjects as a labelled table of sessions, built once per run."""

import pytest

from heartline.detect.dataset import from_database
from heartline.durations.base import EngineParams
from heartline.store.connect import connect


@pytest.fixture(scope="session")
def cohort_data(cohort):
    """Every session of the twelve subjects (three profiles, four seeds, three days), with the
    label of the subject's profile: `human`, `autonomous` or `human-prompted`."""
    with connect(cohort.path, read_only=True) as con:
        return from_database(con, EngineParams())
