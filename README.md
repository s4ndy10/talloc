# talloc

Build more. Consume less.

A local-first companion for getting more development work out of a coding plan.
The goal is to reduce project cost and token use while preserving the requested
result. The current CLI measures usage; proactive optimization is planned.
See the [technical design](DESIGN.md) for the proposed workflow and milestones.

**M1 — local CLI alpha.** Requires Python 3.11+. Tested with OpenCode v2.4.4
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
uv run talloc sync --session <session-id>
uv run talloc status
```

Replace `<session-id>` with the OpenCode session ID for this worktree.
Inside an OpenCode shell, `uv run talloc sync` uses `OPENCODE_SESSION_ID`.
For other projects, install from this checkout with `uv tool install .`,
then run `talloc` in the target repository.

`init` asks before registering the Git worktree root (current directory outside
Git). `sync` reads one full export in memory and adds only new message records.
Repeat it to refresh totals. `status` reads the local database offline.
Session totals already include any unattributed usage. Neither hooks nor
background sync are installed.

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
