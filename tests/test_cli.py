from typer.testing import CliRunner

from talloc import storage
from talloc.cli import app


runner = CliRunner()


def test_registration(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    (root / "src").mkdir()
    monkeypatch.chdir(root)
    assert runner.invoke(app, ["init"], input="n\n").exit_code != 0
    assert not storage.database_path().exists()
    assert runner.invoke(app, ["init", "-y"]).exit_code == 0
    assert storage.database_path().stat().st_mode & 0o777 == 0o600
    monkeypatch.chdir(root / "src")
    assert "Already registered" in runner.invoke(app, ["init", "-y"]).output
    assert "unknown" in runner.invoke(app, ["status"]).output
    other = tmp_path / "worktree"
    other.mkdir()
    (other / ".git").touch()
    monkeypatch.chdir(other)
    assert runner.invoke(app, ["status"]).exit_code == 1
