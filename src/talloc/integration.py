"""Install the OpenCode observer without editing shared settings."""

import hashlib
import json
import sys
import tempfile
from pathlib import Path

from .storage import database_path


def plugin_path(root: Path, memory: bool = False) -> Path:
    return root / ".opencode" / "plugins" / ("talloc-memory.js" if memory else "talloc.js")


def settings_json(root: Path) -> str:
    settings = {"root": str(root), "python": sys.executable,
                "dataHome": str(database_path().parent.parent)}
    return json.dumps(settings)


def render(root: Path, memory: bool = False) -> bytes:
    template = Path(__file__).with_name("opencode_memory.js" if memory else "opencode_plugin.js").read_text()
    return template.replace("TALLOC_SETTINGS", settings_json(root)).encode()


def check(root: Path, memory: bool) -> bool:
    """Return whether an exact, previously generated plugin needs upgrading."""
    path = plugin_path(root, memory)
    if any(p.is_symlink() for p in (path, path.parent, path.parent.parent)):
        raise ValueError("Refusing to follow a symlink in the OpenCode plugin path.")
    if not path.exists():
        return False
    if path.is_file():
        content = path.read_bytes()
        if content == render(root, memory):
            return False
        settings = settings_json(root).encode()
        if memory and settings in content:
            template = content.replace(settings, b"TALLOC_SETTINGS", 1)
            if hashlib.sha256(template).hexdigest() in {
                "51f612456c065ba99c4ba4d06ce0afe94bdb32708aa5bc1a0b92e94bbeb7fce2",
                "e40f3fe5ed0df859c785f65df931a2c7fac070ad8f5eaddd0cd7ca6c1f9d65fc",
                "38cfd13d5e3311b448da69f26017608fc988c3fac70e45a070ac661ed1be2117",
                "0154ff26e23688a20bc867cf52ebe10ee1ab53558630d50cbb206d6c301812e8",
                "97e7c559055539fabfcd12f210ba456bbd8060edb95f8c16ff3eebe069363508",
                "edf0fb26410ecc62051ecc1cedc795263297d5cf39118a7bdb24213bc12f3662",
                "ec40d80e5dd8bb1478a21fbd87ac7ea0295bad735c49e899fbf1f981b9b48252",
            }:
                return True
    raise ValueError("Different plugin found. Left it untouched: " + str(path))


def configure(root: Path, *, enable: bool, memory: bool = False) -> str:
    upgrade = check(root, memory)
    path = plugin_path(root, memory)
    label = "OpenCode memory" if memory else "OpenCode observer"
    if path.exists():
        if enable and upgrade:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                stream.write(render(root, memory))
            Path(stream.name).replace(path)
            return f"{label} updated."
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
