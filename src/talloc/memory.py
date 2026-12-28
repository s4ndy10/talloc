"""Local retrieval over explicitly approved project notes."""

import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

from . import storage

MAX_BYTES = 640
MAX_FILE = 512 * 1024
SECRET = re.compile(
    r"(?i)(?:-----BEGIN .*PRIVATE KEY|(?:password|secret|api[_-]?key|token)\s*[:=]"
    r"|bearer\s+\S+|sk-[\w-]{12,}|gh[pousr]_\w{12,}|github_pat_|AKIA[A-Z0-9]{16}"
    r"|://[^/\s]+:[^/\s]+@)"
)
STOP = set("the and for with from this that into our are you can please should would could "
           "build implement create make add fix update use using need want have what how".split())


def read_note(root: Path, name: str) -> tuple[str, str]:
    path = root / name
    if (Path(name).is_absolute() or ".." in Path(name).parts or path.suffix.lower() != ".md"
            or path.resolve() != path or not path.is_file() or path.stat().st_size > MAX_FILE
            or ".git" in path.relative_to(root).parts
            or any((root / p / ".git").exists() for p in Path(name).parents if p != Path("."))
            or len(name) > 160 or not name.isprintable() or SECRET.search(name)):
        raise ValueError("Use a project-relative Markdown file up to 512 KiB, without symlinks.")
    data = path.read_bytes()
    text = data.decode("utf-8")
    if SECRET.search(text):
        raise ValueError("Possible credentials in memory source. Use a sanitized document.")
    return hashlib.sha256(data).hexdigest(), text


def passages(text: str):
    heading = ""
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if line.startswith(("```", "~~~")):
            if fence is None:
                fence = line[:3]
            elif line.startswith(fence):
                fence = None
        elif fence is None and line.startswith("#"):
            heading = line.lstrip("# ").strip()[:100]
        elif fence is None and len(line) >= 12:
            parts = [line] if len(line.encode()) <= 440 else re.split(r"(?<=[.!?])\s+", line)
            for sentence in parts:
                if 12 <= len(sentence) and len(sentence.encode()) <= 440:
                    yield number, heading, sentence


def index(root: Path, files: list[str]) -> int:
    notes = {name: read_note(root, name) for name in files}
    with storage.database() as db:
        project = storage.project_id(db, root)
        db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS memory_items USING fts5(
            project UNINDEXED, source UNINDEXED, digest UNINDEXED, line UNINDEXED,
            heading, passage, tokenize='porter unicode61')""")
        db.execute("DELETE FROM memory_items WHERE project=?", (project,))
        for name, (digest, text) in notes.items():
            db.executemany("INSERT INTO memory_items VALUES(?,?,?,?,?,?)",
                           ((project, name, digest, *row) for row in passages(text)))
        return db.execute("SELECT count(*) FROM memory_items WHERE project=?", (project,)).fetchone()[0]


def terms(text: str) -> set[str]:
    return set(re.findall(r"\b\w{3,64}\b", text.casefold())) - STOP


def retrieve(root: Path, prompt: str) -> str:
    words = terms(prompt[:4096])
    if not 2 <= len(words) <= 32 or not storage.database_path().exists():
        return ""
    query = " OR ".join(f'"{word}"' for word in sorted(words))
    with sqlite3.connect(storage.database_path().as_uri() + "?mode=ro", uri=True, timeout=0.05) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='memory_items'").fetchone():
            return ""
        rows = db.execute("""SELECT source,digest,line,heading,passage FROM memory_items
            WHERE project=? AND memory_items MATCH ? ORDER BY rank LIMIT 12""",
                          (storage.project_id(db, root), query)).fetchall()
    checked = {}
    rows.sort(key=lambda row: len(words & terms(row[-1])), reverse=True)
    for source, digest, line, heading, passage in rows:
        if len(words & terms(heading + " " + passage)) < 2 or not words & terms(passage):
            continue
        if passage.casefold() in prompt.casefold():
            continue
        if source not in checked:
            checked[source] = read_note(root, source)[0]
        if checked[source] != digest:
            continue
        excerpt = json.dumps({"source": f"{source}:{line}", "excerpt": passage}, ensure_ascii=False)
        if len(excerpt.encode()) <= MAX_BYTES:
            return excerpt
    return ""


if __name__ == "__main__":
    try:
        sys.stdout.write(retrieve(Path.cwd(), sys.stdin.read(4096)))
    except (ValueError, OSError, sqlite3.Error, LookupError):
        pass  # Optional advice must never prevent a turn.
