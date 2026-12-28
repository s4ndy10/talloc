import json
import subprocess
from pathlib import Path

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


def test_incremental_sync_and_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("OPENCODE_SESSION_ID", "ses_private")
    root = tmp_path / "first"
    root.mkdir()
    monkeypatch.chdir(root)
    assert runner.invoke(app, ["init", "-y"]).exit_code == 0

    def usage(row):
        return dict(input=row[0], output=row[1], reasoning=row[2],
                    cache=dict(read=row[3], write=row[4]))

    sample = json.loads(Path(__file__).with_name("opencode_usage.json").read_text())
    export = {
        "info": dict(id="ses_private", location=dict(directory=str(root)), tokens=usage(sample["session"])),
        "messages": [dict(id=f"private_{i}", type="assistant", finish="stop",
                          content="private text", tokens=usage(row))
                     for i, row in enumerate(sample["messages"])],
    }

    def fake_export(command, **kwargs):
        assert command[-1] == "/api/experimental/session/ses_private/export"
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps({"data": export}))

    monkeypatch.setattr(subprocess, "run", fake_export)
    last = export["messages"].pop()
    for name in ("input", "output", "reasoning"):
        export["info"]["tokens"][name] -= last["tokens"][name]
    for name in ("read", "write"):
        export["info"]["tokens"]["cache"][name] -= last["tokens"]["cache"][name]
    assert "51 new" in runner.invoke(app, ["sync"]).output
    export["messages"].append(last)
    export["info"]["tokens"] = usage(sample["session"])
    assert "1 new" in runner.invoke(app, ["sync"]).output
    before = storage.summary(root)
    assert list(before[0]) == [1, *sample["session"]]
    assert "0 new" in runner.invoke(app, ["sync"]).output
    assert "490" in runner.invoke(app, ["status"]).output
    last["tokens"]["input"] += 1
    assert runner.invoke(app, ["sync"]).exit_code == 1
    assert storage.summary(root) == before
    assert b"private" not in storage.database_path().read_bytes()
    other = tmp_path / "second"
    other.mkdir()
    monkeypatch.chdir(other)
    assert runner.invoke(app, ["init", "-y"]).exit_code == 0
    assert runner.invoke(app, ["sync"]).exit_code == 1
    assert "unknown" in runner.invoke(app, ["status"]).output
