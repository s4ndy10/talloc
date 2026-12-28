import os

import pytest

from talloc.discovery.ignore import Rules


def enter(path, parent=Rules(), prefix=""):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        return parent.enter(fd, prefix)
    finally:
        os.close(fd)


def test_rules_are_relative_and_nested_exceptions_win(tmp_path):
    (tmp_path / ".gitignore").write_text("/local.py\n*.txt\nscratch/\n**/generated/*.ts\n")
    (tmp_path / ".tallocignore").write_text("src/internal/**\n!src/internal/public.md\n")
    src = tmp_path / "src"
    src.mkdir()
    (src / ".gitignore").write_text("!keep.txt\n/internal-only.py\n!internal/private.md\n")
    root = enter(tmp_path)
    child = enter(src, root, "src/")
    assert root.ignores("local.py", False)
    assert not child.ignores("src/local.py", False)
    assert child.ignores("src/internal-only.py", False)
    assert child.ignores("src/generated/ui.ts", False)
    assert child.ignores("src/scratch", True)
    assert not child.ignores("src/scratch", False)
    assert child.ignores("src/other.txt", False)
    assert not child.ignores("src/keep.txt", False)
    assert child.ignores("src/internal/private.md", False)
    assert not child.ignores("src/internal/public.md", False)


def test_builtin_exclusions_cannot_be_undone(tmp_path):
    (tmp_path / ".gitignore").write_text("!*\n")
    rules = enter(tmp_path)
    for name in ("node_modules", ".venv", ".env", "dist", ".git", "__pycache__"):
        assert rules.ignores(name, True)
    for name in (".env.production", "server.KEY", "service-account.json", "secret.yaml",
                 "id_ed25519", "app.min.js", "credentials.json", "unsafe\nname"):
        assert rules.ignores(name, False)
    for name in ("AGENTS.md", "package-lock.json", "env.py", "src/main.rs"):
        assert not rules.ignores(name, False)


def test_ignore_symlink_never_read(tmp_path):
    (tmp_path / ".gitignore").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(ValueError):
        enter(tmp_path)
