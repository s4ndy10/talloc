import json
import sqlite3

import pytest
from typer.testing import CliRunner

from talloc import memory, storage
from talloc.cli import app


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    root = tmp_path / "project"
    root.mkdir()
    storage.register(root)
    return root


def test_scoped_retrieval_and_staleness(project):
    source = project / "design.md"
    source.write_text("# Dashboard\nBind the dashboard server to localhost.\n"
                      "```sh\nlaunch dashboard server\n```\n")
    assert memory.index(project, ["design.md"]) == 1
    prompt = "Build the dashboard server"
    result = memory.retrieve(project, prompt)
    assert json.loads(result)["source"] == "design.md:2"
    assert len(result.encode()) <= memory.MAX_BYTES
    assert not memory.retrieve(project, "dashboard")
    assert not memory.retrieve(project, "change server configuration")
    assert not memory.retrieve(project, "Bind the dashboard server to localhost.")
    storage.register(project.parent)
    assert not memory.retrieve(project.parent, prompt)
    source.write_text("Dashboard server now uses a socket.")
    assert not memory.retrieve(project, prompt)
    memory.index(project, ["design.md"])
    assert "socket" in memory.retrieve(project, prompt)
    memory.index(project, [])
    assert not memory.retrieve(project, prompt)


def test_unsafe_notes_rejected_before_storage(project):
    private = project.parent / "private.md"
    private.write_text("password=not-a-real-key")
    (project / "link.md").symlink_to(private)
    (project / "secret.md").write_bytes(private.read_bytes())
    (project / "nested" / ".git").mkdir(parents=True)
    (project / "nested" / "design.md").write_text("Another project's decisions.")
    for name in ("../private.md", str(private), "link.md", "secret.md", "nested/design.md"):
        with pytest.raises(ValueError):
            memory.index(project, [name])
    with sqlite3.connect(storage.database_path()) as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='memory_items'").fetchone()


def test_memory_is_opt_in_and_removable(project, monkeypatch):
    runner = CliRunner()
    monkeypatch.chdir(project)
    (project / "README.md").write_text("Bind the dashboard server to localhost.")
    plugin = project / ".opencode/plugins/talloc-memory.js"
    assert runner.invoke(app, ["init", "--auto-sync", "-y"]).exit_code == 0
    assert not plugin.exists()
    assert runner.invoke(app, ["init", "--memory", "README.md", "-y"]).exit_code == 0
    assert plugin.exists()
    assert memory.retrieve(project, "dashboard server")
    assert runner.invoke(app, ["disable", "--forget-memory"]).exit_code == 0
    assert not plugin.exists()
    assert not memory.retrieve(project, "dashboard server")
