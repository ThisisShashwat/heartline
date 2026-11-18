"""`import_file` on heartline's own export, as a recipient of a shared export would run it.

The rows keep the format they were read from (`hackatime-export` here), and the import is
`heartline-export`. That difference is what these tests are about: the overlap check must tell a
second import of the same export (nothing to say) from the export of rows that another import of
the subject already holds (they may now be stored twice).
"""

import json
import shutil

import pytest

from heartline.ingest.formats.heartline_export import ExportFileError
from heartline.ingest.runner import OverlapError, UnknownFormat, import_file
from heartline.privacy.export import Redaction
from ingest.exports import SALT, stored_export, stored_rows, write_parquet

REDACTIONS = [
    pytest.param(None, id="raw"),
    pytest.param(Redaction(SALT), id="redacted"),
]


def import_row(con, import_id):
    columns = (
        "subject, source_format, rows_read, rows_inserted, rows_duplicate, rows_rejected, meta"
    )
    return con.execute(f"SELECT {columns} FROM imports WHERE id = ?", [import_id]).fetchone()


def count(con, where="true"):
    return con.execute(f"SELECT count(*) FROM heartbeats WHERE {where}").fetchone()[0]


@pytest.mark.parametrize("name", ["out.parquet", "out.json"])
@pytest.mark.parametrize("redaction", REDACTIONS)
def test_an_export_is_detected_and_its_rows_are_stored_as_the_heartbeats_they_were(
    con, tmp_path, name, redaction
):
    path = stored_export(tmp_path, stored_rows(), redaction, name)
    summary = import_file(con, path, "other")
    assert summary.source_format == "heartline-export"
    assert (summary.inserted, summary.duplicate, summary.rejected) == (4, 0, 0)
    assert summary.time_range == (1704116694.123456, 1704116694.123456 + 183)
    row = import_row(con, summary.import_id)
    assert row[:6] == ("other", "heartline-export", 4, 4, 0, 0)
    stored = con.execute("SELECT DISTINCT subject, source_format FROM heartbeats").fetchall()
    assert stored == [("other", "hackatime-export")]


@pytest.mark.parametrize("name", ["out.parquet", "out.json"])
def test_importing_the_same_export_again_inserts_nothing_and_is_no_overlap(con, tmp_path, name):
    path = stored_export(tmp_path, stored_rows(), Redaction(SALT), name)
    import_file(con, path, "other")
    again = import_file(con, path, "other")
    assert (again.inserted, again.duplicate, again.rejected) == (0, 4, 0)
    assert count(con) == 4


def test_two_exports_of_the_same_subject_are_one_set_of_rows(con, tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = stored_export(tmp_path / "a", stored_rows(4), Redaction(SALT))
    second = stored_export(tmp_path / "b", stored_rows(6), Redaction(SALT))
    import_file(con, first, "other")
    summary = import_file(con, second, "other")  # the same salt gives the same pseudonyms
    assert (summary.inserted, summary.duplicate) == (2, 4)


@pytest.mark.parametrize("name", ["out.parquet", "out.json"])
def test_an_export_of_rows_the_subject_already_has_from_another_import_is_an_overlap(
    con, tmp_path, name
):
    # Another import's rows in the export's time range: stored twice under different keys.
    import_file(con, _original(tmp_path), "other")
    path = stored_export(tmp_path, stored_rows(), Redaction(SALT), name)
    with pytest.raises(OverlapError) as error:
        import_file(con, path, "other")
    assert error.value.overlap["formats"] == ["hackatime-export"]
    assert error.value.overlap["rows"] == 4
    assert count(con) == 4  # nothing was stored
    summary = import_file(con, path, "other", allow_overlap=True)
    assert summary.inserted == 4
    assert "may now be stored twice" in summary.warnings[0]


def _original(directory):
    """A Hackatime export holding the same four heartbeats, so that they are in `other` already."""
    rows = [
        {
            "id": n,
            # 13:45:00 to 13:46:30Z, inside the export's 13:44:54 to 13:47:57Z
            "time": f"2024-01-01T13:{45 + n // 2}:{30 * (n % 2):02d}+00:00",
            "entity": f"/src/f{n}.py",
            "type": "file",
            "category": "coding",
        }
        for n in range(4)
    ]
    path = directory / "original.json"
    path.write_text(json.dumps({"export_info": {"total_heartbeats": 4}, "heartbeats": rows}))
    return path


def test_the_report_beside_the_file_is_kept_in_the_meta(con, tmp_path):
    path = stored_export(tmp_path, stored_rows(), Redaction(SALT))
    summary = import_file(con, path, "other")
    meta = json.loads(import_row(con, summary.import_id)[6])["export_report"]
    assert (meta["redacted"], meta["rows"], meta["kind"]) == (True, 4, "heartbeats")
    assert summary.warnings == []


def test_a_file_with_fewer_rows_than_its_report_says_is_a_warning(con, tmp_path):
    path = stored_export(tmp_path, stored_rows(), Redaction(SALT), "out.json")
    rows = json.loads(path.read_text())
    path.write_text(json.dumps(rows[:3]))
    summary = import_file(con, path, "other")
    assert summary.inserted == 3
    assert summary.warnings == ["the export's report says 4 heartbeats but the file has 3 rows"]


def test_a_file_moved_without_its_report_still_imports(con, tmp_path):
    path = stored_export(tmp_path, stored_rows(), Redaction(SALT))
    (tmp_path / "lonely").mkdir()
    moved = shutil.copy(path, tmp_path / "lonely" / "out.parquet")
    summary = import_file(con, moved, "other")
    assert (summary.inserted, summary.warnings) == (4, [])
    assert json.loads(import_row(con, summary.import_id)[6] or "{}") == {}


def test_a_feature_export_is_refused_before_anything_is_stored(con, tmp_path):
    path = write_parquet(tmp_path / "features.parquet", "SELECT 1.0 AS time, 'x' AS source_format")
    (tmp_path / "features.parquet.report.json").write_text(json.dumps({"kind": "features"}))
    with pytest.raises(ExportFileError, match="features export, not heartbeats"):
        import_file(con, path, "other")
    assert con.execute("SELECT count(*) FROM imports").fetchone()[0] == 0


def test_a_parquet_file_that_is_not_an_export_is_an_error_the_import_records(con, tmp_path):
    path = write_parquet(tmp_path / "other.parquet", "SELECT 1 AS a")
    with pytest.raises(ExportFileError, match="no column time, source_format"):
        import_file(con, path, "other")
    ((error,),) = con.execute("SELECT meta ->> '$.error' FROM imports").fetchall()
    assert error.startswith("ExportFileError: other.parquet is a Parquet file but not")
    assert count(con) == 0


def test_a_broken_parquet_file_is_an_error(con, tmp_path):
    path = tmp_path / "broken.parquet"
    path.write_bytes(b"PAR1 and then nothing a reader could use")
    with pytest.raises(ExportFileError, match="cannot be read as Parquet"):
        import_file(con, path, "other")


def test_a_json_array_without_source_formats_is_not_an_export_and_is_rejected_row_by_row(
    con, tmp_path
):
    path = tmp_path / "rows.json"
    path.write_text(json.dumps([{"time": 1700000000.5, "entity": "/a.py"}]))
    summary = import_file(con, path, "other", format="heartline-export")
    assert (summary.inserted, summary.rejected) == (0, 1)
    ((reason,),) = con.execute("SELECT error FROM rejects").fetchall()
    assert reason.startswith("source_format: an export names the format")


def test_an_unknown_name_lists_the_new_format(con, tmp_path):
    path = tmp_path / "x.json"
    path.write_text("[]")
    with pytest.raises(UnknownFormat, match="heartline-export"):
        import_file(con, path, "other", format="nope")
