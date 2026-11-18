"""`synth.rows.export_row`: what a profile's dict becomes (backlog T059)."""

import pytest

from heartline.ingest.formats import hackatime_export
from heartline.synth.rows import DEFAULTS, MACHINE, export_row, iso

# 14 November 2023 22:13:20 UTC.
NOW = 1_700_000_000


def test_the_times_are_iso_with_an_offset_and_created_at_follows_by_a_second():
    row = export_row(5, {"time": NOW, "entity": "/home/synthetic/x.py"})
    assert row["id"] == 5
    assert row["time"] == "2023-11-14T22:13:20+00:00"
    assert row["created_at"] == row["updated_at"] == "2023-11-14T22:13:21+00:00"


def test_what_a_profile_leaves_out_is_the_default_and_what_it_gives_wins():
    row = export_row(1, {"time": NOW, "category": "debugging", "is_write": True})
    assert (row["category"], row["is_write"]) == ("debugging", True)
    assert (row["type"], row["editor"], row["machine"]) == ("file", "vscode", MACHINE)
    assert row["ai_model"] is None
    assert row["dependencies"] == ()


def test_the_keys_are_the_exports_in_its_order():
    row = export_row(1, {"time": NOW})
    assert list(row) == ["id", "time", "created_at", "updated_at", *DEFAULTS]
    assert sorted(row) == sorted(
        [*hackatime_export.EXPORT_FIELDS, "time", "created_at", "updated_at"]
    )


def test_a_key_that_is_not_an_export_field_is_an_error():
    with pytest.raises(ValueError, match="not an export field: colour, entiti"):
        export_row(1, {"time": NOW, "entiti": "x", "colour": "red"})


def test_the_default_machine_says_it_is_synthetic():
    assert "synthetic" in MACHINE


def test_iso_is_utc():
    assert iso(0) == "1970-01-01T00:00:00+00:00"
