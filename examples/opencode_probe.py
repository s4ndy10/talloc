"""Reduce one consented OpenCode V2 export to anonymous numeric evidence."""

import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from talloc.opencode import parse


def snapshot(export, session_id, root):
    result = parse(export, session_id, root)
    return {"session": list(result.totals), "messages": list(map(list, result.messages.values()))}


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
