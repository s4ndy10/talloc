# talloc

Build more. Consume less.

A local-first companion for measuring and reducing coding-agent token usage.
See the [technical design](DESIGN.md) for the proposed workflow and milestones.

**Current milestone: M0 — Claude Code integration feasibility.** The commands
in the design are proposals, not an installable product yet.

See [M0 evidence and acceptance checks](docs/claude-code.md).

Try the offline protocol demo with Python 3.11+ (no agent or API key needed):

```sh
python3 examples/m0_probe.py preflight
python3 -m unittest discover -s tests -v
```
