import json

import pytest
from typer.testing import CliRunner

from talloc import profile, storage
from talloc.cli import app


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.chdir(root)
    storage.register(root)
    return root


def snapshot(requests, **counters):
    return dict(session="ses_private", run="a" * 32, requests=requests, counters=counters)


def test_latency_replay_restart_and_isolation(project):
    first = snapshot(1, read=100)
    latest = snapshot(3, read=4000, search=1000, errors=1, error_text=100)
    for row in (first, latest, latest, first):
        profile.save(project, row)
    profile.save(project, dict(first, run="b" * 32))
    assert profile.summary(project)["requests"] == 4
    assert profile.summary(project)["read"] == 4100
    storage.register(project.parent)
    assert not profile.summary(project.parent)
    assert not storage.summaries(project)
    status = CliRunner().invoke(app, ["status"])
    assert status.exit_code == 0
    assert "hook calls: 4" in status.output and "1,025" in status.output
    assert "80.4%" in status.output and "Not billed" in status.output
    assert "ses_private" not in status.output
    with storage.database() as db:
        assert "ses_private" not in "\n".join(db.iterdump())


@pytest.mark.parametrize("counters", [{"raw_command": 4}, {"test": "private text"},
                                      {"shell": -1}, {"errors": True}, {"read": 2**60}])
def test_profile_rejects_unapproved_data(project, counters):
    with pytest.raises(ValueError):
        profile.save(project, snapshot(1, **counters))
    assert not profile.summary(project)


def test_upgrade_from_v5_preserves_index(project):
    from talloc import memory

    memory.index(project, [], paths={"main.py"})
    with storage.database() as db:
        db.execute("DELETE FROM schema_migrations WHERE version=6")
        db.execute("DROP TABLE context_profiles")
    profile.save(project, snapshot(1, test=20))
    assert profile.summary(project)["test"] == 20
    assert memory.technologies(project) == ["Python"]
