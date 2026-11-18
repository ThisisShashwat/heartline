import socket

import pytest
from hypothesis import settings


@pytest.mark.parametrize("address", [("203.0.113.1", 80), ("::2", 80)])
def test_a_connection_beyond_this_machine_is_refused(address):
    # 203.0.113.0/24 is documentation space, which is not routed. IP literals only, so that the
    # test does not make a DNS query.
    with pytest.raises(RuntimeError, match="must not use the network"):
        socket.create_connection(address, timeout=1)


def test_a_connection_to_this_machine_is_allowed():
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        with socket.create_connection(server.getsockname(), timeout=1) as client:
            assert client.getpeername() == server.getsockname()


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
