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
  close()
  console.log("Pass summaries, warning preservation, full-output requests and fallbacks passed.")
} finally {
  rmSync(directory, { recursive: true, force: true })
}
