"""Install the OpenCode observer without editing shared settings."""

import json
import sys
from pathlib import Path

from .storage import database_path


def plugin_path(root: Path, memory: bool = False) -> Path:
    return root / ".opencode" / "plugins" / ("talloc-memory.js" if memory else "talloc.js")


def render(root: Path, memory: bool = False) -> bytes:
    settings = {"root": str(root), "python": sys.executable,
                "dataHome": str(database_path().parent.parent)}
    template = Path(__file__).with_name("opencode_memory.js" if memory else "opencode_plugin.js").read_text()
    return template.replace("TALLOC_SETTINGS", json.dumps(settings)).encode()


def check(root: Path, memory: bool) -> None:
    path = plugin_path(root, memory)
    if any(p.is_symlink() for p in (path, path.parent, path.parent.parent)):
        raise ValueError("Refusing to follow a symlink in the OpenCode plugin path.")
    if path.exists() and (not path.is_file() or path.read_bytes() != render(root, memory)):
        raise ValueError("Different plugin found. Left it untouched: " + str(path))


def configure(root: Path, *, enable: bool, memory: bool = False) -> str:
    check(root, memory)
    path = plugin_path(root, memory)
    label = "OpenCode memory" if memory else "OpenCode observer"
    if path.exists():
        if enable:
            return f"{label} already installed."
        path.unlink()
        return f"{label} removed. Stored data retained."
    if not enable:
        return f"{label} not installed."
    content = render(root, memory)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as plugin:
        plugin.write(content)
    return f"Installed {label}. Keep this machine-specific file out of Git."
