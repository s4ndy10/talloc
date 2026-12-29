// Exercise the installed hook with file changes and missing context.
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { pathToFileURL } from "node:url"

const directory = mkdtempSync(join(tmpdir(), "talloc-overlap-"))
const hooks = {}
function read(id, start, end, change = 0, path = "app.js") {
  const input = { path, offset: start, limit: end - start + 1 }
  const lines = [`Read file ${path}, lines ${start}-${end}`]
  for (let n = start; n <= end; n++) {
    lines.push(`${n}: export const item_${n} = "${n === change ? "UPDATED" : "original"}";`)
  }
  lines.push(`[Output truncated. Continue reading with offset: ${end + 1}]`)
  const result = { type: "text", value: lines.join("\n") }
  return [
    { role: "assistant", content: [{ type: "tool-call", name: "read", id, input }] },
    { role: "tool", content: [{ type: "tool-result", name: "read", id, result }] },
  ]
}

async function render(...calls) {
  const original = calls.flat()
  const snapshot = structuredClone(original)
  const messages = [...original]
  await hooks.context({ sessionID: "fixture", messages })
  assert.deepEqual(original, snapshot)
  return messages.at(-1).content[0].result.value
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
  const first = read("a", 1, 200)
  const second = read("b", 100, 300)
  const third = read("c", 150, 250)
  const changed = await render(first, read("edited", 100, 300, 150))
  assert(changed.includes("100-149 unchanged; see read a"))
  assert(changed.includes('150: export const item_150 = "UPDATED";'))
  assert(changed.includes("151-200 unchanged; see read a"))
  assert(changed.includes("201: export const item_201"))
  assert(changed.endsWith("[Output truncated. Continue reading with offset: 301]"))
  const across = await render(first, second, third)
  assert(across.includes("150-200 unchanged; see read a"))
  assert(across.includes("201-250 unchanged; see read b"))
  assert.equal(await render(third), third[1].content[0].result.value)
  assert.equal(await render(read("other", 1, 200, 0, "other.js"), second), await render(second))
  assert.equal(await render(first, read("tiny", 198, 260)), await render(read("tiny", 198, 260)))
  const malformed = read("bad", 100, 300)
  const result = malformed[1].content[0].result
  result.value = result.value.replace("\n155: ", "\n999: ")
  assert.equal(await render(first, malformed), result.value)
  close()
  console.log("Changed lines, range references, missing history and fallback checks passed.")
} finally {
  rmSync(directory, { recursive: true, force: true })
}
