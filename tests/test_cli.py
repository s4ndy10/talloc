import json
import subprocess
from pathlib import Path

from typer.testing import CliRunner

from talloc import adapters, storage
from talloc.cli import app
from talloc.usage import Counters, Snapshot


runner = CliRunner()


def test_observer_install_and_disable(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _: "/bin/opencode")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.chdir(tmp_path)
    plugin = tmp_path / ".opencode/plugins/talloc.js"
    plugin.parent.mkdir(parents=True)
    sibling = plugin.with_name("other.js")
    sibling.write_text("untouched")
    install = ["init", "-y"]
    assert runner.invoke(app, install).exit_code == 0
    original = plugin.read_bytes()
    assert "Already registered" in runner.invoke(app, install).output
    assert plugin.read_bytes() == original
    plugin.write_text("user changes")
    for args in (install, ["disable"]):
        assert runner.invoke(app, args).exit_code == 1
        assert plugin.read_text() == "user changes"
    plugin.write_bytes(original)
    assert runner.invoke(app, ["disable"]).exit_code == 0
    assert not plugin.exists()
    assert sibling.read_text() == "untouched"
    assert runner.invoke(app, ["status"]).exit_code == 0


def test_one_command_setup(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr("shutil.which", lambda _: "/bin/opencode")
    (tmp_path / "README.md").write_text("Use a single database connection pool.")
    (tmp_path / "AGENTS.md").write_text("Exercise all test fixtures.")
    (tmp_path / "private.txt").write_text("Use staging credentials for smoke tests.")
    declined = runner.invoke(app, ["init"], input="n\n")
    assert declined.exit_code != 0
    assert not (tmp_path / ".opencode").exists()
    assert not storage.database_path().exists()
    setup = runner.invoke(app, ["init"], input="\n")
    assert setup.exit_code == 0, setup.output
    assert "AGENTS.md" in setup.output and "README.md" in setup.output
    assert "private.txt" not in setup.output
    assert "2 document passages" in setup.output
    assert (tmp_path / ".opencode/plugins/talloc.js").exists()
    assert (tmp_path / ".opencode/plugins/talloc-memory.js").exists()
    assert "talloc sync" not in runner.invoke(app, ["status"]).output


def test_init_without_supported_agent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr("shutil.which", lambda _: None)
    result = runner.invoke(app, ["init"], input="y\n")
    assert result.exit_code == 0
    assert "Local memory only" in result.output
    assert not (tmp_path / ".opencode").exists()


def test_observer_rejects_linked_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.chdir(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    (tmp_path / ".opencode").symlink_to(other)
    assert runner.invoke(app, ["init", "--auto-sync", "-y"]).exit_code == 1
    assert not list(other.iterdir())


def test_ambiguous_harness_requires_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("OPENCODE_SESSION_ID", "ses_active")
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(app, ["init", "-y"]).exit_code == 0
    calls = []

    def fetch(session, root):
        calls.append((session, root))
        usage = Counters(10, 2, 0, 0, 0)
        return Snapshot("test", "hash", usage, {"message": usage})

    adapter = adapters.Adapter("Test harness", lambda: "ok", lambda: "active", fetch)
    monkeypatch.setitem(adapters.registry, "test", adapter)
    assert "Multiple active" in runner.invoke(app, ["sync"]).output
    assert not calls
    assert runner.invoke(app, ["sync", "--agent", "test"]).exit_code == 0
    assert calls == [("active", tmp_path.resolve())]
    assert "Test harness" in runner.invoke(app, ["status"]).output


def test_migrate_existing_usage_and_isolate_matching_ids(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    root = tmp_path.resolve()
    storage.register(root)
    with storage.database() as db:
        db.execute("DELETE FROM schema_migrations WHERE version>=3")
        db.execute("DROP TABLE memory_watch")
        db.execute("INSERT INTO sessions VALUES ('same',1,10,2,0,0,0)")
        db.execute("INSERT INTO usage_records VALUES ('same','message',10,2,0,0,0)")
    for agent, count, added in [("opencode", 10, 0), ("test", 20, 1)]:
        tokens = Counters(count, 2, 0, 0, 0)
        sample = Snapshot(agent, "same", tokens, {"message": tokens})
        assert storage.save(root, sample) == added
        assert storage.save(root, sample) == 0
    totals = storage.summaries(root)
    assert totals["opencode"][0] == totals["opencode"][1] == (1, 10, 2, 0, 0, 0)
    assert totals["test"][0] == totals["test"][1] == (1, 20, 2, 0, 0, 0)
    with storage.database() as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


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
    before = storage.summaries(root)["opencode"]
    assert list(before[0]) == [1, *sample["session"]]
    assert "0 new" in runner.invoke(app, ["sync"]).output
    assert "490" in runner.invoke(app, ["status"]).output
    last["tokens"]["input"] += 1
    assert runner.invoke(app, ["sync"]).exit_code == 1
    assert storage.summaries(root)["opencode"] == before
    assert b"private" not in storage.database_path().read_bytes()
    other = tmp_path / "second"
    other.mkdir()
    monkeypatch.chdir(other)
    assert runner.invoke(app, ["init", "-y"]).exit_code == 0
    assert runner.invoke(app, ["sync"]).exit_code == 1
    assert "unknown" in runner.invoke(app, ["status"]).output
