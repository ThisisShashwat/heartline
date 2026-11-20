"""The `rhythm` part of the report: credited seconds by local day and hour (T069).

No command prints it, so the part is held to the builder it comes from (`sessions/rhythm.py`,
whose figures are worked out by hand in its own tests) and to the engine's total. One subject, two
heartbeats at 09:00:00 and 09:00:50 UTC on 14 November 2023 and one at 09:59:50: the gaps of 50 s
and 3,540 s (capped at 120 s) are credited to the heartbeats that end them, both in hour 9, so the
only cell is (14 Nov, 9) with 170 s, and in Kolkata (UTC+5:30) it is (14 Nov, 14) 50 s and
(14 Nov, 15) 120 s.
"""

from datetime import UTC, datetime

from factories import heartbeat
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.model import as_dict
from heartline.sessions.rhythm import as_dict as rhythm_dict
from heartline.sessions.rhythm import build_rhythm


def epoch(clock):
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, 14, hour, minute, second, tzinfo=UTC).timestamp()


def loaded(store):
    clocks = ["09:00:00", "09:00:50", "09:59:50"]
    store([heartbeat(time=epoch(c), entity=f"/f{n}.py") for n, c in enumerate(clocks)])


def test_the_cell_is_worked_out_by_hand(con, store):
    loaded(store)
    rhythm = as_dict(build_report(con, "me", EngineParams()))["rhythm"]
    assert rhythm["cells"] == [{"day": "2023-11-14", "hour": 9, "credited_s": 170.0}]
    assert (rhythm["engine"], rhythm["tz"], rhythm["total_s"]) == ("hackatime", "UTC", 170.0)


def test_the_part_is_the_builders_mapping_for_the_same_options(con, store):
    loaded(store)
    params = EngineParams(tz="Asia/Kolkata")
    part = as_dict(build_report(con, "me", params))["rhythm"]
    assert part == rhythm_dict(build_rhythm(con, "me", "hackatime", params))
    assert [(c["day"], c["hour"], c["credited_s"]) for c in part["cells"]] == [
        ("2023-11-14", 14, 50.0),
        ("2023-11-14", 15, 120.0),
    ]


def test_the_total_is_hackatimes_total_in_the_hours_part(con, store):
    loaded(store)
    data = as_dict(build_report(con, "me", EngineParams()))
    hackatime = next(e for e in data["hours"]["engines"] if e["engine"] == "hackatime")
    assert data["rhythm"]["total_s"] == hackatime["total"]["credited_s"]
