"""`heartline privacy init`: the salt is created once, where the options and the environment say."""

from typer.testing import CliRunner

from heartline.cli import app
from heartline.privacy.salt import read_salt, salt_id

runner = CliRunner()


def init(*args, env=None):
    return CliRunner(env=env).invoke(app, ["privacy", "init", *args])


def test_the_salt_is_written_beside_the_database_and_the_database_is_left_alone(tmp_path):
    db = tmp_path / "x.duckdb"
    result = init("--db", str(db))
    assert result.exit_code == 0, result.output
    salt = read_salt(tmp_path / "heartline.salt")
    assert f"salt written to {tmp_path / 'heartline.salt'} (id {salt_id(salt)})" in result.output
    assert "Keep it private and out of git" in result.output
    assert not db.exists()


def test_the_root_database_option_decides_where_the_salt_goes(tmp_path):
    db = tmp_path / "y.duckdb"
    result = runner.invoke(app, ["--db", str(db), "privacy", "init"])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "heartline.salt").is_file()


def test_a_salt_file_option_names_the_file(tmp_path):
    path = tmp_path / "elsewhere.salt"
    assert init("--db", str(tmp_path / "x.duckdb"), "--salt-file", str(path)).exit_code == 0
    assert len(read_salt(path)) == 32
    assert not (tmp_path / "heartline.salt").exists()


def test_the_environment_names_the_file_and_the_option_beats_it(tmp_path):
    from_env, from_option = tmp_path / "env.salt", tmp_path / "option.salt"
    env = {"HEARTLINE_SALT_FILE": str(from_env)}
    assert init("--db", str(tmp_path / "x.duckdb"), env=env).exit_code == 0
    assert from_env.is_file()
    init("--db", str(tmp_path / "x.duckdb"), "--salt-file", str(from_option), env=env)
    assert from_option.is_file()


def test_an_existing_salt_is_an_error_and_is_left_as_it_was(tmp_path):
    path = tmp_path / "heartline.salt"
    assert init("--db", str(tmp_path / "x.duckdb")).exit_code == 0
    before = path.read_text(encoding="ascii")
    result = init("--db", str(tmp_path / "x.duckdb"))
    assert isinstance(result.exception, SystemExit)
    assert result.exit_code == 1
    assert "error:" in result.output
    assert "already exists and is never replaced" in result.output
    assert path.read_text(encoding="ascii") == before


def test_a_folder_that_does_not_exist_is_an_error_line_and_not_a_traceback(tmp_path):
    result = init("--salt-file", str(tmp_path / "no" / "such" / "heartline.salt"))
    assert isinstance(result.exception, SystemExit)
    assert result.exit_code == 1
    assert result.output.startswith("error: cannot write")
    assert "does not exist" in result.output
    assert len(result.output.strip().splitlines()) == 1


def test_the_help_lists_init_and_says_the_salt_is_never_replaced():
    assert "init" in runner.invoke(app, ["privacy", "--help"]).output
    result = CliRunner(env={"COLUMNS": "200"}).invoke(app, ["privacy", "init", "--help"])
    assert "never replaced" in result.output
    assert "--salt-file" in result.output
