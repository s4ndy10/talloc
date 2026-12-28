"""Reduce one consented OpenCode V2 export to anonymous numeric evidence."""

import argparse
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


def report(sample):
    labels = ("Input", "Output", "Reasoning", "Cache read", "Cache write")
    gap = difference(sample)
    print(f"OpenCode usage ({len(sample['messages'])} unique assistant messages)")
    print(f"{'Counter':<14}{'Session':>14}{'Assistant':>14}{'Difference':>14}")
    for label, total, delta in zip(labels, sample["session"], gap, strict=True):
        print(f"{label:<14}{total:>14,}{total - delta:>14,}{delta:>14,}")
    if any(n < 0 for n in gap):
        print("Mismatch: assistant usage exceeds the session in at least one counter.")
    elif any(gap):
        print("Unattributed usage: the export does not identify its source.")
    else:
        print("All five counters match.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Report on the saved M0 fixture")
    mode.add_argument("--report", action="store_true", help="Report on a CLI export from stdin")
    args = parser.parse_args()
    try:
        if args.demo:
            fixture = Path(__file__).resolve().parents[1] / "tests/opencode_usage.json"
            sample = json.loads(fixture.read_text())
            print("Saved M0 snapshot (offline)")
        else:
            sample = snapshot(json.load(sys.stdin)["data"], os.environ["OPENCODE_SESSION_ID"],
                              Path.cwd())
        if args.report or args.demo:
            report(sample)
        else:
            print(json.dumps(sample))
    except (KeyError, TypeError, ValueError, OSError, AttributeError, RecursionError):
        sys.exit("Unsupported, incomplete or out-of-scope OpenCode export")
