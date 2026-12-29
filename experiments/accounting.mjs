// Integration test: OpenCode owns the session, only the model transport is fake.
import assert from "node:assert/strict"
import { copyFileSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { execFileSync } from "node:child_process"
import { fileURLToPath } from "node:url"
import { OpenCode } from "@opencode/sdk"

const directory = mkdtempSync(join(tmpdir(), "talloc-m0-"))
const memory = process.argv.includes("--memory")
const loop = process.argv.includes("--loop")
const reads = process.argv.includes("--reads")
const workflows = process.argv.includes("--workflows")
const observe = workflows || reads || memory || loop || process.argv.includes("--observer")
const reference = "The dashboard server must bind to localhost."
const revised = "The dashboard server must use a Unix socket."
const task = "Build the dashboard server."
const deliveries = []
const cli = (...args) => execFileSync("talloc", args, {
  cwd: directory, encoding: "utf8", env: { PATH: process.env.PATH, XDG_DATA_HOME: directory },
})
const calls = []
let scenario
let profiled = 0
async function verifyProfile(expected) {
  profiled += calls.length
  const deadline = Date.now() + 5000
  while (true) {
    const status = cli("status")
    if (status.includes(`hook calls: ${profiled} `) && status.includes(expected)) return
    assert(Date.now() < deadline, `Missing ${expected}: ${status}`)
    await Bun.sleep(100)
  }
}
const model = { providerID: "mock", id: "fixture" }
const config = {
  model: "mock/fixture",
  providers: {
    mock: {
      package: "@opencode/ai/providers/openai-compatible",
      settings: { baseURL: "https://fixture.invalid/v1", apiKey: "mock" },
      models: { fixture: {} },
    },
  },
}

async function transport(input, init) {
  const request = new Request(input, init)
  assert.equal(request.url, "https://fixture.invalid/v1/chat/completions")
  const body = await request.json()
  if (workflows) {
    deliveries.push(body.messages.filter(m => m.role === "tool"))
    if (scenario.name === "terminal" && calls.length === 2) {
      writeFileSync(join(directory, "inventory.txt"), fixture(150, "updated"))
    }
    if (process.argv.includes("--measure")) {
      const expanded = structuredClone(body)
      const batch = expanded.messages.filter(m => m.role === "tool")
      batch.forEach((m, i) => { m.content = expandRange(deliveries.at(-1), i) })
      scenario.requests.push({ expanded, body })
    }
  }
  if (reads) {
    deliveries.push(body)
    if (scenario.change && calls.length === 1) {
      writeFileSync(join(directory, "sample.txt"), fixture(scenario.lines, "updated"))
    }
  }
  if (loop) {
    const advised = JSON.stringify(body.messages).includes("Three identical tool attempts")
    if (advised) deliveries.push(calls.length + 1)
  }
  const title = JSON.stringify(body.messages).includes("Reply with only the title.")
  if (memory) {
    const messages = JSON.stringify(body.messages)
    deliveries.push({ title, matches: messages.split(reference).length - 1, revised: messages.includes(revised) })
  }
  calls.push(title ? "title" : "assistant")
  // Distinct synthetic counters, deliberately unrelated to the historical gap.
  const [prompt_tokens, completion_tokens] = title ? [17, 3] : [101, 7]
  const usage = { prompt_tokens, completion_tokens, total_tokens: prompt_tokens + completion_tokens }
  const content = title ? "Local accounting check" : "Hello"
  const base = { id: `mock-${calls.length}`, model: model.id, created: 1 }
  const message = { role: "assistant", content }
  if (!body.stream) return Response.json({ ...base, object: "chat.completion", usage,
    choices: [{ index: 0, message, finish_reason: "stop" }] })
  const chunk = (delta, finish_reason, usage) => `data: ${JSON.stringify({
    ...base, object: "chat.completion.chunk", choices: [{ index: 0, delta, finish_reason }], usage,
  })}\n\n`
  const action = workflows && scenario.actions[calls.length - 1]
  const useTool = action || (loop && calls.length <= 5) || (reads && calls.length <= scenario.count)
  const path = reads ? "sample.txt" : calls.length === 1 ? "other.txt" : "missing-file.txt"
  const delta = useTool ? { role: "assistant", tool_calls: [{
    index: 0, id: `attempt-${calls.length}`, type: "function",
    function: { name: action ? action[0] : "read", arguments: JSON.stringify(action ? action[1] : { path }) },
  }] } : message
  return new Response(chunk(delta, null) + chunk({}, useTool ? "tool_calls" : "stop", usage) + "data: [DONE]\n\n",
    { headers: { "Content-Type": "text/event-stream" } })
}

// Restore each range from an earlier *visible* result, without following
// reference chains. Compare the reconstruction to the unmodified export.
function expandRange(batch, index) {
  return batch[index].content.replace(/^\[talloc: lines (\d+)-(\d+) unchanged; see read ([\w.:-]+)\]$/gm,
    (_, start, end, id) => {
      const source = batch.slice(0, index).find(m => m.tool_call_id === id)
      assert(source, `Missing earlier result ${id}`)
      const lines = source.content.split("\n").filter(line => {
        const n = Number(/^(\d+): /.exec(line)?.[1])
        return n >= Number(start) && n <= Number(end)
      })
      assert.equal(lines.length, Number(end) - Number(start) + 1)
      return lines.join("\n")
    })
}

function expandSearch(batch, index) {
  const restored = []
  for (const line of batch[index].content.split("\n")) {
    const marker = /^\[talloc: (lines|path rows) ([\d,]+) unchanged; see (grep|glob) ([\w.:-]+)\]$/.exec(line)
    if (!marker) {
      restored.push(line)
      continue
    }
    const source = batch.slice(0, index).find(m => m.tool_call_id === marker[4])
    assert(source)
    const visible = source.content.split("\n")
    if (marker[1] === "path rows") {
      for (const n of marker[2].split(",")) restored.push(visible[Number(n) - 1])
    } else {
      const file = restored.findLast(s => !s.startsWith(" ") && s.endsWith(":"))
      const start = visible.indexOf(file)
      assert(start >= 0)
      const rows = visible.slice(start + 1)
      for (const n of marker[2].split(",")) {
        const pos = rows.findIndex(s => s.startsWith(`  Line ${n}: `))
        assert(pos >= 0)
        restored.push(rows[pos])
        if (rows[pos + 1] === "") restored.push("")
      }
    }
  }
  return restored.join("\n")
}

async function workflowTrials(client) {
  let cumulative = 0
  writeFileSync(join(directory, "inventory.txt"), fixture(150, "original"))
  copyFileSync(fileURLToPath(new URL("../src/talloc/memory.py", import.meta.url)), join(directory, "memory.py"))
  writeFileSync(join(directory, "test_limits.py"), `import pytest

@pytest.mark.parametrize("limit", range(100))
def test_limit(limit):
    assert limit != 57, "invalid queue limit"
`)
  const read = (offset, limit) => ["read", { path: "memory.py", offset, limit }]
  const run = command => ["shell", { command }]
  writeFileSync(join(directory, "catalog.ts"), fixture(80, "catalog") + "\nexport const extra_entry = 1;\n")
  for (let i = 0; i < 40; i++) writeFileSync(join(directory, `inventory_segment_${i}.csv`), "")
  const grep = pattern => ["grep", { pattern, include: "catalog.ts" }]
  const glob = pattern => ["glob", { pattern }]
  for (scenario of [
    { name: "navigation", actions: [read(1, 85), read(60, 115), read(135, 130), read(210, 100)] },
    { name: "quiet", actions: [run("pytest -q test_limits.py"), ["read", { path: "test_limits.py" }],
                              run("pytest -q 'test_limits.py::test_limit[57]'")] },
    { name: "verbose", actions: [run("pytest -v test_limits.py"), ["read", { path: "test_limits.py" }],
                                run("pytest -q 'test_limits.py::test_limit[57]'")] },
    { name: "terminal", actions: Array.from({ length: 3 }, () => run("cat inventory.txt")) },
    { name: "search", actions: [grep("catalog_"), grep("export const"), glob("*.csv"), glob("inventory*.csv")] },
  ]) {
    calls.length = deliveries.length = 0
    scenario.requests = []
    const { id: sessionID } = await client.sessions.create({ location: { directory }, model, title: scenario.name })
    await client.sessions.prompt({ sessionID, text: "Investigate the implementation and report the issue." })
    await client.experimental.session.wait({ sessionID })
    assert.equal(calls.length, scenario.actions.length + 1)
    const data = await client.experimental.session.export({ sessionID })
    const results = deliveries.at(-1)
    assert.equal(results.length, scenario.actions.length)
    if (scenario.name === "navigation") {
      assert(results.every(m => m.content.includes("Read file memory.py")))
      assert(results.slice(1).every(m => m.content.includes("[talloc: lines ")))
      await verifyProfile("File reads")
    } else if (scenario.name === "search") {
      assert(results[1].content.includes("unchanged; see grep"), results.map(r => r.content.slice(0, 180)).join("\n"))
      assert(results[1].content.includes("Line 81: export const extra_entry"))
      assert(results[3].content.includes("unchanged; see glob"))
      await verifyProfile("Repeated search matches:")
    } else if (scenario.name === "terminal") {
      assert(results[0].content.includes("original_149"))
      assert(results[1].content.includes(`output identical to shell call ${results[0].tool_call_id}`))
      assert(results[2].content.includes("updated_149"))
      await verifyProfile("Repeated terminal results: 2")
    } else {
      assert(results[0].content.includes("99 passed"), results[0].content.slice(-500))
      assert(results[2].content.includes("invalid queue limit"))
      if (scenario.name === "verbose") {
        assert(results[0].content.includes("[talloc: 99 passing test names omitted"))
        assert(results[0].content.includes("test_limit[57] FAILED"))
        assert(results[0].content.includes("Exit code: 1"))
        await verifyProfile("Passing test lines folded: 297")
      } else await verifyProfile("Test output")
    }
    // Independently count actual model-facing tool text, with and without replay.
    const units = batch => batch.reduce((sum, m) => sum + m.content.length, 0)
    const probe = fileURLToPath(new URL("./session_profile.py", import.meta.url))
    const report = JSON.parse(execFileSync("python3", [probe, "--fixture"], {
      cwd: directory, input: JSON.stringify(data), env: { PATH: process.env.PATH, OPENCODE_SESSION_ID: sessionID },
    }))
    // The compatible provider inserts a newline between output and exit
    // status. Compare only actual text parts, excluding that wire framing.
    const lengths = new Map()
    const originals = new Map()
    for (const m of data.messages.filter(m => m.type === "assistant")) {
      for (const p of m.content.filter(p => p.type === "tool")) {
        const parts = p.state.content.map(c => c.text)
        const original = parts.join("\n")
        originals.set(p.id, original)
        for (const batch of deliveries) {
          const index = batch.findIndex(r => r.tool_call_id === p.id)
          if (index === -1) continue
          const sent = scenario.name === "search" ? expandSearch(batch, index) : expandRange(batch, index)
          if (scenario.name === "terminal" && index === 1) {
            assert.equal(sent, `[talloc: command ran again; output identical to shell call ${batch[0].tool_call_id}]`)
            assert.equal(batch[0].content, original)
          } else if (scenario.name === "verbose" && index === 0) {
            const lines = original.split("\n")
            const diagnostics = lines.filter(line => !/^test_limits\.py::test_limit\[\d+\] PASSED /.test(line))
            assert.equal(lines.length - diagnostics.length, 99)
            assert.equal(sent.replace(/^\[talloc: 99 passing test names omitted; .+\]\n/m, ""), diagnostics.join("\n"))
          } else assert.equal(sent, original)
        }
        lengths.set(p.id, parts.join("").length)
      }
    }
    const once = [...lengths.values()].reduce((a, b) => a + b, 0)
    const withReplay = deliveries.flat().reduce((sum, m) => sum + lengths.get(m.tool_call_id), 0)
    const estimated = Object.values(report.sources).reduce((sum, source) => sum + source.output, 0)
    assert(Math.abs(estimated - once / 4) <= results.length / 2)
    const omitted = deliveries.flat().reduce((sum, m) =>
      sum + originals.get(m.tool_call_id).length - m.content.length, 0)
    cumulative += withReplay - omitted
    const measured = execFileSync("python3", ["-c", `import json, sqlite3
rows = sqlite3.connect("talloc/usage.sqlite3").execute("SELECT counters FROM context_profiles")
print(sum(c.get("read", 0) + c.get("test", 0) + c.get("shell", 0) + c.get("search", 0) + c.get("talloc", 0) for c in (json.loads(row[0]) for row in rows)))`],
      { cwd: directory, encoding: "utf8" })
    assert.equal(Number(measured), cumulative)
    if (process.argv.includes("--measure")) {
      for (const { expanded } of scenario.requests) {
        for (const m of expanded.messages) {
          if (m.role === "tool") m.content = originals.get(m.tool_call_id)
        }
      }
      console.log(JSON.stringify({ scenario: { workflow: scenario.name }, requests: scenario.requests }))
    } else {
      console.log(JSON.stringify({ workflow: scenario.name, onceUnits: once,
        replayedUnits: withReplay, omitted, wireUnits: units(deliveries.flat()), ...report }))
    }
  }
}

function fixture(lines, version) {
  return Array.from({ length: lines }, (_, i) =>
    `export const ${version}_${i} = { retries: ${i % 5}, timeout: ${i * 11} };`).join("\n")
}

async function readTrials(client, persist) {
  for (scenario of [
    { lines: 20, count: 3, repeats: 0 },
    { lines: 300, count: 1, repeats: 0 },
    { lines: 300, count: 2, change: true, repeats: 0 },
    { lines: 100, count: 3, repeats: 2 },
    { lines: 300, count: 3, repeats: 2 },
    { lines: 800, count: 3, repeats: 2 },
  ]) {
    calls.length = deliveries.length = 0
    writeFileSync(join(directory, "sample.txt"), fixture(scenario.lines, "original"))
    const { id: sessionID } = await client.sessions.create({ location: { directory }, model, title: "Reads" })
    await client.sessions.prompt({ sessionID, text: "Inspect the sample." })
    await client.experimental.session.wait({ sessionID })
    assert.equal(calls.length, scenario.count + 1)
    const data = await client.experimental.session.export({ sessionID })
    const stored = JSON.stringify(data.messages)
    assert(!stored.includes("[talloc:"))
    assert.equal(stored.split("original_0 =").length - 1, scenario.change ? 1 : scenario.count)
    if (scenario.change) assert(stored.includes("updated_0 ="))
    const requests = deliveries.map((body, i) => {
      const expanded = structuredClone(body)
      const results = expanded.messages.filter(m => m.role === "tool")
      assert.equal(results.length, i)
      let references = 0
      for (const [j, result] of results.entries()) {
        const version = scenario.change && j ? "updated" : "original"
        if (result.content.startsWith("[talloc:")) {
          assert(result.content.includes(results[0].tool_call_id))
          result.content = results[0].content
          references++
        }
        assert(result.content.includes(`${version}_${scenario.lines - 1} =`))
        assert(stored.includes(JSON.stringify(result.content).slice(1, -1)))
      }
      assert.equal(references, scenario.repeats ? Math.max(0, i - 1) : 0)
      return { expanded, body }
    })
    if (persist && process.argv.includes("--measure")) {
      console.log(JSON.stringify({ scenario, requests }))
    } else {
      console.error({ persist, ...scenario })
    }
    await verifyProfile(scenario.repeats ? "Repeat read references:" : "File reads")
  }
}

async function trial(client, automatic, persist) {
  calls.length = 0
  deliveries.length = 0
  const { id: sessionID } = await client.sessions.create({
    location: { directory }, model, title: automatic ? undefined : "Preset",
  })
  const api = client.experimental.session
  if (memory) writeFileSync(join(directory, "DESIGN.md"), reference)
  for (let turn = 1; turn <= 2; turn++) {
    const edit = memory && !automatic && turn === 2
    if (edit) writeFileSync(join(directory, "DESIGN.md"), revised)
    await client.sessions.prompt({ sessionID, text: memory && (turn === 1 || edit) ? task : "Say hello." })
    await api.wait({ sessionID })
    if (automatic && turn === 1) {
      // Naming is a background task. Session idle alone isn't a barrier.
      const deadline = Date.now() + 5000
      while ((await client.sessions.get({ sessionID })).title !== "Local accounting check") {
        assert(Date.now() < deadline, "Timed out waiting for the generated title")
        await Bun.sleep(25)
      }
    }
    const events = await Array.fromAsync(api.log({ sessionID }))
    const aux = events.filter(e => e.type === "session.usage.recorded")
    assert.equal(events.at(-1)?.type, "log.synced")
    if (!persist) assert.equal(events.length, 1)
    assert.deepEqual(aux.map(e => e.data.source), automatic && persist ? ["title"] : [])
    assert.equal(calls.filter(c => c === "title").length, Number(automatic))
    assert.equal(calls.filter(c => c === "assistant").length, turn)
    const data = await api.export({ sessionID })
    if (memory) {
      assert.equal(JSON.stringify(data.messages).includes(reference), false)
      assert.equal(JSON.stringify(data.messages).includes(revised), false)
      assert.equal(data.messages.find(m => m.type === "user").text, task)
      assert.deepEqual(deliveries.filter(d => !d.title).map(d => d.matches), turn === 1 ? [1] : [1, 0])
      assert(!deliveries.some(d => d.title && d.matches))
      assert.equal(deliveries.filter(d => d.revised).length, edit ? 1 : 0)
    }
    const probe = fileURLToPath(new URL("../examples/opencode_probe.py", import.meta.url))
    const result = JSON.parse(execFileSync("python3", [probe], {
      cwd: directory, input: JSON.stringify({ data }), env: { PATH: process.env.PATH, OPENCODE_SESSION_ID: sessionID },
    }))
    const extra = automatic ? [17, 3, 0, 0, 0] : [0, 0, 0, 0, 0]
    if (automatic && persist) assert.deepEqual(aux[0].data.tokens,
      { input: 17, output: 3, reasoning: 0, cache: { read: 0, write: 0 } })
    assert.deepEqual(result.messages, Array(turn).fill([101, 7, 0, 0, 0]))
    const residual = result.session.map((total, i) =>
      total - result.messages.reduce((sum, row) => sum + row[i], 0))
    assert.deepEqual(residual, extra)
    if (observe) {
      const expected = (persist ? 0 : 4) + (automatic ? 2 : 0) + turn
      const deadline = Date.now() + 6000
      while (!cli("status").includes(`Assistant messages: ${expected}`)) {
        assert(Date.now() < deadline, `Observer failed: ${cli("status")}`)
        await Bun.sleep(100)
      }
    }
    console.log({ persist, automatic, turn, session: result.session, residual, sources: aux.map(e => e.data.source) })
  }
}

try {
  if (observe) cli("init", "-y")
  for (const persist of workflows ? [true] : [true, false]) {
    const client = await OpenCode.create({
      database: { path: ":memory:" }, events: { persist }, fetch: transport,
      models: { fetch: false }, fs: { filewatcher: false, fff: false },
      config: { directory: join(directory, "config"), project: observe, claude: false, content: JSON.stringify(config) },
      instructions: { claude: false },
    })
    try {
      if (workflows) {
        await workflowTrials(client)
        continue
      }
      if (reads) {
        await readTrials(client, persist)
        continue
      }
      if (loop) {
        calls.length = 0
        deliveries.length = 0
        const { id: sessionID } = await client.sessions.create({ location: { directory }, model, title: "Retry" })
        await client.sessions.prompt({ sessionID, text: "Read the missing file." })
        await client.experimental.session.wait({ sessionID })
        assert.equal(calls.length, 6)
        assert.deepEqual(deliveries, [5])
        await verifyProfile("error tokens")
        const data = await client.experimental.session.export({ sessionID })
        assert(!JSON.stringify(data.messages).includes("Three identical tool attempts"))
        console.log({ persist, attempts: 5, advisoryOnRequest: deliveries[0] })
        continue
      }
      await trial(client, false, persist)
      await trial(client, true, persist)
    } finally {
      await client.close()
    }
  }
  if (observe) console.error(cli("disable"))
} finally {
  rmSync(directory, { recursive: true, force: true })
}
