"""Archives for the robustness tests: well made ones and the ways one can be unreadable."""

import gzip
import io
import struct
import zipfile


def zipped(members: dict[str, bytes], method: int = zipfile.ZIP_DEFLATED) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", method) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def central_directory(data: bytearray) -> int:
    """Where the (last) central directory record of a one-member zip starts."""
    return data.rfind(b"PK\x01\x02")


def encrypted(archive: bytes) -> bytes:
    """The zip with its one member marked encrypted, in the local header and the directory."""
    data = bytearray(archive)
    data[6] |= 1
    data[central_directory(data) + 8] |= 1
    return bytes(data)


def with_method(archive: bytes, method: int) -> bytes:
    """The zip with its one member's compression method changed (99 is AES, which Python lacks)."""
    data = bytearray(archive)
    struct.pack_into("<H", data, 8, method)
    struct.pack_into("<H", data, central_directory(data) + 10, method)
    return bytes(data)


def corrupt_gzip() -> bytes:
    """A gzip header and then bytes that are not a deflate stream."""
    return b"\x1f\x8b\x08\x00" + bytes(range(64))


def gzipped(data: bytes) -> bytes:
    return gzip.compress(data)
