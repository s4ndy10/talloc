# talloc

talloc helps OpenCode use fewer tokens by reusing project information and
avoiding repeated copies of large files. Keep writing prompts as usual.

## Quick start

**Alpha:** Python 3.11+ and [uv](https://docs.astral.sh/uv/). Tested with
OpenCode v2.4.4 on Linux. No extra model API key needed.

Install once from the talloc checkout: `uv tool install .`

In your project directory, run:

```sh
talloc init
```

Review the preview and press Enter. When you see **Ready**, open OpenCode
and start working. If OpenCode was already running, use `/reload` if needed.
If setup reports **Local memory only**, make sure `opencode` is on your
PATH and run `talloc init` again.

That's all for setup. `talloc status` shows usage and `talloc disable`
removes the plugins. Both are optional.

## How it works

### Project discovery

Discovery starts at the nearest Git worktree root, or the current directory
outside Git. Empty projects are supported. Discovery indexes relative
paths without reading source code. `status` shows detected technologies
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

### Repeated and overlapping reads

OpenCode still reads the file. If it reads lines 1–200 and then 100–300,
talloc can replace unchanged lines 100–200 with a short reference. New and
changed lines stay visible. If the earlier text is no longer in the model's
current context, the full requested section goes through.

This only changes outgoing context. The original reads remain in the session
export. Talloc skips small overlaps, errors and media. Rerun `talloc init`
once after upgrading to update an existing managed plugin.

### Overlapping code searches

When OpenCode searches file contents or filenames again, talloc can point
back to repeated matches still visible to the model. It keeps new and
changed matches, file headings, line numbers and notices about incomplete
results. Ask for **all matches** to get the full search output.

### Repeated terminal output

OpenCode runs every command. When a command with the same settings produces
the same long text again, talloc points to the earlier output if it is still
visible to the model. Small results, changed output, background commands
and error notices stay visible. Ask for **full output** to see every copy.
The full session history is preserved.

### Verbose pytest output

For long pytest reports, talloc replaces individual `PASSED` rows with
one count in the model's context. Failures, warnings, tracebacks, skipped
tests, totals and exit status stay visible. The session keeps the full log.
Ask OpenCode for **full output** to keep individual test names visible.
Short, incomplete or unfamiliar reports pass through unchanged.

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

See the [technical design](DESIGN.md) and [1.0 checklist](RELEASE.md).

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
