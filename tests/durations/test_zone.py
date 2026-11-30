"""`check_zone` turns whatever a zone name does wrong into a ValueError, so a command says `error:`
and the API answers 400 and neither fails with a traceback or a 500."""

import pytest

from heartline.durations.base import check_zone


@pytest.mark.parametrize("name", ["UTC", "Asia/Kolkata", "America/New_York"])
def test_a_zone_that_exists_passes(name):
    check_zone(name)


# The names with `"`, `|`, `?`, `*`, `<` and `:` are what a Windows file name cannot hold: Windows
# answers an OSError (errno 22) for them where other systems say the zone is not found. The API's
# robustness test drew `"` (run 034).
@pytest.mark.parametrize(
    "name", ["Mars/Base", "", "../etc/passwd", '"', "a|b", "a?b", "a*b", "a<b", "a:b"]
)
def test_a_name_that_is_not_a_zone_is_a_value_error_whatever_the_system_says(name):
    with pytest.raises(ValueError, match="unknown time zone"):
        check_zone(name)
