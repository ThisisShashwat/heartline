import pytest

from durations.spec import credit_rows
from factories import EPOCH, heartbeat
from heartline.durations.base import EngineParams
from heartline.durations.hackatime import Hackatime
from heartline.durations.scoped import quote_identifier, scoped_rows
from heartline.durations.scopes import SCOPES


def test_without_a_window_every_row_in_scope_is_selected():
    sql, parameters = scoped_rows("heartbeats", EngineParams())
    assert sql == 'SELECT * FROM "heartbeats" WHERE (TRUE)'
    assert parameters == {}


def test_a_window_is_half_open_and_passed_as_parameters():
    sql, parameters = scoped_rows("heartbeats", EngineParams(window=(1.5, 9.0)))
    assert "(time >= $window_start AND time < $window_end)" in sql
    assert parameters == {"window_start": 1.5, "window_end": 9.0}


def test_a_scope_and_a_window_are_both_applied():
    sql, _ = scoped_rows("heartbeats", EngineParams(scope="coding_only", window=(1.0, 2.0)))
    assert "(category = 'coding') AND (time >= $window_start" in sql


def test_an_unknown_scope_names_the_known_ones():
    known = ", ".join(SCOPES)
    with pytest.raises(ValueError, match=f"unknown scope 'nope', available: {known}"):
        scoped_rows("heartbeats", EngineParams(scope="nope"))


def test_a_name_is_quoted_so_it_cannot_end_the_statement():
    assert quote_identifier("a") == '"a"'
    assert quote_identifier('a" ; DROP TABLE heartbeats; --') == '"a"" ; DROP TABLE heartbeats; --"'


def test_the_relation_can_be_a_view(load, shared):
    # Only the rows of project "a" are in the view: offsets 0 and 20, gap 20.
    load(
        [
            heartbeat(time=EPOCH, entity="/a", project="a"),
            heartbeat(time=EPOCH + 5, entity="/b", project="b"),
            heartbeat(time=EPOCH + 20, entity="/c", project="a"),
        ]
    )
    shared.execute("CREATE OR REPLACE VIEW only_a AS SELECT * FROM heartbeats WHERE project = 'a'")
    credits = Hackatime().credits(shared, "only_a", EngineParams())
    rows = credit_rows(credits)
    assert [(row[2], row[3], row[4]) for row in rows] == [
        (None, 0.0, "first"),
        (20.0, 20.0, "joined"),
    ]
