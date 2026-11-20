"""`open_dump` on archives that are wrong in every way an archive can be (docs/robustness.md).

Whatever the bytes are, opening the file and reading it ends in the bytes of the one JSON member
or in an error that `import_file` documents (`IMPORT_ERRORS`), which the commands turn into one
`error:` line. Nothing else may come out: a corrupt deflate stream, an encrypted member and a
compression method this Python does not have are the usual way for a library to raise a
`RuntimeError`, a `NotImplementedError` or a `zlib.error` instead.
"""

import gzip
import io
import struct
import zipfile

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from heartline.ingest.container import ContainerError, open_dump
from heartline.ingest.runner import IMPORT_ERRORS

PAYLOAD = b'[{"time": 1700000000, "entity": "a", "type": "file"}]'

# The names a zip member may have: the JSON ones, a folder, macOS litter and other files.
NAMES = ["a.json", "B.JSON", "dir/c.json", "d.txt", "__MACOSX/._e.json", "f.json/", "g"]


def read_all(path) -> bytes:
    with open_dump(path) as stream:
        return stream.read()


def outcome(path):
    """The bytes read, or the exception that came out."""
    try:
        return read_all(path)
    except Exception as error:
        return error


def zipped(members: dict[str, bytes], method=zipfile.ZIP_DEFLATED) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", method) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def documented(error: object) -> bool:
    return isinstance(error, IMPORT_ERRORS)


@pytest.fixture(scope="module")
def file(tmp_path_factory):
    """`file(data)` writes the bytes to one file of the module's folder, which every example of
    a property rewrites (Hypothesis cannot take a function-scoped fixture)."""
    path = tmp_path_factory.mktemp("containers") / "dump.bin"

    def write(data: bytes):
        path.write_bytes(data)
        return path

    return write


def qualifies(name: str) -> bool:
    """The rule of `container._is_json_file`, written again from its description."""
    return name.lower().endswith(".json") and not name.endswith("/") and name[:9] != "__MACOSX/"


@settings(max_examples=100)
@given(
    members=st.dictionaries(st.sampled_from(NAMES), st.binary(max_size=40), max_size=4),
    method=st.sampled_from([zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED]),
)
def test_a_zip_gives_its_one_json_member_or_the_documented_error(file, members, method):
    path = file(zipped(members, method))
    found = [name for name in members if qualifies(name)]
    result = outcome(path)
    if len(found) == 1:
        assert result == members[found[0]]
    else:
        assert isinstance(result, ContainerError)


@settings(max_examples=200)
@given(
    kind=st.sampled_from(["zip", "gzip"]),
    flips=st.lists(st.tuples(st.integers(0, 10_000), st.integers(0, 255)), min_size=1, max_size=4),
)
def test_a_corrupted_archive_is_read_or_refused_with_a_documented_error(file, kind, flips):
    data = bytearray(zipped({"x.json": PAYLOAD}) if kind == "zip" else gzip.compress(PAYLOAD))
    for position, value in flips:
        data[position % len(data)] = value
    result = outcome(file(bytes(data)))
    assert isinstance(result, bytes) or documented(result), repr(result)


@settings(max_examples=100)
@given(magic=st.sampled_from([b"PK\x03\x04", b"PK\x05\x06", b"\x1f\x8b"]), rest=st.binary())
def test_bytes_behind_a_magic_number_are_read_or_refused_with_a_documented_error(file, magic, rest):
    result = outcome(file(magic + rest))
    assert isinstance(result, bytes) or documented(result), repr(result)


@pytest.mark.parametrize("kind", ["gzip", "zip"])
def test_a_file_cut_at_every_byte_is_read_or_refused_with_a_documented_error(file, kind):
    whole = gzip.compress(PAYLOAD) if kind == "gzip" else zipped({"x.json": PAYLOAD})
    for cut in range(len(whole) + 1):
        result = outcome(file(whole[:cut]))
        assert isinstance(result, bytes) or documented(result), (cut, repr(result))
    assert outcome(file(whole)) == PAYLOAD


def test_an_encrypted_member_is_refused_by_name(file):
    data = bytearray(zipped({"x.json": PAYLOAD}))
    data[6] |= 1  # the flag of the local header
    data[data.rfind(b"PK\x01\x02") + 8] |= 1  # and of the central directory
    result = outcome(file(bytes(data)))
    assert isinstance(result, ContainerError)
    assert "encrypted" in str(result)


def test_a_compression_method_this_python_lacks_is_refused_by_name(file):
    data = bytearray(zipped({"x.json": PAYLOAD}))
    struct.pack_into("<H", data, 8, 99)  # the method of the local header, 99 is AES
    struct.pack_into("<H", data, data.rfind(b"PK\x01\x02") + 10, 99)
    result = outcome(file(bytes(data)))
    assert isinstance(result, ContainerError)
    assert "compression method" in str(result)


def test_a_zip_with_a_name_that_is_not_utf8_is_refused(file):
    data = bytearray(zipped({"é.json": PAYLOAD}))  # the utf-8 flag is set by writestr
    data[data.rfind(b"\xc3\xa9")] = 0xF1  # in the central directory name
    assert isinstance(outcome(file(bytes(data))), ContainerError)


def test_a_zip_whose_header_points_outside_the_file_is_refused(file):
    data = bytearray(zipped({"x.json": PAYLOAD}))
    struct.pack_into("<I", data, data.rfind(b"PK\x01\x02") + 42, 0xFFFFFF00)  # header offset
    assert isinstance(outcome(file(bytes(data))), ContainerError | zipfile.BadZipFile)
