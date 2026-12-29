// Test the generated plugin independently of SDK message serialization.
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { pathToFileURL } from "node:url"

const directory = mkdtempSync(join(tmpdir(), "talloc-pytest-"))
const hooks = {}
function log(count, extra = "") {
  const rows = Array.from({ length: count }, (_, i) =>
    `tests/test_orders.py::test_discount[${i}] PASSED                    [ 50%]`)
  return ["===== test session starts =====", "platform linux -- Python 3.12, pytest-8.4.2",
    ...rows, extra, `===== ${count} passed in 0.01s =====`].join("\n")
}

async function render(value, prompt = "Run all tests", command = "uv run pytest -v") {
  const tool = { id: "one", name: "shell" }
  const original = [
    { role: "user", content: [{ type: "text", text: prompt }] },
    { role: "assistant", content: [{ ...tool, type: "tool-call", input: { command } }] },
    { role: "tool", content: [{ ...tool, type: "tool-result", result: { type: "text", value } }] },
  ]
  const messages = [...original]
  await hooks.context({ sessionID: "fixture", messages })
  assert.equal(original[2].content[0].result.value, value)
  return messages[2].content[0].result.value
}

async function repeat(results, options = {}, prompt = "Inspect the project") {
  const messages = [{ role: "user", content: [{ type: "text", text: prompt }] }]
  for (const [index, result] of results.entries()) {
    const tool = { id: `call-${index}`, name: "shell" }
    const input = { command: "git status", ...(index ? options : {}) }
    messages.push({ role: "assistant", content: [{ ...tool, type: "tool-call", input }] })
    messages.push({ role: "tool", content: [{ ...tool, type: "tool-result", result }] })
  }
  const original = structuredClone(messages)
  const context = [...messages]
  await hooks.context({ sessionID: "fixture", messages: context })
  assert.deepEqual(messages, original)
  return context.at(-1).content[0].result
}

try {
  execFileSync("talloc", ["init", "-y", "--auto-sync"], {
    cwd: directory, env: { PATH: process.env.PATH, XDG_DATA_HOME: directory },
  })
  const plugin = (await import(pathToFileURL(join(directory, ".opencode/plugins/talloc-memory.js")))).default
  const location = { directory }
  const close = await plugin.setup({ location, session: {
    hook: (name, handler) => { hooks[name] = handler },
    get: async () => ({ location }),
  } })
  const full = log(25)
  const compact = await render(full)
  assert(compact.includes("25 passing test names omitted") && compact.includes("25 passed in"))
  const warnings = "===== warnings summary =====\nDeprecationWarning: old API\ntest_fake.py::test_x PASSED [ 99%]"
  assert((await render(log(25, warnings))).includes(warnings))
  for (const prompt of ["Show the full output", "Which tests passed?", "List test names", "Show verbose output"]) {
    assert.equal(await render(full, prompt), full)
  }
  for (const command of ["cat output.log", "pytest -v | tee log", "pytest -s"]) {
    assert.equal(await render(full, undefined, command), full)
  }
  for (const output of [log(3), full.split("===== 25 passed")[0], full.replace("25 passed", "80 passed")]) {
    assert.equal(await render(output), output)
  }
  const output = { type: "text", value: "modified: src/app.py\n".repeat(100) }
  const changed = { ...output, value: output.value + "modified: other.py" }
  const error = { type: "error", value: { error: output.value } }
  const exit = { type: "content", value: [output, { type: "text", text: "Exit code: 1" }] }
  assert.match((await repeat([output, output, output])).value, /shell call call-0/)
  assert.deepEqual(await repeat([output]), output)
  assert.deepEqual(await repeat([output, changed, output]), output)
  assert.deepEqual(await repeat([output, error, output]), output)
  assert.deepEqual(await repeat([output, exit, output]), output)
  assert.deepEqual(await repeat([output, output], {}, "Show the full output"), output)
  for (const options of [{ workdir: "src" }, { command: "git diff" }, { background: true }]) {
    assert.deepEqual(await repeat([output, output], options), output)
  }
  for (const item of [error, exit, { type: "text", value: "ok" },
                      { type: "text", value: output.value + "Exit code: 1" },
                      { type: "text", value: output.value + "[Output truncated]" }]) {
    assert.deepEqual(await repeat([item, item]), item)
  }
  close()
  console.log("Terminal repeats, pytest summaries, full-output requests and fallbacks passed.")
} finally {
  rmSync(directory, { recursive: true, force: true })
}
