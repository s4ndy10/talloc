"""Command-line interface for talloc."""

import sqlite3
import shutil
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from . import adapters, integration, memory, profile, storage
from .discovery import scanner

app = typer.Typer(no_args_is_help=True, add_completion=False,
                  pretty_exceptions_show_locals=False)
console = Console(markup=False, highlight=False)


def project_root() -> Path:
    cwd = Path.cwd().resolve()
    return next((p for p in (cwd, *cwd.parents) if (p / ".git").exists()), cwd)


@app.callback(invoke_without_command=True)
def main(version_flag: bool = typer.Option(False, "--version", is_eager=True)):
    """Run talloc init once, then work in your coding agent as usual."""
    if version_flag:
        console.print(f"talloc {version('talloc-ai')}")
        raise typer.Exit()


@app.command(hidden=True)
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


@app.command(hidden=True)
def scan(files: bool = typer.Option(False, "--files", help="List included project-relative paths.")):
    """Preview discovery without registering, indexing or writing files."""
    root = project_root()
    console.print(f"Project: {root}")
    result = preview(root, files)
    if result.errors or result.truncated:
        raise typer.Exit(1)


@app.command()
def init(yes: bool = typer.Option(False, "--yes", "-y", help="Confirm listed actions."),
         notes: list[str] = typer.Option([], "--memory", help="Add a project document (.md, .txt, .rst). Repeat to add more."),
         auto_sync: bool | None = typer.Option(None, "--auto-sync/--no-auto-sync", hidden=True)):
    """Build local project memory and enable background monitoring."""
    root = project_root()
    console.print(f"Project: {root}")
    result = preview(root)
    paths = {item.path for item in result.files}
    if auto_sync is None:
        auto_sync = bool(shutil.which("opencode"))
    with local_errors():
        documents = memory.sources(root, paths, notes)
        if auto_sync:
            integration.check(root, False)
            integration.check(root, True)
    console.print("Local memory: file paths and technologies from dependency files.")
    if documents:
        console.print("Documents: " + ", ".join(documents))
    if auto_sync:
        console.print("Install local OpenCode plugins to reduce repeated context and track usage "
                      "(including earlier turns in active sessions).")
        console.print("Memory updates automatically, including new root README.md, DESIGN.md, "
                      "AGENTS.md, CLAUDE.md, ARCHITECTURE.md and CONTRIBUTING.md.")
        console.print("Your model may receive relevant paths and excerpts.")
    else:
        console.print("Local memory only. No monitoring plugin will be installed.")
    if not yes:
        typer.confirm("Set up talloc?", default=True, abort=True)
    skipped = []
    with local_errors():
        storage.register(root)
        memory.index(root, documents, paths=paths, skipped=skipped)
        if auto_sync:
            integration.configure(root, enable=True)
            integration.configure(root, enable=True, memory=True)
    if skipped:
        console.print("Skipped unsafe, unreadable or unsupported documents: " + ", ".join(skipped))
    if auto_sync:
        console.print("Ready. Use OpenCode as usual.")
    else:
        console.print("Local memory ready. To connect OpenCode, run talloc init with OpenCode on PATH.")


@app.command()
def disable(forget_memory: bool = typer.Option(False, "--forget-memory", help="Clear this project's indexed passages.")):
    """Remove managed OpenCode plugins without deleting usage."""
    with local_errors():
        console.print(integration.configure(project_root(), enable=False, memory=True))
        console.print(integration.configure(project_root(), enable=False))
        if forget_memory:
            memory.index(project_root(), [])
            console.print("Cleared indexed project memory.")


@app.command(hidden=True)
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
    """Show detected technologies and usage for this project."""
    root = project_root()
    with local_errors():
        summaries = storage.summaries(root)
        context = profile.summary(root)
        console.print(f"Project: {root}")
        show_stack(root)
    if not summaries:
        console.print("No sessions recorded yet. Token usage is unknown.")
    for agent, (sessions, messages) in summaries.items():
        show_usage(agent, sessions, messages)
    if context:
        show_profile(context)


def show_profile(context):
    table = Table(f"OpenCode context · hook calls: {context['requests']}", "Est. tokens", "Share")
    total = sum(context[key] for key in profile.SOURCES)
    for key in sorted(profile.SOURCES, key=lambda k: context[k], reverse=True):
        if context[key]:
            table.add_row(profile.SOURCES[key], f"{profile.estimate(context[key]):,}",
                          f"{context[key] / total:.1%}")
    if total:
        console.print(table)
    if context["large"]:
        console.print(f"Large tool results (4,096+ chars): ~{profile.estimate(context['large']):,} "
                      "tokens included above")
    console.print(f"Tool errors in context: {context['errors']:,} · "
                  f"~{profile.estimate(context['error_text']):,} error tokens · "
                  f"Repeated failures: {context['retries']:,} · "
                  f"Unsupported parts: {context['unsupported']:,}")
    if context["references"]:
        console.print(f"Repeat read references: {context['references']:,} · "
                      f"~{profile.estimate(context['removed']):,} input tokens omitted")
    if context["pass_lines"]:
        console.print(f"Passing test lines folded: {context['pass_lines']:,} · "
                      f"~{profile.estimate(context['test_removed']):,} input tokens omitted")
    if context["shell_references"]:
        console.print(f"Repeated terminal results: {context['shell_references']:,} · "
                      f"~{profile.estimate(context['shell_removed']):,} input tokens omitted")
    if context["search_matches"]:
        console.print(f"Repeated search matches: {context['search_matches']:,} · "
                      f"~{profile.estimate(context['search_removed']):,} input tokens omitted")
    console.print("Text estimates (4 characters/token), including replayed history. "
                  "Not billed usage or verified savings.")


def show_stack(root: Path):
    labels = memory.technologies(root)
    if labels:
        console.print("Detected stack: " + ", ".join(labels))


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
