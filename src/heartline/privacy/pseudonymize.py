"""Keyed pseudonyms for the identifying columns (architecture.md section 9).

A pseudonym is `HMAC-SHA256(salt, namespace NUL value)`, its first 16 hex characters, behind a tag
that says what kind of value it was (`proj-`, `br-`, `seg-`). The namespace is the field, so the
same text in two fields does not link, and the same text in one field always gives the same
pseudonym, so a project or a file is still one project or one file. Without the salt the names
cannot be guessed back from them; with it they can, which is why the salt never travels.
"""

import hmac
import re
from collections.abc import Collection
from urllib.parse import urlsplit

from heartline.privacy.useragent import reduce_user_agent

MIN_SALT_BYTES = 16
LAST_PROJECT = "<<LAST_PROJECT>>"
DEFAULT_BRANCHES = frozenset({"main", "master", "develop", "dev", "trunk"})

TAGS = {
    "project": "proj",
    "branch": "br",
    "machine": "mach",
    "ai_session": "sess",
    "source_row_id": "row",
    "run_id": "run",
    "dependency": "dep",
    "subject": "subject",
    "segment": "seg",
    "extension": "ext",
    "domain": "dom",
    "entity": "ent",
    "user_agent": "ua",
}
PATH_TYPES = frozenset({"file", "app"})
HOST_TYPES = frozenset({"domain", "url"})

HOME = "~"
DRIVE = "~drive"
HOME_FOLDERS = frozenset({"home", "users"})
DRIVE_LETTER = re.compile(r"[A-Za-z]:")
SEPARATORS = re.compile(r"[\\/]")
# What a file extension looks like. A longer or odder suffix (`.final-acme`) is a name and not a
# type, so it is pseudonymised like the rest of the name.
PLAIN_EXTENSION = re.compile(r"\.[A-Za-z0-9]{0,10}")
KEPT_SEGMENTS = frozenset({"", ".", ".."})


class Pseudonymizer:
    """Pseudonyms under one salt. A value of None stays None in every method."""

    def __init__(self, salt: bytes, branches: Collection[str] = DEFAULT_BRANCHES):
        if len(salt) < MIN_SALT_BYTES:
            raise ValueError(f"a salt needs at least {MIN_SALT_BYTES} bytes, not {len(salt)}")
        self._salt = salt
        # Hackatime's placeholder for "the last project" names nothing, and neither does `main`.
        self._kept = {"project": frozenset({LAST_PROJECT}), "branch": frozenset(branches)}

    def token(self, namespace: str, value: str) -> str:
        return hmac.digest(self._salt, f"{namespace}\0{value}".encode(), "sha256").hex()[:16]

    def whole(self, field: str, value: str | None) -> str | None:
        """The pseudonym of the whole value of `field`, one of the keys of `TAGS`, unless the value
        is one the field keeps (`<<LAST_PROJECT>>`, the branch names that identify nothing)."""
        if value is None or value in self._kept.get(field, ()):
            return value
        return self._tagged(field, value)

    def dependencies(self, values: list[str] | None) -> list[str] | None:
        return None if values is None else [self._tagged("dependency", v) for v in values]

    def user_agent(self, value: str | None) -> str | None:
        """What an export keeps of a wakatime-cli user agent (`useragent.reduce_user_agent`), or one
        pseudonym of the whole text for anything else."""
        if value is None:
            return None
        return reduce_user_agent(value) or self._tagged("user_agent", value)

    def entity(self, value: str | None, kind: str | None) -> str | None:
        """A file or an app as a path with each name pseudonymised, a domain or a URL as its host
        alone, anything else as one pseudonym. `kind` is the heartbeat's `type`."""
        if value is None:
            return None
        if kind in PATH_TYPES:
            return self._path(value)
        if kind in HOST_TYPES:
            return self._tagged("domain", host_of(value))
        return self._tagged("entity", value)

    def _tagged(self, field: str, value: str) -> str:
        return f"{TAGS[field]}-{self.token(field, value)}"

    def _path(self, value: str) -> str:
        """Each directory segment and the stem of the file name become pseudonyms; the depth and
        the final extension stay, so a switch between files, a return to a directory and a mix of
        file types are still countable. A drive and a home directory in front become one fixed
        segment, since the user name in them is the most identifying thing in a path."""
        fixed, parts = collapse_prefix(SEPARATORS.split(value))
        *directories, name = parts
        return "/".join([*fixed, *map(self._segment, directories), self._name(name)])

    def _segment(self, segment: str) -> str:
        return segment if segment in KEPT_SEGMENTS else self._tagged("segment", segment)

    def _name(self, name: str) -> str:
        dot = name.rfind(".")
        stem, extension = (name, "") if dot < 0 else (name[:dot], name[dot:])
        if extension and not PLAIN_EXTENSION.fullmatch(extension):
            extension = "." + self._tagged("extension", extension)
        return self._segment(stem) + extension


def collapse_prefix(parts: list[str]) -> tuple[list[str], list[str]]:
    """The fixed segments that stand for a drive or a home directory at the front of a path split
    into `parts`, and what is left of the path after them."""
    drive = len(parts) > 1 and DRIVE_LETTER.fullmatch(parts[0]) is not None
    rooted = len(parts) > 1 and parts[0] == ""
    body = parts[1:] if drive or rooted else parts
    if (drive or rooted) and len(body) > 2 and body[0].lower() in HOME_FOLDERS:
        return [HOME], body[2:]
    if drive:
        return [DRIVE], body
    return [], parts


def host_of(value: str) -> str:
    """The host of a URL or a bare domain, lower case, with the scheme, user, port, path, query and
    fragment gone. The whole text when no host can be read from it."""
    text = value.strip()
    try:
        host = urlsplit(text if "//" in text else f"//{text}").hostname
    except ValueError:
        host = None
    return host or text.lower()
