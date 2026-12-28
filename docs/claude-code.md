# M0: Claude Code feasibility

**Gate open.** Documentation reviewed 2026-12-28. CLI version detected:
2.1.302 on Linux. No version is certified. Current documentation can describe
features newer than the installed binary.

## What the official interfaces establish

| Capability | Evidence and limit |
| --- | --- |
| Discovery | [Session storage](https://code.claude.com/docs/en/sessions#where-transcripts-are-stored) defaults to `~/.claude/projects/<encoded-directory>/<session-id>.jsonl`. Encoding replaces punctuation and can truncate long paths. A directory match is a candidate, not proof of project identity. |
| Prompt observation and advice | [UserPromptSubmit](https://code.claude.com/docs/en/hooks#userpromptsubmit) supplies `prompt`, `cwd`, `session_id` and `transcript_path`. A synchronous command can return `hookSpecificOutput.additionalContext`. Omit blocking, suppression and replacement controls. Default command timeout behavior allows the prompt through. |
| Tool and lifecycle events | [PostToolUse](https://code.claude.com/docs/en/hooks#posttooluse), [Stop](https://code.claude.com/docs/en/hooks#stop) and [SessionEnd](https://code.claude.com/docs/en/hooks#sessionend) are potential sync points. Stop ends a response, not a session. [Transcript writes can lag](https://code.claude.com/docs/en/hooks#common-input-fields); retry on later sync. |
| Subagents | [SubagentStop](https://code.claude.com/docs/en/hooks#subagentstop) separates child and parent transcript paths. [Agent tool results](https://code.claude.com/docs/en/hooks#agent) report **final request** usage, not whole-child usage. Attribution unverified. |
| Measured usage | [SDK accounting](https://code.claude.com/docs/en/agent-sdk/cost-tracking) deduplicates assistant messages by message ID. Result `usage` excludes subagents; `modelUsage` includes them. Neither establishes the on-disk JSONL schema. Never add summary and request counts together. |
| Interruption | Blocking exists for some hooks but is outside the proposed integration. |

## Proposed adapter boundary

Reuse the four operations in [design §4](../DESIGN.md#4-integration-contract-and-feasibility-gate):

- `discover(project_root)` returns candidate session references. Verify canonical
  working directory and Git worktree before attribution; reject ambiguity.
- `read_events(session, checkpoint)` returns normalized evidence and a proposed
  next checkpoint. Only advance after durable import of complete records.
  Preserve native counters; absent or conflicting evidence stays unknown.
- `capabilities()` distinguishes documented, locally verified and unavailable
  features. Enable only verified features by default.
- `preview_install(project_root)` describes changes without writing settings.
  Use explicit preflight if context delivery cannot be verified.

## Offline check

On Linux, Python 3.14.11, `python3 examples/m0_probe.py preflight` printed
one fixed suggestion. `python3 -m unittest discover -s tests -v` passed 2 tests:
the reduced documentation example produced only that suggestion in the
context envelope, and malformed or unrelated inputs exited silently.
This exercises the explicit fallback and message format, not actual hook
delivery, adaptive coaching or accounting.

## Evidence still required

1. With contributor permission, obtain a short completed session and an
   independent same-scope usage report. Record version, agent nesting and
   session boundaries. Start with a single project and no subagents.
2. Locally allowlist only structural fields and counters. Replace identifiers
   consistently, map paths to test roots, and drop all free text, tool content,
   credentials and environment data. Review before sharing. Never commit raw logs.
3. Import twice, compare each native counter with the independent report,
   and verify another worktree gets no records. Document any discrepancy.
4. Before enabling automatic delivery, demonstrate advice in a consenting
   test session, including failure behavior. Until then use explicit preflight.
