"""Command-line interface for talloc."""

import sqlite3
import subprocess
from importlib.metadata import version
from pathlib import Path

import typer
from rich.console import Console

app = typer.Typer(no_args_is_help=True, add_completion=False,
                  pretty_exceptions_show_locals=False)
console = Console(markup=False, highlight=False)


def project_root() -> Path:
    cwd = Path.cwd().resolve()
    return next((p for p in (cwd, *cwd.parents) if (p / ".git").exists()), cwd)


@app.callback(invoke_without_command=True)
def main(version_flag: bool = typer.Option(False, "--version", is_eager=True)):
    """Measure coding-agent token usage locally."""
    if version_flag:
        console.print(f"talloc {version('talloc-ai')}")
        raise typer.Exit()


@app.command()
def doctor():
    """Check local prerequisites without reading any sessions."""
    console.print(f"Project: {project_root()}")
    with sqlite3.connect(":memory:") as db:
        try:
            db.execute("CREATE VIRTUAL TABLE probe USING fts5(body)")
            fts = "available"
        except sqlite3.OperationalError:
            fts = "unavailable"
    console.print(f"SQLite: {sqlite3.sqlite_version} (FTS5 {fts})")
    try:
        result = subprocess.run(["opencode", "--version"], capture_output=True,
                                text=True, check=True, timeout=5)
        console.print(f"OpenCode: {result.stdout.strip()} (tested: v2.4.4)")
    except (OSError, subprocess.SubprocessError):
        console.print("OpenCode: unavailable. Install OpenCode V2 to sync sessions.")
