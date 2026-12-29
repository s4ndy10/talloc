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
    assert result.exit_code == 0, result.output
    assert "Detected stack: FastAPI, Python, React, TypeScript" in runner.invoke(app, ["status"]).output
    assert "React" in memory.retrieve(root, "What's our tech stack?")
    assert not memory.retrieve(root, "Explain the current project files")
    assert not memory.retrieve(root, "Fix the stack trace")
    with storage.database() as db:
        profile = json.loads(db.execute("SELECT stack FROM memory_watch").fetchone()[0])
        assert profile["React"] == "web/package.json"
        assert "my-private-lib" not in str(profile)
    package.write_text('{"devDependencies":{"vitest":"1"}}')
    assert "React" not in memory.retrieve(root, "Which frameworks do we use?")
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


def test_ambiguous_or_generic_hints_are_suppressed(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    paths = {"billing_gateway.py", "billing_gateway_client.py", "project_files.py",
             "yarn.lock", "package-lock.json"}
    for path in paths:
        (tmp_path / path).touch()
    storage.register(tmp_path)
    memory.index(tmp_path, [], paths=paths)
    assert not memory.retrieve(tmp_path, "Review the project files")
    assert not memory.retrieve(tmp_path, "Which package manager do we use?")
    assert not memory.retrieve(tmp_path, "Fix billing gateway")
    assert "billing_gateway_client.py" in memory.retrieve(tmp_path, "Fix billing gateway client")
