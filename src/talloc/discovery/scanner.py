"""Bounded metadata-only traversal of one project or Git worktree."""

import os
import stat
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

from .ignore import Rules

MAX_ENTRIES = 100_000
MAX_DEPTH = 64
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


@dataclass(frozen=True, slots=True)
class File:
    path: str
    size: int
    mtime_ns: int


@dataclass
class Scan:
    files: list[File] = field(default_factory=list)
    directories: int = 0
    skipped: int = 0
    errors: int = 0
    truncated: bool = False


def eligible(root: Path, relative: str) -> bool:
    """Recheck one indexed path against today's boundaries without scanning the tree."""
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or not path.name:
        return False
    try:
        fd = os.open(root, DIR_FLAGS)
        try:
            prefix = ""
            rules = Rules().enter(fd, prefix)
            for part in path.parts[:-1]:
                if rules.ignores(prefix + part, True):
                    return False
                child = os.open(part, DIR_FLAGS, dir_fd=fd)
                os.close(fd)
                fd = child
                try:
                    os.stat(".git", dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    return False
                prefix += part + "/"
                rules = rules.enter(fd, prefix)
            return (not rules.ignores(prefix + path.name, False)
                    and stat.S_ISREG(os.stat(path.name, dir_fd=fd, follow_symlinks=False).st_mode))
        finally:
            os.close(fd)
    except (OSError, ValueError):
        return False


def scan(root: Path, *, limit: int = MAX_ENTRIES) -> Scan:
    """Return relative paths and stat data. Never descend into links or other repos."""
    result = Scan()
    remaining = limit

    def visit(fd: int, prefix: str, inherited: Rules, depth: int) -> None:
        nonlocal remaining
        if depth > MAX_DEPTH:
            result.truncated = True
            return
        try:
            if prefix:
                try:
                    os.stat(".git", dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    result.skipped += 1
                    return
            rules = inherited.enter(fd, prefix)
            with os.scandir(fd) as stream:
                entries = list(islice(stream, remaining + 1))
        except (ValueError, OSError):
            # Never expose paths under unreadable or malformed ignore rules.
            result.errors += 1
            return
        if prefix:
            result.directories += 1
        if len(entries) > remaining:
            result.truncated = True
            entries.pop()
        remaining -= len(entries)
        for entry in sorted(entries, key=lambda e: e.name):
            path = prefix + entry.name
            try:
                directory = entry.is_dir(follow_symlinks=False)
                if rules.ignores(path, directory) or entry.is_symlink():
                    result.skipped += 1
                elif directory:
                    if not remaining:
                        result.truncated = True
                        continue
                    child = os.open(entry.name, DIR_FLAGS, dir_fd=fd)
                    try:
                        visit(child, path + "/", rules, depth + 1)
                    finally:
                        os.close(child)
                else:
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISREG(info.st_mode):
                        result.files.append(File(path, info.st_size, info.st_mtime_ns))
                    else:
                        result.skipped += 1
            except OSError:
                # Concurrent edits and inaccessible entries don't abort the scan.
                result.errors += 1

    fd = os.open(root, DIR_FLAGS)
    try:
        visit(fd, "", Rules(), 0)
    finally:
        os.close(fd)
    return result
