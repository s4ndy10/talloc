"""Command-line interface for talloc."""

import sqlite3
import shutil
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from . import adapters, integration, memory, storage
from .discovery import scanner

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
    for adapter in adapters.registry.values():
        console.print(f"{adapter.name}: {adapter.diagnostic()}")


@contextmanager
def local_errors():
    try:
        yield
    except (LookupError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None
    except (OSError, sqlite3.Error):
        typer.echo("Cannot access the local database. Check permissions and schema version.", err=True)
        raise typer.Exit(1) from None


def preview(root: Path, files: bool = False) -> scanner.Scan:
    try:
        result = scanner.scan(root)
    except OSError:
        typer.echo("Cannot open the project directory.", err=True)
        raise typer.Exit(1) from None
    console.print(f"Files: {len(result.files):,} · Directories: {result.directories:,} · "
                  f"Skipped: {result.skipped:,}")
    if result.errors:
        console.print(f"Partial scan: {result.errors} inaccessible entries or invalid ignore files.")
    if result.truncated:
        console.print("Partial scan: entry or depth limit reached.")
    if files:
        for item in result.files:
            typer.echo(item.path)
    return result


@app.command()
def scan(files: bool = typer.Option(False, "--files", help="List included project-relative paths.")):
    """Preview discovery without registering, indexing or writing files."""
    root = project_root()
    console.print(f"Project: {root}")
    result = preview(root, files)
    if result.errors or result.truncated:
        raise typer.Exit(1)


@app.command()
def init(yes: bool = typer.Option(False, "--yes", "-y", help="Confirm listed actions."),
         notes: list[str] = typer.Option([], "--memory", help="Approve a Markdown file for automatic context. Repeat for each source."),
         auto_sync: bool | None = typer.Option(None, "--auto-sync/--no-auto-sync",
                                              help="Install the OpenCode usage observer.")):
    """Register the current worktree locally."""
    root = project_root()
    console.print(f"Project: {root}\nStorage: {storage.database_path()}")
    preview(root)
    if notes:
        console.print(f"Memory plugin: {integration.plugin_path(root, True)}")
        console.print("Replace the local memory index with: " + ", ".join(notes))
        console.print("Relevant excerpts may be sent to your configured OpenCode model with your prompt.")
        if auto_sync is None:
            auto_sync = True
    if auto_sync or (auto_sync is None and not yes and shutil.which("opencode")):
        console.print(f"OpenCode plugin: {integration.plugin_path(root)}")
        console.print("Automatically sync local usage for active project sessions, including earlier turns.")
        if auto_sync is None:
            auto_sync = typer.confirm("Install this observer?", default=True)
    if not yes:
        typer.confirm("Register and install?" if auto_sync or notes else "Register this project?", abort=True)
    with local_errors():
        created = storage.register(root)
        if notes:
            count = memory.index(root, notes)
            console.print(f"Indexed {count} passages.")
            console.print(integration.configure(root, enable=True, memory=True))
        if auto_sync:
            console.print(integration.configure(root, enable=True))
    console.print("Registered." if created else "Already registered.")
    console.print("Next: talloc status" if auto_sync else "Next: talloc sync --session <session-id>")


@app.command()
def disable(forget_memory: bool = typer.Option(False, "--forget-memory", help="Clear this project's indexed passages.")):
    """Remove managed OpenCode plugins without deleting usage."""
    with local_errors():
        console.print(integration.configure(project_root(), enable=False, memory=True))
        console.print(integration.configure(project_root(), enable=False))
        if forget_memory:
            memory.index(project_root(), [])
            console.print("Cleared indexed project memory.")


@app.command()
def sync(session: str = typer.Option("", "--session", "-s", help="Defaults to the active session."),
         agent: str = typer.Option("", "--agent", help="Override harness detection.")):
    """Import counters for one session. Discard transcript content."""
    root = project_root()
    with local_errors():
        if not storage.database_path().exists():
            raise LookupError("Run 'talloc init' in this project first.")
        with storage.database() as db:
            storage.project_id(db, root)
        key, selected = adapters.select(agent, session)
        adapter = adapters.registry[key]
        sample = adapter.fetch(selected, root)
        if sample.agent != key:
            raise ValueError("Unexpected session source.")
        added = storage.save(root, sample)
    console.print(f"Synced {adapter.name}: {added} new assistant messages. Run 'talloc status'.")


@app.command()
def status():
    """Show usage stored for this project."""
    root = project_root()
    with local_errors():
        summaries = storage.summaries(root)
    console.print(f"Project: {root}")
    if not summaries:
        console.print("No sessions imported. Token usage is unknown. Run 'talloc sync'.")
        return
    for agent, (sessions, messages) in summaries.items():
        show_usage(agent, sessions, messages)


def show_usage(agent, sessions, messages):
    label = adapters.registry[agent].name if agent in adapters.registry else agent
    console.print(f"{label} sessions: {sessions[0]} · Assistant messages: {messages[0]}")
    table = Table("Tokens")
    for name in ("Session total", "Assistant", "Difference"):
        table.add_column(name, justify="right")
    labels = ("Input", "Output", "Reasoning", "Cache read", "Cache write")
    gaps = []
    for label, total, attributed in zip(labels, sessions[1:], messages[1:], strict=True):
        gap = total - attributed
        gaps.append(gap)
        table.add_row(label, f"{total:,}", f"{attributed:,}", f"{gap:,}")
    console.print(table)
    if min(gaps) < 0:
        console.print("Mismatch: assistant usage exceeds session usage. Retry after the session settles.")
    elif any(gaps):
        console.print("Unattributed usage is included in session totals. Its source is unknown.")
