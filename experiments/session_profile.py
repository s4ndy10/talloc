"""Reduce only the active OpenCode session to numeric tool-output evidence."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path


def category(name, args):
    if name in {"read", "patch"}:
        return name
    if name in {"grep", "glob", "websearch"}:
        return "search"
    if name != "shell":
        return "other"
    command = args.get("command", "").strip()
    if re.match(r"(?:(?:uv run|python3? -m) )?(?:pytest|unittest|vitest|jest|(?:npm|pnpm|yarn|bun|cargo|go) (?:run )?test)\b", command):
        return "test"
    if re.match(r"(?:make|cmake|(?:npm|pnpm|yarn|bun|cargo|go|uv) (?:run )?build)\b", command):
        return "build"
    return "shell"


def overlap(text, previous, count, call_id):
    """Model a reference only to a contiguous span in one earlier result."""
    spans = []
    run = []
    last = origin = None

    def finish():
        if len(run) >= 8:
            marker = f"[talloc: unchanged lines {last - len(run) + 1}-{last}; see earlier read {origin}]\n"
            spans.append((count("".join(run)), count(marker)))

    for line in text.splitlines(keepends=True):
        match = re.match(r"^(\d{1,10}): ", line)
        if not match:
            finish()
            run = []
            continue
        number = int(match[1])
        old, prior = previous.get(number, (None, None))
        same = old == line and prior != call_id
        if not same or last is None or number != last + 1 or origin != prior:
            finish()
            run = []
        if same:
            origin = prior
            run.append(line)
        else:
            previous[number] = (line, call_id)
        last = number
    finish()
    return spans


def summarize(data, session, root, count):
    info = data["info"]
    directory = Path(info["location"]["directory"])
    if (not session or info["id"] != session or not directory.is_absolute()
            or directory.resolve(strict=True) != root or info.get("fork") or info.get("parentID")
            or any(m["type"] == "location-switched" for m in data["messages"])):
        raise ValueError("Unsupported session")
    stats = defaultdict(Counter)
    seen = {}
    lines = defaultdict(dict)
    totals = Counter()
    for message in data["messages"]:
        if message["type"] == "compaction":
            seen.clear()
            lines.clear()
            totals["compactions"] += 1
        if message["type"] == "user":
            totals["turns"] += 1
        if message["type"] != "assistant":
            continue
        for part in message.get("content", []):
            if part["type"] != "tool":
                continue
            state = part["state"]
            args = state.get("input")
            if state["status"] not in {"completed", "error"} or not isinstance(args, dict):
                totals["unsupported_calls"] += 1
                continue
            name = part["name"]
            source = category(name, args)
            row = stats[source]
            row["calls"] += 1
            row["input"] += count(json.dumps(args, separators=(",", ":"), ensure_ascii=False))
            parts = state.get("content", [])
            text = "".join(item["text"] for item in parts if item["type"] == "text")
            unsupported = any(item["type"] != "text" for item in parts)
            if unsupported:
                totals["mixed_media"] += 1
            if state["status"] == "error":
                row["errors"] += 1
                text += str(state.get("error", ""))
            size = count(text)
            row["output"] += size
            row["peak"] = max(row["peak"], size)
            if size >= 1000:
                row["large_calls"] += 1
                row["large_output"] += size
            if unsupported or not text or state["status"] != "completed":
                continue
            key = (name, json.dumps(args, sort_keys=True))
            exact = seen.get(key) == text
            seen[key] = text
            if exact:
                row["repeat_calls"] += 1
                row["repeat_output"] += size
            if source == "read" and isinstance(args.get("path"), str):
                spans = overlap(text, lines[args["path"]], count, part["id"])
                if spans and not exact:
                    row["overlap_calls"] += 1
                    row["overlap_output"] += sum(n for n, _ in spans)
                    for n, cost in spans:
                        if n - cost >= 128:
                            row["candidate_spans"] += 1
                            row["candidate_after_markers"] += n - cost
            if source == "test":
                passed = [line for line in text.splitlines(keepends=True)
                          if re.match(r"^\S+::\S+ PASSED(?:\s+\[\s*\d+%\])?\s*$", line)]
                if passed:
                    row["pass_lines"] += len(passed)
                    row["pass_output"] += count("".join(passed))
    return {"coverage": totals, "sources": dict(sorted(stats.items(), key=lambda p: -p[1]["output"]))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, help="Pinned local GGUF tokenizer from benchmark.py")
    parser.add_argument("--fixture", action="store_true", help="Read an isolated SDK fixture from stdin")
    args = parser.parse_args()
    session = os.environ["OPENCODE_SESSION_ID"]
    if not re.fullmatch(r"ses[a-zA-Z0-9_-]{1,128}", session):
        raise ValueError("Invalid session")
    if args.model:
        import llama_cpp
        from benchmark import MODEL
        with args.model.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != MODEL:
                raise ValueError("Unexpected tokenizer")
        tokenizer = llama_cpp.Llama(model_path=str(args.model), vocab_only=True, verbose=False)

        def count(text):
            return len(tokenizer.tokenize(text.encode(), add_bos=False)) if text else 0
    else:
        def count(text):
            return (len(text.encode("utf-16-le")) + 4) // 8
    if args.fixture:
        data = json.load(sys.stdin)
    else:
        response = subprocess.run(["opencode", "api", "get", f"/api/experimental/session/{session}/export"],
                                  timeout=30, capture_output=True, check=True)
        data = json.loads(response.stdout)["data"]
    report = summarize(data, session, Path.cwd().resolve(), count)
    report["units"] = "Qwen token proxy" if args.model else "UTF-16 length / 4"
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, LookupError, AttributeError, OSError, subprocess.SubprocessError):
        sys.exit("Cannot profile the current session; check the active worktree and export support.")
