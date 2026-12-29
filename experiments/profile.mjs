// Exercise the generated OpenCode plugin with a known category mix.
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { pathToFileURL } from "node:url"

const root = mkdtempSync(join(tmpdir(), "talloc-profile-"))
const env = { PATH: process.env.PATH, XDG_DATA_HOME: root }
const cli = (...args) => execFileSync("talloc", args, { cwd: root, env, encoding: "utf8" })
const location = { directory: root }
const hooks = {}
const privateText = "private_sample_42"
const user = text => ({ role: "user", content: [{ type: "text", text }] })
const messages = [user(privateText), user("task")]
function tool(name, input, size) {
  const call = { id: String(messages.length), name }
  messages.push({ role: "assistant", content: [{ ...call, type: "tool-call", input }] })
  const value = privateText.padEnd(size, "x")
  messages.push({ role: "tool", content: [{ ...call, type: "tool-result", result: { type: "text", value } }] })
}
try {
  cli("init", "-y", "--auto-sync")
  const plugin = (await import(pathToFileURL(join(root, ".opencode/plugins/talloc-memory.js")))).default
  const cleanup = await plugin.setup({ location, session: {
    hook: (name, handler) => { hooks[name] = handler },
    get: async ({ sessionID }) => ({ id: sessionID, location, fork: sessionID === "ignored" }),
  } })
  tool("grep", { pattern: privateText }, 400)
  tool("shell", { command: `uv run pytest ${privateText}` }, 8000)
  tool("shell", { command: "npm run build" }, 1200)
  tool("shell", { command: "pwd" }, 200)
  tool("custom", {}, 80)
  for (const sessionID of ["active", "ignored"]) await hooks.context({ sessionID, messages })
  const deadline = Date.now() + 5000
  while (!cli("status").includes("hook calls: 1")) {
    assert(Date.now() < deadline, "Expected just the supported session")
    await Bun.sleep(100)
  }
  cleanup()
  const report = cli("status")
  for (const [label, count] of [["Search", "100"], ["Test output", "2,000"], ["Build output", "300"],
                                ["Terminal", "50"], ["Other tools", "20"], ["Latest user text", "1"]]) {
    assert.match(report, new RegExp(`${label}[^\\d\\n]+${count}\\s`))
  }
  const dump = execFileSync("python3", ["-c", `import sqlite3
print("\\n".join(sqlite3.connect("talloc/usage.sqlite3").iterdump()))`], { cwd: root, encoding: "utf8" })
  assert(!dump.includes(privateText))
  console.log(report)
} finally {
  rmSync(root, { recursive: true, force: true })
}
