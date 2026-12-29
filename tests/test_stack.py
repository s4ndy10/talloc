import json

from typer.testing import CliRunner

from talloc import memory, storage
from talloc.cli import app
from talloc.discovery import scanner, stack


def test_stack_lifecycle(tmp_path, monkeypatch):
    root = tmp_path / "app"
    root.mkdir()
    monkeypatch.chdir(root)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr("shutil.which", lambda _: "/bin/opencode")
    (root / "pyproject.toml").write_text('[project]\ndependencies=["fastapi>=1", "my-private-lib"]')
    web = root / "web"
    web.mkdir()
    package = web / "package.json"
    package.write_text('{"dependencies":{"react":"18"},"scripts":{"start":"next"}}')
    (web / "index.tsx").touch()
    runner = CliRunner()
    result = runner.invoke(app, ["init", "-y"])
    assert "Detected stack: FastAPI, Python, React, TypeScript" in result.output
    with storage.database() as db:
        profile = json.loads(db.execute("SELECT stack FROM memory_watch").fetchone()[0])
        assert profile["React"] == "web/package.json"
        assert "my-private-lib" not in str(profile)
    package.write_text('{"devDependencies":{"vitest":"1"}}')
    memory.refresh(root, tree=True)
    assert "FastAPI, Python, TypeScript, Vitest" in runner.invoke(app, ["status"]).output
    (root / ".tallocignore").write_text("web/")
    memory.refresh(root, tree=True)
    assert memory.technologies(root) == ["FastAPI", "Python"]
    memory.index(root, [])
    assert not memory.technologies(root)


def test_bad_manifests_and_project_boundaries(tmp_path):
    (tmp_path / "package.json").write_text('{"dependencies":["react"]}')
    (tmp_path / "pyproject.toml").write_bytes(b"\xff")
    (tmp_path / "requirements.txt").write_text("django\n" + " " * stack.LIMIT)
    (tmp_path / "go.mod").touch()
    (tmp_path / "pnpm-lock.yaml").touch()
    sub = tmp_path / "nested"
    sub.mkdir()
    (sub / ".git").mkdir()
    (sub / "package.json").write_text('{"dependencies":{"react":"18"}}')
    (tmp_path / "linked").symlink_to(sub)
    paths = {f.path for f in scanner.scan(tmp_path).files}
    assert set(stack.detect(tmp_path, paths)) == {"Python", "Go", "pnpm"}
    assert not stack.manifest(tmp_path, "linked/package.json")
    assert not stack.manifest(tmp_path, "nested/package.json")
