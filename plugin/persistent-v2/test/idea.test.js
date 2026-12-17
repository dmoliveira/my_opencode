import { expect, test } from "bun:test"
import { EventEmitter, once } from "node:events"
import { mkdir, mkdtemp, readdir, readFile, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { candidates, digest, parseIdea, proposal } from "../idea/plan.ts"
import { setup } from "../idea/server.ts"
import { openStore } from "../idea/store.ts"
import { installOC } from "./mock-oc.js"

const text = "Add CSV export for orders"
const draft = {
  priority: "P2", matches: [], epic: "",
  tasks: [{ title: "Export orders", goal: "Export CSV with explicit headers", after: [] }],
}
const row = { id: "task_7", title: "Generate order CSV", priority: "P1", ready: true, status: "not-started" }
const build = (plan, input = text) =>
  proposal(JSON.stringify(plan), parseIdea(input), "owner/repo", digest(text), [row.id])

test.concurrent("first use requires opt-in, a new submission, and an unambiguous missing config", async () => {
  const cwd = await mkdtemp(join(tmpdir(), "idea-store-"))
  const oc = join(cwd, "oc")
  const settings = { cwd, oc, initRoot: cwd }
  const signal = AbortSignal.timeout(3000)
  const error = code => writeFile(oc + ".error", JSON.stringify({
    type: "error", ok: false, error: { code, message: "private config details" },
  }))
  try {
    await installOC(oc, `
if [ "$1" != config ]; then touch "$0.write"; exit 1; fi
cat "$0.error" >&2
exit 5
`)
    await error("config_not_found")
    await expect(openStore({ cwd, oc }, signal, { create: true })).rejects.toThrow("oc init")
    await expect(openStore(settings, signal)).rejects.toThrow("first /idea")
    await expect(openStore(settings, signal, { browse: true })).rejects.toThrow("No Codememory config")
    await error("config_parse_failed")
    await expect(openStore(settings, signal, { create: true })).rejects.toThrow("oc config --doctor")
    await error("config_not_found")
    await mkdir(join(cwd, ".codememory"))
    await expect(openStore(settings, signal, { create: true })).rejects.toThrow("existing .codememory")
    expect((await readdir(cwd)).sort()).toEqual([".codememory", "oc", "oc.error", "oc.fixture"])
  } finally {
    await rm(cwd, { recursive: true, force: true })
  }
})

test.concurrent.each([
  ["modified", 2], ["journal", 2], ["busy", 2], ["stable", 1],
  ["swapped", 1], ["redirected", 1], ["other-error", 1],
])("SQLite read contention: %s", async (mode, attempts) => {
  const cwd = await mkdtemp(join(tmpdir(), "idea-read-"))
  const settings = { cwd, oc: join(cwd, "oc") }
  const db = join(cwd, "store")
  const config = {
    type: "config", config_path: join(cwd, "config"), defaults: { scope_key: "owner/repo" },
    database: { backend: "sqlite", path: db },
  }
  try {
    await writeFile(db, "")
    await writeFile(config.config_path, JSON.stringify(config))
    const code = mode === "other-error" ? "config_parse_failed" : "config_validation"
    await installOC(settings.oc, `
if [ "$1" = config ]; then cat config; exit; fi
mode=${mode}
if [ -e calls ] && [ "$mode" != busy ]; then
  echo "$@" >> calls
  if [ "$3" = list ]; then
    echo '{"type":"list_result","entity_type":"task","scope_key":"owner/repo","count":1,"items":[{"id":"task_7"}]}'
  else
    echo '{"type":"queue","scope_key":"owner/repo","count":0,"items":[],"has_more":false}'
  fi
  exit 0
fi
echo "$@" >> calls
case "$mode" in
  modified|other-error) echo change >> store ;;
  journal|busy) : > store-journal ;;
  swapped) mv store original; echo new > store ;;
  redirected) echo change >> store; echo other > config ;;
esac
echo '{"type":"error","ok":false,"error":{"code":"${code}","message":"private details"}}' >&2
exit 2
`)
    const store = await openStore(settings, AbortSignal.timeout(3000))
    if (mode === "modified") {
      expect(await store.queue()).toEqual({ rows: [], more: false })
    } else if (mode === "journal") {
      expect(await store.existing(digest(text))).toEqual(["task_7"])
    } else {
      await expect(store.queue()).rejects.toThrow("Could not read the project store. Check `oc config --doctor`.")
    }
    const calls = (await readFile(join(cwd, "calls"), "utf8")).trim().split("\n")
    expect(calls).toHaveLength(attempts)
    expect(new Set(calls).size).toBe(1)
    expect(calls[0]).toContain(`--config ${config.config_path} `)
    expect(calls[0]).toContain("--scope owner/repo")
  } finally {
    await rm(cwd, { recursive: true, force: true })
  }
})

test("honor explicit priority, limit context, admit only typed new work and backward dependencies", () => {
  const related = candidates(text, [
    { ...row, title: "Other topic" }, ...Array(8).fill({ ...row, secret: "unrelated" }),
  ])
  expect(related).toEqual(Array(5).fill({ id: row.id, title: row.title }))
  const { value } = build({
    ...draft, matches: [row.id], epic: "Order export",
    tasks: [...draft.tasks, { title: "Connect UI", goal: "Download CSV", after: [1] }],
  }, "p0 " + text)
  expect(value.records.map(r => [r.entity_type, r.priority])).toEqual([["epic", "P0"], ["task", "P0"], ["task", "P0"]])
  expect(value.links).toContainEqual({ from: "task:2", edge: "depends-on", to: "task:1" })
  for (const priority of ["P0", "P1", "P2", "P3"]) {
    expect(build({ ...draft, priority }).rank).toBe("P2")
    expect(build(draft, `${priority} ${text}`).rank).toBe(priority)
  }
  for (const changes of [
    { scope: "other" }, { matches: ["task_42"] }, { tasks: [] }, { tasks: [{ ...draft.tasks[0], after: [1] }] },
    { tasks: [{ ...draft.tasks[0], command: "run" }] }, { tasks: [{ ...draft.tasks[0], title: "a\nb" }] },
    { tasks: Array(4).fill(draft.tasks[0]) }, { tasks: [...draft.tasks, ...draft.tasks], epic: "Duplicate" },
  ]) expect(() => build({ ...draft, ...changes })).toThrow()
  for (const input of ["p4 bad", "p0", "x".repeat(2001)]) expect(() => parseIdea(input)).toThrow()
})

async function fixture(storage = new Map()) {
  const commands = new Map()
  const events = new EventEmitter()
  const calls = []
  const writes = []
  const notices = []
  const prompts = []
  const tracker = {
    identity: "store-a", scope: "owner/repo",
    existing: async () => [],
    rows: [],
    queue: async label => ({ rows: tracker.rows.filter(row => !label || row.tagged), more: false }),
    apply: async plan => { writes.push(plan.value); return ["task_9"] },
  }
  const model = {
    answer: async () => JSON.stringify(draft),
    text: async request => {
      calls.push(request)
      return { text: await model.answer() }
    },
  }
  const status = { state: "active", mode: "continuous" }
  const rpc = Object.assign(() => ({ status: async () => status }), {
    register: async () => ({ events: { emit: async (_, data) => {
      notices.push(data.message)
      if (!data.message.startsWith("Captured")) events.emit("result", data.message)
    } } }),
  })
  const permission = { assert: async () => {}, hook: async (_, handler) => { permission.evaluate = handler } }
  let context
  const session = {
    time: {},
    get: async () => ({ location: { directory: "/work" }, time: session.time }),
    prompt: async request => { prompts.push(request) },
    hook: async (_, handler) => { context = handler },
  }
  const unload = await setup({
    location: { directory: "/work", project: { id: "repo" } }, options: {},
    experimental: { generate: model }, rpc, permission,
    storage: {
      get: async key => storage.get(key),
      set: async (key, value) => storage.set(key, structuredClone(value)),
      remove: async key => storage.delete(key),
      scan: async ({ prefix, limit }) => ({
        entries: [...storage].filter(([key]) => key.startsWith(prefix)).slice(0, limit).map(([key, value]) => ({ key, value })),
      }),
    },
    session,
    command: { transform: async register => register({ add: def => commands.set(def.name, def.execute) }) },
  }, async () => tracker)
  const submit = (input, sessionID = "a") => commands.get("idea")({ sessionID, prompt: { text: input } })
  async function send(input, id) {
    const result = once(events, "result", { signal: AbortSignal.timeout(1500) })
    await submit(input, id)
    const [message] = await result
    await new Promise(resolve => setImmediate(resolve))
    return message
  }
  async function turn(point, sessionID = "a", tools = { shell: {} }) {
    const messages = [
      { role: "assistant", content: [{ type: "text", text: "Checked.\n[persistent:done]" }] },
      { role: "user", metadata: { ideaCheckpoint: point }, content: [{
        type: "text", text: point === null ? "Persistent mode is active. The last pass is progress, not completion." : "Continue.",
      }] },
    ]
    await context({ sessionID, messages, tools })
    return messages.at(-1).content[0].text
  }
  return { tracker, storage, calls, writes, notices, status, model, unload, submit, send, turn, permission, session, prompts }
}

test("a specific format can reach triage past five generic export matches", async () => {
  const f = await fixture()
  f.tracker.rows = [
    ...["PDF", "JSON", "XML", "HTML", "XLSX"].map((format, i) =>
      ({ ...row, id: `task_${i + 1}`, title: `Export orders to ${format}` })),
    row,
  ]
  f.model.answer = async () => JSON.stringify({ ...draft, matches: [row.id], tasks: [] })
  expect(await f.send(text)).toContain("Already tracked: task_7")
  expect(f.writes).toHaveLength(0)
  const { existing } = JSON.parse(f.calls[0].prompt.split("\nData: ")[1])
  expect(existing.map(item => item.id)).toEqual(["task_7", "task_1", "task_2", "task_3", "task_4"])
  f.unload()
})

test("a focused title wins a scarce slot without reordering suggestions that all fit", () => {
  const guides = Array.from({ length: 5 }, (_, i) => ({
    ...row, id: `task_${i + 1}`, title: `Document CSV export for orders in guide ${i + 1}`,
  }))
  const focused = { ...row, title: "Export orders as CSV" }
  const unrelated = { ...row, id: "task_8", title: "Update translations" }
  const ids = rows => candidates(text, rows).map(item => item.id)
  expect(ids([...guides.slice(0, 4), focused, unrelated])).toEqual(["task_1", "task_2", "task_3", "task_4", row.id])
  expect(ids([...guides, focused])).toEqual([row.id, "task_1", "task_2", "task_3", "task_4"])
})

test("common words still count when nearly every task concerns order exports", () => {
  const titles = [
    "Print PDF", "Edit PDF", "Merge PDF", "Preview PDF", "Upload PDF",
    ...Array.from({ length: 44 }, (_, i) => `Export orders from warehouse ${i + 1}`),
    "Export orders as PDF files",
  ]
  const rows = titles.map((title, i) => ({ ...row, id: `task_${i + 1}`, title }))
  expect(candidates("Please export orders as PDF", rows)[0].id).toBe("task_50")
})

test("two word variants can suggest the missing part of an idea after literal matches", () => {
  const idea = "Support shortcut keys for zooming and hide empty folders"
  const zoom = { ...row, title: "Add keyboard shortcuts for zoom" }
  const folders = { ...row, id: "task_8", title: "Hide empty folders" }
  const noise = { ...row, id: "task_9", title: "Improve zoom controls" }
  const ids = rows => candidates(idea, rows).map(item => item.id)
  expect(ids([zoom, noise, folders])).toEqual([folders.id, zoom.id])
  expect(ids([noise, folders])).toEqual([folders.id])
  expect(ids([zoom, folders, { ...noise, title: "Remove zoom shortcuts" }])).toEqual([folders.id])
  const full = Array.from({ length: 5 }, (_, i) => ({ ...folders, id: `task_${i + 1}` }))
  expect(ids([zoom, ...full])).toEqual(full.map(t => t.id))
  expect(candidates("Exporting reports", [{ ...row, title: "Export exports" }])).toEqual([])
})

test("uncertain writes replay the identical plan across reload without another model turn", async () => {
  const f = await fixture()
  f.tracker.apply = async plan => { f.writes.push(plan.value); throw Error("lost receipt") }
  expect(await f.send(text)).toContain("/idea retry")
  f.unload()
  const next = await fixture(f.storage)
  next.tracker.identity = "store-b"
  expect(await next.send("retry")).toContain("original")
  expect(next.writes).toEqual([])
  next.tracker.identity = "store-a"
  expect(await next.send("retry")).toContain("created task_9")
  expect(next.writes).toEqual(f.writes)
  expect(next.calls).toHaveLength(0)
  expect(JSON.stringify([...next.storage])).not.toContain(text)
  next.unload()
})

test("read-only and destination changes fail closed; invalid plans are recoverable", async () => {
  const f = await fixture()
  f.permission.assert = async () => { throw Error("denied") }
  expect(await f.send(text)).toContain("does not allow")
  expect([...f.storage.keys()].every(key => key.startsWith("tasks/log/"))).toBe(true)
  expect(f.calls).toHaveLength(0)
  f.permission.assert = async () => {}
  f.model.answer = async () => "not JSON"
  expect(await f.send(text)).toContain("invalid task plan")
  const ref = (await f.send("status")).match(/pending retry: (\w+)/)[1]
  expect(await f.send("discard " + ref)).toContain("Discarded")
  expect(JSON.stringify([...f.storage])).not.toContain(text)
  f.model.answer = async () => { f.tracker.identity = "store-b"; return JSON.stringify(draft) }
  expect(await f.send(text)).toContain("store changed")
  expect(f.writes).toHaveLength(0)
  f.unload()
})

test("matches reuse existing IDs; only a verified, same-session continuous checkpoint gets an eligible offer", async () => {
  const f = await fixture()
  f.tracker.rows = [row]
  f.model.answer = async () => JSON.stringify({ ...draft, matches: [row.id], tasks: [] })
  expect(await f.send(text)).toContain("Already tracked: task_7")
  expect(f.calls[0].model).toEqual({ providerID: "openai", id: "gpt-6-luna", variant: "low" })
  expect(f.writes).toHaveLength(0)
  expect(await f.turn(undefined)).toBe("Continue.")
  expect(await f.turn("done", "b")).toBe("Continue.")
  expect(await f.turn("continue")).toBe("Continue.")
  f.status.mode = "goal"
  expect(await f.turn("done")).toBe("Continue.")
  f.status.mode = "continuous"
  f.tracker.rows = [{ ...row, ready: false }]
  expect(await f.turn("done")).toBe("Continue.")
  f.tracker.rows = [row]
  expect(await f.turn(null)).toContain("oc pickup --task task_7")
  expect(await f.send("status")).toContain("Offered · not started")
  await f.send(text)
  expect(await f.turn("done")).toBe("Continue.")
  f.unload()
})

test("pre-P2 committed plans replay their original inferred priority; new intake pins P2", async () => {
  const f = await fixture()
  f.model.answer = async () => JSON.stringify({ ...draft, priority: "P3" })
  f.tracker.apply = async plan => { f.writes.push(plan.value); throw Error("lost receipt") }
  await f.send(text)
  expect(f.writes[0].records[0].priority).toBe("P2")
  const saved = [...f.storage].find(([key]) => key.startsWith("pending/"))[1]
  saved.priority = ""
  f.unload()
  const next = await fixture(f.storage)
  expect(await next.send("retry")).toContain("P3 created")
  expect(next.calls).toHaveLength(0)
  next.unload()
})

test("select one failed intake by its visible reference without replaying an earlier failure", async () => {
  const f = await fixture()
  f.model.answer = async () => { throw Error("private") }
  const first = (await f.send("first idea")).match(/retry ([a-f0-9]{10})/)[1]
  const second = (await f.send("second idea")).match(/retry ([a-f0-9]{10})/)[1]
  expect(await f.send("pending")).toContain("2 pending retry")
  f.model.answer = async () => JSON.stringify(draft)
  expect(await f.send("retry " + second)).toContain("created task_9")
  expect(f.calls.at(-1).prompt).toContain("second idea")
  expect(await f.send("pending")).toContain(`1 pending retry: ${first}`)
  expect(await f.send("retry " + second)).toContain("Unknown")
  expect(f.calls).toHaveLength(3)
  f.unload()
})

test("simultaneous submissions cannot hide a saved idea beyond the session inbox limit", async () => {
  const f = await fixture()
  f.model.answer = async () => { throw Error("offline") }
  await Promise.all(Array.from({ length: 13 }, (_, i) => f.submit(`idea ${i}`)))
  await new Promise(resolve => setImmediate(resolve))
  const saved = [...f.storage.keys()].filter(key => key.startsWith("pending/"))
  expect(saved).toHaveLength(12)
  expect(f.notices.filter(s => s.includes("Inbox full"))).toHaveLength(1)
  const pending = await f.send("pending")
  for (const key of saved) expect(pending).toContain(key.slice(-10))
  expect(await f.send("another session", "b")).toContain("Saved for")
  f.unload()
})

test("overlapping retries share a single attempt even when triage fails immediately", async () => {
  const f = await fixture()
  f.model.answer = async () => { throw Error("offline") }
  const ref = (await f.send(text)).match(/retry ([a-f0-9]{10})/)[1]
  await Promise.all(Array.from({ length: 8 }, () => f.submit(`retry ${ref}`)))
  await new Promise(resolve => setImmediate(resolve))
  expect(f.calls).toHaveLength(2)
  f.model.answer = async () => JSON.stringify(draft)
  expect(await f.send(`retry ${ref}`)).toContain("created task_9")
  expect(f.calls).toHaveLength(3)
  f.unload()
})

test("discard cannot remove an intake being retried by a concurrent command", async () => {
  const f = await fixture()
  f.model.answer = async () => { throw Error("offline") }
  const ref = (await f.send(text)).match(/retry ([a-f0-9]{10})/)[1]
  f.notices.length = 0
  const gate = Promise.withResolvers()
  f.model.answer = () => gate.promise
  try {
    await Promise.all([f.submit(`retry ${ref}`), f.submit(`discard ${ref}`)])
    const accepted = f.notices.filter(s => s.startsWith("Captured") || s.startsWith("Discarded"))
    expect(accepted).toHaveLength(1)
    expect([...f.storage.keys()].some(key => key.endsWith(ref))).toBe(accepted[0].startsWith("Captured"))
  } finally {
    gate.resolve("invalid")
    await new Promise(resolve => setImmediate(resolve))
    f.unload()
  }
})

test("busy sessions, permission changes and unready or unrelated tasks never prompt the agent", async () => {
  const f = await fixture()
  f.tracker.rows = [row]
  f.status.state = "off"
  expect(await f.send("pickup task_7")).toContain("No such open idea")
  f.tracker.existing = async () => ["task_7"]
  await f.send(text)
  expect(await f.send("status")).toContain("no active Continuous")
  f.tracker.rows = [{ ...row, ready: false, wait: "Claimed" }]
  expect(await f.send("pickup task_7")).toContain("Claimed")
  f.tracker.rows = [row]
  f.session.time.busy = 100
  expect(await f.send("pickup")).toContain("busy")
  f.session.time.idle = 101
  f.status.state = "resting"
  expect(await f.send("pickup")).toContain("goal active")
  f.status.state = "off"
  f.permission.assert = async () => { throw Error("private error") }
  expect(await f.send("pickup")).toContain("does not allow")
  expect(f.prompts).toHaveLength(0)
  expect(f.calls).toHaveLength(0)
  f.unload()
})

test("manual P3 pickup survives a failed prompt and reload, without a second automatic offer", async () => {
  const f = await fixture()
  f.tracker.rows = [{ ...row, priority: "P3" }]
  f.tracker.existing = async () => [row.id]
  await f.send(text)
  expect(await f.turn("done")).toBe("Continue.")
  expect(await f.send("status")).toContain("Manual backlog")
  f.status.state = "off"
  f.session.prompt = async () => { throw Error("private error") }
  expect(await f.send("pickup")).toContain("not confirmed")
  expect(JSON.stringify([...f.storage])).toContain("not confirmed")
  expect(JSON.stringify([...f.storage])).not.toContain("private")
  f.unload()
  const next = await fixture(f.storage)
  next.status.state = "off"
  next.tracker.rows = f.tracker.rows
  expect(await next.send("pickup")).toContain("Offered task_7")
  expect(await next.send("pickup")).toContain("No new ready")
  expect(next.prompts).toHaveLength(1)
  expect(next.prompts[0].delivery).toBe("queue")
  expect(next.prompts[0].text).toContain("oc pickup --task task_7")
  expect(next.prompts[0].text).not.toContain(row.title)
  expect(await next.send("pickup task_7")).toContain("Offered task_7")
  next.tracker.rows = [{ ...row, tagged: true }]
  expect(await next.send("pickup task_7", "b")).toContain("Offered task_7")
  expect(next.calls).toHaveLength(0)
  next.unload()
})

test("Read-only keeps an idea pending until the session can act on it", async () => {
  const f = await fixture()
  f.tracker.rows = [row]
  await f.send(row.title)

  f.status.globalAccess = "read-only"
  expect(await f.send("status")).toContain("Waiting · Read-only")
  expect(await f.turn("done")).toBe("Continue.")
  f.status.globalAccess = "full"
  f.status.access = "read-only"
  expect(await f.turn("done")).toBe("Continue.")

  f.status.globalAccess = "read-only"
  f.status.access = "auto"
  expect(await f.send("status")).toContain("Next verified milestone")
  expect(await f.turn("done")).toContain("oc pickup --task task_7")
  expect(await f.turn("done")).toBe("Continue.")
  f.unload()
})

test("a checkpoint without shell leaves the offer for a later tool-enabled turn", async () => {
  const f = await fixture()
  f.tracker.rows = [{ ...row, priority: "P0" }]
  await f.send(row.title)
  expect(await f.turn("continue", "a", { read: {} })).toBe("Continue.")
  expect(await f.turn("done", "a", {})).toBe("Continue.")
  expect(await f.turn("continue")).toContain("oc pickup --task task_7")
  expect(await f.turn("done")).toBe("Continue.")
  f.unload()
})

test("a failed checkpoint preserves its pointer and passive reads never turn asks into prompts", async () => {
  const f = await fixture()
  const evaluation = { action: "read", effect: "ask", metadata: { codememoryPassive: true } }
  await f.permission.evaluate(evaluation)
  expect(evaluation.effect).toBe("deny")
  f.tracker.rows = [row]
  await f.send(row.title)
  f.permission.assert = async () => { throw Error("private path") }
  expect(await f.turn("done")).toBe("Continue.")
  expect(JSON.stringify([...f.storage])).toContain("Store read denied")
  f.permission.assert = async () => {}
  expect(await f.turn("done")).toContain("oc pickup --task task_7")
  f.unload()
})

test("explicit pickup checks exact session receipts even if unrelated history is unreadable", async () => {
  const f = await fixture()
  f.tracker.existing = async () => [row.id]
  await f.send(text)
  f.status.state = "off"
  f.storage[Symbol.iterator] = () => { throw Error("unavailable history page") }
  const queries = []
  f.tracker.queue = async label => {
    queries.push(label)
    return { rows: label ? [] : [row], more: true }
  }
  expect(await f.send("pickup task_7")).toContain("Offered task_7")
  expect(await f.send("pickup task_7")).toContain("Offered task_7")
  expect(await f.send("pickup task_7", "b")).toContain("No such open idea")
  f.tracker.identity = "store-b"
  expect(await f.send("pickup task_7")).toContain("No such open idea")
  expect(queries).toEqual([undefined, undefined, "idea", "idea"])
  expect(f.prompts).toHaveLength(2)
  f.unload()
})

test("a decisive match skips the label queue; a later offer can still need it", async () => {
  const f = await fixture()
  const later = { ...row, id: "task_8", priority: "P2" }
  f.tracker.existing = async () => [row.id, later.id]
  await f.send(text)
  const queries = []
  f.tracker.queue = async label => {
    queries.push(label ?? "all")
    return { rows: label ? [later] : [row], more: !label }
  }
  expect(await f.send("status")).toContain("P1 task_7")
  expect(await f.turn("done")).toContain("oc pickup --task task_7")
  expect(queries).toEqual(["all", "all"])
  // A previous offer is a weaker status match than an unoffered ready idea.
  expect(await f.send("status")).toContain("P2 task_8")
  expect(await f.turn("done")).toContain("oc pickup --task task_8")
  expect(queries.slice(2)).toEqual(["all", "idea", "all", "idea"])
  f.unload()
})

test.each(["rejected", "committed", "unreadable"])("failed automatic receipt: %s", async outcome => {
  const f = await fixture()
  f.tracker.rows = [row]
  await f.send(row.title)
  const set = f.storage.set.bind(f.storage)
  const get = f.storage.get.bind(f.storage)
  let attempted = false
  f.storage.set = (key, value) => {
    if (!key.startsWith("handled/")) return set(key, value)
    attempted = true
    if (outcome !== "rejected") set(key, value)
    throw Error("private write failure")
  }
  f.storage.get = key => {
    if (attempted && outcome === "unreadable" && key.startsWith("handled/")) throw Error("private read failure")
    return get(key)
  }
  const first = await f.turn("done")
  if (outcome === "rejected") {
    expect(first).toBe("Continue.")
    expect(f.notices.at(-1)).toContain("Kept task_7 for another checkpoint")
  } else {
    expect(first).toContain("oc pickup --task task_7")
    expect(f.notices.at(-1)).toContain("Offered task_7")
  }
  expect(f.notices.join(" ")).not.toContain("private")
  f.unload()

  const next = await fixture(new Map(f.storage))
  next.tracker.rows = [row]
  const retry = await next.turn("done")
  if (outcome === "rejected") expect(retry).toContain("oc pickup --task task_7")
  else expect(retry).toBe("Continue.")
  expect(await next.turn("done")).toBe("Continue.")
  next.unload()
})

test.each(["open", "truncated", "closed", "P3"])("failed offer cleanup does not block the next idea: %s", async state => {
  const f = await fixture()
  const later = { ...row, id: "task_8", priority: "P2" }
  f.tracker.existing = async () => [row.id, later.id]
  await f.send(text)
  const queries = []
  let first = { rows: [row, later], more: false }
  f.tracker.queue = async label => {
    queries.push(label ?? "all")
    return label ? { rows: [later], more: false } : first
  }
  const remove = f.storage.delete.bind(f.storage)
  f.storage.delete = key => {
    if (key.startsWith("offers/") && key.endsWith("/task_7")) throw Error("private storage error")
    return remove(key)
  }
  expect(await f.turn("done")).toContain("oc pickup --task task_7")
  if (state === "truncated") first = { rows: [row], more: true }
  if (state === "closed") first = { rows: [later], more: false }
  if (state === "P3") first = { rows: [later, { ...row, priority: "P3" }], more: false }
  expect(await f.turn("done")).toContain("oc pickup --task task_8")
  expect(queries).toEqual(state === "truncated" ? ["all", "all", "idea"] : ["all", "all"])
  f.storage.delete = remove
  first = { rows: [row, later], more: false }
  expect(await f.turn("done")).toBe("Continue.")
  expect([...f.storage.keys()].some(key => key.startsWith("offers/"))).toBe(false)
  expect(f.notices.join(" ")).not.toContain("private storage error")
  f.unload()
})

test.each(["set", "delete"])("inactive idea cleanup cannot block a ready offer: %s", async operation => {
  const f = await fixture()
  const later = { ...row, id: "task_8", priority: "P0" }
  f.tracker.existing = async () => [row.id, later.id]
  await f.send(text)
  f.tracker.rows = [later] // task_7 closed before it could be offered.
  const original = f.storage[operation].bind(f.storage)
  f.storage[operation] = (key, ...args) => {
    if (key.endsWith("/task_7")) throw Error("private cleanup details")
    return original(key, ...args)
  }
  expect(await f.turn("continue")).toContain("oc pickup --task task_8")
  expect(f.notices.at(-1)).toContain("inactive idea links")
  expect(f.notices.join(" ")).not.toContain("private cleanup details")
  expect([...f.storage.keys()].filter(key => key.startsWith("offers/"))).toHaveLength(1)
  f.storage[operation] = original
  expect(await f.turn("done")).toBe("Continue.")
  expect([...f.storage.keys()].some(key => key.startsWith("offers/"))).toBe(false)
  f.unload()
})

test("default pickup can use the first ready match despite an older missing link", async () => {
  const f = await fixture()
  f.status.state = "off"
  f.tracker.existing = async () => [row.id, "task_8"]
  await f.send(text)
  const queries = []
  f.tracker.queue = async label => {
    queries.push(label ?? "all")
    return { rows: label ? [] : [row], more: !label }
  }
  expect(await f.send("pickup")).toContain("Offered task_7")
  expect(queries).toEqual(["all"])
  expect(await f.send("pickup")).toContain("No new ready")
  expect(queries.slice(1)).toEqual(["all", "idea"])
  f.unload()
})

test("covered checkpoints keep truncated pointers and fall back when a task moves out of view", async () => {
  const f = await fixture()
  f.tracker.existing = async () => [row.id]
  await f.send(text)
  const queries = []
  f.tracker.queue = async label => {
    queries.push(label)
    if (label) return { rows: [row], more: false }
    const first = queries.length === 1 ? { ...row, priority: "P3" } : { ...row, id: "task_8" }
    return { rows: [first], more: true }
  }
  expect(await f.turn("done")).toBe("Continue.")
  expect(queries).toEqual([undefined])
  expect(await f.turn("done")).toContain("oc pickup --task task_7")
  expect(queries).toEqual([undefined, undefined, "idea"])
  expect(await f.turn("done")).toBe("Continue.")
  f.unload()
})

test("status includes older offers, but default pickup only searches for unoffered tasks", async () => {
  const f = await fixture()
  f.status.state = "off"
  f.tracker.existing = async () => [row.id]
  const queries = []
  let visible = true
  f.tracker.queue = async label => {
    queries.push(label ?? "all")
    return { rows: visible || label ? [row] : [], more: !label }
  }
  expect(await f.send("status")).toContain("No session ideas")
  await f.send(text)
  expect(await f.send("status")).toContain("no active Continuous")
  expect(await f.send("pickup")).toContain("Offered task_7")
  expect(queries).toEqual(["all", "all", "all"])

  visible = false
  queries.length = 0
  expect(await f.send("status")).toContain("Offered · not started")
  expect(await f.send("pickup")).toContain("No new ready")
  expect(queries).toEqual(["all", "idea", "all"])
  expect(f.prompts).toHaveLength(1)
  f.tracker.queue = async () => { throw Error("private store details") }
  expect(await f.send("status")).toContain("Could not read idea status")
  f.unload()
})

test("skip a blocked P0, offer only the ready P0 on progress and keep P3 manual", async () => {
  const f = await fixture()
  f.tracker.existing = async () => ["task_1", "task_2", "task_3"]
  f.tracker.rows = [
    { ...row, id: "task_1", priority: "P0", ready: false },
    { ...row, id: "task_2", priority: "P0" },
    { ...row, id: "task_3", priority: "P3" },
  ]
  await f.send(text)
  expect(await f.turn("continue")).toContain("oc pickup --task task_2")
  expect(await f.turn("done")).toBe("Continue.")
  expect(f.calls).toHaveLength(0)
  expect(f.writes).toHaveLength(0)
  f.unload()
})
