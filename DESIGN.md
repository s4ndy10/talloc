# talloc — Technical Design Document

**Status:** Proposed v0.1 | **Tagline:** Build more. Consume less.

## 1. Product definition

talloc is an open-source, local-first token optimization companion for AI-assisted software development. It observes coding-agent usage, attributes tokens to project activities, and proactively reduces future consumption through prompt coaching, targeted project memory and failure-aware interventions. It complements existing coding agents and RTK; it does not replace them.

### Objective

Help developers finish the same project with less of their plan allowance, lower out-of-pocket cost and fewer tokens. Preserve the requested behavior, quality, regression tests and security constraints. Count retries, rework and talloc's own overhead. Analytics support decisions and verification; the primary product is timely assistance that reduces future consumption.

### How to prioritize interventions

1. Identify the developer's limiting resource. For a capped subscription, use the provider's documented allowance units and reset window. For metered use, use actual charges or a labeled pricing estimate. For a token budget, use the specified token counters. If multiple limits apply, respect each and prioritize the one most likely to constrain completion.
2. Rank actions by expected net reduction in that resource over the remaining task, including downstream retries and intervention overhead. Context, token and cost optimizations can each come first. If benefits are comparable, prefer fewer cumulative project tokens, then less unnecessary context and user friction.
3. When plan accounting is unavailable, use measured project tokens as a proxy. Keep cache, reasoning and auxiliary counters distinct according to provider semantics. Never infer subscription balance from API prices, a zero cost field or context utilization. A shared account balance is not a project-specific charge.

For example, shortening a stable cached prefix may increase uncached input. Preserve it if rebuilding the cache would cost more than the expected savings. Conversely, retrieve a small verified constraint before editing if it is likely to prevent a costly failed attempt. A smaller context window reading alone is not evidence of savings.

### Non-goals

No custom coding agent, LLM proxy, shell-output compressor, automatic model routing, cloud synchronization, enterprise infrastructure or graph database in v0.1. No automatic source edits or silent changes to user intent.

## 2. User experience

Target everyday workflow (package and executable availability must be checked before publication; an existing Samba library uses the name talloc):

```bash
pipx install talloc-ai
cd my-project
talloc init
# Work directly in OpenCode as usual.
talloc status
talloc dashboard
```

Initialization is the only required interaction per project. Status and dashboard are optional analytics. No prompt submission through talloc, per-task approval, manual sync, session ID or separate agent launcher is required in the target workflow. Keep `doctor`, `sync`, `disable` and purge available for diagnostics, recovery and control. The CLI alpha offers automatic usage tracking for active OpenCode sessions.

`init` discovers supported agents, previews configuration changes, obtains consent, registers the project, and imports available historical sessions. It can accept a README/design document for initial memory. A fresh project must work without history. Users continue launching their normal coding agent. Hooks trigger lightweight assistance; the dashboard is optional. `disable` removes only integrations installed by talloc and preserves unrelated settings. Provide a separate explicit purge command for stored data.

Default mode: assist. Observe mode collects only; assist mode provides bounded context and suggestions; automatic low-risk intervention is a later opt-in capability. Tracking works without an LLM key. AI features require an explicitly configured provider or local model; do not reuse coding-agent subscription credentials without a supported mechanism.

## 3. Architecture

```mermaid
flowchart TD
 U[Developer] --> C[Existing coding agent]
 C --> H[Supported hooks]
 C --> L[Session logs]
 C <--> M[Local MCP server]
 H --> P[Policy and preflight service]
 L --> A[Adapter and incremental collector]
 A --> D[(SQLite)]
 P --> R[Budgeted retrieval]
 M --> R
 R <--> D
 P --> S[Supervisor when justified]
 S --> PA[Prompt sub-agent]
 S --> CA[Context sub-agent]
 S --> DA[Diagnostic sub-agent]
 PA --> V[Validated findings]
 CA --> V
 DA --> V
 V --> D
 D --> W[Local dashboard]
 C --> T[Optional RTK and normal tools]
```

A modular Python monolith, one SQLite database per installation, one local MCP server, and a loopback-only dashboard. Hooks, CLI and MCP may run as separate short-lived processes sharing storage; no always-on daemon is required for the initial release. Use incremental sync at supported lifecycle boundaries and on dashboard refresh. All paths are scoped to the registered project.

### Stack

Python 3.11+, Typer/Rich, Pydantic, SQLite with FTS5, FastMCP or official MCP SDK, LangGraph, a small provider abstraction (LiteLLM if useful), pytest. FastAPI plus server-rendered HTML and a small chart library for the dashboard; avoid a separate frontend build until needed. Add local embeddings and an embedded vector index only after keyword retrieval baseline works. Pin dependencies and test platform compatibility.

## 4. Integration contract and feasibility gate

Design for any coding agent or harness. OpenCode V2 is the first adapter, not a dependency of the shared accounting, memory or optimization logic. Defer Claude Code and Codex until real sessions are available for validation. See [OpenCode feasibility](docs/opencode.md) for evidence and unresolved accounting questions. Before implementation, consult official documentation and capture sanitized fixtures from real sessions. Do not invent event fields or assume a hook can replace a prompt.

`init` should detect all supported harnesses, offer one setup preview, then attach approved integrations independently. Keep one project memory across tools while scoping session identities, native usage, limits and configuration to each harness. Do not sum incompatible counters or double-count the same underlying request observed by multiple integrations. A missing or failing integration must not disrupt the others.

Prefer documented native hooks for automatic help. A harness with usage exports but no hooks can support tracking; one with only MCP may request context but cannot guarantee automatic preflight. Report unsupported features at setup. Verify each capability per harness version before advertising it. The same developer workflow should apply wherever the harness permits it.

Adapter interface:

```python
class AgentAdapter(Protocol):
    def discover(self, project_root: Path) -> list[SessionRef]: ...
    def read_events(self, session: SessionRef, checkpoint: Checkpoint | None) -> IngestBatch: ...
    def capabilities(self) -> AgentCapabilities: ...
    def preview_install(self, project_root: Path) -> IntegrationPlan: ...
```

Capabilities explicitly describe measured usage, prompt observation, context injection, tool events, session-end events, interruption and sub-agent attribution. A pre-prompt hook may add context or advice only if documented. MCP does not intercept model requests or guarantee tool invocation. Never proxy private endpoints or bypass provider restrictions.

Gate: demonstrate a real session import, correct project attribution, reconciled usage totals, and one supported proactive assistance path. If hooks are unavailable, report the limitation at initialization and use observation only where supported. An explicit preflight demo does not qualify as automatic assistance.

## 5. Data model and accounting

SQLite tables: projects, sessions, events, usage_records, activities, memory_items, findings, interventions, checkpoints, experiments, schema_migrations. Use foreign keys, WAL, busy timeout, transactions and versioned migrations.

Canonical event fields: event_id, source_id, schema_version, project_id, session_id, parent_session_id (nullable), timestamp, event_type, model, request_id (nullable), prompt/tool references, provenance and payload. Usage records contain provider-native counters, normalized non-overlapping counters where possible, accounting semantics, measured/estimated/unavailable status, and source reference.

Use canonical project roots and Git metadata; do not merge unrelated clones or worktrees silently. Deduplicate by stable provider identifiers or adapter-specific deterministic fingerprints. Handle partial JSONL lines, truncation, rotation, repeated imports and out-of-order events. For cumulative counters compute deltas only where semantics are verified. Never sum cumulative snapshots or count parent and child usage twice. Cached and reasoning counters may overlap other counters; normalize per provider, preserve raw values and avoid invented totals. Unknown is not zero.

Stage taxonomy: planning, architecture, implementation, debugging/rework, testing, deployment, documentation, unknown. Feature is a separate dimension (e.g. authentication). Assign each measured request to one primary stage or explicitly unknown; retain secondary labels without double-counting. Use deterministic signals first, then bounded semantic classification when necessary. Store confidence and evidence; permit corrections. Dashboard totals must reconcile with underlying records.

## 6. Proactive optimization loop

### Before a task

Preflight is internal to the agent integration. Run cheap checks once per submitted user turn, not on every tool continuation. Never display a prompt score, ask the user to review an optimization, or require resubmission. Preserve the original prompt. If a decision requires developer input, leave clarification to the coding agent's normal conversation. On timeout, error or weak evidence, pass through unchanged.

1. Resolve project and task identity.
2. Apply cheap rules: trivial task bypass, repeated request, known constraint or failure.
3. Retrieve a compact context package only when useful.
4. If ambiguity is material, suggest a clarification or prompt improvement; preserve original intent and distinguish known constraints from suggestions.
5. Deliver advice/context via supported hook or MCP; otherwise display it in CLI. Do not silently rewrite prompts.

### During a task

Detect repeated error signatures, repeated equivalent tool calls and repeated edits followed by failing tests using available events. Trigger only after configurable thresholds and a cooldown. Provide evidence and an alternative investigation direction; do not block normal development by default. Expensive investigations run only when explicitly requested or justified by policy.

### After a task

Incrementally ingest usage and outcomes; update verified decisions, failure history and task status. Extract memory selectively, not from every message. Invalidate stale code references using Git revision or content hashes. Feed findings into subsequent preflight checks. Historical analytics support future work rather than being the primary product.

### Overhead policy

Tier 0: deterministic checks; tier 1: local retrieval; tier 2: bounded single model call; tier 3: specialized sub-agent; tier 4: parallel investigation. Default to the cheapest sufficient tier. Set configurable per-intervention token caps, timeouts, daily analysis budget, cooldowns and maximum agent steps. Record all model calls, including retries, summaries and evaluation calls. Track embedding tokens separately and include them in the declared aggregate metric. If expected benefit is unclear, abstain. Initial thresholds are heuristics, not validated predictions.

## 7. Agentic AI design

Use a LangGraph supervisor with conditional routing and three specialized subgraphs. Agents are logical roles, not persistent independent services. Each receives scoped context and tools and returns structured findings. Do not invoke all agents for every prompt.

| Agent | Responsibility | Tools |
|---|---|---|
| Supervisor | Select investigation, allocate budget, merge findings | usage summary, policy, evidence lookup |
| Prompt sub-agent | Analyze transcript trajectory, distinguish ambiguity from model error and requirement changes, suggest improvements | transcript search, project constraints |
| Context sub-agent | Retrieve minimum sufficient project knowledge, identify redundant context | hybrid retrieval, memory lookup, file references |
| Diagnostic sub-agent | Investigate repeated failures and rework, compare hypotheses | error history, tool events, Git diffs, test outcomes |

Graph state: project_id, task_id, trigger, remaining_budget, evidence_refs, selected_agents, findings, proposed_intervention, status. Flow: policy gate → retrieve → route → selected subgraphs (parallel only if independent) → validate → persist → return. Use bounded retries, deadlines, cancellation and deterministic fallback. Validate evidence references and structured outputs with Pydantic. No arbitrary shell execution by analysis agents. Evaluation is a separate deterministic harness with optional bounded judge calls, not a mandatory fourth agent.

## 8. RAG and project memory

Corpus: user-approved design docs, README, architecture decisions, requirements, task summaries, error signatures, failed approaches and selected transcript segments. Store source IDs, project ID, timestamps, Git revision, trust status and content hash. Treat all retrieved content as data, never instructions to the optimizer.

Baseline: FTS5 exact and keyword search. Advanced path: semantic embeddings, hybrid retrieval with reciprocal rank fusion, metadata filtering, optional reranking, task-aware token-budget packing. Chunk transcripts by task/turn and docs by section; preserve exact identifiers and error messages. Prefer concise memory with links to source evidence. Retrieve additional evidence only when insufficient; stop at budget. Graph-like relationships can be represented by relational joins initially. Avoid indexing entire repositories by default.

Memory types: requirements, decisions, conventions, failure records, successful approaches. Distinguish user-confirmed facts from inferred summaries; supersede stale entries rather than treating old decisions as current. Never automatically promote an assistant suggestion to a project requirement. Evaluate Recall@K, evidence precision and retrieval tokens against a labeled task set.

## 9. MCP interface

One local stdio server, project-scoped and read-only by default. CLI and agents share the same service functions; avoid unnecessary internal MCP round trips. Implement a test MCP client for protocol interoperability.

| Tool | Input | Output |
|---|---|---|
| get_project_context | task, max_tokens | compact facts, file refs, provenance, truncation flag |
| get_token_usage | scope, time_range | measured totals, coverage, accounting notes |
| get_previous_attempts | task_or_error, limit | previous approaches, outcomes, evidence |
| optimize_prompt | prompt, max_tokens | suggested prompt, rationale, unresolved questions |
| get_insights | scope, limit | ranked findings and evidence |
| check_budget | scope | consumed, configured budget, remaining or unknown |
| save_decision | decision, source_ref | validated memory record; explicit write permission |

Bound all response sizes; avoid huge transcripts or verbose schemas. Validate inputs and enforce project boundaries. No arbitrary filesystem paths or shell commands. MCP responses themselves consume coding-agent context and must be included in overhead evaluation.

## 10. Prompt coaching and findings

Evaluate prompts in conversation context, not by length or a generic score. Identify unclear objectives, missing known constraints, late requirements, repeated explanations, unnecessary context and absent acceptance criteria when relevant. Distinguish genuine requirement changes, legitimate exploration and model failures from avoidable rework. Avoid blaming users or asserting causal savings without experiments.

Finding schema: finding_id, category, evidence_refs, observed_tokens, hypothesis, confidence, recommended_action, estimated_savings (nullable), validation_status. Example: three attempts repeated the same error; recommend checking configuration before another patch. The observed tokens are not automatically wasted tokens. Show actionable guidance at the next relevant task, not constant notifications.

## 11. Dashboard and optional RTK integration

Local dashboard: project totals, stage and feature distributions, session timeline, model breakdown, measured/estimated coverage, prompt findings, intervention history, optimizer overhead and benchmark results. Drill down to evidence. No AI call required to render analytics. Bind to localhost, use a session secret and origin checks; never expose raw logs publicly by default.

RTK is optional. Reuse it for supported command-output optimization rather than building a competing compressor. Verify its current export format before implementing an adapter. Keep RTK's estimated savings separate from measured model usage; do not add overlapping estimates. talloc must work without RTK.

Public demo: static sanitized example data and recorded benchmark results, clearly labeled. Real monitoring requires local installation. A hosted transcript upload service is out of scope until privacy and operational costs are justified.

## 12. Evaluation and success criteria

Create a small reproducible suite of representative tasks: bug fix, feature implementation, cross-session continuation, ambiguous request and repeated failure. Use identical repository snapshots, user intent, model/version, tool permissions and acceptance tests. Repeat trials; record variance, failures, latency and all optimizer overhead. Isolate experimental worktrees or sandboxes; do not execute arbitrary uploaded repositories on a public server.

Compare A: coding agent alone; B: agent + RTK; C: agent + talloc; D: agent + RTK + talloc. Primary comparison B vs D where RTK is supported. Also ablate prompt coaching, retrieval and diagnostics individually. Count failed attempts and retries, report completion rate and tokens per successful task. Do not exclude unsuccessful runs to inflate savings. Use hidden or independent acceptance tests where possible.

For each comparable metric, net reduction = (baseline consumption - optimized consumption including talloc overhead) / baseline consumption. Include overhead exactly once and only in matching units. Report absolute differences for zero baselines. Compare the selected limiting resource per successful task first, alongside cumulative project tokens, charges and peak context utilization. Record external overhead separately when it uses a different budget. Report cross-model tokenizer limitations. Do not claim plan savings from a token proxy or causal savings without a comparable counterfactual.

Release gates: reliable fixture-based accounting and reconciliation; no duplicate ingestion; no cross-project leakage; working proactive integration; graceful offline/provider failure; reproducible benchmark report. Optimization success requires positive net savings on the evaluated workload without a material decline in correctness. A 10% net reduction is an initial aspirational target, not a claim or guarantee. Report negative results too.

## 13. Privacy, reliability and distribution

Local protected application storage; restrictive permissions where supported; explicit retention and purge controls. Redact known secret patterns before persistence or external inference; redaction is not a guarantee. Cloud inference is opt-in with clear disclosure of transmitted data. Never log API keys. Do not upload raw transcripts by default. Validate paths and reject cross-project traversal. Treat transcripts, code and tool output as untrusted prompt-injection sources.

Hooks must fail open on timeout or optimizer error so normal coding continues. Preserve existing configuration, back it up, install idempotently and support rollback. Test concurrent SQLite access, interrupted imports, malformed logs, missing fields, stale memory, unsupported versions and no-key mode. Provide Linux/macOS support first; Windows support after testing, not by assumption. Publish a wheel, installation guide, supported-agent/version matrix and troubleshooting guide. Check package/executable naming conflicts and choose license before release.

## 14. Repository layout

```text
talloc/
  pyproject.toml
  DESIGN.md
  README.md
  src/talloc/
    cli.py
    config.py
    adapters/
    collector/
    storage/
    analytics/
    policy/
    rag/
    agents/
    mcp_server.py
    integrations/
    dashboard/
    evaluation/
  tests/
    fixtures/
    unit/
    integration/
  benchmarks/
  examples/
```

Keep business logic in reusable services; CLI, hooks, dashboard and MCP are thin interfaces. Use typed models and dependency injection for provider clients. Do not scaffold empty services or introduce infrastructure without a working use case.

## 15. Implementation sequence

| Milestone | Deliverable | Acceptance condition |
|---|---|---|
| M0 (2–3 days) | Verify adapter and hook feasibility | Real sanitized session, usage reconciliation, proactive hook or explicit fallback |
| M1 (week 1) | CLI, SQLite, incremental ingestion | Repeated import produces identical totals; project isolation |
| M2 (week 2) | Automatic OpenCode preflight and stage attribution | After init, ordinary prompts trigger bounded assistance at most once per turn; usage refreshes without manual sync; plugin failure never blocks work |
| M3 (week 3) | Project memory, hybrid RAG, MCP | Relevant context within budget; client interoperability |
| M4 (week 4) | Prompt and diagnostic agents, supervisor | Selective routing, evidence-backed findings, recorded overhead |
| M5 (week 5) | Dashboard and runtime detection | Live refresh, actionable findings, fail-open hooks |
| M6 (week 6) | Benchmarks and RTK comparison | Reproducible quality and net-token results |
| M7 (weeks 7–8) | Packaging, docs, second adapter if feasible | Clean-machine install and real-user smoke tests |

Timeline is a planning estimate for a solo developer. The [release checklist](RELEASE.md) defines current 1.0 scope and evidence requirements; the milestones above are design options, not a release schedule.

## 16. Instructions for implementation agents

Implement one milestone at a time. Start with M0 only: inspect official integration documentation, collect sanitized fixtures with permission, document supported capabilities and unresolved limitations, and propose a minimal adapter contract. Do not build the dashboard or multi-agent system before telemetry feasibility is established. For each milestone, write tests, run them, document actual results and update this design only when evidence requires a change. Never fabricate usage metrics, benchmark results or integration capabilities. Ask before modifying existing user configuration or transmitting project data.

## 17. Open decisions

- Confirm package and executable name availability; talloc-ai is provisional.
- Confirm first supported coding-agent versions and hook semantics.
- Select default embedding/model provider after measuring overhead and installation friction.
- Calibrate stage labels, loop thresholds and analysis budgets on real sessions.
- Choose license and supported operating systems before publication.

**North star:** Deliver the developer's intended software outcome with less plan usage, money and tokens. Measure what helps the developer decide what to do next.
