"""Private SQLite storage shared by local talloc commands."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .usage import Snapshot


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
            if version > 6:
                raise sqlite3.DatabaseError("unsupported schema")
            if version < 1:
                db.execute("""CREATE TABLE projects(
                    id INTEGER PRIMARY KEY, root TEXT UNIQUE NOT NULL,
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
                db.execute("INSERT INTO schema_migrations VALUES (1)")
            if version < 2:
                db.execute("""CREATE TABLE sessions(
                    key TEXT PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id),
                    input INTEGER, output INTEGER, reasoning INTEGER, cache_read INTEGER,
                    cache_write INTEGER)""")
                db.execute("""CREATE TABLE usage_records(
                    session_key TEXT REFERENCES sessions(key), message_key TEXT,
                    input INTEGER, output INTEGER, reasoning INTEGER, cache_read INTEGER,
                    cache_write INTEGER, PRIMARY KEY(session_key, message_key))""")
                db.execute("INSERT INTO schema_migrations VALUES (2)")
            if version < 3:
                # All v2 rows came from OpenCode. Update both sides atomically.
                db.execute("PRAGMA defer_foreign_keys=ON")
                db.execute("UPDATE sessions SET key='opencode:' || key")
                db.execute("UPDATE usage_records SET session_key='opencode:' || session_key")
                db.execute("INSERT INTO schema_migrations VALUES (3)")
            if version < 4:
                db.execute("""CREATE TABLE IF NOT EXISTS memory_watch(
                    project INTEGER PRIMARY KEY REFERENCES projects(id),
                    generation TEXT NOT NULL, digests TEXT NOT NULL)""")
                # Preserve legacy approvals without expanding their scope.
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='memory_items'").fetchone():
                    db.execute("""INSERT OR IGNORE INTO memory_watch
                        SELECT project, hex(randomblob(16)), json_group_object(source,digest)
                        FROM (SELECT DISTINCT project,source,digest FROM memory_items WHERE line>0)
                        GROUP BY project""")
                    db.execute("""INSERT OR IGNORE INTO memory_watch
                        SELECT project, hex(randomblob(16)), '{}' FROM memory_items GROUP BY project""")
                db.execute("INSERT INTO schema_migrations VALUES (4)")
            if version < 5:
                db.execute("ALTER TABLE memory_watch ADD COLUMN stack TEXT NOT NULL DEFAULT '{}'")
                db.execute("INSERT INTO schema_migrations VALUES (5)")
            if version < 6:
                db.execute("""CREATE TABLE IF NOT EXISTS context_profiles(
                    project INTEGER REFERENCES projects(id), agent TEXT NOT NULL,
                    session_hash TEXT NOT NULL, run TEXT NOT NULL,
                    requests INTEGER NOT NULL, counters TEXT NOT NULL,
                    PRIMARY KEY(project, agent, session_hash, run))""")
                db.execute("INSERT INTO schema_migrations VALUES (6)")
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


def save(root: Path, sample: Snapshot) -> int:
    """Append unseen messages and replace, never sum, the cumulative session counters."""
    with database() as db:
        project = project_id(db, root)
        old = db.execute("SELECT * FROM sessions WHERE key=?", (sample.key,)).fetchone()
        if old:
            if old[1] != project or any(a > b for a, b in zip(old[2:], sample.totals, strict=True)):
                raise ValueError("Session belongs to another project or counters regressed.")
        previous = db.execute("SELECT * FROM usage_records WHERE session_key=?", (sample.key,))
        new = sample.messages.copy()
        for row in previous:
            if new.pop(row[1], None) != row[2:]:
                raise ValueError("Previously imported messages changed or disappeared.")
        db.execute("""INSERT INTO sessions VALUES (?,?,?,?,?,?,?)
                      ON CONFLICT(key) DO UPDATE SET input=excluded.input, output=excluded.output,
                      reasoning=excluded.reasoning, cache_read=excluded.cache_read,
                      cache_write=excluded.cache_write""", (sample.key, project, *sample.totals))
        db.executemany("INSERT INTO usage_records VALUES (?,?,?,?,?,?,?)",
                       ((sample.key, key, *usage) for key, usage in new.items()))
        return len(new)


def summaries(root: Path):
    if not database_path().exists():
        raise LookupError("Run 'talloc init' in this project first.")
    with database() as db:
        project = project_id(db, root)
        sessions = db.execute("""SELECT substr(key,1,instr(key,':')-1) AS agent,
            count(*), sum(input), sum(output), sum(reasoning), sum(cache_read), sum(cache_write)
            FROM sessions WHERE project_id=? GROUP BY agent ORDER BY agent""", (project,))
        result = {}
        for agent, *totals in sessions:
            messages = db.execute("""SELECT count(*), sum(input), sum(output), sum(reasoning),
                sum(cache_read), sum(cache_write) FROM usage_records WHERE session_key IN
                (SELECT key FROM sessions WHERE project_id=? AND substr(key,1,instr(key,':')-1)=?)""",
                (project, agent)).fetchone()
            result[agent] = (tuple(totals), messages)
        return result
