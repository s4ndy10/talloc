"""Allowlist only usage counters from an explicitly selected OpenCode V2 session."""

import json
import os
import re
import subprocess
from hashlib import sha256
from pathlib import Path

from .usage import Counters, Snapshot


def current_session() -> str | None:
    return os.environ.get("OPENCODE_SESSION_ID")


def diagnostic() -> str:
    try:
        result = subprocess.run(["opencode", "--version"], capture_output=True,
                                text=True, check=True, timeout=5)
        return f"{result.stdout.strip()} (tested: v2.4.4)"
    except (OSError, subprocess.SubprocessError):
        return "unavailable. Install OpenCode V2 to sync sessions."


def fingerprint(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def counters(tokens: dict) -> Counters:
    values = (tokens["input"], tokens["output"], tokens["reasoning"],
              tokens["cache"]["read"], tokens["cache"]["write"])
    if any(type(n) is not int or not 0 <= n < 2**63 for n in values):
        raise ValueError("invalid usage")
    return Counters(*values)


def parse(export: dict, session_id: str, root: Path) -> Snapshot:
    info = export["info"]
    directory = Path(info["location"]["directory"])
    if (not session_id or info["id"] != session_id or not directory.is_absolute()
            or directory.resolve(strict=True) != root.resolve(strict=True)
            or info.get("fork") or info.get("parentID")):
        raise ValueError("unsupported session")
    seen = {}
    for message in export["messages"]:
        if message["type"] in ("location-switched", "compaction"):
            raise ValueError("unsupported history")
        if message["type"] != "assistant":
            continue
        key = message["id"]
        if not isinstance(key, str) or not key or not message.get("finish"):
            raise ValueError("incomplete message")
        row = counters(message["tokens"])
        if seen.setdefault(fingerprint(key), row) != row:
            raise ValueError("conflicting usage")
    if not seen:
        raise ValueError("no assistant evidence")
    return Snapshot("opencode", fingerprint(session_id), counters(info["tokens"]), seen)


def fetch(session_id: str, root: Path) -> Snapshot:
    if not re.fullmatch(r"ses[a-zA-Z0-9_-]{1,128}", session_id):
        raise ValueError("Supply a valid OpenCode session ID.")
    try:
        result = subprocess.run(
            ["opencode", "api", "get", f"/api/experimental/session/{session_id}/export"],
            cwd=root, capture_output=True, timeout=30, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        raise ValueError("OpenCode export failed. Check the session ID and run 'talloc doctor'.") from None
    try:
        return parse(json.loads(result.stdout)["data"], session_id, root)
    except (LookupError, TypeError, ValueError, OSError, AttributeError, RecursionError):
        raise ValueError("Incomplete, unsupported or out-of-project OpenCode export.") from None
