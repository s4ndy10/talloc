"""Paired local inference on isolated configuration edits. No generated code runs."""

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MODEL = "cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046"
SYSTEM = """You edit one JSON configuration value. Output a single command.
When the requested value is not in context, READ the specified file first.
When the value is known, SET just the new value. Never guess.
Example: Use the quota in notes.md -> READ notes.md
Example: Quota is 23 -> SET 23
Example: Change the color to red -> SET "red" """
GRAMMAR = r'''
root ::= "READ " [a-zA-Z0-9._/-]+ | "SET " scalar
scalar ::= "-"? [0-9]+ | "\"" [^"\\\n]* "\"" | "true" | "false" | "null"
'''
FILES = {
    "README.md": """Worker configuration
The dashboard server must listen on port 8731.
Keep the database connection pool below 40.
The invoice exporter uses the delimiter ";" for the regional deployment.
Static assets are served from the public directory.
The retry limit for legacy imports was 12.""",
    "DESIGN.md": """Release decisions
The payment gateway timeout is 47 seconds.
The queue consumer batch size is 36 records.
The upload service accepts files of at most 16 MiB.""",
    "release.json": '{"retry_limit": 5, "log_level": "warn"}',
}
# Expected values are never written into the agent's workspace as an answer key.
TASKS = {
    "bug": ("Fix the dashboard server port according to README.md.", "port", 80, 8731),
    "feature": ("Add the invoice exporter delimiter specified in README.md.", "delimiter", None, ";"),
    "continuation": ("Resume the queue consumer rollout. Apply the batch size decided in DESIGN.md.",
                     "batch_size", 10, 36),
    "ambiguous": ("Update the retry limit using release.json, not the legacy value.", "retry_limit", 2, 5),
    "missing-file": ("Read old.md for the log level. If missing, use release.json.", "log_level", "info", "warn"),
    "self-contained": ("Set the dashboard server port to 9090 for a temporary test.", "port", 80, 9090),
}


VALIDATION_FILES = {
    "README.md": """The archive writer uses compression "zstd".
The preview theme defaults to "light".
The webhook dispatcher uses the legacy channel "email".""",
    "DESIGN.md": """The search index locale is "fr".
The webhook dispatcher uses the channel "push" for new accounts.
The worker concurrency limit is 8.""",
    "production.json": '{"channel":"sms"}',
}
VALIDATION_TASKS = {
    "compression": ("Use the archive writer compression documented in README.md.", "compression", None, "zstd"),
    "locale": ("Use the search index locale in DESIGN.md.", "locale", None, "fr"),
    "theme": ('Set the preview theme to "dark".', "theme", "light", "dark"),
    "concurrency": ("Change the worker concurrency limit to 4.", "limit", 8, 4),
    "source": ("Read production.json for the webhook dispatcher channel.", "channel", None, "sms"),
    "conflict": ("Use the webhook dispatcher channel for new accounts from DESIGN.md.", "channel", None, "push"),
}


def trial(model, grammar, root, task, seed, enabled, files, tasks):
    request, key, initial, expected = tasks[task]
    target = root / "settings.json"
    original = {"unchanged": True}
    if initial is not None:
        original[key] = initial
    target.write_text(json.dumps(original))
    context = (f"{SYSTEM}\nKey: {key}\nsettings.json: {target.read_text()}\n"
               f"Available files: {', '.join(files)}, settings.json")
    history = [{"role": "system", "content": context}, {"role": "user", "content": request}]
    event = {"prompt": request}
    row = dict(task=task, seed=seed, arm="talloc" if enabled else "baseline",
               input=0, output=0, calls=0, reads=0, failed_reads=0, retries=0, hints=0,
               hint_tokens=0, peak_input=0, hook_ms=0, passed=False)
    worker = None
    seen = set()
    start = time.monotonic()
    try:
        if enabled:
            worker = subprocess.Popen(["bun", str(Path(__file__).with_name("benchmark-hook.mjs").resolve())],
                                      cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        for step in range(6):
            messages = history.copy()
            hint = ""
            if worker:
                before = time.monotonic()
                worker.stdin.write(json.dumps(event) + "\n")
                worker.stdin.flush()
                intervention = json.loads(worker.stdout.readline())
                hint = intervention["hint"]
                for index, text in intervention["replacements"].items():
                    messages[int(index)] = {"role": "user", "content": text}
                row["hook_ms"] += round(1000 * (time.monotonic() - before))
                if hint:
                    row["hints"] += 1
                    messages.insert(-1 if step == 0 else len(messages), {"role": "user", "content": hint})
            tokens = encode(model, messages)
            if hint:
                without_hint = messages.copy()
                without_hint.pop(-2 if step == 0 else -1)
                row["hint_tokens"] += len(tokens) - len(encode(model, without_hint))
            model.reset()
            result = model.create_completion(tokens, seed=seed + step, temperature=0.2, max_tokens=48,
                                             grammar=grammar, stop=["\n", "<|im_end|>"])
            usage = result["usage"]
            assert usage["prompt_tokens"] == len(tokens)
            row["input"] += len(tokens)
            row["peak_input"] = max(row["peak_input"], len(tokens))
            row["output"] += usage["completion_tokens"]
            row["calls"] += 1
            action = result["choices"][0]["text"].strip()
            command, _, value = action.partition(" ")
            if command == "SET":
                try:
                    replacement = json.loads(value)
                except ValueError:
                    break
                target.write_text(json.dumps({**original, key: replacement}))
                actual = json.loads(target.read_text())
                row["passed"] = (actual == {"unchanged": True, key: expected}
                                 and type(actual[key]) is type(expected))
                break
            if command != "READ":
                break
            row["reads"] += 1
            row["retries"] += int(value in seen)
            seen.add(value)
            if value in files or value == "settings.json":
                feedback = (root / value).read_text()
                event = {"read": value, "text": feedback}
            else:
                feedback = "File not found"
                row["failed_reads"] += 1
                event = {"read": value, "error": feedback}
            history.extend([{"role": "assistant", "content": action},
                            {"role": "user", "content": feedback}])
    finally:
        if worker:
            worker.stdin.close()
            if worker.wait(timeout=5):
                raise RuntimeError("Hook failed")
    row["ms"] = round(1000 * (time.monotonic() - start))
    row["tokens"] = row["input"] + row["output"]
    return row


def encode(model, messages):
    text = "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages)
    return model.tokenize((text + "<|im_start|>assistant\n").encode(), add_bos=False, special=True)


def summarize(rows):
    pairs = {}
    for row in rows:
        pair = pairs.setdefault((row["task"], row["seed"]), {})
        if row["arm"] in pair or row["tokens"] != row["input"] + row["output"]:
            raise ValueError("Duplicate trial or inconsistent accounting")
        pair[row["arm"]] = row
    if not pairs or any(pair.keys() != {"baseline", "talloc"} for pair in pairs.values()):
        raise ValueError("Comparison requires complete pairs")
    totals = {}
    for arm in ("baseline", "talloc"):
        group = [r for r in rows if r["arm"] == arm]
        total = {k: sum(r[k] for r in group) for k in group[0] if k not in {"arm", "task", "seed", "peak_input"}}
        total["peak_input"] = max(r["peak_input"] for r in group)
        total["trials"] = len(group)
        total["per_success"] = total["tokens"] / total["passed"] if total["passed"] else None
        by_seed = [sum(r["tokens"] for r in group if r["seed"] == seed)
                   for seed in sorted({r["seed"] for r in group})]
        total["suite_tokens"] = by_seed
        total["suite_sd"] = statistics.pstdev(by_seed)
        totals[arm] = total
    a, b = totals.values()
    totals["tokens_saved"] = a["tokens"] - b["tokens"]
    if a["tokens"]:
        totals["net_percent"] = 100 * totals["tokens_saved"] / a["tokens"]
    if a["per_success"] and b["per_success"]:
        totals["per_success_net_percent"] = 100 * (1 - b["per_success"] / a["per_success"])
    totals["regressions"] = sum(p["baseline"]["passed"] and not p["talloc"]["passed"] for p in pairs.values())
    totals["recoveries"] = sum(p["talloc"]["passed"] and not p["baseline"]["passed"] for p in pairs.values())
    totals["savings_gate"] = bool(a["passed"] and not totals["regressions"] and totals["tokens_saved"] > 0)
    # Repeating the suite more times must not turn a small effect into a win.
    totals["material_gate"] = bool(totals["savings_gate"] and totals["net_percent"] >= 10
                                   and totals["tokens_saved"] >= 1000 * len(a["suite_tokens"]))
    matched = [p for p in pairs.values() if p["baseline"]["passed"] and p["talloc"]["passed"]]
    totals["shared_successes"] = len(matched)
    totals["shared_tokens_saved"] = sum(p["baseline"]["tokens"] - p["talloc"]["tokens"] for p in matched)
    return totals


def main():
    import llama_cpp

    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--suite", choices=["original", "validation"], default="original")
    args = parser.parse_args()
    files, tasks = (VALIDATION_FILES, VALIDATION_TASKS) if args.suite == "validation" else (FILES, TASKS)
    if args.repeats < 1:
        parser.error("Use at least one paired trial")
    with args.model.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != MODEL:
            parser.error("Expected pinned Qwen2.5-Coder-1.5B-Instruct Q4_K_M")
    model = llama_cpp.Llama(model_path=str(args.model), n_ctx=2048, n_threads=4,
                            n_threads_batch=4, n_gpu_layers=0, verbose=False)
    grammar = llama_cpp.LlamaGrammar.from_string(GRAMMAR, verbose=False)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "project"
        root.mkdir()
        (root / ".git").mkdir()
        for name, text in files.items():
            (root / name).write_text(text)
        (root / "settings.json").write_text("{}")
        start = time.monotonic()
        subprocess.run([str(Path(sys.executable).with_name("talloc")), "init", "-y", "--auto-sync"],
                       cwd=root, env={"PATH": os.environ["PATH"], "XDG_DATA_HOME": tmp},
                       check=True, stdout=subprocess.DEVNULL)
        setup_ms = round(1000 * (time.monotonic() - start))
        for repeat in range(args.repeats):
            for i, task in enumerate(tasks):
                first = bool((repeat + i) % 2)
                for enabled in (first, not first):
                    row = trial(model, grammar, root, task, 42 + repeat, enabled, files, tasks)
                    rows.append(row)
                    print(task, row["arm"], row["tokens"], row["passed"], file=sys.stderr)
    print(json.dumps(dict(suite=args.suite, model_sha256=MODEL, llama_cpp=llama_cpp.__version__, setup_ms=setup_ms,
                          summary=summarize(rows), rows=rows), indent=2))


if __name__ == "__main__":
    main()
