"""Reduce one consented OpenCode V2 export to anonymous numeric evidence."""

import json
import os
from pathlib import Path
import sys


def counters(tokens):
    values = [tokens["input"], tokens["output"], tokens["reasoning"],
              tokens["cache"]["read"], tokens["cache"]["write"]]
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError("invalid usage")
    return values


def snapshot(export, session_id, root):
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
        if seen.setdefault(key, row) != row:
            raise ValueError("conflicting usage")
    if not seen:
        raise ValueError("no assistant evidence")
    return {"session": counters(info["tokens"]), "messages": list(seen.values())}


def difference(sample):
    return [total - sum(column) for total, column in
            zip(sample["session"], zip(*sample["messages"], strict=True), strict=True)]


if __name__ == "__main__":
    try:
        sample = snapshot(json.load(sys.stdin)["data"], os.environ["OPENCODE_SESSION_ID"],
                          Path.cwd())
    except (KeyError, TypeError, ValueError, OSError, AttributeError, RecursionError):
        sys.exit("Unsupported, incomplete or out-of-scope OpenCode export")
    print(json.dumps(sample))
