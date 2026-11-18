"""The salt file: written once, read back, and told apart by an id that does not give it away."""

import os
import stat

import pytest

from heartline.privacy.salt import (
    SALT_BYTES,
    SALT_FILE,
    create_salt,
    default_salt_file,
    file_mode_is_enforced,
    read_salt,
    salt_id,
)


def test_the_salt_is_32_random_bytes_written_as_hex(tmp_path):
    path = tmp_path / "a.salt"
    salt = create_salt(path)
    assert len(salt) == SALT_BYTES == 32
    assert path.read_text(encoding="ascii") == salt.hex() + "\n"
    assert read_salt(path) == salt


def test_two_salts_differ(tmp_path):
    assert create_salt(tmp_path / "a.salt") != create_salt(tmp_path / "b.salt")


def test_an_existing_salt_is_never_replaced(tmp_path):
    path = tmp_path / "a.salt"
    first = create_salt(path)
    with pytest.raises(FileExistsError):
        create_salt(path)
    assert read_salt(path) == first


@pytest.mark.skipif(not file_mode_is_enforced(), reason="Windows ignores POSIX file modes")
def test_the_file_is_readable_by_its_owner_only(tmp_path):
    path = tmp_path / "a.salt"
    create_salt(path)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_the_salt_sits_beside_the_database_by_default(tmp_path):
    assert default_salt_file(tmp_path / "data" / "x.duckdb") == tmp_path / "data" / SALT_FILE


def test_the_id_is_the_first_eight_hex_characters_of_the_sha256():
    # sha256(b"\x00" * 32) is 66687aadf862bd776c8fc18b8e9f8e20089714856ee233b3902a591d0d5f2925
    assert salt_id(bytes(32)) == "66687aad"
    assert salt_id(bytes(31) + b"\x01") != salt_id(bytes(32))


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("not hex at all", "is not a heartline salt file"),
        ("abcd\n", "holds 2 bytes"),
        ("", "holds 0 bytes"),
        ("00" * 33, "holds 33 bytes"),
    ],
)
def test_a_file_that_is_not_a_salt_is_a_value_error_that_says_so(tmp_path, content, message):
    path = tmp_path / "bad.salt"
    path.write_text(content, encoding="ascii")
    with pytest.raises(ValueError, match=message):
        read_salt(path)


def test_a_binary_file_is_not_a_salt(tmp_path):
    path = tmp_path / "bad.salt"
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ValueError, match="is not a heartline salt file"):
        read_salt(path)


def test_a_missing_file_says_to_run_init(tmp_path):
    with pytest.raises(ValueError, match=r"no salt at .*heartline privacy init"):
        read_salt(tmp_path / "missing.salt")
