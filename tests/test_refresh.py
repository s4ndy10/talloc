import json
import sqlite3
import subprocess
import sys

import pytest

from talloc import memory, storage
from talloc.discovery import scanner


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    project = tmp_path / "project"
    project.mkdir()
    storage.register(project)
    memory.index(project, [], paths=set())
    return project


def test_fresh_project_updates_without_indexing_source_text(root):
    (root / "billing_gateway.py").write_text("Never include internal implementation")
    (root / "README.md").write_text("The billing gateway uses sandbox mode.")
    (root / "work.md").write_text("Never include internal implementation")
    memory.refresh(root, tree=True)
    assert "sandbox" in memory.retrieve(root, "billing gateway")
    assert not memory.retrieve(root, "internal implementation")
    (root / "README.md").unlink()
    memory.refresh(root)
    assert json.loads(memory.retrieve(root, "billing gateway"))["excerpt"] == "billing_gateway.py"
    (root / "billing_gateway.py").rename(root / "payments_service.py")
    memory.refresh(root, tree=True)
    assert not memory.retrieve(root, "billing gateway")
    assert "payments_service.py" in memory.retrieve(root, "payments service")


def test_collector_refreshes_map_after_turn(root):
    (root / "invoice_service.py").touch()
    usage = dict(input=10, output=1, reasoning=0, cache=dict(read=0, write=0))
    payload = {
        "info": dict(id="sample", location=dict(directory=str(root)), tokens=usage),
        "messages": [dict(type="assistant", id="one", finish="stop", tokens=usage)],
    }
    subprocess.run([sys.executable, "-I", "-m", "talloc.collect"], cwd=root,
                   input=json.dumps(payload), text=True, check=True, timeout=5)
    assert "invoice_service.py" in memory.retrieve(root, "invoice service")
    assert storage.summaries(root)["opencode"][0][0] == 1


def test_upgrade_keeps_only_previously_approved_sources(root):
    note = root / "notes.md"
    note.write_text("Dashboard requests use cookies.")
    memory.index(root, ["notes.md"], paths={"notes.md"})
    with storage.database() as db:
        db.execute("DELETE FROM schema_migrations WHERE version>=4")
        db.execute("DROP TABLE memory_watch")
    (root / "DESIGN.md").write_text("Database access requires authentication.")
    note.write_text("Dashboard requests use headers.")
    with storage.database():
        pass
    memory.refresh(root, tree=True)
    assert "headers" in memory.retrieve(root, "dashboard requests")
    assert not memory.retrieve(root, "database access")


def test_edit_secret_deletion_and_restore(root, monkeypatch):
    note = root / "custom.txt"
    note.write_text("Gateway retries are disabled.")
    memory.index(root, ["custom.txt"], paths={"custom.txt"})
    monkeypatch.setattr(scanner, "scan", lambda _: pytest.fail("Prompt refresh scanned the tree"))
    note.write_text("Gateway retries use backoff.")
    memory.refresh(root)
    assert "backoff" in memory.retrieve(root, "gateway retries")
    note.write_text("Gateway retries use password=private")
    memory.refresh(root)
    assert not memory.retrieve(root, "gateway retries")
    with sqlite3.connect(storage.database_path()) as db:
        assert not db.execute("SELECT 1 FROM memory_items WHERE line>0").fetchone()
    note.unlink()
    memory.refresh(root)
    note.write_text("Gateway retries are limited.")
    memory.refresh(root)
    assert "limited" in memory.retrieve(root, "gateway retries")


def test_ignore_change_and_nested_boundary(root):
    docs = root / "docs"
    docs.mkdir()
    (docs / "retry_limits.md").write_text("Gateway retries use backoff.")
    memory.index(root, ["docs/retry_limits.md"], paths={"docs/retry_limits.md"})
    (docs / ".gitignore").write_text("*.md\n")
    assert not memory.retrieve(root, "retry limits")
    assert not memory.retrieve(root, "gateway retries")
    memory.refresh(root, tree=True)
    (docs / ".gitignore").unlink()
    (docs / ".git").touch()
    memory.refresh(root, tree=True)
    assert not memory.retrieve(root, "gateway retries")
    (docs / ".git").unlink()
    memory.refresh(root, tree=True)
    assert memory.retrieve(root, "gateway retries")


def test_incremental_refresh_and_concurrent_forget(root, monkeypatch):
    (root / "README.md").write_text("Background monitoring is enabled.")
    memory.refresh(root, tree=True)
    before = storage.database_path().stat().st_mtime_ns
    memory.refresh(root, tree=True)
    assert storage.database_path().stat().st_mtime_ns == before
    (root / "new_file.py").touch()
    scan = scanner.scan

    def forget(path):
        memory.index(path, [])
        return scan(path)

    monkeypatch.setattr(scanner, "scan", forget)
    memory.refresh(root, tree=True)
    memory.refresh(root)
    assert not memory.retrieve(root, "background monitoring")
    assert not memory.retrieve(root, "new file")
