"""`verify_file` on a listing or an export whose own totals are any JSON (docs/robustness.md).

The file's totals are what it is checked against, and they come from the file. Whatever they are,
the answer is a verdict or an error `heartline verify` reports: a total that is not a whole number
of seconds is `ValueError`, not an overflow or a type error.
"""

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from heartline.durations.verify import Verification, verify_file
from heartline.ingest.runner import IMPORT_ERRORS
from robustness.sources import FINITE_JSON

ROW = {"time": "2023-11-14T22:13:20+00:00", "entity": "a.py", "type": "file", "category": "coding"}
TOTALS = FINITE_JSON | st.sampled_from([0, 1, 5, 5.0, 5.5, 1e308, -1, True, "5"])
OUTCOMES = (Verification, ValueError, *IMPORT_ERRORS)


@pytest.fixture(scope="module")
def file(tmp_path_factory):
    path = tmp_path_factory.mktemp("verify") / "totals.json"

    def write(document: dict):
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    return write


def verdict(path):
    """The verification, or the error `heartline verify` reports for the file."""
    try:
        return verify_file(path)
    except (ValueError, *IMPORT_ERRORS) as error:
        return error


@given(total=TOTALS, count=TOTALS)
def test_an_export_with_any_totals_is_a_verdict_or_an_error_the_command_reports(file, total, count):
    info = {"total_heartbeats": count, "total_duration_seconds": total}
    result = verdict(file({"export_info": info, "heartbeats": [ROW]}))
    assert isinstance(result, OUTCOMES)


@given(start=TOTALS, end=TOTALS, total=TOTALS)
def test_a_listing_with_any_header_is_a_verdict_or_an_error_the_command_reports(
    file, start, end, total
):
    header = {"start_time": start, "end_time": end, "total_seconds": total}
    result = verdict(file({**header, "heartbeats": [ROW]}))
    assert isinstance(result, OUTCOMES)
