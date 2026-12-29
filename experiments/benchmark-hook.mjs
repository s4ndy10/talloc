// Drive the installed hook with fixture events, without loading user configuration.
import { pathToFileURL } from "node:url"
import { resolve } from "node:path"
import { createInterface } from "node:readline"

const plugin = (await import(pathToFileURL(resolve(".opencode/plugins/talloc-memory.js")))).default
const hooks = {}
const location = { directory: process.cwd() }
const cleanup = await plugin.setup({ location, session: {
  hook: (name, handler) => { hooks[name] = handler },
  get: async () => ({ location }),
} })
const sessionID = "fixture"
const messages = []
for await (const line of createInterface({ input: process.stdin })) {
  const { prompt, read, error, text } = JSON.parse(line)
  if (prompt) {
    await hooks.prompt({ sessionID, prompt: { text: prompt } })
    messages.push({ role: "user", content: [{ type: "text", text: prompt }] })
  } else {
    const tool = { id: String(messages.length), name: "read" }
    messages.push({ role: "assistant", content: [{ ...tool, type: "tool-call", input: { path: read } }] })
    const result = error ? { type: "error", value: { error } } : { type: "text", value: text }
    messages.push({ role: "tool", content: [{ ...tool, type: "tool-result", result }] })
  }
  const context = [...messages]
  await hooks.context({ sessionID, messages: context })
  const hint = context.find(m => m.role === "user" && !messages.includes(m))
  const replacements = {}
  for (const [index, m] of context.entries()) {
    if (m.role === "tool" && !messages.includes(m)) {
      // Fixture history has one extra system message before the prompt.
      replacements[index + 1] = m.content[0].result.value
    }
  }
  console.log(JSON.stringify({ hint: hint?.content[0].text ?? "", replacements }))
}
cleanup()
