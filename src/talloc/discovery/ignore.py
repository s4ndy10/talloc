"""Directory-scoped Git rules with non-overridable discovery exclusions."""

import os
import re
import stat
from dataclasses import dataclass

from pathspec import GitIgnoreSpec


SKIP_DIRS = frozenset("""
    .git .hg .svn .idea .vscode .talloc .ssh .aws .gnupg .kube .terraform
    node_modules bower_components vendor .pnpm-store .yarn .venv venv __pycache__
    .tox .nox .pytest_cache .mypy_cache .ruff_cache .cache .gradle .dart_tool
    build dist target coverage htmlcov .next .nuxt .output .svelte-kit .turbo
    .parcel-cache .angular .bundle .eggs .secret .secrets secrets .credentials
""".split())
SKIP_FILES = frozenset("""
    .git .ds_store thumbs.db .netrc .npmrc .pypirc .envrc .git-credentials
    .htpasswd id_rsa id_dsa id_ecdsa id_ed25519 kubeconfig .coverage
""".split())
SKIP_SUFFIXES = (
    ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".gpg", ".kdbx",
    ".tfstate", ".tfstate.backup", ".log", ".sqlite", ".sqlite3", ".db",
    ".pyc", ".class", ".jar", ".o", ".a", ".so", ".dylib", ".dll", ".exe",
    ".min.js", ".min.css", ".map", ".wasm", ".zip", ".tar", ".gz", ".7z",
)
PRIVATE = re.compile(r"(^|[._-])(?:credentials?|secrets?|service[-_]?account)(?:[._-]|$)")
MAX_RULE_BYTES = 128 * 1024


def excluded(name: str, directory: bool) -> bool:
    """Check the basename before considering any project-supplied exceptions."""
    if not name.isprintable():
        return True
    name = name.casefold()
    if name == ".env" or name.startswith(".env.") or name.endswith(".env"):
        return True
    if directory:
        return name in SKIP_DIRS or name.endswith(".egg-info")
    return name in SKIP_FILES or name.endswith(SKIP_SUFFIXES) or bool(PRIVATE.search(name))


def load(directory_fd: int, filename: str) -> GitIgnoreSpec | None:
    """Only open regular rule files in the directory being walked."""
    try:
        info = os.stat(filename, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Unsafe ignore file")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(filename, flags, dir_fd=directory_fd), "rb") as stream:
        data = stream.read(MAX_RULE_BYTES + 1)
    if len(data) > MAX_RULE_BYTES:
        raise ValueError("Oversized ignore file")
    try:
        return GitIgnoreSpec.from_lines(data.decode("utf-8-sig").splitlines())
    except (re.error, OverflowError, RecursionError) as exc:
        raise ValueError("Invalid ignore pattern") from exc


@dataclass(frozen=True)
class Rules:
    # Nearest .gitignore wins. Patterns are relative to its containing directory.
    layers: tuple[tuple[str, GitIgnoreSpec], ...] = ()
    custom: GitIgnoreSpec | None = None

    def enter(self, directory_fd: int, prefix: str) -> "Rules":
        spec = load(directory_fd, ".gitignore")
        custom = load(directory_fd, ".tallocignore") if not prefix else self.custom
        layers = ((prefix, spec), *self.layers) if spec else self.layers
        return Rules(layers, custom)

    def ignores(self, relative: str, directory: bool) -> bool:
        if relative in (".opencode/plugins/talloc.js", ".opencode/plugins/talloc-memory.js"):
            return True
        if excluded(relative.rsplit("/", 1)[-1], directory):
            return True
        path = relative + "/" if directory else relative
        if self.custom and self.custom.match_file(path):
            return True
        for prefix, spec in self.layers:
            match = spec.check_file(path[len(prefix):]).include
            if match is not None:
                return match
        return False
