// Check the installed search hook without accessing any real project data.
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { pathToFileURL } from "node:url"

const directory = mkdtempSync(join(tmpdir(), "talloc-search-"))
const hooks = {}
const rows = Array.from({ length: 25 }, (_, i) => `  Line ${i + 1}: const item_${i} = "${"x".repeat(60)}";`)
const text = ["Found 25 matches", "src/app.ts:", ...rows].join("\n")
const notice = "(Results are truncated: showing first 25 results. Consider using a more specific path or pattern.)"

function search(id, value, name = "grep", path = ".") {
  const input = { path, pattern: "item" }
  const result = { type: "text", value }
  return [
    { role: "assistant", content: [{ type: "tool-call", name, id, input }] },
    { role: "tool", content: [{ type: "tool-result", name, id, result }] },
  ]
}

async function render(calls, prompt = "Find the entries") {
  const original = [{ role: "user", content: [{ type: "text", text: prompt }] }, ...calls.flat()]
  const before = structuredClone(original)
  const messages = [...original]
  await hooks.context({ sessionID: "fixture", messages })
  assert.deepEqual(original, before)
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
  const first = search("one", text)
  const changed = text.replace(rows[12], "  Line 13: updated") + "\n\n" + notice
  const partial = await render([first, search("two", changed)])
  assert(partial.startsWith("Found 25 matches\nsrc/app.ts:\n[talloc: lines 1,2,"))
  assert(partial.includes("\n  Line 13: updated\n[talloc: lines 14,15,"))
  assert(partial.endsWith(notice))
  const other = text.replace("app.ts", "other.ts")
  assert.equal(await render([first, search("two", other)]), other)
  assert.equal(await render([first, search("two", text, "grep", "lib")]), text)
  assert.equal(await render([first, search("two", text)], "Show all matches"), text)
  assert.equal(await render([search("two", changed)]), changed)
  const tiny = "Found 1 matches\nsrc/app.ts:\n" + rows[0]
  assert.equal(await render([first, search("two", tiny)]), tiny)
  const paths = rows.map((_, i) => `src/inventory/entry_${i}.ts`)
  const more = paths.map(p => p.replace("src", "tests"))
  const a = search("a", paths.join("\n"), "glob")
  const b = search("b", [...paths, ...more].join("\n"), "glob")
  const c = search("c", more.join("\n"), "glob")
  assert((await render([a, b, c])).startsWith("[talloc: path rows 2,3,4,"))
  assert((await render([a, b, c])).endsWith("see glob b]"))
  close()
  console.log("Search changes, scope, truncation, full output and visible path references passed.")
} finally {
  rmSync(directory, { recursive: true, force: true })
}
