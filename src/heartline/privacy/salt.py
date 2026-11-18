"""The secret that keys the pseudonyms (architecture.md section 9).

It is 32 random bytes in a hex text file, written once and never replaced: a new salt would make
the exports made after it unlinkable to the ones before. The file is created readable by its owner
only where the operating system honours that, which Windows largely does not.
"""

import hashlib
import os
import secrets
from pathlib import Path

SALT_BYTES = 32
SALT_FILE = "heartline.salt"


def default_salt_file(db: Path) -> Path:
    """`heartline.salt` in the folder of the database."""
    return db.parent / SALT_FILE


def create_salt(path: Path) -> bytes:
    """Write a new salt to `path` and return it. Raises FileExistsError rather than replace one."""
    salt = secrets.token_bytes(SALT_BYTES)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="ascii") as file:
        file.write(salt.hex() + "\n")
    return salt


def read_salt(path: Path) -> bytes:
    """The salt in `path`. A ValueError says what is wrong with a file that is not one."""
    try:
        text = path.read_text(encoding="ascii")
        salt = bytes.fromhex(text.strip())
    except FileNotFoundError:
        raise ValueError(f"no salt at {path}. Run `heartline privacy init` first.") from None
    except (UnicodeDecodeError, ValueError):
        raise ValueError(f"{path} is not a heartline salt file (hex text).") from None
    if len(salt) != SALT_BYTES:
        raise ValueError(f"{path} holds {len(salt)} bytes and a salt has {SALT_BYTES}.")
    return salt


def salt_id(salt: bytes) -> str:
    """The first 8 hex characters of the salt's SHA-256: enough to tell whether two exports were
    made with the same salt, and no help in finding it."""
    return hashlib.sha256(salt).hexdigest()[:8]


def file_mode_is_enforced() -> bool:
    return os.name != "nt"
