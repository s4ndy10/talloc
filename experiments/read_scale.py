"""Measure input volume on scripted SDK reads, not provider charges or task quality."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import llama_cpp

from benchmark import MODEL, encode


def count(tokenizer, requests, key):
    previous = []
    full = fresh = 0
    for request in requests:
        body = request[key]
        # Count tool schemas too. Serialize them first so new messages append
        # to the previous prefix, independent of JSON property insertion order.
        payload = [body["tools"], body["messages"]]
        tokens = tokenizer.tokenize(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(),
                                    add_bos=False)
        shared = len(os.path.commonprefix([previous, tokens]))
        full += len(tokens)
        fresh += len(tokens) - shared
        previous = tokens
    return {"full": full, "fresh": fresh}


def lookup(model, case, key):
    """Replay the three SDK read results, then ask one independently scored question."""
    messages = [{"role": "system", "content": "Answer using the file contents. Return just one integer."}]
    for message in case["requests"][-1][key]["messages"]:
        if message["role"] == "tool":
            messages.append({"role": "assistant", "content": "READ sample.txt " + message["tool_call_id"]})
            messages.append({"role": "user", "content": message["content"]})
    records = []
    for line in (13, 52, 91):
        question = {"role": "user", "content": f"What is the timeout for original_{line}? Return only the number."}
        tokens = encode(model, messages + [question])
        model.reset()
        result = model.create_completion(tokens, temperature=0, max_tokens=12, stop=["\n", "<|im_end|>"])
        answer = result["choices"][0]["text"].strip()
        passed = bool(re.fullmatch(r"\d+", answer)) and int(answer) == line * 11
        records.append({"index": line, "passed": passed, "input": len(tokens),
                        "output": result["usage"]["completion_tokens"]})
    return records


def main():
    path = Path(sys.argv[1])
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != MODEL:
            raise ValueError("Use the same pinned tokenizer as benchmark.py")
    verify = "--verify" in sys.argv
    tokenizer = llama_cpp.Llama(model_path=str(path), vocab_only=not verify, verbose=False,
                                 n_ctx=8192, n_threads=4, n_threads_batch=4, n_gpu_layers=0)
    sdk = Path(__file__).with_name("accounting.mjs")
    workflows = "--workflows" in sys.argv
    suite = "--workflows" if workflows else "--reads"
    with tempfile.TemporaryDirectory() as home:
        result = subprocess.run(["bun", "--no-install", sdk, suite, "--measure"],
                                env={"PATH": os.environ["PATH"], "HOME": home}, timeout=60,
                                stdout=subprocess.PIPE, check=True)
    rows = []
    for line in result.stdout.splitlines():
        case = json.loads(line)
        before = count(tokenizer, case["requests"], "expanded")
        after = count(tokenizer, case["requests"], "body")
        saved = {key: before[key] - after[key] for key in before}
        if case["scenario"].get("workflow") in {"navigation", "verbose", "terminal", "search"}:
            assert saved["full"] > 0 and saved["fresh"] > 0
        elif not case["scenario"].get("repeats"):
            assert before == after
        row = {**case["scenario"], "expanded": before, "compact": after, "saved": saved}
        if verify and row.get("lines") == 100:
            row["lookup"] = {key: lookup(tokenizer, case, key) for key in ("expanded", "body")}
        rows.append(row)
    assert len(rows) == (5 if workflows else 6)
    print(json.dumps({"tokenizer_sha256": MODEL, "llama_cpp": llama_cpp.__version__, "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
