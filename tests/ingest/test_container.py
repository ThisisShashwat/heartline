import gzip
import zipfile

import pytest

from heartline.ingest.container import ContainerError, open_dump

PAYLOAD = b'{"heartbeats": [{"time": 1700000000.5}]}'


def write_zip(path, members: dict[str, bytes]):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return path


def read_all(path) -> bytes:
    with open_dump(path) as stream:
        return stream.read()


@pytest.fixture
def plain(tmp_path):
    path = tmp_path / "dump.json"
    path.write_bytes(PAYLOAD)
    return path


@pytest.fixture
def gzipped(tmp_path):
    path = tmp_path / "dump.json.gz"
    path.write_bytes(gzip.compress(PAYLOAD))
    return path


@pytest.fixture
def zipped(tmp_path):
    return write_zip(tmp_path / "dump.zip", {"export.json": PAYLOAD})


def test_plain_json_is_read_as_it_is(plain):
    assert read_all(plain) == PAYLOAD


def test_gzip_is_unpacked(gzipped):
    assert read_all(gzipped) == PAYLOAD


def test_the_json_member_of_a_zip_is_read(zipped):
    assert read_all(zipped) == PAYLOAD


def test_a_member_in_a_folder_of_the_zip_is_found(tmp_path):
    path = write_zip(tmp_path / "dump.zip", {"export/heartbeats.json": PAYLOAD})
    assert read_all(path) == PAYLOAD


def test_an_empty_file_is_empty_json_input_not_a_container_error(tmp_path):
    path = tmp_path / "empty.json"
    path.write_bytes(b"")
    assert read_all(path) == b""


@pytest.mark.parametrize(
    ("name", "content"),
    [
        pytest.param("really-gzip.json", gzip.compress(PAYLOAD), id="gzip named json"),
        pytest.param("really-plain.gz", PAYLOAD, id="plain named gz"),
        pytest.param("really-plain.zip", PAYLOAD, id="plain named zip"),
    ],
)
def test_the_wrapper_is_read_from_the_bytes_and_not_from_the_name(tmp_path, name, content):
    path = tmp_path / name
    path.write_bytes(content)
    assert read_all(path) == PAYLOAD


def test_a_zip_named_json_is_still_a_zip(tmp_path):
    path = write_zip(tmp_path / "export.json", {"inner.json": PAYLOAD})
    assert read_all(path) == PAYLOAD


class TestZipMembers:
    def test_two_json_files_are_an_error_that_names_both(self, tmp_path):
        path = write_zip(tmp_path / "dump.zip", {"a.json": PAYLOAD, "b.json": PAYLOAD})
        with pytest.raises(ContainerError, match=r"exactly one .*a\.json, b\.json"):
            read_all(path)

    def test_no_json_file_is_an_error(self, tmp_path):
        path = write_zip(tmp_path / "dump.zip", {"notes.txt": b"hello"})
        with pytest.raises(ContainerError, match="holds: none"):
            read_all(path)

    def test_an_empty_zip_is_an_error(self, tmp_path):
        path = write_zip(tmp_path / "dump.zip", {})
        with pytest.raises(ContainerError, match="holds: none"):
            read_all(path)

    def test_other_files_beside_the_json_file_are_ignored(self, tmp_path):
        path = write_zip(tmp_path / "dump.zip", {"README.txt": b"x", "export.json": PAYLOAD})
        assert read_all(path) == PAYLOAD

    def test_the_extension_is_matched_in_any_case(self, tmp_path):
        path = write_zip(tmp_path / "dump.zip", {"EXPORT.JSON": PAYLOAD})
        assert read_all(path) == PAYLOAD

    def test_macos_resource_fork_files_are_not_a_second_member(self, tmp_path):
        members = {"export.json": PAYLOAD, "__MACOSX/._export.json": b"\x00\x05\x16\x07"}
        assert read_all(write_zip(tmp_path / "dump.zip", members)) == PAYLOAD

    def test_a_folder_named_like_json_is_not_a_member(self, tmp_path):
        path = tmp_path / "dump.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.mkdir("looks-like.json")
            archive.writestr("export.json", PAYLOAD)
        assert read_all(path) == PAYLOAD


@pytest.mark.parametrize("kind", ["plain", "gzipped", "zipped"])
def test_the_stream_is_closed_afterwards(kind, request):
    path = request.getfixturevalue(kind)
    with open_dump(path) as stream:
        pass
    assert stream.closed


def test_a_missing_file_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError), open_dump(tmp_path / "nope.json"):
        pass


def test_a_truncated_gzip_fails_when_read(tmp_path):
    path = tmp_path / "cut.gz"
    path.write_bytes(gzip.compress(PAYLOAD * 100)[:-20])
    with pytest.raises(EOFError):
        read_all(path)
