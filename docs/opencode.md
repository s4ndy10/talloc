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
are retained. **M0 remains open:** verify the difference against independent
usage evidence. The schema lists auxiliary usage events, but the snapshot
does not establish their contribution.
