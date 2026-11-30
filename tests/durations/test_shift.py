"""`subject_relation(shift_s)` asks what a table would be later: every time moves, `created_at`
included, so `created_at - time` (what the source features read, T104) does not."""

from factories import heartbeat
from heartline.durations.report import subject_relation

THEN = 1_700_000_000.0
FOUR_WEEKS_S = 28 * 86_400.0


def rows(con, shift_s):
    with subject_relation(con, "me", shift_s) as relation:
        return con.execute(f"SELECT time, created_at FROM {relation} ORDER BY seq").fetchall()


def test_a_shift_moves_time_and_the_moment_of_receipt_together(con, store):
    store([heartbeat(time=THEN, created_at=THEN + 75.0)])
    assert rows(con, 0.0) == [(THEN, THEN + 75.0)]
    assert rows(con, FOUR_WEEKS_S) == [(THEN + FOUR_WEEKS_S, THEN + 75.0 + FOUR_WEEKS_S)]


def test_a_row_with_no_moment_of_receipt_stays_without_one(con, store):
    store([heartbeat(time=THEN)])
    assert rows(con, FOUR_WEEKS_S) == [(THEN + FOUR_WEEKS_S, None)]
