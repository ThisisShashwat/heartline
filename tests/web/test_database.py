"""/api/health, /api/subjects and /api/summary over a database of two subjects.

`demo` is the synthetic day of docs/durations.md: 11 heartbeats from 2023-11-14 09:00:00 to
12:47:30 UTC, 13,650 s apart (epoch 1699952400 to 1699966050), all `coding` files. `mixed` is the
wakatime-cli fixture: 10 rows read, 5 of them rejected, and 5 heartbeats from 1700000000.5 to
1700000140.5.
"""

import duckdb

from heartline import __version__
from heartline.store.migrate import load_migrations

LATEST = max(migration.version for migration in load_migrations())
DEMO = (1699952400.0, 1699966050.0)
MIXED = (1700000000.5, 1700000140.5)


class TestHealth:
    def test_the_versions(self, client):
        assert client.get("/api/health").json() == {
            "schema": "heartline.api.health/1",
            "status": "ok",
            "heartline_version": __version__,
            "duckdb_version": duckdb.__version__,
            "schema_version": LATEST,
        }

    def test_an_empty_database_is_healthy(self, empty_client):
        assert empty_client.get("/api/health").json()["status"] == "ok"


class TestSubjects:
    def test_each_subject_with_its_count_and_time_range_in_name_order(self, client):
        assert client.get("/api/subjects").json() == {
            "schema": "heartline.api.subjects/1",
            "subjects": [
                {"subject": "demo", "heartbeats": 11, "first": DEMO[0], "last": DEMO[1]},
                {"subject": "mixed", "heartbeats": 5, "first": MIXED[0], "last": MIXED[1]},
            ],
        }

    def test_none_in_an_empty_database(self, empty_client):
        assert empty_client.get("/api/subjects").json() == {
            "schema": "heartline.api.subjects/1",
            "subjects": [],
        }


class TestSummary:
    def test_one_subject(self, client):
        summary = client.get("/api/summary", params={"subject": "demo"}).json()
        assert summary == {
            "schema": "heartline.api.summary/1",
            "subject": "demo",
            "heartbeats": 11,
            "first": DEMO[0],
            "last": DEMO[1],
            "imports": 1,
            "rejects": 0,
            "counts": {
                "category": [{"value": "coding", "heartbeats": 11}],
                "type": [{"value": "file", "heartbeats": 11}],
                "source_format": [{"value": "wakatime-cli-json", "heartbeats": 11}],
                "editor": [{"value": None, "heartbeats": 11}],
            },
        }

    def test_the_rows_an_import_rejected_are_counted(self, client):
        summary = client.get("/api/summary", params={"subject": "mixed"}).json()
        assert (summary["heartbeats"], summary["imports"], summary["rejects"]) == (5, 1, 5)

    def test_no_subject_is_every_subject(self, client):
        summary = client.get("/api/summary").json()
        assert summary["subject"] is None
        assert (summary["heartbeats"], summary["first"], summary["last"]) == (16, DEMO[0], MIXED[1])
        assert (summary["imports"], summary["rejects"]) == (2, 5)

    def test_counts_are_most_common_first_and_a_missing_value_is_null(self, client):
        counts = client.get("/api/summary").json()["counts"]["editor"]
        assert counts[0] == {"value": None, "heartbeats": 12}
        assert sum(count["heartbeats"] for count in counts) == 16

    def test_an_unknown_subject_is_a_404_that_names_it(self, client):
        response = client.get("/api/summary", params={"subject": "nobody"})
        assert response.status_code == 404
        assert response.json() == {"detail": "no heartbeats for subject 'nobody'"}

    def test_an_empty_database(self, empty_client):
        summary = empty_client.get("/api/summary").json()
        assert summary["heartbeats"] == 0
        assert (summary["first"], summary["last"]) == (None, None)
        assert summary["counts"] == {"category": [], "type": [], "source_format": [], "editor": []}
