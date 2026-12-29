# OpenCode V2 — M0

First target: OpenCode 2.4.4 on Linux. The [API](https://opencode.ai/docs/api)
and [OpenAPI schemas](https://opencode.ai/docs/openapi.json) describe experimental
session routes. Recheck them on upgrades.

## Adapter proposal

- `discover`: start with the explicitly selected session only. Match its ID
  and canonical `info.location.directory` to the requested worktree. Reject
  moved, forked or child sessions until attribution is tested.
- `read_events`: use `GET /api/experimental/session/{sessionID}/export` for
  a snapshot. Compare completed assistant messages by ID with `info.tokens`.
  Keep input, output, reasoning and cache read/write separate. Never add
  session summaries to messages. Missing usage is unknown. The log endpoint
  returned only `log.synced` here; incremental replay is unverified.
- `capabilities`: session export is available. The [server plugin guide](https://opencode.ai/docs/build/plugins/server/)
  documents prompt admission and a `context` hook before agent-loop requests,
  including continuations. Test bounded context delivery and failure behavior
  before enabling automatic advice. Tool events, interruption and child
  attribution are outside this probe.
- `preview_install`: no plugin required for manual preflight. Future plugin
  installation requires a reviewed settings diff and consent.

The [Claude Code notes](claude-code.md) and `m0_probe.py hook` describe a
deferred integration. Only `m0_probe.py preflight` is agent-independent.

## Automatic sync integration check

After installing the experiment dependencies below and running `uv sync`,
run from the checkout:

```sh
env -i PATH="$PWD/.venv/bin:$PATH" HOME="$(mktemp -d)" timeout 45 bun --no-install experiments/accounting.mjs --observer
```

The SDK loads the project-local observer installed by `talloc init` in a
temporary project. All eight turns across four sessions reached `status`
without manual sync on v2.4.4. The observer checks the session directory
before reading context, then forwards only identifiers, the project path,
completion markers and counters to the local collector. A failed import
does not block the agent. A missed notification can leave stale totals;
use manual sync to recover a supported history.

## Context profiling

The managed memory plugin measures visible context after talloc's edits.
The `status` table ranks the observed text, not total session usage. It
uses OpenCode v2.4.4's `packages/core/src/util/token.ts` heuristic (UTF-16
string length divided by four, rounded after aggregation). Shares use
unrounded lengths. Code, JSON and non-English text can differ substantially
from provider tokenization. No usage counters are apportioned by this ratio.

- Each hook invocation counts the context it sees, even if history is
  replayed, the request is cancelled, another hook edits it, or the provider
  reuses a prefix. The latest user text, earlier conversation, system text
  when present, serialized tool arguments, results and talloc additions are
  separate buckets. This is not a count of unique messages or completed API calls.
- Shell classification uses common command prefixes (`pytest`, `npm test`,
  `cargo build`, etc.). Other commands stay under terminal. Unknown tools
  have their own combined bucket. Media, unsupported parts, tool schemas
  and provider framing aren't estimated. Large outputs and error text are
  subsets, not additional spend. Repeated failures count adjacent identical
  structured failures within a turn, not all failed tests or agent retries.
- Estimated omitted text is the length difference between full reads and
  the references actually inserted. It is not measured savings. References
  themselves contribute to talloc overhead.
- Counters start when the plugin loads. Each session's cumulative snapshots
  are coalesced over 500 ms, verified against the project, and written by a
  background child. The last partial window, evicted sessions (32 active
  slots), failed writes and unsupported contexts can be missing. Parent/child
  and fork checks exclude child and fork sessions. There is no history backfill.
  The profile table holds fixed counters, project and agent keys, a hashed
  session ID and random run ID. Tool text and commands stay in memory.

With the development environment on PATH, run `bun --no-install
experiments/profile.mjs` to verify a synthetic mix of commands, searches,
history and tool output, fork exclusion and absence of the fixture's private
text from SQLite. The `--reads` and `--loop` SDK experiments also check
profile delivery via `status` with event persistence on and off.

## Automatic memory refresh

For the optional memory check use `--memory` instead of `--observer` in
the SDK experiment above. Setup runs once in an empty project. Across four
two-turn sessions, the mock provider received the newly created `DESIGN.md`
reference on each matching first request. In the two preset-title sessions
the next prompt received only the edited version. Unrelated follow-ups
and title requests received neither. The exported user prompt was unchanged,
and there were no additional model calls. This checks delivery, not savings.

## Repeated failure check

Run the same SDK experiment with `--loop`. The mock provider issues a
different read first, then repeats one failing read four times. Only request
five should receive a hint, and no hint should appear in the session export.
The experiment runs with event persistence both enabled and disabled.

## Snapshot result

With permission, `examples/opencode_probe.py` reduced the current session
export in memory to `tests/opencode_usage.json`. Its session row and 52
assistant rows contain only integers in this order:

| Source | Input | Output | Reasoning | Cache read | Cache write |
| --- | ---: | ---: | ---: | ---: | ---: |
| Session | 73385 | 9179 | 149 | 1770624 | 0 |
| Assistant sum | 72895 | 9168 | 149 | 1770624 | 0 |
| Unattributed | 490 | 11 | 0 | 0 | 0 |

`python3 -m unittest discover -s tests -v`: 4 passed on Linux. Replay tests
rebuild message envelopes from the numeric rows; no original text or IDs
are retained. The historical difference remains unattributed. The controlled
test below verifies a mechanism, not the source of that particular difference.

## Why a session can have totals but no event history

Source trace for [OpenCode v2.4.4](https://github.com/anomalyco/opencode/tree/v2.4.4/packages):

- `server/src/routes.ts:187` passes `options.events?.persist` to the bus.
  `core/src/bus.ts:228,413–441` defaults it to false. Projectors run and
  the sequence advances regardless; inserting an event row is conditional.
  The durable designation alone does not guarantee retained history.
- `core/src/bus.ts:783–815,854–882` reads stored rows and then emits
  `log.synced` using the sequence high-water mark. A marker alone is
  consistent with disabled persistence, not proof of zero auxiliary usage.
- `core/src/session/transfer.ts:61–66` reads session info and settled messages
  separately. `message-updater.ts:95,274–299` ignores auxiliary records but
  copies usage onto completed and metered failed assistant messages. Do not
  add failed-step counters again. Recheck active snapshots after settling.
- `core/src/session/runner/llm.ts:205–206` can start background naming for
  untitled root sessions. A title charge is plausible, not established.
  `schema/src/session-event.ts:628–631` also warns that compaction repeats
  accounting figures. Count either the compaction message or its usage
  event, never both.

## Controlled accounting experiment — passed

Run from the repository root (Linux, Bun 1.5.0, npm and Python 3.11+):

```sh
npm ci --prefix experiments --ignore-scripts --no-audit --no-fund
env -i PATH="$PATH" HOME="$(mktemp -d)" timeout 30 bun --no-install experiments/accounting.mjs
```

The experiment embeds OpenCode SDK 2.4.4 with an in-memory database and
intercepts model requests. The mock supplies **synthetic** input/output
counters: 101/7 per assistant turn and 17/3 for naming. These are test
inputs, not real token measurements. Each session receives the same prompt
twice. The test waits for background naming, then passes each real SDK
export through the Python probe and checks the replayed event sources.

| Event persistence | Title | Session after turn 1 | Session after turn 2 | Gap on both turns | Replayed auxiliary source |
| --- | --- | ---: | ---: | ---: | --- |
| On | Preset | 101/7 | 202/14 | 0/0 | None |
| On | Automatic | 118/10 | 219/17 | 17/3 | `title` once |
| Off | Preset | 101/7 | 202/14 | 0/0 | Marker only |
| Off | Automatic | 118/10 | 219/17 | 17/3 | Marker only |

All eight snapshots matched the mock provider's cumulative counters.
Persistence changed replay availability, not session accounting. The other
three counters were zero throughout; cache and reasoning semantics were
not exercised. All four Python tests also passed.

**CLI rule:** show the session counters once. Break them down by assistant
messages and verified auxiliary records. Preserve any unexplained positive
difference as unattributed; flag negative differences as mismatches. Never
infer a title charge from a constant gap alone.
