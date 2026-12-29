"""Bounded stack discovery. Retain one evidence path per known label."""

import json
import os
import re
import stat
import tomllib
from pathlib import Path

from . import scanner

LANGUAGES = {
    "py": "Python", "js": "JavaScript", "jsx": "JavaScript", "mjs": "JavaScript",
    "ts": "TypeScript", "tsx": "TypeScript", "rs": "Rust", "go": "Go",
    "java": "Java", "kt": "Kotlin", "rb": "Ruby", "php": "PHP", "cs": "C#",
    "c": "C", "cpp": "C++", "swift": "Swift", "dart": "Dart", "scala": "Scala",
    "vue": "Vue", "svelte": "Svelte",
}
MARKERS = {
    "pyproject.toml": "Python", "requirements.txt": "Python", "uv.lock": "uv",
    "poetry.lock": "Poetry", "package-lock.json": "npm", "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "Yarn", "bun.lock": "Bun", "bun.lockb": "Bun", "tsconfig.json": "TypeScript",
    "Cargo.toml": "Rust", "go.mod": "Go", "Gemfile": "Ruby", "composer.json": "PHP",
    "pom.xml": "Maven", "build.gradle": "Gradle", "build.gradle.kts": "Gradle",
    "Dockerfile": "Docker", "compose.yaml": "Docker Compose", "docker-compose.yml": "Docker Compose",
    "pubspec.yaml": "Dart", "Package.swift": "Swift", "CMakeLists.txt": "CMake",
}
JS = {"react": "React", "next": "Next.js", "vue": "Vue", "nuxt": "Nuxt",
      "@angular/core": "Angular", "svelte": "Svelte", "express": "Express",
      "vite": "Vite", "vitest": "Vitest", "jest": "Jest", "typescript": "TypeScript",
      "tailwindcss": "Tailwind CSS", "@playwright/test": "Playwright"}
PY = {"django": "Django", "fastapi": "FastAPI", "flask": "Flask", "pytest": "pytest",
      "typer": "Typer", "sqlalchemy": "SQLAlchemy", "pydantic": "Pydantic"}
FRAMEWORKS = {"React", "Next.js", "Vue", "Nuxt", "Angular", "Svelte", "Express",
              "Django", "FastAPI", "Flask", "Typer"}
MANIFESTS = {"package.json", "pyproject.toml", "requirements.txt"}
LIMIT = 256 * 1024


def dependencies(name: str, text: str) -> set[str]:
    if name == "package.json":
        data = json.loads(text)
        if not isinstance(data, dict):
            return set()
        return {JS[key] for group in ("dependencies", "devDependencies")
                if isinstance(data.get(group), dict) for key in data[group] if key in JS}
    if name == "requirements.txt":
        groups = [text.splitlines()]
    else:
        data = tomllib.loads(text)
        project = data.get("project", {})
        if not isinstance(project, dict):
            return set()
        groups = [project.get("dependencies", [])]
        for section in (project.get("optional-dependencies"), data.get("dependency-groups")):
            if isinstance(section, dict):
                groups.extend(section.values())
    labels = set()
    for group in groups:
        if isinstance(group, list):
            for item in group:
                if isinstance(item, str) and (match := re.match(r"\s*([\w.-]+)", item)):
                    key = match[1].lower()
                    if key in PY:
                        labels.add(PY[key])
    return labels


def manifest(root: Path, path: str) -> set[str]:
    if not scanner.eligible(root, path):
        return set()
    try:
        fd = os.open(root, scanner.DIR_FLAGS)
        try:
            *parents, name = Path(path).parts
            for part in parents:
                child = os.open(part, scanner.DIR_FLAGS, dir_fd=fd)
                os.close(fd)
                fd = child
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as stream:
                info = os.fstat(stream.fileno())
                if stat.S_ISREG(info.st_mode) and info.st_size <= LIMIT:
                    raw = stream.read(LIMIT + 1)
                    if len(raw) <= LIMIT:
                        return dependencies(name, raw.decode("utf-8-sig"))
        finally:
            os.close(fd)
    except (OSError, ValueError, RecursionError, OverflowError):
        pass
    return set()


def detect(root: Path, paths: set[str]) -> dict[str, str]:
    evidence = {}
    budget = 64
    for path in sorted(paths, key=lambda p: (p.count("/"), p)):
        if path in {".opencode/plugins/talloc.js", ".opencode/plugins/talloc-memory.js"}:
            continue
        name = path.rsplit("/", 1)[-1]
        label = MARKERS.get(name) or LANGUAGES.get(name.rpartition(".")[2].lower() if "." in name else "")
        if label:
            evidence.setdefault(label, path)
        if budget and name in MANIFESTS:
            budget -= 1
            for label in manifest(root, path):
                evidence.setdefault(label, path)
    return dict(sorted(evidence.items()))
