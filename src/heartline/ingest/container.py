"""Open a dump as a binary stream, whatever it is wrapped in (architecture.md section 3).

The wrapper is read from the first bytes of the file, never from its name: a zip starts `PK`, a
gzip file starts `1f 8b`, anything else is taken as plain JSON.
"""

import gzip
import zipfile
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import BinaryIO

ZIP_MAGIC = (b"PK\x03\x04", b"PK\x05\x06")  # an archive with files, and an empty one
GZIP_MAGIC = b"\x1f\x8b"


class ContainerError(ValueError):
    """The file is a zip that cannot be opened or does not hold exactly one JSON document, the
    message says why."""


# What `zipfile` raises, besides `BadZipFile` and `RuntimeError` (an encrypted member, which it asks
# a password for), for an archive it cannot open: an offset out of the file (`OSError`), a name
# that is not UTF-8 (`UnicodeDecodeError`) and a version, flag or compression method it does not
# have (`NotImplementedError`).
UNOPENABLE_ZIP = (OSError, UnicodeDecodeError, NotImplementedError)


@contextmanager
def open_dump(path: str | Path) -> Iterator[BinaryIO]:
    """Yield the JSON bytes of the file at `path`, unzipped or gunzipped when it is wrapped."""
    with open(path, "rb") as raw:
        magic = raw.read(4)
        raw.seek(0)
        if magic.startswith(ZIP_MAGIC):
            with _open_json_member(raw) as stream:
                yield stream
        elif magic.startswith(GZIP_MAGIC):
            with gzip.GzipFile(fileobj=raw) as stream:
                yield stream
        else:
            yield raw


@contextmanager
def _open_json_member(raw: BinaryIO) -> Iterator[BinaryIO]:
    with ExitStack() as stack:
        try:
            archive = stack.enter_context(zipfile.ZipFile(raw))
            stream = stack.enter_context(archive.open(_only_json_member(archive)))
        except UNOPENABLE_ZIP as error:  # before `RuntimeError`, which `NotImplementedError` is
            raise ContainerError(f"cannot open the zip: {error}") from None
        except RuntimeError:
            raise ContainerError(
                "cannot open the zip: it is encrypted and needs a password"
            ) from None
        yield stream


def _only_json_member(archive: zipfile.ZipFile) -> zipfile.ZipInfo:
    members = [info for info in archive.infolist() if _is_json_file(info)]
    if len(members) != 1:
        found = ", ".join(info.filename for info in members) or "none"
        raise ContainerError(f"a zip must hold exactly one .json file, this one holds: {found}")
    return members[0]


def _is_json_file(info: zipfile.ZipInfo) -> bool:
    """A `.json` file that is not macOS resource-fork litter (`__MACOSX/._name.json`)."""
    return (
        info.filename.lower().endswith(".json")
        and not info.is_dir()
        and not info.filename.startswith("__MACOSX/")
    )
