# talloc 1.0 release checklist

**Status: local alpha. Not release-ready.** The release promise is one setup
command, ordinary coding sessions, and materially lower consumption for the
same completed work. A checked item means there is evidence for the stated
scope. Check every required item below before tagging 1.0. Link the test,
report or release artifact when closing an item. Reopen it on regression.

## 1. Setup and control

- [x] `talloc init` discovers a worktree, previews setup once, supports empty
  projects, and enables background OpenCode monitoring when available.
  [CLI tests](tests/test_cli.py)
- [x] `status` works offline; `disable` removes managed plugins and can
  forget memory without removing usage. [Memory tests](tests/test_memory.py)
- [ ] Verify clean install, upgrade, rollback and removal on each supported
  OS and agent version, including changed Python paths and partial setup.
- [ ] Keep generated machine-specific files out of commits automatically.
  Demonstrate that pre-existing settings and modified plugins survive.
- [ ] Show inactive, stale, unsupported and degraded integrations in `status`
  with an actionable recovery step. Provide an observe-only mode.

## 2. Project understanding

- [x] Ignore rules, nested repository boundaries, symlinks and worktree
  isolation have [scanner coverage](tests/test_scanner.py).
- [x] Local file map, approved notes, stack detection and incremental refresh
  work without model calls. [Refresh](tests/test_refresh.py) · [Stack](tests/test_stack.py)
- [ ] Verify large monorepos, branch switches, partial scans, renames,
  concurrent sessions and stale or withdrawn approvals under load.
- [ ] Test cross-session handoffs: reuse current decisions without leaking
  history, resurrecting obsolete constraints or duplicating agent context.

## 3. Measurement and waste profiling — current priority

- [x] Reconcile supported OpenCode counters, deduplicate repeated imports
  and separate cache, reasoning and unattributed usage. [Evidence](docs/opencode.md)
- [x] Profile model-bound context by source, repeated reads, searches,
  terminal/build/test output, history, failures and talloc overhead. Show
  coverage, exclusions and uncertainty. Never add estimates to agent totals.
  [Scope and controlled tests](docs/opencode.md#context-profiling)
- [x] Verify read and test text attribution against [controlled SDK
  workflows](experiments/README.md#controlled-workflow-profiles), accounting
  for replay and transport separators.
- [ ] Validate attribution on consented live development sessions beyond
  single-export profiles. Test interrupted, forked, compacted and moved
  sessions; explicitly mark unsupported histories as incomplete.
- [ ] Rank recoverable opportunities by frequency and absolute impact on
  representative workloads. Distinguish necessary high usage from waste.
- [ ] Verify model-specific cache accounting and pricing before displaying
  money or plan estimates; leave unknown fields unavailable.

## 4. Interventions and developer control

- [x] Bounded retrieval, explicit override suppression, repeated structured
  failure advice and exact duplicate read compaction have controlled
  [checks](experiments/README.md).
- [ ] Use profiles to prioritize the largest remaining source. Validate
  targeted reads or output reduction against unmodified output; preserve
  diagnostics and a way to recover omitted details. Abstain on weak evidence.
- [ ] Evaluate failed test/edit cycles and repeated equivalent operations;
  verify progress resets, cooldowns and false-positive rates.
- [ ] Prove interventions preserve user instructions, permissions, session
  exports and current evidence. Verify timeout, cancellation, unavailable
  storage and plugin errors never stop the agent.
- [ ] Show developers which interventions ran, their overhead and the
  evidence behind reported reductions, without requiring per-prompt actions.

## 5. Compatibility, privacy and reliability

- [x] OpenCode v2.4.4 on Linux has an isolated [SDK experiment](experiments/accounting.mjs).
- [ ] Verify at least one additional agent end to end before marketing
  multi-agent support. Publish a version and capability matrix including
  limitations, shared project memory and agent-specific usage isolation.
- [ ] Audit default data flows: no raw prompts, commands or tool output
  retained by profiling; test secrets, hostile project content and links.
  Document model-bound excerpts, storage paths and file permissions.
- [ ] Provide per-project deletion of all local data and verify that late
  collectors cannot restore deleted records. Test migration and recovery.
- [ ] Measure p50/p95 hook latency, background CPU, memory and disk growth
  on small and large projects. Keep interactive assistance inside its
  350 ms deadline and bound collection queues and retention.

## 6. Release evidence — required even if all features work

- [x] Paired [local benchmark](experiments/README.md) counts failures,
  retries and intervention overhead, with reproducible negative results.
- [ ] Freeze a realistic six-task suite before tuning: bug fix, feature,
  multi-file refactor, test failure, handoff and a no-intervention control.
  Run at least three paired seeds per supported agent with the same snapshots,
  models, permissions and independent acceptance tests. Include RTK
  comparisons where supported. Publish raw sanitized results and variance.
- [ ] **Materiality gate:** preserve each baseline success, complete at least
  one baseline task, and save both ≥10% and ≥1,000 total tokens per six-task
  run on average. Include failures, retries and optimizer costs. Report shared
  successes separately. Neither scripted input reductions nor the existing
  small configuration suites qualify as release evidence.
- [ ] Confirm the benefit in opt-in developer trials across project sizes.
  Review latency, task duration, output quality and cache effects alongside
  tokens. Investigate any regression before release.

## 7. Ship

- [ ] Choose license and package name, document supported environments,
  privacy, troubleshooting, uninstall and known limitations.
- [ ] CI passes unit, migration, integration and packaging tests from a
  clean checkout. Install the built wheel in a clean environment and smoke
  test setup, an actual edit, status, disable and deletion.
- [ ] Review dependencies and release artifacts for credentials and local
  paths. Publish versioned artifacts, checksums, changelog and rollback
  instructions. Resolve all blocking bugs and record the release decision.

## Deferred unless evidence makes them necessary

Dashboard, MCP server, embeddings, model-based coaching and multi-agent
analysis are design options, not conditions for shipping a useful CLI.
Reconsider each only with evidence of additional net developer benefit.
