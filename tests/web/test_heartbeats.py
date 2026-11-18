"""/api/heartbeats on the synthetic day: 11 heartbeats at offsets 0, 30, 60, 90, 390, 420, 1,620,
2,220, 2,820, 13,620 and 13,650 s from 1699952400 (09:00:00 UTC), of which the 8th and 9th are not
writes.

At limit 10 the span of 13,650 s over 7 widths (10 - 3) needs 1,950 s, so the width is 2,000 s and
the heartbeats fall in three buckets aligned to multiples of 2,000: 1699952000 holds the first six,
1699954000 the next three and 1699966000 the last two. At limit 4 the span over one width is 13,650
and the width is 20,000: 1699940000 holds the first nine and 1699960000 the last two.
"""

import pytest

START = 1699952400.0
OFFSETS = [0, 30, 60, 90, 390, 420, 1620, 2220, 2820, 13620, 13650]


def get(client, **params):
    return client.get("/api/heartbeats", params={"subject": "demo", **params})


class TestPoints:
    def test_every_heartbeat_in_time_order_with_its_columns(self, demo_client):
        window = get(demo_client, limit=100).json()
        assert window["subject"] == "demo"
        assert (window["total"], window["first"], window["last"]) == (11, START, START + 13650)
        assert (window["limit"], window["bucket_s"], window["buckets"]) == (100, None, [])
        assert [point["time"] for point in window["points"]] == [START + at for at in OFFSETS]
        assert window["points"][0] == {
            "seq": 1,
            "time": START,
            "category": "coding",
            "type": "file",
            "entity": "/src/app.py",
            "project": "demo",
            "language": "Python",
            "editor": None,
            "is_write": True,
        }
        assert [p["is_write"] for p in window["points"]].count(False) == 2

    def test_at_the_limit_they_are_all_returned(self, demo_client):
        window = get(demo_client, limit=11).json()
        assert (len(window["points"]), window["bucket_s"]) == (11, None)

    def test_the_window_is_start_included_and_end_excluded(self, demo_client):
        window = get(demo_client, since=START + 30, until=START + 90).json()
        assert [p["time"] for p in window["points"]] == [START + 30, START + 60]
        assert (window["total"], window["first"], window["last"]) == (2, START + 30, START + 60)

    def test_a_window_with_nothing_in_it(self, demo_client):
        window = get(demo_client, since=0, until=1).json()
        assert (window["total"], window["first"], window["last"]) == (0, None, None)
        assert (window["points"], window["buckets"]) == ([], [])


class TestBuckets:
    def test_one_over_the_limit_is_three_buckets_of_2000_s(self, demo_client):
        window = get(demo_client, limit=10).json()
        assert (window["total"], window["bucket_s"], window["points"]) == (11, 2000.0, [])
        assert window["buckets"] == [
            {
                "start": 1699952000.0,
                "end": 1699954000.0,
                "heartbeats": 6,
                "ai_coding": 0,
                "writes": 6,
            },
            {
                "start": 1699954000.0,
                "end": 1699956000.0,
                "heartbeats": 3,
                "ai_coding": 0,
                "writes": 1,
            },
            {
                "start": 1699966000.0,
                "end": 1699968000.0,
                "heartbeats": 2,
                "ai_coding": 0,
                "writes": 2,
            },
        ]

    def test_the_smallest_limit_is_two_buckets_of_20000_s(self, demo_client):
        window = get(demo_client, limit=4).json()
        assert window["bucket_s"] == 20000.0
        assert [(b["start"], b["heartbeats"], b["writes"]) for b in window["buckets"]] == [
            (1699940000.0, 9, 7),
            (1699960000.0, 2, 2),
        ]

    def test_ai_coding_heartbeats_are_counted_apart(self, client):
        # `mixed`: 5 heartbeats from 1700000000.5 to 1700000140.5, two of them `ai coding`.
        window = client.get("/api/heartbeats", params={"subject": "mixed", "limit": 4}).json()
        assert window["total"] == 5
        assert sum(bucket["ai_coding"] for bucket in window["buckets"]) == 2
        assert sum(bucket["heartbeats"] for bucket in window["buckets"]) == 5

    @pytest.mark.parametrize("limit", [4, 5, 7, 10])
    def test_never_more_buckets_than_the_limit(self, demo_client, limit):
        window = get(demo_client, limit=limit).json()
        assert len(window["buckets"]) <= limit
        assert sum(bucket["heartbeats"] for bucket in window["buckets"]) == 11


class TestScope:
    def test_a_scope_narrows_before_counting(self, client):
        everything = client.get("/api/heartbeats", params={"subject": "mixed"}).json()
        coding = client.get(
            "/api/heartbeats", params={"subject": "mixed", "scope": "no_ai_coding"}
        ).json()
        assert everything["total"] == 5
        assert coding["total"] == 5 - 2 - 1  # the two `ai coding` and the one with no category
        assert all(p["category"] not in (None, "ai coding") for p in coding["points"])


class TestWhatIsRefused:
    @pytest.mark.parametrize("limit", [3, 0, -1, 100_001])
    def test_a_limit_outside_the_range_is_a_422(self, demo_client, limit):
        assert get(demo_client, limit=limit).status_code == 422

    def test_a_parameter_it_does_not_have_is_a_422(self, demo_client):
        response = get(demo_client, bogus=1)
        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == ["query", "bogus"]

    def test_an_unknown_subject_is_a_400_that_names_it(self, client):
        response = client.get("/api/heartbeats", params={"subject": "nobody"})
        assert response.status_code == 400
        assert "'nobody'" in response.json()["detail"]

    def test_no_subject_when_there_are_two_is_a_400(self, client):
        response = client.get("/api/heartbeats")
        assert response.status_code == 400
        assert "demo, mixed" in response.json()["detail"]

    def test_an_unknown_scope_is_a_400(self, demo_client):
        response = get(demo_client, scope="nope")
        assert response.status_code == 400
        assert "unknown scope 'nope'" in response.json()["detail"]

    def test_an_unknown_zone_is_a_400(self, demo_client):
        assert get(demo_client, tz="Nowhere/Land").status_code == 400
