import pytest
import typer

from heartline.commands.options import instant

# 2023-11-14 22:13:20Z
EPOCH = 1_700_000_000.0


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("1700000000", EPOCH),
        ("1700000000.5", EPOCH + 0.5),
        ("2023-11-14T22:13:20Z", EPOCH),
        ("2023-11-14T22:13:20", EPOCH),  # no offset means UTC
        ("2023-11-14 22:13:20", EPOCH),
        ("2023-11-15T03:43:20+05:30", EPOCH),  # the same instant in India
        ("2023-11-14", EPOCH - (22 * 3600 + 13 * 60 + 20)),  # midnight UTC
    ],
)
def test_instant_reads_numbers_dates_and_times(text, seconds):
    assert instant(text) == seconds


@pytest.mark.parametrize("text", ["yesterday", "", "2023-13-45", "12:00"])
def test_instant_refuses_anything_else(text):
    with pytest.raises(typer.BadParameter, match=r"not a date \(2024-01-05\).*or epoch seconds"):
        instant(text)
