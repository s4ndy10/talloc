"""Cheap, deterministic gates for optional project context."""

import re

GENERIC = set("""
    project code codebase file files folder directory change changes current existing
    check review look explain show write help tell just now thanks thank again continue
    run running tests test error errors issue problem failing failed working work
""".split())

# A concrete replacement takes precedence over a project's usual default.
VALUE = r"""(?:["'`][^"'`\n]+["'`]|[+-]?\d+(?:\.\d+)?(?:%|[a-z]+)?\b|(?:true|false|null|on|off|enabled|disabled)\b)"""
ASSIGNMENT = re.compile(
    rf"""\b(?:set|change|update|switch|override|configure|replace|make)\b
         [^.!?\n]{{1,120}}?(?:\b(?:to|with|as|at)\s+|[:=]\s*){VALUE}""",
    re.IGNORECASE | re.VERBOSE,
)
SOURCE = re.compile(
    r"""(?<![\w./-])(?:\./)?([\w./-]+\.(?:md|rst|txt|json|ya?ml|toml|ini|csv))\b""",
    re.IGNORECASE,
)


def self_contained(prompt: str) -> bool:
    return bool(ASSIGNMENT.search(prompt))


def requested_sources(prompt: str) -> set[str]:
    """Do not substitute a different document when the user names their evidence."""
    return {s.casefold() for s in SOURCE.findall(prompt)}


def matches_source(path: str, sources: set[str]) -> bool:
    return not sources or path.casefold() in sources or path.rsplit("/", 1)[-1].casefold() in sources


def relevant(words: set[str], evidence: set[str]) -> bool:
    matches = words & evidence
    # Two generic words or a tiny overlap with a broad request are weak signals.
    return bool(matches - GENERIC) and len(matches) >= max(2, (len(words - GENERIC) + 3) // 4)


def stack_question(prompt: str) -> bool:
    return bool(re.fullmatch(
        r"(?:what(?:'s| is| are)?|which|show|list|identify|detect) "
        r"(?:(?:me|the|our|this|project|project's|current|my|tech|technology) )*"
        r"(?:stack|technologies|frameworks|languages|package manager)"
        r"(?: (?:do we use|are we using|does this project use|in this project|here))?[?.!]*",
        " ".join(prompt.casefold().split())))
