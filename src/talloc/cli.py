"""Command-line interface for talloc."""

import sqlite3
import subprocess
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path

import typer
from rich.console import Console

from . import storage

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
    console.print(f"Local database: {storage.database_path()}")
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


@contextmanager
def local_errors():
    try:
        yield
    except LookupError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None
    except (OSError, sqlite3.Error):
        typer.echo("Cannot access the local database. Check permissions and schema version.", err=True)
        raise typer.Exit(1) from None


@app.command()
def init(yes: bool = typer.Option(False, "--yes", "-y", help="Confirm registration.")):
    """Register the current worktree locally."""
    root = project_root()
    console.print(f"Project: {root}\nStorage: {storage.database_path()}")
    console.print("Only the project path is registered. No agent settings or history are accessed.")
    if not yes:
        typer.confirm("Register this project?", abort=True)
    with local_errors():
        created = storage.register(root)
    console.print("Registered." if created else "Already registered.")


@app.command()
def status():
    """Show usage stored for this project."""
    root = project_root()
    with local_errors():
        if not storage.database_path().exists():
            raise LookupError("Run 'talloc init' in this project first.")
        with storage.database() as db:
            storage.project_id(db, root)
    console.print(f"Project: {root}")
    console.print("No sessions imported. Token usage is unknown.")
