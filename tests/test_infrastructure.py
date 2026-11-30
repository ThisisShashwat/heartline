import socket
import tempfile
from pathlib import Path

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


def test_default_hypothesis_profile_is_the_light_one_for_everyday_runs():
    default = settings.get_profile("default")
    assert default.max_examples == 20
    assert default.derandomize is False
    assert default.max_examples < settings.get_profile("ci").max_examples


def test_temp_files_land_in_the_repository_tmp_folder(tmp_path):
    # `.tmp` may be a junction or a symlink to another drive (run 031 moved it to E:), so both
    # sides are resolved: what matters is that the temp files go where the repository's folder is.
    root = (Path(__file__).parents[1] / ".tmp").resolve()
    assert Path(tempfile.gettempdir()).resolve() == root
    assert root in tmp_path.resolve().parents
    with tempfile.TemporaryDirectory() as folder:
        assert root in Path(folder).resolve().parents


def test_pytest_keeps_a_temp_directory_only_for_a_failed_test(request):
    config = request.config
    assert config.getini("tmp_path_retention_policy") == "failed"
    assert config.getini("tmp_path_retention_count") == 1


def test_slow_marker_is_registered_and_excluded_by_default(request):
    markers = request.config.getini("markers")
    assert any(marker.startswith("slow:") for marker in markers)
    assert request.config.getoption("markexpr") == "not slow"
