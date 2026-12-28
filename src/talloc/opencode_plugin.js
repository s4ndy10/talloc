// Managed by talloc. Local installation only; do not commit this generated file.
import { spawn } from "node:child_process"

const { root, python, dataHome } = TALLOC_SETTINGS

async function sync(ctx, sessionID, signal) {
  const { id, location, parentID, fork, tokens } = await ctx.session.get({ sessionID })
  if (id !== sessionID || location.directory !== root || parentID || fork || signal.aborted) return
  const history = await ctx.session.context({ sessionID })
  if (signal.aborted || history.some(m => ["location-switched", "compaction"].includes(m.type))) return
  const messages = history.filter(m => m.type === "assistant")
    .map(({ id, finish, tokens }) => ({ type: "assistant", id, finish, tokens }))
  if (!messages.length || messages.some(m => !m.finish || !m.tokens)) return
  const payload = JSON.stringify({ info: { id, location: { directory: root }, tokens }, messages })
  const child = spawn(python, ["-I", "-m", "talloc.collect"], {
    cwd: root, env: { XDG_DATA_HOME: dataHome }, timeout: 5000, signal,
    stdio: ["pipe", "ignore", "ignore"],
  })
  child.on("error", () => {})
  child.stdin.on("error", () => {})
  child.stdin.end(payload)
}

export default {
  id: "talloc",
  async setup(ctx) {
    if (ctx.location.directory !== root) return
    const controller = new AbortController()
    const { signal } = controller
    const timers = new Map()
    const types = ["session.idle", "session.execution.succeeded", "session.execution.failed",
      "session.execution.interrupted", "session.usage.updated"]
    async function observe() {
      for await (const event of ctx.event.subscribe({ signal, types })) {
        if (signal.aborted) break
        if (event.location && event.location.directory !== root) continue
        const { sessionID } = event.data
        clearTimeout(timers.get(sessionID))
        timers.set(sessionID, setTimeout(() => {
          timers.delete(sessionID)
          sync(ctx, sessionID, signal).catch(() => {})
        }, event.type === "session.usage.updated" ? 1500 : 200))
      }
    }
    observe().catch(() => {})
    return () => {
      controller.abort()
      for (const timer of timers.values()) clearTimeout(timer)
    }
  },
}
