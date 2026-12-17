import { expect, test } from "bun:test"
import { EventEmitter, on } from "node:events"
import { setImmediate } from "node:timers/promises"
import { setup } from "../src/server.ts"

const minute = 60_000
const hour = 60 * minute
const start = Date.UTC(2026, 0, 1)
const tool = { type: "tool", name: "shell", state: { status: "completed" } }

async function fixture(storage = new Map(), now = start, directory = "/work", projectID) {
  let elapsed = 0
  let replies = 0
  const timers = new Map()
  const events = new EventEmitter()
  const hooks = {}
  const notices = []
  const changes = []
  const permissions = []
  const calls = []
  const automation = { list: async () => [] }
  const items = new Map()
  const info = { time: {}, location: { directory }, outcome: "succeeded", projectID }
  const commands = new Map()
  let rpc
  const session = {
    hook: async (name, hook) => { (hooks[name] ??= []).push(hook) },
    get: async () => info,
    prompt: async input => calls.push(["prompt", input]),
    synthetic: async input => calls.push(["synthetic", input]),
    interrupt: async input => calls.push(["interrupt", input]),
    context: async ({ sessionID }) => [items.get(sessionID)],
  }
  const store = {
    get: async key => storage.get(key),
    set: async (key, value) => storage.set(key, value),
    remove: async key => storage.delete(key),
    async scan({ prefix, after }) {
      // One record per page to exercise the cursor even for small fixtures.
      const keys = [...storage.keys()].filter(k => k.startsWith(prefix) && (!after || k > after)).sort()
      const key = keys[0]
      return { entries: key ? [{ key, value: storage.get(key) }] : [], next: keys.length > 1 ? key : undefined }
    },
  }
  const unload = await setup({
    location: { ...info.location, project: { id: projectID ?? "global" } },
    experimental: { automation },
    permission: { hook: session.hook },
    tool: { hook: session.hook },
    rpc: { register: async (_, handlers) => {
      rpc = handlers
      return { events: { emit: async (name, data) => {
        if (name === "changed") changes.push(data.global ? "*" : data.sessionID)
        if (name === "notice") notices.push(data)
        if (name === "permissions") permissions.push(data)
      } } }
    } },
    session,
    storage: store,
    model: { transform: async fn => fn({ list: () => [], provider: new Map() }) },
    command: { transform: async fn => fn({ add: command => commands.set(command.name, command.execute) }) },
    event: {
      async *subscribe({ signal }) {
        for await (const [event] of on(events, "event", { signal })) {
          if (event.type === "disconnect") return
          yield event
        }
      },
    },
  }, {
    now: () => now,
    after(ms, callback) {
      timers.set(callback, elapsed + ms)
      return () => timers.delete(callback)
    },
  })
  return {
    unload, storage, store, timers, notices, changes, calls, info, session, automation, permissions,
    access: (text = "", sessionID = "a") =>
      commands.get("permissions")({ sessionID, prompt: { text }, delivery: "steer" }),
    async evaluate(action, resource = "*", effect = "ask", sessionID = "a") {
      const event = { sessionID, action, resources: [resource], effect }
      for (const hook of hooks.evaluate) await hook(event)
      return event.effect
    },
    beforeTool: (tool, sessionID = "a") => hooks["execute.before"][0]({ sessionID, tool }),
    async tools(names, sessionID = "a") {
      const tools = Object.fromEntries(names.map(name => [name, {}]))
      for (const hook of hooks.context) await hook({ sessionID, system: [], tools })
      return Object.keys(tools)
    },
    status: (sessionID = "a") => rpc.status({ sessionID }),
    list: () => rpc.list({}, { signal: new AbortController().signal }),
    command: (text, sessionID = "a") =>
      commands.get("persistent")({ sessionID, prompt: { text }, delivery: "steer" }),
    context(sessionID = "a", name = "context", messages = []) {
      const system = []
      for (const hook of hooks[name]) hook({ sessionID, system, tools: {}, messages })
      return system
    },
    reply(text, sessionID = "a", background = [], finish = "stop", id = `msg_${++replies}`) {
      const content = [text].flat().map(part => typeof part === "string" ? { type: "text", text: part } : part)
      items.set(sessionID, { id, type: "assistant", finish, content })
      return hooks["experimental.idle"][0]({ sessionID, background })
    },
    async event(type, data = {}) {
      events.emit("event", { type, location: info.location, data: { sessionID: "a", ...data } })
      await setImmediate()
    },
    suspend(ms) { now += ms },
    async advance(ms) {
      now += ms
      elapsed += ms
      for (const [callback, at] of timers) {
        if (at <= elapsed && timers.delete(callback)) callback()
      }
      await setImmediate()
    },
  }
}

test("the permissions picker and status are session scoped and don't call the model", async () => {
  const f = await fixture()
  await f.access()
  expect(f.permissions.at(-1)).toEqual({ sessionID: "a", mode: "default", open: true })
  await f.access("auto")
  await f.access("full extra")
  await f.access("constructor")
  await f.access("status")
  expect(f.permissions.at(-1)).toEqual({ sessionID: "a", mode: "auto", open: false })
  expect(await f.evaluate("shell")).toBe("allow")
  expect(await f.evaluate("edit")).toBe("allow")
  expect(await f.evaluate("read", ".env.local")).toBe("ask")
  expect(await f.evaluate("external_directory")).toBe("ask")
  expect(await f.evaluate("custom_tool")).toBe("ask")
  expect(await f.evaluate("shell", "*", "ask", "b")).toBe("ask")
  expect(await f.status("b")).toEqual({ state: "off" })
  expect(await f.list()).toEqual([])
  expect(f.calls).toHaveLength(0)
  await f.unload()
})

test("Full access keeps denies, survives reload and restores existing rules on Default", async () => {
  const f = await fixture()
  f.info.permissions = [{ action: "shell", resource: "custom", effect: "deny" }]
  await f.access("full")
  expect(await f.evaluate("external_directory")).toBe("allow")
  expect(await f.evaluate("custom_tool")).toBe("allow")
  expect(await f.evaluate("shell", "custom", "deny")).toBe("deny")
  expect(f.info.permissions).toEqual([{ action: "shell", resource: "custom", effect: "deny" }])
  await f.unload()
  const restarted = await fixture(f.storage)
  expect(await restarted.status()).toEqual({ state: "off", access: "full" })
  await restarted.access("default")
  expect(await restarted.evaluate("shell")).toBe("ask")
  expect(await restarted.evaluate("read", "file", "allow")).toBe("allow")
  expect(await restarted.status()).toEqual({ state: "off" })
  await restarted.unload()
})

test("global permissions reach open and new projects, survive reload, and can be cleared from either", async () => {
  const first = await fixture(new Map(), start, "/one", "global-one")
  const other = await fixture(first.storage, start, "/two", "global-two")
  expect(await other.evaluate("shell")).toBe("ask")
  await first.access("global")
  expect(first.permissions.at(-1)).toMatchObject({ open: true, global: true, mode: "default" })
  await first.access("global allow")
  expect(await other.evaluate("external_directory")).toBe("allow")
  expect(await other.evaluate("shell", "blocked", "deny")).toBe("deny")
  expect(first.changes).toEqual(["*"])
  await first.event("session.deleted")
  await first.unload()

  const fresh = await fixture(first.storage, start, "/three", "global-three")
  expect(await fresh.status("new")).toEqual({ state: "off", globalAccess: "full" })
  await fresh.access("global status", "new")
  expect(fresh.permissions.at(-1)).toMatchObject({ open: false, global: true, globalAccess: "full" })
  for (const invalid of ["global full extra", "global constructor", "global deny all", "global global"]) {
    await fresh.access(invalid, "new")
  }
  expect(fresh.changes).toEqual([])
  await fresh.access("global deny", "new")
  expect(await other.evaluate("shell")).toBe("deny")
  expect(await other.evaluate("read", ".env")).toBe("deny")
  expect(await other.evaluate("edit", "ok", "allow")).toBe("allow")
  await other.access("global default")
  expect(await fresh.evaluate("shell")).toBe("ask")
  expect(await fresh.status()).toEqual({ state: "off" })
  expect([...first.calls, ...other.calls, ...fresh.calls]).toEqual([])
  await Promise.all([other.unload(), fresh.unload()])
})

test("session overrides win until reset, and in-flight tools follow the latest global mode", async () => {
  const f = await fixture()
  await f.access("read-only")
  await f.access("global auto", "b")
  expect(await f.status()).toEqual({ state: "off", access: "read-only", globalAccess: "auto" })
  await expect(f.beforeTool("shell")).rejects.toThrow("Read-only")
  await f.access("default")
  expect(await f.evaluate("shell")).toBe("allow")
  expect(await f.evaluate("read", ".env")).toBe("ask")
  const get = f.session.get
  f.session.get = async () => { throw new Error("session lookup unavailable") }
  expect(await f.tools(["read", "shell"])).toContain("shell")
  await f.beforeTool("shell")
  expect(await f.evaluate("shell")).not.toBe("allow")
  f.session.get = get
  await f.access("global read-only", "b")
  await expect(f.beforeTool("shell")).rejects.toThrow("Read-only")
  expect(await f.tools(["read", "shell"])).toEqual(["read"])
  await f.unload()
})

test("global grants exclude children and failed updates do not report success", async () => {
  const f = await fixture()
  await f.access("global full")
  f.info.parentID = "parent"
  expect(await f.evaluate("shell")).toBe("ask")
  await f.access("global deny")
  expect(f.notices.at(-1).message).toContain("top-level")
  f.info.parentID = undefined
  expect(await f.evaluate("shell")).toBe("allow")
  f.store.set = async () => { throw new Error("out of space") }
  await f.access("global deny")
  expect(f.notices.at(-1).message).toContain("/permissions status")
  expect(f.changes).toEqual(["*"])
  expect(await f.evaluate("shell")).toBe("allow")
  await f.unload()
})

test("Read-only blocks previously advertised tools, including nested and custom tools", async () => {
  const f = await fixture()
  const inspect = ["read", "glob", "grep", "webfetch", "websearch", "question"]
  const mutate = ["shell", "edit", "patch", "write", "execute", "subagent", "custom_tool"]
  expect(await f.tools([...inspect, ...mutate])).toContain("shell")
  await f.access("read-only")
  expect(await f.tools([...inspect, ...mutate])).toEqual(inspect)
  for (const tool of mutate) {
    await expect(f.beforeTool(tool)).rejects.toThrow("Read-only")
    expect(await f.evaluate(tool, "file", "allow")).toBe("deny")
  }
  await f.beforeTool("read")
  expect(await f.evaluate("read", ".env")).toBe("ask")
  await f.access("default")
  await f.beforeTool("shell")
  await f.unload()
})

test("only decisions that access mode can change read storage", async () => {
  const f = await fixture()
  const inspect = ["read", "glob", "grep", "webfetch", "websearch", "question"]
  await f.access("full")
  const get = f.store.get
  let reads = 0
  f.store.get = async key => { reads++; return get(key) }
  expect(await f.tools([])).toEqual([])
  expect(await f.tools(inspect)).toEqual(inspect)
  for (const action of [...inspect, "external_directory"]) {
    expect(await f.evaluate(action, "file", "allow")).toBe("allow")
  }
  expect(await f.evaluate("edit", "file", "deny")).toBe("deny")
  expect(reads).toBe(0)

  // Approval prompts and pre-approved mutations still need the latest mode.
  expect(await f.evaluate("external_directory")).toBe("allow")
  expect(await f.evaluate("read", ".env")).toBe("allow")
  expect(await f.evaluate("shell", "*", "allow")).toBe("allow")
  await f.access("read-only")
  expect(await f.evaluate("external_directory")).toBe("ask")
  expect(await f.evaluate("read", ".env")).toBe("ask")
  expect(await f.evaluate("shell", "*", "allow")).toBe("deny")
  expect(await f.tools([...inspect, "edit"])).toEqual(inspect)
  f.store.get = async () => { throw new Error("unavailable") }
  expect(await f.evaluate("custom_tool", "*", "allow")).toBe("deny")
  expect(await f.evaluate("read")).toBe("ask")
  await f.unload()
})

test("permission grants follow the session in its repository but do not cross projects or outlive deletion", async () => {
  const f = await fixture(new Map(), start, "/one", "access-repo")
  await f.access("full")
  const next = await fixture(f.storage, start, "/two", "access-repo")
  const other = await fixture(f.storage, start, "/three", "unrelated-repo")
  expect(await next.evaluate("shell")).toBe("allow")
  expect(await other.evaluate("shell")).toBe("ask")
  await next.event("session.deleted")
  expect(await next.evaluate("shell")).toBe("ask")
  await Promise.all([f.unload(), next.unload(), other.unload()])
})

test("changing permissions cannot restart a resting goal, and a failed write cannot cancel it", async () => {
  const f = await fixture()
  await f.command("monitor 12h every 30m CI")
  await f.reply("Build pending.\n[persistent:wait 15m]")
  const timing = await f.status()
  await f.access("read-only")
  f.store.set = async () => { throw new Error("out of space") }
  await f.access("full")
  expect(await f.status()).toEqual({ ...timing, access: "read-only" })
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt"])
  f.store.get = async () => { throw new Error("unavailable") }
  await expect(f.beforeTool("shell")).rejects.toThrow("Read-only")
  await f.unload()
})

test("only explicit presets arm a window, and the original prompt is never shell input", async () => {
  const f = await fixture()
  for (const text of ["", "4h", "4h  ", "8h do it", "7d!", "stop 24h", "status", "resume"]) {
    await f.command(text)
  }
  expect(f.calls).toEqual([])
  expect(f.notices[0].menu).toBe("off")
  expect(f.context()).toEqual([])
  f.info.time.busy = start
  await f.command("24h busy")
  expect(f.calls).toEqual([])
  delete f.info.time.busy
  const text = "7 days Review `foo` and $(bar)\nVerify it."
  await Promise.all([f.command(text), f.command("4h do something else")])
  expect(f.calls).toEqual([["prompt", { sessionID: "a", delivery: "steer", text }]])
  expect(JSON.stringify([...f.storage])).not.toContain("foo")
  expect(f.context()[0].text).toContain("2026-01-08")
  expect(f.context()[0].text).not.toContain("foo")
  f.unload()
})

for (const [duration, length] of [["4h", 4], ["12h", 12], ["24h", 24], ["48h", 48], ["7d", 168]]) {
  test(`${duration} expires exactly at the deadline and cannot be resumed`, async () => {
    const f = await fixture()
    await f.command(`${duration} complete migration`)
    await f.advance(length * hour - 1)
    expect(f.calls).toHaveLength(1)
    await f.advance(1)
    await f.reply("More work.\n[persistent:continue]")
    await f.command("resume")
    expect(f.calls.slice(1)).toEqual([["interrupt", { sessionID: "a", resume: false }]])
    expect(f.storage.size).toBe(0)
    expect(f.context()).toEqual([])
    f.unload()
  })
}

test("parallel sessions have distinct deadlines, checkpoints, and cancellation", async () => {
  const f = await fixture()
  await Promise.all([f.command("4h task A"), f.command("12h task B", "b")])
  expect(f.context("unrelated")).toEqual([])
  expect(f.context("unrelated", "compaction")).toEqual([])
  expect(f.context("a", "compaction")).toHaveLength(1)
  await f.reply("Still going.\n[persistent:continue]", "a", [{ sessionID: "a", kind: "shell" }])
  await f.reply("Still going.\n[persistent:continue]", "b")
  await f.reply("Evidence: the first task's check passed.\n[persistent:done]", "a")
  await f.command("status", "b")
  expect(f.notices.at(-1).message).toContain("12h · active")
  await f.advance(5 * hour)
  await f.command("stop", "b")
  expect(f.calls.slice(2).map(([kind, input]) => [kind, input.sessionID])).toEqual([
    ["synthetic", "b"], ["interrupt", "b"],
  ])
  expect(f.timers.size).toBe(0)
  f.unload()
})

test("rest wakes once; steering, stop and the deadline supersede pending wakes", async () => {
  const f = await fixture()
  await f.command("4h monitor")
  await f.reply("Waiting.\n[persistent:wait 10m]")
  await f.advance(9 * minute)
  expect(f.calls).toHaveLength(1)
  await f.advance(minute)
  expect(f.calls[1][0]).toBe("synthetic")
  await f.reply("Waiting.\n[persistent:wait 10m]")
  f.context()
  await f.advance(11 * minute)
  await f.reply("Waiting.\n[persistent:wait 10m]")
  await f.command("stop")
  await f.advance(11 * minute)
  expect(f.calls).toHaveLength(2)
  await f.command("4h monitor again")
  await f.reply("Waiting.\n[persistent:wait 300m]")
  await f.advance(5 * hour)
  expect(f.calls).toHaveLength(3)
  expect(f.timers.size).toBe(0)
  f.unload()
})

test("pause and service reload preserve the original deadline without auto-starting", async () => {
  const f = await fixture()
  await f.command("4h task")
  await f.advance(hour)
  await f.command("pause")
  await f.advance(hour)
  await f.command("resume")
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "interrupt", "synthetic"])
  await f.command("7d monitor", "b")
  await f.reply("Watching.\n[persistent:wait 15m]", "b")
  await f.unload()
  expect(f.timers.size).toBe(0)
  expect(f.calls.slice(4)).toEqual([["interrupt", { sessionID: "a", resume: false }]])
  const restarted = await fixture(f.storage, start + 3 * hour)
  expect((await restarted.status("b")).state).toBe("paused")
  await restarted.command("status")
  expect(restarted.notices.at(-1).message).toContain("paused")
  expect(restarted.calls).toEqual([])
  await restarted.command("resume")
  await restarted.advance(hour)
  expect(restarted.calls.map(([kind]) => kind)).toEqual(["synthetic", "interrupt"])
  restarted.unload()
})

test("status reports the paused timer without prompting the model", async () => {
  const f = await fixture()
  await f.command("12h task")
  await f.command("pause")
  await f.advance(hour)
  await f.command("status")
  expect(f.notices.at(-1).message).toContain("12h · paused · 11h left · /persistent resume")
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "interrupt"])
  await f.command("resume")
  expect(await f.status()).toMatchObject({ state: "active", preset: "12h", deadline: start + 12 * hour, mode: "goal" })
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "interrupt", "synthetic"])
  await f.unload()
})

test("no continuation from a malformed, blocked, truncated or repeated reply", async () => {
  const f = await fixture()
  for (const text of ["Not yet.", "Need input.\n[persistent:blocked]", "[persistent:continue]",
    ["Can't proceed.\n[persistent:blocked]", "More.\n[persistent:continue]"],
    ["Next.\n[persistent:continue]", { type: "tool", name: "pending" }],
    "Quoted:\n[persistent:continue]\nOther text", "Checking.\n[persistent:wait 1m]"]) {
    await f.command("4h task")
    await f.reply(text)
    await f.command("stop")
  }
  await f.command("4h task")
  await f.reply("More.\n[persistent:continue]", "a", [], "length")
  expect(f.calls.every(([kind]) => kind === "prompt")).toBe(true)
  await f.command("resume")
  await f.reply("More.\n[persistent:continue]")
  await f.reply("More.\n[persistent:continue]")
  expect(f.calls.filter(([kind]) => kind === "synthetic")).toHaveLength(2)
  expect(f.notices.at(-1).message).toContain("repeated")
  f.unload()
})

test("a failed or interrupted execution cannot restart; moving a session cancels its wake", async () => {
  const f = await fixture()
  await f.command("48h goal")
  await f.event("session.execution.failed")
  expect(f.context()).toEqual([])
  await f.command("resume")
  await f.event("session.execution.interrupted")
  expect(f.context()).toEqual([])
  await f.command("resume")
  await f.reply("Waiting.\n[persistent:wait 10m]")
  await f.event("session.moved")
  await f.advance(hour)
  await f.command("resume")
  expect(f.calls).toHaveLength(3)
  f.unload()
})

test("stop during an outstanding context read suppresses the racing continuation", async () => {
  const f = await fixture()
  await f.command("24h goal")
  let release
  const pending = new Promise(resolve => { release = resolve })
  const read = f.session.context
  f.session.context = async input => { await pending; return read(input) }
  const idle = f.reply("Next step.\n[persistent:continue]")
  await setImmediate()
  await f.command("stop")
  expect(f.timers.size).toBe(0)
  release()
  await idle
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "interrupt"])
  f.unload()
})

test("suspended timers catch up to wall time without waking an expired goal", async () => {
  const f = await fixture()
  await f.command("4h active")
  await f.command("4h resting", "b")
  await f.command("12h resting", "c")
  for (const id of ["b", "c"]) await f.reply("Waiting.\n[persistent:wait 15m]", id)
  f.suspend(5 * hour)
  await f.advance(minute)
  expect(f.calls.slice(3).map(([kind, input]) => [kind, input.sessionID])).toEqual([
    ["interrupt", "a"], ["synthetic", "c"],
  ])
  expect(await f.list()).toMatchObject([{ sessionID: "c", state: "active", preset: "12h", deadline: start + 12 * hour }])
  await f.unload()
})

test("expiry aborts a stalled continuation before waiting for the control queue", async () => {
  const f = await fixture()
  await f.command("4h task")
  let pending
  f.session.synthetic = (_, { signal }) => new Promise((_, reject) => {
    pending = signal
    signal.addEventListener("abort", () => reject(signal.reason), { once: true })
  })
  const idle = f.reply("Completed first pass.\n[persistent:continue]")
  await setImmediate()
  expect(pending.aborted).toBe(false)
  await f.advance(4 * hour)
  expect(pending.aborted).toBe(true)
  await idle
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "interrupt"])
  expect(await f.status()).toEqual({ state: "off" })
  await f.unload()
})

test("duplicate idle delivery is harmless but a repeated report from a new turn still pauses", async () => {
  const f = await fixture()
  await f.command("12h task")
  const report = "Built package one.\n[persistent:continue]"
  const replay = () => f.reply(report, "a", [], "stop", "msg_repeat")
  await Promise.all([replay(), replay()])
  await replay()
  expect((await f.status()).state).toBe("active")
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "synthetic"])
  await f.reply(report)
  expect((await f.status()).state).toBe("paused")
  await f.unload()
})

test("steering supersedes an in-flight completion decision", async () => {
  const f = await fixture()
  await f.command("24h migrate")
  let release
  const read = f.session.context
  f.session.context = input => new Promise(resolve => { release = () => resolve(read(input)) })
  const idle = f.reply("Verified.\n[persistent:done]")
  await f.event("session.inbox.enqueued", { item: { type: "user" } })
  release()
  await idle
  expect(f.context()[0].text).toContain("Persistent mode")
  expect((await f.status()).state).toBe("active")
  await f.unload()
})

test("stop while enrolling a goal revokes the prompt before admission", async () => {
  const f = await fixture()
  let release
  const gate = new Promise(resolve => { release = resolve })
  const save = f.store.set
  f.store.set = async (...args) => { await gate; await save(...args) }
  const start = f.command("24h goal")
  await setImmediate()
  const stop = f.command("stop")
  release()
  await Promise.all([start, stop])
  expect(f.calls).toEqual([])
  expect(f.storage.size).toBe(0)
  expect(f.timers.size).toBe(0)
  f.unload()
})

test("pausing during first prompt admission cannot restore a goal that never reached the session", async () => {
  const f = await fixture()
  f.session.prompt = (_, { signal }) => new Promise((_, reject) => {
    signal.addEventListener("abort", () => reject(signal.reason), { once: true })
  })
  const enrolling = f.command("continuous 12h build the project")
  await setImmediate()
  await f.command("pause")
  await enrolling
  await f.command("resume")
  expect(await f.status()).toEqual({ state: "off" })
  expect(f.calls.some(([type]) => type === "synthetic")).toBe(false)
  expect(f.timers.size).toBe(0)
  await f.unload()
})

test("a delayed wake cannot hold stop or revive a replaced goal", async () => {
  const f = await fixture()
  await f.command("4h monitor")
  await f.reply("Waiting.\n[persistent:wait 5m]")
  const get = f.session.get
  let release
  f.session.get = () => new Promise(resolve => { release = resolve })
  await f.advance(5 * minute)
  await f.command("stop")
  f.session.get = get
  await f.command("12h replacement")
  release(f.info)
  await setImmediate()
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "prompt"])
  expect(await f.status()).toMatchObject({ state: "active", preset: "12h" })
  f.unload()
})

test("a paused window cannot be revived after undoing the goal", async () => {
  const f = await fixture()
  await f.command("4h task")
  await f.command("pause")
  await f.event("session.revert.staged")
  await f.command("resume")
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "interrupt"])
  f.unload()
})

test("one status change per rest, wake or continuation, even when activity is unchanged", async () => {
  const f = await fixture()
  async function transition(action, state, iteration) {
    await action()
    expect(f.changes.splice(0)).toEqual(["a"])
    expect(await f.status()).toMatchObject({ state, iteration })
  }
  await transition(() => f.command("4h check"), "active", 1)
  await transition(() => f.reply("Progress.\n[persistent:continue]"), "active", 2)
  await transition(() => f.reply("Waiting.\n[persistent:wait 15m]"), "resting", 2)
  await transition(() => f.command("wake"), "active", 3)
  await transition(() => f.reply("Waiting.\n[persistent:wait 5m]"), "resting", 3)
  await transition(() => f.advance(5 * minute), "active", 4)
  await transition(() => f.command("pause"), "paused", 4)
  await transition(() => f.command("resume"), "active", 5)
  await transition(() => f.reply("Finished.\n[persistent:done]"), "active", 6)
  expect((await f.status()).activity).toBe("Verifying")
  await f.unload()
})

test("the status API reports timing and progress without leaking session content", async () => {
  const f = await fixture()
  await f.command("7d monitor the private repo")
  const timing = { mode: "goal", preset: "7d", deadline: start + 168 * hour, iteration: 1, milestones: 0, lastActivity: start }
  expect(await f.status()).toEqual({ state: "active", ...timing, activity: "Working" })
  expect(await f.status("other")).toEqual({ state: "off" })
  await f.reply(["No changes yet.", "[persistent:wait 15m]"])
  expect(await f.status()).toEqual({ state: "resting", wake: start + 15 * minute, ...timing, activity: "Waiting" })
  await f.advance(15 * minute)
  timing.iteration++
  timing.lastActivity += 15 * minute
  expect(await f.status()).toEqual({ state: "active", ...timing, activity: "Checking" })
  await f.command("pause")
  expect(await f.status()).toEqual({ state: "paused", ...timing, activity: "Paused by user" })
  await f.advance(168 * hour)
  expect(await f.status()).toEqual({ state: "off" })
  f.unload()
})

test("the switcher lists only live windows here, including paused ones after reload", async () => {
  const f = await fixture()
  await f.command("7d private task")
  await f.command("4h monitor", "b")
  await f.reply("Watching.\n[persistent:wait 15m]", "b")
  await f.command("12h private task", "c")
  await f.command("pause", "c")
  f.storage.set("window/moved", { start, preset: "4h", directory: "/other" })
  f.storage.set("window/old", { start: start - 4 * hour, preset: "4h", directory: "/work" })
  f.storage.set("window/nested/key", f.storage.get("window/a"))
  f.storage.set("window/invalid", null)
  const calls = f.calls.length
  await f.command("list", "blank")
  expect(f.notices.at(-1).menu).toBe("list")
  expect(await f.list()).toMatchObject([
    { sessionID: "b", state: "resting", preset: "4h", deadline: start + 4 * hour, wake: start + 15 * minute },
    { sessionID: "c", state: "paused", preset: "12h", deadline: start + 12 * hour },
    { sessionID: "a", state: "active", preset: "7d", deadline: start + 168 * hour },
  ])
  expect(f.calls).toHaveLength(calls)
  await f.command("stop", "c")
  await f.unload()
  const reloaded = await fixture(f.storage, start + 4 * hour)
  expect(await reloaded.list()).toMatchObject([
    { sessionID: "a", state: "paused", preset: "7d", deadline: start + 168 * hour },
  ])
  expect(reloaded.calls).toEqual([])
  await reloaded.unload()
})

test("Check now claims a rest once and keeps the original deadline", async () => {
  const f = await fixture()
  await f.command("4h watch")
  await f.reply("Not ready.\n[persistent:wait 15m]")
  await f.command("")
  expect(f.notices.at(-1).menu).toBe("resting")
  await f.advance(2 * minute)
  await Promise.all([f.command("wake"), f.command("wake")])
  await f.advance(15 * minute)
  await f.command("wake")
  expect(await f.status()).toMatchObject({ state: "active", preset: "4h", deadline: start + 4 * hour })
  await f.command("pause")
  await f.command("wake")
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "synthetic", "interrupt"])
  expect((await f.status()).state).toBe("paused")
  await f.unload()
})

test("an automatic check that wins a race cannot wake a subsequent rest twice", async () => {
  const f = await fixture()
  await f.command("4h watch")
  await f.reply("Not ready.\n[persistent:wait 5m]")
  const get = f.session.get
  let release
  f.session.get = () => new Promise(resolve => { release = resolve })
  const manual = f.command("wake")
  f.session.get = get
  await f.advance(5 * minute)
  await f.reply("Still waiting.\n[persistent:wait 30m]")
  release(f.info)
  await manual
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "synthetic"])
  expect((await f.status()).wake).toBe(start + 35 * minute)
  await f.unload()
})

test("storage failure before enrollment cannot launch an unbounded prompt", async () => {
  const f = await fixture()
  f.store.set = async () => { throw new Error("out of space") }
  await f.command("24h migrate")
  expect(f.calls).toEqual([])
  expect(f.timers.size).toBe(0)
  expect(await f.status()).toEqual({ state: "off" })
  f.unload()
})

test("a failed deletion cannot resurrect a stopped goal on reload when storage is writable", async () => {
  const f = await fixture()
  await f.command("24h migrate")
  f.store.remove = async () => { throw new Error("delete failed") }
  await f.command("stop")
  await f.unload()
  const next = await fixture(f.storage)
  expect(await next.list()).toEqual([])
  await next.command("resume")
  expect(next.calls).toEqual([])
  await next.unload()
})

test("losing the event stream pauses active work and blocks fresh starts until reload", async () => {
  const f = await fixture()
  await f.command("4h migrate")
  await f.event("disconnect")
  await f.command("resume")
  await f.command("24h another task", "b")
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "interrupt"])
  expect((await f.status()).state).toBe("paused")
  f.unload()
})

test("alternating reports do not defeat repeat detection", async () => {
  const f = await fixture()
  await f.command("4h migrate")
  for (const progress of ["Step one.", "Step two.", "Step  one."]) {
    await f.reply(`${progress}\n[persistent:continue]`)
  }
  expect(f.calls.filter(([kind]) => kind === "synthetic")).toHaveLength(2)
  expect((await f.status()).state).toBe("paused")
  f.unload()
})

test("rapid unique reports pause only the session that exhausted its allowance", async () => {
  const f = await fixture()
  await f.command("4h migrate")
  await f.command("12h review", "b")
  for (let i = 1; i <= 9; i++) await f.reply(`Package ${i} migrated.\n[persistent:continue]`)
  await f.reply("Reviewed the first package.\n[persistent:continue]", "b")
  expect(f.calls.filter(([kind, input]) => kind === "synthetic" && input.sessionID === "a")).toHaveLength(8)
  expect((await f.status()).state).toBe("paused")
  expect((await f.status("b")).state).toBe("active")
  await f.unload()
})

test("rejected admission cannot be resumed and a rejected permission pauses the goal", async () => {
  const f = await fixture()
  const prompt = f.session.prompt
  f.session.prompt = async () => { throw new Error("rejected") }
  await f.command("24h goal")
  await f.command("resume")
  expect(f.calls).toEqual([])
  f.session.prompt = prompt
  await f.command("24h goal")
  await f.event("permission.replied", { reply: "once" })
  expect(f.context()).toHaveLength(1)
  await f.event("permission.replied", { reply: "reject" })
  await f.reply("Next step.\n[persistent:continue]")
  expect(f.context()).toEqual([])
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "interrupt"])
  f.unload()
})

test("Continuous treats done as a milestone, honors steering and keeps the original deadline", async () => {
  const f = await fixture()
  await f.command("continuous 12h improve private benchmark")
  const initial = f.context()[0].text
  expect(initial).toContain("Continuous improvement")
  await f.event("session.tool.input.started", { name: "shell" })
  expect((await f.status()).activity).toBe("Running shell")
  await f.event("session.tool.success")
  await f.advance(64 * minute)
  await f.reply([tool, "Accuracy held at 12/12. Tokens down 29%.\n[persistent:done]"])
  expect(f.calls.map(([type]) => type)).toEqual(["prompt", "synthetic"])
  expect(await f.status()).toMatchObject({
    state: "active", mode: "continuous", iteration: 2, milestones: 1, deadline: start + 12 * hour,
  })
  expect(f.context()[0].text).toBe(initial)
  expect(JSON.stringify([...f.storage])).not.toContain("benchmark")
  expect(JSON.stringify([...f.storage])).not.toContain("Accuracy")
  await f.command("pause")
  await f.unload()
  const restarted = await fixture(f.storage, start + 2 * hour)
  expect(await restarted.status()).toMatchObject({ mode: "continuous", state: "paused", iteration: 2, milestones: 1 })
  await restarted.command("resume")
  expect((await restarted.status()).deadline).toBe(start + 12 * hour)
  expect(restarted.context()[0].text).toBe(initial)
  await restarted.reply("Stopping as requested.\n[persistent:stop]")
  expect(await restarted.status()).toEqual({ state: "off" })
  expect(restarted.calls).toHaveLength(1)
  await restarted.unload()
})

test("Continuous cannot spin on text-only claims, duplicate checkpoints or a blocker", async () => {
  const f = await fixture()
  await f.command("continuous 4h task")
  await f.reply("First pass.\n[persistent:done]")
  await f.reply("Second pass.\n[persistent:continue]")
  expect(await f.status()).toMatchObject({ state: "resting", wake: start + 15 * minute, milestones: 0 })
  await f.advance(15 * minute)
  await f.reply("Third claim.\n[persistent:done]")
  expect((await f.status()).state).toBe("paused")
  expect(f.calls).toHaveLength(3)
  await f.command("resume")
  await f.reply([tool, "One change.\n[persistent:done]"])
  await f.reply("One change.\n[persistent:continue]")
  expect((await f.status()).state).toBe("paused")
  await f.command("resume")
  await f.reply("Need access.\n[persistent:blocked]")
  expect((await f.status()).state).toBe("paused")
  await f.unload()
})

test("Monitor never loops immediately, honors an explicit cadence and finishes on success", async () => {
  const f = await fixture()
  for (const invalid of ["monitor 12h every 2m CI", "monitor 12h every 20m", "continuous 12h", "goal 2h CI"]) {
    await f.command(invalid)
  }
  expect(f.calls).toHaveLength(0)
  await f.command("monitor 12h every 20m wait for CI")
  const initial = f.context()[0].text
  expect(initial).toContain("for 20 minutes")
  await f.reply("Not ready.\n[persistent:continue]")
  expect(await f.status()).toMatchObject({ state: "resting", mode: "monitor", wake: start + 20 * minute })
  await f.advance(19 * minute)
  expect(f.calls).toHaveLength(1)
  await f.advance(minute)
  expect((await f.status()).iteration).toBe(2)
  expect(f.context()[0].text).toBe(initial)
  await f.reply("Not ready.\n[persistent:wait 5m]")
  expect((await f.status()).wake).toBe(start + 40 * minute)
  await f.command("wake")
  expect((await f.status()).iteration).toBe(3)
  expect(f.context()[0].text).toBe(initial)
  await f.reply("Evidence: all jobs passed.\n[persistent:done]")
  await f.advance(hour)
  expect(await f.status()).toEqual({ state: "off" })
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt", "synthetic", "synthetic"])
  await f.unload()
})

test("legacy timers resume in Goal mode and bare completion does not erase the timer", async () => {
  const f = await fixture(new Map([["window/a", { preset: "4h", start, directory: "/work" }]]))
  await f.command("resume")
  expect(await f.status()).toMatchObject({ state: "active", mode: "goal", deadline: start + 4 * hour })
  await f.reply("[persistent:done]")
  expect((await f.status()).state).toBe("paused")
  await f.unload()
})

test("Goal audits unsupported completion once and cannot borrow an earlier tool result", async () => {
  const f = await fixture()
  await f.command("goal 4h check the release")
  const read = f.session.context
  f.session.context = async input => [
    { type: "assistant", content: [tool] },
    { type: "synthetic", text: "Check the release" },
    { type: "assistant", content: [{ ...tool, state: { status: "error" } }] },
    ...await read(input),
  ]
  await f.reply("Complete.\n[persistent:done]")
  expect(f.calls[1][1].description).toContain("Verify")
  await f.reply("Verified.\n[persistent:done]")
  expect(await f.status()).toMatchObject({ state: "paused", activity: "Missing evidence" })
  expect(f.calls).toHaveLength(2)
  await f.command("resume")
  await f.reply("Evidence: version in the published manifest matches the tag.\n[persistent:done]")
  expect(await f.status()).toEqual({ state: "off" })
  await f.unload()
})

const compacted = { type: "compaction", status: "completed", reason: "auto", summary: "The tests passed." }
const toolStep = [
  { role: "assistant", id: "msg_check", content: [{ type: "tool-call", name: "shell", id: "check" }] },
  { role: "tool", content: [{ type: "tool-result", name: "shell", id: "check", result: { type: "text", value: "OK" } }] },
]
const failedRead = { role: "tool", content: [{ type: "tool-result", name: "read", id: "file", result: { type: "error" } }] }

test("an automatic compaction can preserve a verified step for just its own pass in either event order", async () => {
  for (const [early, messages] of [
    [false, toolStep], [true, [...toolStep, failedRead]],
    [false, [...toolStep, { role: "assistant", id: "msg_read" }, failedRead]],
  ]) {
    const f = await fixture()
    const read = f.session.context
    f.session.context = async input => [compacted, ...await read(input)]
    await f.command("continuous 4h check")
    const success = () => f.event("session.tool.success", { assistantMessageID: "msg_check", id: "check" })
    if (early) await success()
    f.context("a", "compaction", messages)
    if (!early) await success()
    f.context()
    await f.reply("First check.\n[persistent:done]")
    expect(f.calls.at(-1)[1].metadata).toEqual({ ideaCheckpoint: "done" })
    expect(JSON.stringify([...f.storage])).not.toContain("msg_check")
    await f.reply("Another claim.\n[persistent:done]")
    expect(f.calls.at(-1)[1].description).toContain("Verify")
    expect((await f.status()).milestones).toBe(1)
    await f.unload()
  }
})

test("a summary needs a matching completed step and cannot bypass a new input or failed turn", async () => {
  const f = await fixture()
  const read = f.session.context
  for (const { step = toolStep, message = compacted, extra = [], success = {}, steer } of [
    { step: [] }, { step: [toolStep[0], failedRead] }, { step: [...toolStep, { role: "user" }] },
    { success: { assistantMessageID: "msg_other" } }, { success: { metadata: { status: "running" } } },
    { message: { ...compacted, reason: "manual" } }, { message: { ...compacted, status: "failed" } },
    { extra: [{ type: "user" }] }, { extra: [{ type: "synthetic" }] },
    { extra: [{ type: "assistant", error: {}, content: [] }] }, { steer: true },
  ]) {
    await f.command("goal 4h check")
    f.session.context = async input => [message, ...extra, ...await read(input)]
    await f.event("session.tool.success", { assistantMessageID: "msg_check", id: "check", ...success })
    f.context("a", "compaction", step)
    if (steer) await f.event("session.inbox.enqueued", { item: { type: "user" } })
    await f.reply("Finished.\n[persistent:done]")
    expect(f.calls.at(-1)[1].description).toContain("Verify")
    await f.command("stop")
  }
  await f.unload()
})

function backgroundShell(shellID) {
  const state = { status: "completed", metadata: { status: "running", shellID } }
  return {
    launch: { type: "assistant", content: [{ ...tool, state }] },
    idle: { type: "idle", outcome: "succeeded" },
    result: { type: "synthetic", metadata: { source: "shell", shellID, jobID: shellID, state: "completed", exit: 0 } },
  }
}

test("a compacted shell launch can match its later result once, in either event order", async () => {
  for (const early of [true, false]) {
    const f = await fixture()
    const read = f.session.context
    const shellID = "sh_build"
    const { launch, idle, result } = backgroundShell(shellID)
    const history = [compacted, idle, result]
    f.session.context = async input => [...history, ...await read(input)]
    await f.command("continuous 4h build")
    const start = () => f.event("session.tool.success", {
      assistantMessageID: "msg_check", id: "check", metadata: launch.content[0].state.metadata,
    })
    if (early) await start()
    // Another shell can be the last tool before compaction and finish first.
    const other = backgroundShell("sh_other")
    await f.event("session.tool.success", {
      assistantMessageID: "msg_other", id: "check", metadata: other.launch.content[0].state.metadata,
    })
    f.context("a", "compaction", [...toolStep, { ...toolStep[0], id: "msg_other" }, toolStep[1]])
    if (!early) await start()
    await f.reply("Waiting.", "a", [{ sessionID: "a", kind: "shell", shellID }])
    await f.event("session.inbox.enqueued", { item: { type: "synthetic", payload: result } })
    await f.reply("Build passed.\n[persistent:done]")
    expect((await f.status()).milestones).toBe(1)
    expect(f.calls.at(-1)[1].metadata).toEqual({ ideaCheckpoint: "done" })
    expect(JSON.stringify([...f.storage])).not.toContain(shellID)
    await f.reply("Another claim.\n[persistent:done]")
    expect(f.calls.at(-1)[1].description).toContain("Verify")
    await f.unload()
  }
})

test("a compacted launch needs the same shell, call, step and pass as the successful notice", async () => {
  const f = await fixture()
  const read = f.session.context
  const { launch, result } = backgroundShell("sh_build")
  for (const { step = toolStep, event, notice = result, message = compacted, steer } of [
    { step: [] }, { step: [...toolStep, { role: "user" }] },
    { step: [toolStep[0], { ...failedRead, content: [{ ...failedRead.content[0], name: "shell", id: "check" }] }] },
    { step: [toolStep[0], { ...toolStep[1], content: [{ ...toolStep[1].content[0], name: "other" }] }] },
    { event: { id: "wrong" } }, { event: { assistantMessageID: "msg_wrong" } },
    { event: { sessionID: "elsewhere" } }, { notice: backgroundShell("sh_wrong").result },
    { notice: { ...result, metadata: { ...result.metadata, exit: 1 } } },
    { message: { ...compacted, reason: "manual" } }, { message: { ...compacted, status: "failed" } },
    { steer: { type: "user" } }, { steer: { type: "synthetic", payload: { text: "New goal" } } },
    { steer: { type: "synthetic", payload: { metadata: { ...result.metadata, exit: 1 } } } },
  ]) {
    await f.command("goal 4h check")
    f.session.context = async input => [message, notice, ...await read(input)]
    await f.event("session.tool.success", {
      assistantMessageID: "msg_check", id: "check", metadata: launch.content[0].state.metadata, ...event,
    })
    f.context("a", "compaction", step)
    if (steer) await f.event("session.inbox.enqueued", { item: steer })
    await f.event("session.inbox.enqueued", { item: { type: "synthetic", payload: notice } })
    await f.reply("Finished.\n[persistent:done]")
    expect(f.calls.at(-1)[1].description).toContain("Verify")
    await f.command("stop")
  }
  await f.unload()
})

test("a running job cannot postpone a stop acknowledgement or a request for input", async () => {
  const f = await fixture()
  const jobs = [{ sessionID: "a", kind: "shell", shellID: "sh_build" }]
  await f.command("continuous 4h build")
  await f.reply("Started.\n[persistent:continue]", "a", jobs)
  await f.event("session.inbox.enqueued", { item: { type: "user" } })
  await f.reply("Stopped as requested.\n[persistent:stop]", "a", jobs)
  expect(await f.status()).toEqual({ state: "off" })
  await f.reply("Build finished.\n[persistent:continue]")
  expect(f.calls).toHaveLength(1)

  await f.command("monitor 4h check")
  await f.reply("Choose a target.\n[persistent:blocked]", "a", jobs)
  await f.reply("Build finished.\n[persistent:continue]")
  expect(await f.status()).toMatchObject({ state: "paused", activity: "Input needed" })
  expect(f.calls).toHaveLength(2)
  await f.advance(minute)
  await f.command("resume")
  expect(await f.status()).toMatchObject({ state: "active", deadline: start + 4 * hour })
  await f.unload()
})

test("background work still defers ordinary, unfinished and ambiguous reports", async () => {
  const f = await fixture()
  await f.command("continuous 4h build")
  const jobs = [{ sessionID: "a", kind: "shell", shellID: "sh_build" }]
  for (const report of ["Waiting.", "Done.\n[persistent:done]", "Later.\n[persistent:wait 5m]",
    "[persistent:stop]\nNot the last line.", "[persistent:stop]\n[persistent:blocked]"]) {
    await f.reply(report, "a", jobs)
  }
  await f.reply("[persistent:stop]", "a", jobs, "length")
  expect(await f.status()).toMatchObject({ state: "active", iteration: 1, milestones: 0, activity: "Waiting for shell" })
  expect(f.calls).toHaveLength(1)
  await f.unload()
})

test("a successful background shell can finish its pass after idle, but cannot verify the next pass", async () => {
  const f = await fixture()
  await f.command("continuous 4h build")
  const read = f.session.context
  const shellID = "sh_build"
  const { launch, idle, result } = backgroundShell(shellID)
  const history = [launch, { type: "assistant", content: [{ type: "text", text: "Waiting." }] }, idle, result]
  f.session.context = async input => [...history, ...await read(input)]
  await f.reply("Waiting.", "a", [{ sessionID: "a", kind: "shell", shellID }])
  expect(f.calls).toHaveLength(1)
  await f.reply("Build passed.\n[persistent:done]")
  expect(await f.status()).toMatchObject({ milestones: 1, iteration: 2 })
  expect(f.calls[1][1].metadata).toEqual({ ideaCheckpoint: "done" })
  history.push({ type: "synthetic", ...f.calls[1][1] })
  await f.reply("Another claim.\n[persistent:done]")
  expect(f.calls[2][1].description).toContain("Verify")
  expect((await f.status()).milestones).toBe(1)
  await f.unload()
})

test("parallel shell results can arrive in a different order from their launches", async () => {
  const f = await fixture()
  await f.command("goal 4h check")
  const read = f.session.context
  const a = backgroundShell("sh_a")
  const b = backgroundShell("sh_b")
  f.session.context = async input => [
    a.launch, b.launch, b.idle, b.result, { type: "assistant", content: [] }, a.idle, a.result, ...await read(input),
  ]
  await f.reply("Both checks passed.\n[persistent:done]")
  expect(await f.status()).toEqual({ state: "off" })
  expect(f.calls).toHaveLength(1)
  await f.unload()
})

test("a shell notice needs a matching launch and cannot cross steering or a failed execution", async () => {
  const f = await fixture()
  const read = f.session.context
  const { launch, idle, result } = backgroundShell("sh_a")
  const { metadata } = result
  for (const history of [
    [launch, idle, { type: "synthetic", text: "<background-result>success</background-result>" }],
    [launch, idle, { ...result, metadata: { ...metadata, exit: 1 } }],
    [launch, idle, { ...result, metadata: { ...metadata, state: "killed" } }],
    [launch, idle, backgroundShell("sh_b").result],
    [launch, idle, { ...result, metadata: { ...metadata, jobID: "sh_b" } }],
    [{ type: "assistant", content: [tool] }, idle, result],
    [launch, { ...idle, outcome: "failed" }, result],
    [launch, idle, result, { type: "assistant", error: {}, content: [] }],
    [launch, idle, { type: "user" }, result],
    [launch, idle, result, { type: "user" }],
    [launch, idle, result, idle, result],
  ]) {
    await f.command("goal 4h check")
    f.session.context = async input => [...history, ...await read(input)]
    await f.reply("Finished.\n[persistent:done]")
    expect(f.calls.at(-1)[1].description).toContain("Verify")
    await f.command("stop")
  }
  await f.unload()
})

test("a Monitor completion audit waits for the next check and respects the deadline", async () => {
  const f = await fixture()
  await f.command("monitor 4h every 30m watch CI")
  await f.reply("Ready.\n[persistent:done]")
  expect(await f.status()).toMatchObject({ state: "resting", activity: "Awaiting evidence", wake: start + 30 * minute })
  await f.advance(30 * minute)
  expect(f.calls[1][1].description).toContain("Verify")
  await f.reply([tool, "The build passed.\n[persistent:done]"])
  await f.advance(4 * hour)
  expect(await f.status()).toEqual({ state: "off" })
  expect(f.calls).toHaveLength(2)
  await f.unload()
})

test("status distinguishes separate native schedules without reading or exposing their prompts to the model", async () => {
  const f = await fixture()
  const scheduled = { status: "active", nextDueAt: start + hour, action: { type: "prompt", to: { session: "a" }, prompt: "private" } }
  let reads = 0
  f.automation.list = async ({ sessionID }) => {
    reads++
    expect(sessionID).toBe("a")
    return [scheduled, { ...scheduled, status: "done" }, { ...scheduled, expires: start },
      { ...scheduled, action: { type: "shell" } }, { ...scheduled, action: { type: "prompt", to: { session: "b" } } }]
  }
  await f.status()
  await f.list()
  expect(reads).toBe(0)
  await f.command("status")
  expect(f.notices.at(-1).message).toBe("Off.\nSeparate scheduled prompts: 1\nNext scheduled prompt 2026-01-01 01:00 UTC")
  expect(f.calls).toHaveLength(0)
  await f.command("monitor 12h check CI")
  await f.reply("Build running.\n[persistent:wait 15m]")
  await f.command("status")
  expect(f.notices.at(-1).message).toContain("Next check 2026-01-01 00:15 UTC")
  expect(f.notices.at(-1).message).toContain("Separate scheduled prompts: 1")
  expect(reads).toBe(2)
  expect(f.calls).toHaveLength(1)
  await f.unload()
})

test("activity shows permission, user and background waits, without the underlying content", async () => {
  const f = await fixture()
  await f.command("continuous 4h build")
  await f.event("permission.asked", { resources: ["private"] })
  expect((await f.status()).activity).toBe("Waiting for permission")
  await f.event("permission.replied", { reply: "once" })
  await f.event("form.created", { form: { sessionID: "a", title: "private" } })
  expect((await f.status()).activity).toBe("Waiting for your reply")
  await f.event("form.replied")
  await f.reply("Progress.\n[persistent:continue]", "a", [{ sessionID: "a", kind: "shell", command: "private" }])
  expect((await f.status()).activity).toBe("Waiting for shell")
  expect(JSON.stringify(await f.list())).not.toContain("private")
  await f.event("permission.replied", { reply: "reject" })
  expect(await f.status()).toMatchObject({ state: "paused", activity: "Permission denied" })
  await f.unload()
})

test("steering during a checkpoint write supersedes automatic continuation", async () => {
  const f = await fixture()
  await f.command("continuous 4h build")
  const save = f.store.set
  let release
  f.store.set = (...args) => new Promise(resolve => { release = () => resolve(save(...args)) })
  const idle = f.reply([tool, "Package built.\n[persistent:done]"])
  await setImmediate()
  await f.event("session.inbox.enqueued", { item: { type: "user" } })
  release()
  await idle
  expect(f.calls.map(([kind]) => kind)).toEqual(["prompt"])
  expect((await f.status()).state).toBe("active")
  await f.unload()
})

test("a warm worktree takes over a rest exactly once, even if the source unloads", async () => {
  const f = await fixture(new Map(), start, "/one", "repo")
  const target = await fixture(f.storage, start, "/two", "repo")
  await f.command("monitor 4h every 10m CI")
  await f.reply("CI pending.\n[persistent:wait 5m]")
  const before = await f.status()
  await f.event("session.moved", { location: { directory: "/two" }, projectID: "repo" })
  expect(f.timers.size).toBe(0)
  expect(await f.status()).toEqual({ state: "off" })
  expect(await f.list()).toEqual([])
  expect(await target.status()).toEqual(before)
  await f.unload()
  await target.advance(10 * minute)
  expect(target.calls.map(([kind]) => kind)).toEqual(["synthetic"])
  await target.advance(4 * hour)
  expect(target.calls.map(([kind]) => kind)).toEqual(["synthetic", "interrupt"])
  await target.unload()
})

test("a replacement plugin in the same worktree cannot inherit a running goal during reload", async () => {
  const f = await fixture(new Map(), start, "/one", "reload-repo")
  await f.command("continuous 4h improve")
  const next = await fixture(f.storage, start + hour, "/one", "reload-repo")
  await f.unload()
  expect(f.calls.map(([type]) => type)).toEqual(["prompt", "interrupt"])
  expect(await next.status()).toMatchObject({ state: "paused", mode: "continuous", deadline: start + 4 * hour })
  expect(next.timers.size).toBe(0)
  await next.unload()
})

test("a cold destination inherits progress and timing, never a second admission", async () => {
  const f = await fixture(new Map(), start, "/one", "other-repo")
  await f.command("continuous 12h build")
  await f.reply([tool, "Tests passed.\n[persistent:done]"])
  const before = await f.status()
  await f.event("session.moved", { location: { directory: "/two" }, projectID: "other-repo" })
  const target = await fixture(f.storage, start + hour, "/two", "other-repo")
  expect(await target.status()).toEqual(before)
  expect(target.calls).toHaveLength(0)
  expect(target.context()[0].text).toContain("Continuous improvement")
  await f.unload()
  await target.advance(11 * hour)
  expect(target.calls.map(([kind]) => kind)).toEqual(["interrupt"])
  await target.unload()
})

test("paused work stays paused after a move; crossing projects clears a running goal", async () => {
  const f = await fixture(new Map(), start, "/one", "test-repo")
  await f.command("goal 4h build")
  await f.command("pause")
  await f.event("session.moved", { location: { directory: "/two" }, projectID: "test-repo" })
  const target = await fixture(f.storage, start + hour, "/two", "test-repo")
  await f.command("status")
  await f.command("stop")
  expect(await target.status()).toMatchObject({ state: "paused", deadline: start + 4 * hour })
  expect(target.timers.size).toBe(0)
  await target.command("resume")
  await target.event("session.moved", { location: { directory: "/other" }, projectID: "unrelated" })
  expect(await target.status()).toEqual({ state: "off" })
  expect(f.storage.size).toBe(0)
  await target.unload()
  await f.unload()
})
