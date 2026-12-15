import { expect, test } from "bun:test"
import { EventEmitter, once } from "node:events"
import { mkdir, mkdtemp, readdir, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { candidates, digest, parseIdea, proposal } from "../idea/plan.ts"
import { setup } from "../idea/server.ts"
import { openStore } from "../idea/store.ts"

const text = "Add CSV export for orders"
const draft = {
  priority: "P2", matches: [], epic: "",
  tasks: [{ title: "Export orders", goal: "Export CSV with explicit headers", after: [] }],
}
const row = { id: "task_7", title: "Generate order CSV", priority: "P1", ready: true, status: "not-started" }
const build = (plan, input = text) =>
  proposal(JSON.stringify(plan), parseIdea(input), "owner/repo", digest(text), [row.id])

test("first use requires opt-in, a new submission, and an unambiguous missing config", async () => {
  const cwd = await mkdtemp(join(tmpdir(), "idea-store-"))
  const oc = join(cwd, "oc")
  const settings = { cwd, oc, initRoot: cwd }
  const signal = AbortSignal.timeout(3000)
  const error = code => writeFile(oc + ".error", JSON.stringify({
    type: "error", ok: false, error: { code, message: "private config details" },
  }))
  try {
    await writeFile(oc, `#!/bin/sh
if [ "$1" != config ]; then touch "$0.write"; exit 1; fi
cat "$0.error" >&2
exit 5
`, { mode: 0o700 })
    await error("config_not_found")
    await expect(openStore({ cwd, oc }, signal, { create: true })).rejects.toThrow("oc init")
    await expect(openStore(settings, signal)).rejects.toThrow("first /idea")
    await expect(openStore(settings, signal, { browse: true })).rejects.toThrow("No Codememory config")
    await error("config_parse_failed")
    await expect(openStore(settings, signal, { create: true })).rejects.toThrow("oc config --doctor")
    await error("config_not_found")
    await mkdir(join(cwd, ".codememory"))
    await expect(openStore(settings, signal, { create: true })).rejects.toThrow("existing .codememory")
    expect((await readdir(cwd)).sort()).toEqual([".codememory", "oc", "oc.error"])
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
  expect(build({ ...draft, priority: "P0" }).rank).toBe("P1")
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
  const tracker = {
    identity: "store-a", scope: "owner/repo",
    existing: async () => [],
    rows: [],
    queue: async () => ({ rows: tracker.rows, more: false }),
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
  const permission = { assert: async () => {} }
  let context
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
    session: {
      get: async () => ({ location: { directory: "/work" }, time: {} }),
      hook: async (_, handler) => { context = handler },
    },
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
  async function turn(point, sessionID = "a") {
    const messages = [
      { role: "assistant", content: [{ type: "text", text: "Checked.\n[persistent:done]" }] },
      { role: "user", metadata: { ideaCheckpoint: point }, content: [{
        type: "text", text: point === null ? "Persistent mode is active. The last pass is progress, not completion." : "Continue.",
      }] },
    ]
    await context({ sessionID, messages })
    return messages.at(-1).content[0].text
  }
  return { tracker, storage, calls, writes, notices, status, model, unload, send, turn, permission }
}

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
  expect(f.storage.size).toBe(0)
  expect(f.calls).toHaveLength(0)
  f.permission.assert = async () => {}
  f.model.answer = async () => "not JSON"
  expect(await f.send(text)).toContain("invalid task plan")
  const ref = (await f.send("status")).match(/pending retry: (\w+)/)[1]
  expect(await f.send("discard " + ref)).toContain("Discarded")
  expect(f.storage.size).toBe(0)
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
  expect(await f.turn("done")).toBe("Continue.")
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
