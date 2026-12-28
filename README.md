# talloc

Build more. Consume less.

A local-first companion for getting more development work out of a coding plan.
The goal is to reduce project cost and token use while preserving the requested
result. The CLI measures usage and can supply relevant project notes automatically.
See the [technical design](DESIGN.md) for the proposed workflow and milestones.

**Local CLI alpha.** Requires Python 3.11+. Tested with OpenCode v2.4.4
on Linux. No model API key needed.

OpenCode is the first supported harness. Each adapter handles its own
session detection and export format; `status` reports usage by harness.
Other agents need verified adapters before automatic integration is possible.

## Quick start

From this checkout with [uv](https://docs.astral.sh/uv/):

```sh
uv sync --locked
uv run talloc doctor
uv run talloc init
# Work in OpenCode as usual, then:
uv run talloc status
```

Accept the OpenCode observer during `init` for automatic usage tracking.
Already registered? Run `uv run talloc init --auto-sync`. The generated
`.opencode/plugins/talloc.js` contains machine-specific paths; keep it local.
OpenCode loads project plugins automatically; use `/reload` if needed.
`uv run talloc disable` removes the unmodified plugins and keeps your data.

### Optional project memory

From the project root, approve one or more reviewed Markdown files:

```sh
uv run talloc init --memory DESIGN.md --memory README.md
```

This replaces the project's local SQLite FTS5 index and installs a separate
`.opencode/plugins/talloc-memory.js` alongside the observer. Keep both generated
plugins out of Git. Only approve documents suitable for sharing with your
OpenCode model. Credential detection is best effort. Files must be inside
the project, at most 512 KiB each, and not symlinks.

Prompt OpenCode normally. On a keyword match, talloc can include one quoted
reference with its file and line number (up to 640 UTF-8 bytes plus framing).
Retrieval runs locally without a model call. Included text consumes input
tokens; net savings have not been measured. Changed sources are skipped until
you rerun `init --memory` with the complete source list. `disable --forget-memory`
removes both plugins and clears the project's indexed passages.

For manual imports, run `uv run talloc sync --session <session-id>` or
`uv run talloc sync` inside a shell with `OPENCODE_SESSION_ID`.
For other projects, install from this checkout with `uv tool install .`,
then run `talloc` in the target repository.

`init` asks before registering the Git worktree root (current directory outside
Git). `sync` reads one full export in memory and adds only new message records.
The observer refreshes active sessions, including earlier turns, without
scanning unrelated sessions. `init -y` alone registers only; add `--auto-sync`
to explicitly request installation. `status` reads SQLite offline.
Session totals already include any unattributed usage. The observer does
not edit prompts or make model calls.

The database at `$XDG_DATA_HOME/talloc/usage.sqlite3` (default
`~/.local/share/talloc/usage.sqlite3`) stores project roots, registration
timestamps, hashed identifiers and numeric counters. Raw transcripts are
discarded. The first adapter requires sessions started at the registered
root and rejects moved, forked, compacted, child or incomplete histories.
If sync fails during an active turn, retry after the response finishes.

Run `uv run pytest -q` for the offline tests.

See [M0 evidence and acceptance checks](docs/opencode.md).
The [controlled accounting experiment](docs/opencode.md#controlled-accounting-experiment--passed)
tests automatic titles with event persistence on and off.

Try the offline usage report and preflight with Python 3.11+ (no agent or API key needed):

```sh
python3 examples/opencode_probe.py --demo
python3 examples/m0_probe.py preflight
python3 -m unittest discover -s tests -v
```

To inspect the current session, run this in an OpenCode shell with
`OPENCODE_SESSION_ID` set, from the talloc root where the session started:

```sh
opencode api get "/api/experimental/session/${OPENCODE_SESSION_ID:?}/export" | python3 examples/opencode_probe.py --report
```

The export is processed in memory. The difference column is session usage
minus assistant usage; it does not establish what caused a gap.
