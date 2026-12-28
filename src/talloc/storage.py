"""Private SQLite storage shared by local talloc commands."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


def database_path() -> Path:
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    if not home.is_absolute():
        home = Path.home() / ".local/share"
    return home / "talloc" / "usage.sqlite3"


@contextmanager
def database():
    path = database_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.is_symlink():
        raise OSError("unexpected database link")
    path.parent.chmod(0o700)
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    db = sqlite3.connect(path, timeout=5)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY)")
            version = db.execute("SELECT coalesce(max(version),0) FROM schema_migrations").fetchone()[0]
            if version > 1:
                raise sqlite3.DatabaseError("unsupported schema")
            if version < 1:
                db.execute("""CREATE TABLE projects(
                    id INTEGER PRIMARY KEY, root TEXT UNIQUE NOT NULL,
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
                db.execute("INSERT INTO schema_migrations VALUES (1)")
            yield db
    finally:
        db.close()


def register(root: Path) -> bool:
    with database() as db:
        return bool(db.execute("INSERT OR IGNORE INTO projects(root) VALUES (?)",
                               (str(root),)).rowcount)


def project_id(db: sqlite3.Connection, root: Path) -> int:
    row = db.execute("SELECT id FROM projects WHERE root=?", (str(root),)).fetchone()
    if not row:
        raise LookupError("Run 'talloc init' in this project first.")
    return row[0]
