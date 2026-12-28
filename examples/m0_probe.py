"""Offline M0 demonstration. No configuration, transcript access or model calls."""

import argparse
import json
import sys

ADVICE = "Before editing, identify the smallest check that demonstrates the requested behavior."
MAX_BYTES = 64 * 1024


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "hook"))
    args = parser.parse_args()
    if args.mode == "preflight":
        print(ADVICE)
        return

    raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        return
    try:
        event = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        return
    if not isinstance(event, dict) or event.get("hook_event_name") != "UserPromptSubmit":
        return
    prompt = event.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": ADVICE,
    }}))


if __name__ == "__main__":
    main()
