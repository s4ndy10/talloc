"""Install the OpenCode observer without editing shared settings."""

import json
import sys
from pathlib import Path

from .storage import database_path


def plugin_path(root: Path) -> Path:
    return root / ".opencode" / "plugins" / "talloc.js"


def render(root: Path) -> bytes:
    settings = {"root": str(root), "python": sys.executable,
                "dataHome": str(database_path().parent.parent)}
    template = Path(__file__).with_name("opencode_plugin.js").read_text()
    return template.replace("TALLOC_SETTINGS", json.dumps(settings)).encode()


def configure(root: Path, *, enable: bool) -> str:
    path = plugin_path(root)
    if any(p.is_symlink() for p in (path, path.parent, path.parent.parent)):
        raise ValueError("Refusing to follow a symlink in the OpenCode plugin path.")
    content = render(root)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise ValueError("Different plugin found. Left it untouched: " + str(path))
        if enable:
            return "OpenCode observer already installed."
        path.unlink()
        return "OpenCode observer removed. Stored usage retained."
    if not enable:
        return "OpenCode observer not installed."
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as plugin:
        plugin.write(content)
    return "Installed OpenCode observer. Keep this machine-specific file out of Git."
