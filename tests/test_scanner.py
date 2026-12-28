import os

from typer.testing import CliRunner

from talloc.cli import app
from talloc.discovery.scanner import scan


def test_worktree_boundaries_and_metadata(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / ".git").touch()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.py").touch()
    (root / "link").symlink_to(outside)
    (root / "alias").symlink_to(outside / "private.py")
    (root / "loop").symlink_to(root)
    os.mkfifo(root / "pipe")
    for name in ("submodule", "clone", "node_modules", "src"):
        (root / name).mkdir()
        (root / name / "app.py").write_bytes(b"\x00\xff")
    (root / "submodule/.git").touch()
    (root / "clone/.git").mkdir()
    result = scan(root)
    assert not result.errors and not result.truncated
    assert result.directories == 1
    assert [f.path for f in result.files] == ["src/app.py"]
    assert result.files[0].size == 2
    assert result.files[0].mtime_ns == (root / "src/app.py").stat().st_mtime_ns


def test_non_git_rules_and_pruning(tmp_path):
    (tmp_path / ".gitignore").write_text("ignored/\n*.txt\n")
    (tmp_path / ".tallocignore").write_text("notes/\n")
    for name in ("ignored", "notes", "src"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / ".gitignore").write_text("!keep.txt\n")
        (folder / "keep.txt").touch()
        (folder / "omit.txt").touch()
    result = scan(tmp_path)
    assert [item.path for item in result.files] == [
        ".gitignore", ".tallocignore", "src/.gitignore", "src/keep.txt",
    ]
    assert result.skipped == 3


def test_limits_and_invalid_rules(tmp_path):
    assert scan(tmp_path).files == []
    for n in range(10):
        (tmp_path / str(n)).touch()
    limited = scan(tmp_path, limit=4)
    assert limited.truncated and len(limited.files) == 4
    unsafe = tmp_path / "bad"
    unsafe.mkdir()
    (unsafe / ".gitignore").write_bytes(b"\xff")
    (unsafe / "hidden.md").touch()
    result = scan(tmp_path)
    assert result.errors == 1
    assert len(result.files) == 10


def test_cli_preview_no_writes_or_content(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    (tmp_path / ".git").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "src/app.py").write_text("unread source")
    (tmp_path / ".env").write_text("excluded")
    monkeypatch.chdir(tmp_path / "src")
    before = set(tmp_path.rglob("*"))
    result = CliRunner().invoke(app, ["scan", "--files"])
    assert result.exit_code == 0
    assert "src/app.py" in result.output
    assert "unread source" not in result.output and ".env" not in result.output
    assert set(tmp_path.rglob("*")) == before
    result = CliRunner().invoke(app, ["init", "-y"])
    assert result.exit_code == 0 and "Files: 1 ·" in result.output
