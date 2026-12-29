import json
import sqlite3

import pytest
from typer.testing import CliRunner

from talloc import memory, storage
from talloc.cli import app
from talloc.discovery.scanner import scan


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


def test_default_memory_and_persistent_custom_sources(project):
    (project / "README.md").write_text("Dashboard requests require a session cookie.")
    (project / "agents.md").write_text("Run unit tests before submitting changes.")
    (project / "DESIGN.md").write_text("password=unsafe-example")
    (project / ".gitignore").write_text("CLAUDE.md\n")
    (project / "CLAUDE.md").write_text("Do not include this document.")
    (project / "notes.txt").write_text("Billing retries must use exponential backoff.")
    paths = {f.path for f in scan(project).files}
    notes = memory.sources(project, paths, ["notes.txt"])
    assert set(notes) == {"agents.md", "README.md", "DESIGN.md", "notes.txt"}
    skipped = []
    memory.index(project, notes, paths=paths, skipped=skipped)
    assert skipped == ["DESIGN.md"]
    assert "notes.txt" in memory.sources(project, paths, [])
    assert "exponential" in memory.retrieve(project, "billing retries")
    assert not memory.retrieve(project, "unsafe example")
    with pytest.raises(ValueError):
        memory.sources(project, paths, ["CLAUDE.md"])


def test_structure_only_memory_without_docs(project):
    source = project / "src" / "payment_gateway.py"
    source.parent.mkdir()
    source.write_text("this source text must never be indexed")
    paths = {f.path for f in scan(project).files}
    memory.index(project, [], paths=paths)
    assert json.loads(memory.retrieve(project, "fix payment gateway"))["excerpt"] == "src/payment_gateway.py"
    assert not memory.retrieve(project, "source text")
    source.unlink()
    assert not memory.retrieve(project, "payment gateway")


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


def test_custom_memory_is_additive_and_removable(project, monkeypatch):
    runner = CliRunner()
    monkeypatch.setattr("shutil.which", lambda _: "/bin/opencode")
    monkeypatch.chdir(project)
    (project / "README.md").write_text("Bind the dashboard server to localhost.")
    (project / "extra.txt").write_text("Billing retries use exponential backoff.")
    plugin = project / ".opencode/plugins/talloc-memory.js"
    assert runner.invoke(app, ["init", "-y"]).exit_code == 0
    assert plugin.exists()
    assert not memory.retrieve(project, "billing retries")
    assert runner.invoke(app, ["init", "--memory", "extra.txt", "-y"]).exit_code == 0
    assert runner.invoke(app, ["init", "-y"]).exit_code == 0
    assert "exponential" in memory.retrieve(project, "billing retries")
    assert memory.retrieve(project, "dashboard server")
    assert runner.invoke(app, ["disable", "--forget-memory"]).exit_code == 0
    assert not plugin.exists()
    assert not memory.retrieve(project, "dashboard server")
