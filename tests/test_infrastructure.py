import socket

import pytest
from hypothesis import settings


def test_network_connect_is_refused():
    with pytest.raises(RuntimeError, match="must not use the network"):
        socket.create_connection(("127.0.0.1", 9), timeout=1)


def test_ci_hypothesis_profile_is_deterministic_with_200_examples():
    ci = settings.get_profile("ci")
    assert ci.max_examples == 200
    assert ci.derandomize is True


def test_default_hypothesis_profile_runs_100_examples():
    assert settings.get_profile("default").max_examples == 100


def test_slow_marker_is_registered_and_excluded_by_default(request):
    markers = request.config.getini("markers")
    assert any(marker.startswith("slow:") for marker in markers)
    assert request.config.getoption("markexpr") == "not slow"
