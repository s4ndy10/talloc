# Local token benchmark

`benchmark.py` runs real local inference against synthetic JSON configuration
edits. It compares the same small tool-using agent alone and with the installed
talloc memory plugin. This is **not** the full OpenCode runtime. The Bun bridge
supplies prompt/context events to the actual plugin; the agent can only read
fixture files or replace one JSON scalar. Model output is never executed.
The separate `accounting.mjs` experiment exercises OpenCode with synthetic
usage counters, which must not be used to estimate savings.

## Reproduce

From the repository root on Linux x86-64 with Bun, uv and curl, use an
isolated environment. The pinned Qwen2.5-Coder-1.5B-Instruct Q4_K_M model
is approximately 1.12 GB. No API key, project data or session history is used.

```sh
work=$(mktemp -d)
uv venv "$work/eval" --python 3.12
uv pip install --python "$work/eval/bin/python" --only-binary llama-cpp-python \
  --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu \
  llama-cpp-python==0.3.38 .
curl -fL 'https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/f86cb2c1fa58255f8052cc32aeede1b7482d4361/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf' -o "$work/model.gguf"
"$work/eval/bin/python" experiments/benchmark.py "$work/model.gguf" > "$work/report.json"
```

Reinstall the checkout in the evaluation environment after changes. The
runner checks the model SHA-256. Each task starts with a fresh target and
conversation. Three paired seeds (42–44) alternate arm order, with temperature
0.2, a six-call cap and 48 generated tokens per call. Both arms use the same
command grammar for `READ path` or `SET scalar`; it supplies no answers.
Model sampling and timings can vary by machine. Never mix trials from
different revisions.

## Interpretation

- Compare **all** input and completion tokens across calls, including repeated
  context, tool feedback, hints and unsuccessful attempts. Hint tokens are the
  difference in tokenized prompt length with and without the hint, already
  included in input. No discount for cached tokens or adjustment for price.
- `per_success` divides total consumption by correct edits. The independent
  check compares the entire resulting object and the replaced value's type.
  Count paired regressions even when recoveries offset them. A lower token
  total accompanied by worse correctness is not an optimization win.
- `suite_sd` is population standard deviation of six-task token totals across
  seeds. `peak_input` is the largest request. `retries` counts repeated reads
  of the same path. `ms` includes hook time and bridge startup/teardown, but
  excludes one-time initialization (`setup_ms`) and model loading.
- The tasks cover a documented fix, adding a setting, a handoff from a written
  decision, conflicting documentation, a missing file with fallback and a
  direct override. A missing file does not guarantee a retry loop. These small
  fixtures cannot establish subscription savings or performance on large
  repositories, multi-session agent work or RTK-assisted development.

## Profile a single development session

`python experiments/session_profile.py` is a development probe for the
current `OPENCODE_SESSION_ID` only. Run from its worktree root. The export
is processed in memory; output contains numeric counts by fixed category.
Use `"$work/eval/bin/python" experiments/session_profile.py --model "$work/model.gguf"`
for the pinned offline Qwen tokenizer instead of the four-character heuristic.

Unlike `talloc status`, this counts **each exported tool result once**, not
each replay in model context. Inputs are serialized arguments. Outputs
exclude unrecorded or non-text media. Reports from active sessions can be
partial. Never add these proxy counts to provider counters.

`repeat_output` counts identical results from identical inputs. For other
reads, `overlap_output` counts runs of at least eight identical numbered
lines from a single earlier read of the same path. `candidate_after_markers`
subtracts a hypothetical reference and ignores spans below 128 net tokens.
Compaction resets the comparison. The export cannot establish whether an
earlier read was actually available to the model, what was cached, or
whether shortening the output would cause extra calls. These figures are
opportunities to test, not savings. Large outputs and test pass lines
overlap other counts and must not be summed as separate sources.

## Controlled workflow profiles

From the checkout after `uv sync --locked` and `npm ci --prefix experiments`:

```sh
env -i PATH="$PWD/.venv/bin:$PATH" HOME="$(mktemp -d)" timeout 45 bun --no-install experiments/accounting.mjs --workflows
```

Five scripted OpenCode SDK sessions use actual file reads, local searches
and shell commands in a temporary directory. The transport scripts the actions; no
model decides what to do. The harness checks the session export against
outgoing tool content and compares the profiler's cumulative read and test
counts to the text passed to the transport, excluding separator newlines.
Totals below are **UTF-16 units**, not billed tokens. Counts can vary with
source revisions, timing and paths.

| Workflow | Tool text once | Including replay | With provider separators |
|---|---:|---:|---:|
| Navigate four overlapping ranges in `memory.py` | 22,133 | 53,601 | 53,601 |
| Quiet pytest, inspect test, rerun failure | 1,613 | 3,317 | 3,321 |
| Verbose pytest, inspect test, rerun failure | 9,795 | 27,863 | 27,867 |

The navigation case yielded three candidate spans (~1,471 tokens after
reference costs by the four-character heuristic). The verbose run had
99 individual passing lines (~1,980 tokens before any replacement). The
quiet run had none. These workloads deliberately exercise the patterns;
they do not establish their frequency in normal development.

### Overlapping reads

Run `PATH="$PWD/.venv/bin:$PATH" bun --no-install experiments/overlap.mjs`
to check edits, multiple earlier ranges, missing context and malformed
numbering. The plugin requires a matching file path, line numbers and text.
Each range must have at least eight consecutive lines from one earlier
visible read and save at least 512 UTF-16 units after its reference.
The SDK workflow reconstructs every shortened read from the outgoing
request and checks it against the original session export.

To count the full input using the pinned tokenizer, run
`PATH="$PWD/.venv/bin:$PATH" "$work/eval/bin/python" experiments/read_scale.py "$work/model.gguf" --workflows`.
On the navigation fixture, tool text including replay fell from 53,601
to 43,708 UTF-16 units (18.5%). Across all model requests including
tool schemas, the input proxy fell from 48,696 to 45,624 tokens (6.3%).
Excluding reused prefixes it fell from 13,410 to 11,579. Both pytest
controls were unchanged. Actions were scripted: this does not establish
end-to-end task savings or meet the release gate.

### Overlapping local searches

The search workflow runs two overlapping `grep` queries and two `glob`
patterns. It reconstructs every result from the text actually visible in
each outgoing request, then compares it to the original session export.
The plugin groups at least four identical matches when a reference saves
at least 512 UTF-16 units. Grep references retain file headings and line
numbers. Glob references identify rows in earlier visible results, even if
the order changes. Web searches are excluded.

Run `PATH="$PWD/.venv/bin:$PATH" bun --no-install experiments/search.mjs`
for changed results, missing history, different paths, truncation and
full-output requests. The `--workflows` tokenizer check measured 50,162
vs 43,480 estimated input tokens (13.3% fewer) in the scripted search
session. Excluding shared prefixes, the estimate fell from 12,480 to
9,890. This checks input size and recoverability, not task completion.

### Repeated terminal output

The terminal workflow runs `cat inventory.txt` three times and changes the
file before the last call. The harness verifies that the second result
references an identical, visible first result, that the third result contains
the changed text and that all original outputs remain in the export.
The `--workflows` tokenizer check counted 45,765 vs 39,026 input tokens
(14.7% fewer), or 16,612 vs 13,241 excluding reused prefixes. This measures
a scripted repeat, not a typical session or a provider bill.

`experiments/pytest-output.mjs` also checks different directories, missing
history, mixed output, errors and full-output requests. Only plain terminal
results of at least 1,024 UTF-16 units qualify for deduplication.

### Verbose pytest output

The same `--workflows` benchmark also checks a real pytest run with one
failure and 99 passing tests. It compares every line other than the passing
rows and the new marker against the original export, including the failing
case, traceback and exit code 1. Standard pytest reports must have at least
eight matching pass rows, a matching summary count and a net reduction of
at least 512 UTF-16 units. Run `PATH="$PWD/.venv/bin:$PATH" bun --no-install
experiments/pytest-output.mjs` for warnings, all-passing runs, full output
requests and unsupported formats.

On this scripted workflow, the pinned tokenizer counted 32,421 input tokens
with original results and 26,562 with passing rows folded (18.1% fewer).
Excluding shared prefixes, the proxy fell from 8,902 to 6,949. Quiet
pytest output was unchanged. This measures input volume, not whether an
agent can fix the failure or how many retries it needs.

## What counts as a material improvement?

`material_gate` requires every baseline success to be preserved, a positive
baseline completion count, **at least 10% fewer total tokens and at least
1,000 fewer tokens per six-task suite**, averaged across seeds. These are
initial engineering targets, not a conversion to dollars or plan limits.
The earlier 5% improvements below do not clear this bar. Neither a large
single request reduction nor a favorable tokens-per-success ratio is enough.

## Repeated-read scale check

After the setup above, run `npm ci --prefix experiments` to install the
pinned OpenCode SDK, then:

```sh
PATH="$work/eval/bin:$PATH" "$work/eval/bin/python" experiments/read_scale.py "$work/model.gguf" --verify
```

The SDK reads generated source files with a scripted model transport.
For each outgoing request, the harness reconstructs the uncompressed
comparison by restoring each reference from the first full read. It checks
that the restored results are present in the unmodified session export with
event persistence both on and off. The measurement uses the persistence-on
run only. Input is tokenized as compact JSON `[tools,messages]` with the
pinned Qwen tokenizer. `full` counts all requests; `fresh` excludes each
request's longest exact token prefix shared with the immediately preceding
request. These are input proxies, not a provider chat template, actual
cache hits, billed tokens, or evidence of how often agents repeat reads.

`--verify` additionally runs the local model on three isolated lookup
questions after replaying the 100-line read history. It compares the exact
integer answers with the fixture generator. These six real completions
are separate from the scripted SDK input-volume check.

[Results with the 90a93a2 plugin](read-scale-90a93a2.json), three reads
of the same generated file across four model requests:

| Lines | Full input reduction | Relative | New input reduction with prefix reuse |
|---:|---:|---:|---:|
| 20 | 0 | 0% | 0 |
| 100 | 7,423 | 18.4% | 4,950 |
| 300 | 24,223 | 32.8% | 16,150 |
| 800 | 66,223 | 41.9% | 44,150 |

A single 300-line read and a changed second read both produced zero
reduction. For the local lookup check, expanded vs compact input plus
output totaled 20,907 vs 7,245 tokens. Both answered only the last
question correctly (1/3). The low accuracy limits this to an initial
context-retention check. It cannot establish equivalent coding outcomes
or pass the separate six-task material improvement test.

## Intervention policy results

The primary check is now **lower total tokens without losing any successful
task/seed pair**. `savings_gate` also requires at least one baseline success.
Extra successes cannot compensate for a regression. `shared_tokens_saved`
shows the difference on pairs where both arms succeeded, separately from
the all-attempt result. Neither metric estimates subscription savings.

Run the command above with `--suite validation` for six additional edits
covering named sources, conflicting defaults and literal overrides. The
fixtures were committed before the policy change. Both engines used
separate installations. A mixed-version run during installation was discarded.

| Suite, 18 attempts per arm | Agent alone | Previous talloc | Revised talloc | Revised vs alone |
|---|---:|---:|---:|---:|
| Original | 4,329 / 3 passed | 4,329 / 6 | 4,086 / 6 | 5.61% fewer |
| Validation | 3,471 / 9 passed | 3,493 / 14 | 3,297 / 15 | 5.01% fewer |

The revised engine preserved every successful pair from both comparisons.
Across both suites it used **439 fewer tokens than the previous engine**
(7,822 → 7,383) and **417 fewer than the agent alone** (7,800 → 7,383).
It supplied 18 hints instead of 33. The suites are small and repeated
seeds often yielded identical behavior; these are not 36 independent tasks.

- Original: the 243-token reduction came entirely from suppressing hints on
  two still-failing tasks. The six previously successful edits cost the same.
- Validation: the nine edits successful with and without talloc used 411
  fewer tokens with talloc. The search locale lookup avoided a read. Across
  all attempts the remaining tasks offset part of that benefit. Versus the
  previous engine, the 14 shared successes saved 194 tokens; the revised
  engine also recovered one production-channel edit.
- These results test retrieval, not loop prevention. There were no retries.
  Scores remain too low to extrapolate to full development sessions.

Raw data: [original before](results-c5cde34.json), [original after](original-a5754d5.json),
[validation before](validation-7a17e27.json), [validation after](validation-a5754d5.json).

## First results

**No net token reduction.** At revision `c5cde34`, both arms consumed
4,329 tokens across 18 attempts. The agent with talloc completed one more
distinct task, repeated across all three seeds. The other four tasks
failed in both arms. This does not meet the positive savings gate.

| Metric | Baseline | With talloc |
|---|---:|---:|
| Accepted edits | 3/18 | 6/18 |
| Input | 4,206 | 4,221 |
| Output | 123 | 108 |
| Total tokens per accepted edit, failures included | 1,443 | 721.5 |
| Model requests | 27 | 24 |
| File reads / failed reads / retries | 9 / 3 / 0 | 6 / 3 / 0 |
| Peak input tokens | 203 | 188 |
| Total wall time | 47.041 s | 47.270 s |

The 15 hints contributed 624 input tokens, already counted. Hook and bridge
time totaled 1.060 s inside the talloc arm; initialization took another
117 ms. Each seed produced identical suite totals (1,443 each, SD 0).
The lower tokens per accepted edit reflects the additional successes,
not a reduction in overall usage. No repeated-error advisory fired.

| Task, per seed | Baseline tokens | With talloc | Correct |
|---|---:|---:|---|
| Dashboard port fix | 143 | 188 | Neither |
| Invoice delimiter | 345 | 178 | Talloc only |
| Queue handoff | 151 | 192 | Neither |
| Conflicting retry limits | 148 | 187 | Neither |
| Missing file fallback | 504 | 504 | Both |
| Explicit port override | 152 | 194 | Neither |

The invoice task avoided a second request, saving 167 tokens per seed.
Four other tasks added exactly 167 combined. In particular the legacy
retry limit and the default port were poor matches for the user's intent.
Both controls failed even without hints, so the failures cannot be attributed
to talloc. Prioritize abstaining on conflicting evidence and explicit
overrides, then validate on **new** tasks with stronger baseline accuracy.

[Raw paired results](results-c5cde34.json) · [Earlier pilot](pilot-9a44599.json).
The pilot at `9a44599` used unconstrained commands and a different system
prompt. Both arms failed every edit, often due to invalid command syntax
(3,056 baseline vs 3,722 with talloc). It is reported separately, not pooled.
