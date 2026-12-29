"""Numeric-only snapshots of observed context, separate from billed usage."""

import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

from . import opencode, storage

SOURCES = {
    "read": "File reads", "search": "Search", "shell": "Terminal",
    "build": "Build output", "test": "Test output", "other": "Other tools",
    "conversation": "Conversation history", "prompt": "Latest user text", "arguments": "Tool inputs",
    "system": "System text", "talloc": "Talloc hints & references",
}
# Overlapping diagnostics must never be summed into the source breakdown.
METRICS = {"errors", "error_text", "removed", "references", "unsupported", "retries", "large",
           "pass_lines", "test_removed", "shell_references", "shell_removed",
           "search_matches", "search_removed"}


def save(root: Path, payload: dict) -> None:
    session, run = payload["session"], payload["run"]
    requests, counters = payload["requests"], payload["counters"]
    if (not isinstance(session, str) or not 0 < len(session) <= 256
            or not re.fullmatch("[0-9a-f]{32}", run)
            or type(requests) is not int or not 1 <= requests <= 10**9
            or not isinstance(counters, dict) or counters.keys() - SOURCES.keys() - METRICS
            or any(type(n) is not int or not 0 <= n <= 2**53 for n in counters.values())):
        raise ValueError("Invalid context counters")
    with storage.database() as db:
        db.execute("""INSERT INTO context_profiles VALUES (?,?,?,?,?,?)
                      ON CONFLICT(project,agent,session_hash,run) DO UPDATE SET
                      requests=excluded.requests,counters=excluded.counters
                      WHERE excluded.requests > context_profiles.requests""",
                   (storage.project_id(db, root), "opencode", opencode.fingerprint(session),
                    run, requests, json.dumps(counters)))


def summary(root: Path) -> Counter:
    result = Counter()
    with storage.database() as db:
        for count, counters in db.execute(
                "SELECT requests,counters FROM context_profiles WHERE project=? AND agent='opencode'",
                (storage.project_id(db, root),)):
            result["requests"] += count
            result.update(json.loads(counters))
    return result


def estimate(units: int) -> int:
    # OpenCode v2.4.4 packages/core/src/util/token.ts uses JS string length / 4.
    return (units + 2) // 4


if __name__ == "__main__":
    try:
        if storage.database_path().is_file():
            save(Path.cwd(), json.loads(sys.stdin.read(8192)))
    except (LookupError, TypeError, ValueError, sqlite3.Error, OSError):
        sys.exit(1)
