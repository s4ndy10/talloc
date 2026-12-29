"""Private stdin entry point for the local OpenCode observer."""

import json
import sqlite3
import sys
from pathlib import Path

from . import memory, opencode, storage


def main() -> int:
    try:
        root = Path.cwd().resolve()
        data = json.load(sys.stdin)
        sample = opencode.parse(data, data["info"]["id"], root)
        if not storage.database_path().is_file():
            return 1
        storage.save(root, sample)
        # Commit accounting first. Discovery is best effort and runs off the prompt path.
        memory.refresh(root, tree=True)
        return 0
    except (OSError, sqlite3.Error, LookupError, ValueError, TypeError, AttributeError, RecursionError):
        return 1


if __name__ == "__main__":
    sys.exit(main())
