# talloc

Build more. Consume less.

A local-first companion for getting more development work out of a coding plan.
The goal is to reduce project cost and token use while preserving the requested
result. The CLI measures usage and can supply relevant project notes automatically.
See the [technical design](DESIGN.md) for the proposed workflow and milestones.

**Local CLI alpha.** Requires Python 3.11+. Tested with OpenCode v2.4.4
on Linux. No model API key needed.

Track progress and release criteria in the [1.0 checklist](RELEASE.md).

OpenCode is the first supported harness. Each adapter handles its own
session detection and export format; `status` reports usage by harness.
Other agents need verified adapters before automatic integration is possible.

## Quick start

Install once from this checkout with [uv](https://docs.astral.sh/uv/): `uv tool install .`.
In your project directory, run:

```sh
talloc init
```

Review the preview and press Enter. Continue prompting OpenCode as usual.
Talloc scans the project, builds local memory and sets up background tracking.
Use `talloc status` for analytics or `talloc disable` to remove the plugins.
If OpenCode isn't detected, setup builds local memory only.

### Project discovery

Discovery starts at the nearest Git worktree root, or the current directory
outside Git. Empty projects are supported. Discovery indexes relative
paths without reading source code. `init` and `status` show detected technologies
across the worktree, including nested packages and development tools. These are
signals, not proof of the runtime or preferred package manager.

Stack detection uses filenames and up to 64 eligible `package.json`,
`pyproject.toml` and `requirements.txt` files (256 KiB each), shallowest first.
It stores known labels and one evidence path per label, not manifest contents.
Background tree refreshes also detect dependency changes. Nothing is executed.

- Nested `.gitignore` files apply relative to their directory, even without
  Git installed. Rules apply to tracked paths too. Git's global excludes
  and `.git/info/exclude` are not consulted.
- To exclude more paths, add Git-style patterns to `.tallocignore` at the
  project root, for example `private/` or `**/fixtures/*.json`. Exceptions
  in this file cannot override Git exclusions or built-in safeguards.
- Discovery skips symlinks, nested repositories, special files, common
  dependency and build directories, and likely secrets such as `.env`
  and private keys. Filename filtering cannot identify every secret.
  Custom documents must also pass discovery.
- A pruned directory counts as one skipped entry. A scan stops at 100,000
  examined entries or 64 directory levels. Unreadable, invalid or oversized
  (over 128 KiB) rule files exclude their subtree. `init` reports partial scans.

### OpenCode setup

Keep the generated `.opencode/plugins/talloc.js` and `talloc-memory.js`
out of Git. They contain machine-specific paths.
OpenCode loads project plugins automatically; use `/reload` if needed.
`uv run talloc disable` removes the unmodified plugins and keeps your data.

### Project memory

Setup includes eligible root-level README.md, DESIGN.md, AGENTS.md, CLAUDE.md,
ARCHITECTURE.md and CONTRIBUTING.md. To add custom documents:

```sh
talloc init --memory docs/decisions.md
```

Repeat `--memory` for additional `.md`, `.txt` or `.rst` files. Review the
preview: relevant paths or excerpts can reach your configured coding model.
Credential detection is best effort. Documents must be UTF-8 and at most 512 KiB.

Prompt OpenCode normally. On a keyword match, talloc can include one quoted
reference or matching file path (up to 640 UTF-8 bytes plus framing).
Generic requests and tied matches are skipped. Talloc also skips common
explicit overrides like `Set the preview theme to "dark"`, limits hints to
named documents when detected, and budgets less space for weaker matches.
Direct questions like
“What's our tech stack?” can receive a short list of rechecked labels.
For a package manager question, conflicting lockfile signals suppress the hint.
Retrieval runs locally without a model call. Included text consumes input
tokens. Two [small local suites](experiments/README.md#intervention-policy-results)
used about 5% fewer tokens than the same agent alone after tuning the policy.
Real-world savings remain unverified.

**Memory updates as you work.** Before a supported prompt, talloc checks the
approved documents and reindexes changed text. A new project can start empty:
standard root documents (such as `README.md` or `design.md`) are picked up
when created. Other documents require `--memory` before their text is used.
The background collector checks the file tree after a successful usage sync
and updates added, renamed and deleted paths. This is event-driven: there's
no daemon watching your files while OpenCode is idle.

Deleted, ignored, unsafe or stale sources are excluded from retrieval.
`talloc disable --forget-memory` removes both plugins and clears the index.
Existing installations retain their previous document approvals; rerun
`talloc init` once to approve future standard root documents.

### Large repeated reads

OpenCode still runs every read. When it would send the same input and
identical plain-text result again, talloc keeps the first result in full
and replaces the repeat with a short reference to that tool call. This only
affects outgoing context. The original read remains in the session export.
It skips small results (under 4,096 JavaScript string units), errors, media
and changed content. The check uses only the current request and stops at
2,048 messages or a four-million-unit inspection budget. Rerun `talloc init`
once to upgrade a previous managed plugin.

### Repeated tool failures

When OpenCode makes three consecutive identical tool calls with the same
structured error in one turn, talloc adds a short suggestion to the next
model request, at most once per turn. The agent decides whether to retry.
Parallel calls, different inputs and ordinary text output (including failing
test logs) do not trigger it. No extra model request is made. Talloc does
not store tool inputs or errors. Rerun `talloc init` once to update an
older managed memory plugin; locally modified plugins are left untouched.

### Tracking and storage

`talloc status` ranks the text observed in OpenCode context hooks by
estimated token volume. It separates reads, searches, terminal, test and
build results, conversation history, tool inputs and talloc's own hints.
Look for large recurring sources to investigate. High volume alone does
not mean the output was unnecessary.

These are **text estimates**, separate from OpenCode's usage counters.
They count replayed history each time it appears, including errors and
references. They exclude tool schemas, hidden provider framing and non-text
media. Only numeric profile data and hashed or random identifiers are stored.
See [profiling scope](docs/opencode.md#context-profiling). After upgrading
an older installation, run `talloc init` once to update the managed plugin.

The observer refreshes active sessions, including earlier turns, without
scanning unrelated sessions. `status` reads SQLite offline.
Session totals already include any unattributed usage. The observer does
not edit prompts or make model calls.

The database at `$XDG_DATA_HOME/talloc/usage.sqlite3` (default
`~/.local/share/talloc/usage.sqlite3`) stores project roots, registration
timestamps, project memory, hashed identifiers and numeric counters. Raw transcripts are
discarded. The first adapter requires sessions started at the registered
root and rejects moved, forked, compacted, child or incomplete histories.

### Development

Run `uv run pytest -q` for the offline tests.

See the [paired local token benchmark](experiments/README.md) and
[repeated-read scale check](experiments/README.md#repeated-read-scale-check).
The development target is at least 10% and 1,000 tokens saved per six-task
suite, with no lost baseline successes.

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
