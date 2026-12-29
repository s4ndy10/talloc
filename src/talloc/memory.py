"""Local retrieval over a worktree map and approved project notes."""

import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

from . import policy, storage
from .discovery import scanner, stack

MAX_BYTES = 640
MAX_FILE = 512 * 1024
DEFAULT_NOTES = {"readme.md", "design.md", "architecture.md", "agents.md",
                 "claude.md", "contributing.md"}
SECRET = re.compile(
    r"(?i)(?:-----BEGIN .*PRIVATE KEY|(?:password|secret|api[_-]?key|token)\s*[:=]"
    r"|bearer\s+\S+|sk-[\w-]{12,}|gh[pousr]_\w{12,}|github_pat_|AKIA[A-Z0-9]{16}"
    r"|://[^/\s]+:[^/\s]+@)"
)
STOP = set("the and for with from this that into our are you can please should would could "
           "build implement create make add fix update use using need want have what how".split())


def sources(root: Path, paths: set[str], extra: list[str]) -> list[str]:
    """Keep existing approvals on repeat setup, subject to current discovery rules."""
    selected = {p for p in paths if p.casefold() in DEFAULT_NOTES}
    if storage.database_path().is_file():
        with sqlite3.connect(storage.database_path().as_uri() + "?mode=ro", uri=True) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='memory_watch'").fetchone():
                watch = db.execute("""SELECT digests FROM memory_watch
                    WHERE project=(SELECT id FROM projects WHERE root=?)""", (str(root),)).fetchone()
                if watch:
                    selected.update(paths.intersection(json.loads(watch[0])))
            elif db.execute("SELECT 1 FROM sqlite_master WHERE name='memory_items'").fetchone():
                previous = db.execute("""SELECT DISTINCT source FROM memory_items
                    WHERE project=(SELECT id FROM projects WHERE root=?) AND line>0""", (str(root),))
                selected.update(name for name, in previous if name in paths)
    for name in extra:
        name = Path(name).as_posix()
        if name not in paths:
            raise ValueError("Custom memory files must be inside the project and not ignored.")
        selected.add(name)
    return sorted(selected)


def read_note(root: Path, name: str) -> tuple[str, str]:
    path = root / name
    if (Path(name).is_absolute() or ".." in Path(name).parts or path.suffix.lower() not in {".md", ".txt", ".rst"}
            or path.resolve() != path or not path.is_file() or path.stat().st_size > MAX_FILE
            or ".git" in path.relative_to(root).parts
            or any((root / p / ".git").exists() for p in Path(name).parents if p != Path("."))
            or len(name) > 160 or not name.isprintable() or SECRET.search(name)):
        raise ValueError("Use a project-relative .md, .txt or .rst file up to 512 KiB, without symlinks.")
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


def index(root: Path, files: list[str], *, paths: set[str] | None = None,
          skipped: list[str] | None = None) -> int:
    notes = {}
    for name in files:
        try:
            notes[name] = read_note(root, name)
        except (ValueError, OSError):
            if skipped is None:
                raise
            skipped.append(name)
    profile = profile_for(root, paths or set())
    with storage.database() as db:
        project = storage.project_id(db, root)
        db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS memory_items USING fts5(
            project UNINDEXED, source UNINDEXED, digest UNINDEXED, line UNINDEXED,
            heading, passage, tokenize='porter unicode61')""")
        db.execute("DELETE FROM memory_items WHERE project=?", (project,))
        db.execute("DELETE FROM memory_watch WHERE project=?", (project,))
        if paths is not None or files:
            watched = dict.fromkeys(files)
            if paths is not None:
                watched.update(dict.fromkeys(Path(name).stem.upper() + ".md" for name in DEFAULT_NOTES))
                watched.update(dict.fromkeys(DEFAULT_NOTES))
            watched.update({name: digest for name, (digest, _) in notes.items()})
            db.execute("INSERT INTO memory_watch VALUES (?,hex(randomblob(16)),?,?)",
                       (project, json.dumps(watched), profile))
        for name, (digest, text) in notes.items():
            db.executemany("INSERT INTO memory_items VALUES(?,?,?,?,?,?)",
                           ((project, name, digest, *row) for row in passages(text)))
        count = db.execute("SELECT count(*) FROM memory_items WHERE project=?", (project,)).fetchone()[0]
        # A zero line marks a path-only entry, never a source-code excerpt.
        if paths:
            add_paths(db, project, paths)
        return count


def profile_for(root: Path, paths: set[str]) -> str:
    return json.dumps(stack.detect(root, {p for p in paths if len(p) <= 240 and not SECRET.search(p)}))


def technologies(root: Path) -> list[str]:
    with storage.database() as db:
        row = db.execute("SELECT stack FROM memory_watch WHERE project=?",
                         (storage.project_id(db, root),)).fetchone()
        return list(json.loads(row[0])) if row else []


def add_paths(db: sqlite3.Connection, project: int, paths: set[str]) -> None:
    db.executemany("INSERT INTO memory_items VALUES(?,?,NULL,0,'',?)",
                   ((project, path, path.replace("_", " ")) for path in sorted(paths)
                    if len(path) <= 240 and not SECRET.search(path)))


def refresh(root: Path, *, tree: bool = False) -> None:
    """Refresh approved texts and, off the prompt path, reconcile file names."""
    if not storage.database_path().is_file():
        return
    with sqlite3.connect(storage.database_path().as_uri() + "?mode=ro", uri=True, timeout=0.05) as db:
        if not db.execute("SELECT 1 FROM schema_migrations WHERE version=5").fetchone():
            return  # The next collector write migrates an older database.
        project = storage.project_id(db, root)
        watch = db.execute("SELECT generation,digests,stack FROM memory_watch WHERE project=?",
                           (project,)).fetchone()
        if not watch:
            return
        existing = {}
        if tree:
            existing = dict(db.execute(
                "SELECT source,rowid FROM memory_items WHERE project=? AND line=0", (project,)))

    generation, encoded, previous_profile = watch
    profile = previous_profile
    digests = json.loads(encoded)
    additions, removals = set(), set()
    if tree:
        result = scanner.scan(root)
        paths = {f.path for f in result.files}
        profile = profile_for(root, paths)
        additions = paths - existing.keys()
        # Missing entries in a partial scan aren't evidence of deletion.
        if not result.truncated and not result.errors:
            removals = existing.keys() - paths

    changed = {}
    for name, previous in digests.items():
        digest, text = None, ""
        # Most conventional document names won't exist. Avoid parsing ignore
        # files repeatedly for absent root-level candidates.
        if previous is None and "/" not in name and not (root / name).is_file():
            continue
        if scanner.eligible(root, name):
            try:
                digest, text = read_note(root, name)
            except (ValueError, OSError):
                pass
        if digest != previous:
            digests[name] = digest
            changed[name] = text
    if not (changed or additions or removals or profile != previous_profile):
        return

    with storage.database() as db:
        # Never replay a scan over a concurrent setup, refresh or forget.
        if not db.execute("""UPDATE memory_watch SET generation=hex(randomblob(16)), digests=?, stack=?
                             WHERE project=? AND generation=?""",
                          (json.dumps(digests), profile, project, generation)).rowcount:
            return
        db.executemany("DELETE FROM memory_items WHERE rowid=?",
                       ((existing[name],) for name in removals))
        add_paths(db, project, additions)
        for name, text in changed.items():
            db.execute("DELETE FROM memory_items WHERE project=? AND source=? AND line>0",
                       (project, name))
            db.executemany("INSERT INTO memory_items VALUES(?,?,?,?,?,?)",
                           ((project, name, digests[name], *row) for row in passages(text)))


def terms(text: str) -> set[str]:
    return set(re.findall(r"\b\w{3,64}\b", text.casefold())) - STOP


def stack_reference(db: sqlite3.Connection, project: int, root: Path, prompt: str) -> str:
    row = db.execute("SELECT stack FROM memory_watch WHERE project=?", (project,)).fetchone()
    if not row:
        return ""
    profile = json.loads(row[0])
    paths = set(profile.values())
    if not paths or len(paths) > 12:
        return ""
    # Revalidate a small evidence set rather than trusting a stale dependency list.
    live = stack.detect(root, {path for path in paths if scanner.eligible(root, path)})
    labels = sorted(profile.keys() & live.keys())
    question = " ".join(prompt.casefold().split())
    if "package manager" in question:
        labels = [item for item in labels if item in {"npm", "pnpm", "Bun", "Yarn", "uv", "Poetry"}]
        if len(labels) != 1:
            return ""
    elif "frameworks" in question:
        labels = [item for item in labels if item in stack.FRAMEWORKS]
    elif "languages" in question:
        labels = [item for item in labels if item in stack.LANGUAGES.values() and item not in stack.FRAMEWORKS]
    if not labels:
        return ""
    note = json.dumps({"source": "project filenames and dependencies",
                       "excerpt": "Detected in worktree: " + ", ".join(labels)})
    return note if len(note.encode()) <= MAX_BYTES else ""


def retrieve(root: Path, prompt: str) -> str:
    if policy.self_contained(prompt):
        return ""
    sources = policy.requested_sources(prompt)
    words = terms(prompt[:4096])
    ask_stack = policy.stack_question(prompt)
    if not storage.database_path().exists():
        return ""
    if not ask_stack and (not 2 <= len(words) <= 32 or not words - policy.GENERIC):
        return ""
    query = " OR ".join(f'"{word}"' for word in sorted(words))
    with sqlite3.connect(storage.database_path().as_uri() + "?mode=ro", uri=True, timeout=0.05) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='memory_items'").fetchone():
            return ""
        project = storage.project_id(db, root)
        if ask_stack:
            return stack_reference(db, project, root, prompt)
        rows = db.execute("""SELECT source,digest,line,heading,passage FROM memory_items
            WHERE project=? AND line>0 AND memory_items MATCH ? ORDER BY rank LIMIT 12""",
                          (project, query)).fetchall()
        paths = [] if sources else db.execute("""SELECT source,passage FROM memory_items
            WHERE project=? AND line=0 AND memory_items MATCH ? ORDER BY rank LIMIT 12""",
                           (project, query)).fetchall()
    checked = {}
    best_score = 0
    best = {}
    for source, digest, line, heading, passage in rows:
        if not policy.matches_source(source, sources):
            continue
        if not policy.relevant(words, terms(heading + " " + passage)) or not words & terms(passage):
            continue
        score = len(words & terms(passage))
        if score < best_score:
            continue
        if passage.casefold() in prompt.casefold():
            continue
        if source not in checked:
            if not scanner.eligible(root, source):
                continue
            try:
                checked[source] = read_note(root, source)[0]
            except (OSError, ValueError):
                checked[source] = None
        if checked[source] != digest:
            continue
        excerpt = json.dumps({"source": f"{source}:{line}", "excerpt": passage}, ensure_ascii=False)
        # Don't spend a full paragraph on two matching words. Stronger
        # overlap or a named source earns a larger share of the byte cap.
        budget = min(MAX_BYTES, 128 + 48 * score + (96 if sources else 0))
        if len(excerpt.encode()) <= budget:
            if score > best_score:
                best_score = score
                best.clear()
            best.setdefault(passage, excerpt)
    if best_score:
        return next(iter(best.values())) if len(best) == 1 else ""
    candidates = []
    for source, searchable in paths:
        evidence = terms(searchable)
        if not policy.relevant(words, evidence) or source in prompt:
            continue
        if not scanner.eligible(root, source):
            continue
        reference = json.dumps({"source": "project file map", "excerpt": source}, ensure_ascii=False)
        if len(reference.encode()) <= MAX_BYTES:
            candidates.append((len(words & evidence), reference))
    candidates.sort(reverse=True)
    if candidates and (len(candidates) == 1 or candidates[0][0] > candidates[1][0]):
        return candidates[0][1]
    return ""


if __name__ == "__main__":
    try:
        root = Path.cwd()
        prompt = sys.stdin.read(4096)
        refresh(root)
        sys.stdout.write(retrieve(root, prompt))
    except (ValueError, OSError, sqlite3.Error, LookupError):
        pass  # Optional advice must never prevent a turn.
