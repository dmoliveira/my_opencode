import { expect, test } from "bun:test"
import { Database } from "bun:sqlite"
import { mkdtemp, readdir, realpath, rm, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { basename, join } from "node:path"
import { digest } from "../idea/plan.ts"
import { taskReader } from "../idea/task-reader.ts"
import { displayTask, duration, pageSize, parseTasks } from "../idea/tasks.ts"
import { installOC } from "./mock-oc.js"

const sessionID = "ses_fixture"
const scope = "owner/repo"

async function fixture(run) {
  const directory = await mkdtemp(join(tmpdir(), "task view-"))
  const database = join(directory, process.platform === "win32" ? "store #1.sqlite3" : "store %23 π?mode=memory#1.sqlite3")
  const oc = join(directory, "oc")
  const db = new Database(database)
  const storage = new Map()
  const settings = { cwd: directory, python: "python3", oc, initRoot: directory }
  const ctx = {
    location: { directory, project: { id: "test" } },
    session: { get: async () => ({ location: { directory } }) },
    permission: { assert: async () => {} },
    storage: {
      get: async key => storage.get(key),
      set: async (key, value) => storage.set(key, value),
      scan: async ({ prefix }) => ({
        entries: [...storage].filter(([key]) => key.startsWith(prefix)).map(([key, value]) => ({ key, value })),
      }),
    },
  }
  const { read, overview } = taskReader(ctx, settings, id => id)
  const counts = () => overview(sessionID, AbortSignal.timeout(4000))
  const browse = (args, offset = 0) =>
    read({ sessionID, offset, ...parseTasks(args, sessionID) }, AbortSignal.timeout(4000))
  const config = {
    type: "config", config_path: join(directory, "config.yaml"), defaults: { scope_key: scope },
    database: { backend: "sqlite", path: database },
  }
  const install = () => installOC(oc, `
if [ "$*" != "config --format json" ]; then touch "$0.unexpected"; exit 1; fi
cat <<'JSON'
${JSON.stringify(config)}
JSON
`)
  try {
    await install()
    db.exec(`
      create table __codememory_migrations(dirty);
      insert into __codememory_migrations values (0);
      create table task(id primary key, scope_key default 'owner/repo', title default 'New task', summary, goal,
        priority default 'P2', status default 'not-started', created_at default '2026-12-10T00:00:00Z', started_at, done_at,
        labels default '[]');
      create table session(id, scope_key, last_task_id, title, actor);
      create table link(from_id, from_type, edge_type, to_id, to_type);
      create table session_file_change(session_id, task_id);
      create table event(id, entity_id, entity_type, event_type, created_at, text);
      insert into task(id, status, title, priority, started_at)
        values ('task_1','doing','Build exporter','P1','2026-12-10T09:00:00+00:00');
      insert into task(id, status, summary, goal) values ('task_2','blocked',null,'Fix CSV' || char(27) || ' output');
      insert into task(id, status, done_at) values ('task_3','done','2026-12-12T02:05:00Z');
      insert into task(id, status) values ('task_4','failed'),('task_5','canceled');
      insert into task(id, scope_key) values ('task_6','other/repo');
      insert into event values (1,'task_4','task','failed','2026-12-10T02:25:00Z','private reason');
      insert into event values (2,'task_4','task','updated','2026-12-13T02:25:00Z','private update');
    `)
    await run({ browse, counts, ctx, db, storage, install, oc, database, directory, settings })
  } finally {
    db.close()
    await rm(directory, { recursive: true, force: true })
  }
}

test.concurrent("repo and priority filters, closure evidence, unknown time and elapsed vs running", () => fixture(async ({ browse }) => {
  const { rows } = await browse("")
  expect(rows.map(t => t.id)).toEqual(["task_1", "task_2"])
  expect(rows[1].description).toBe("Fix CSV output")
  const now = Date.parse("2026-12-10T09:05:00Z")
  expect(displayTask(rows[0], now).details).toContain("Open for  9h 5m\nRunning  5m")
  expect((await browse("running p1")).rows).toEqual([rows[0]])
  expect((await browse("repo blocked --find csv")).rows).toEqual([rows[1]])
  expect((await browse("all --scope other/repo")).rows.map(t => t.id)).toEqual(["task_6"])
  const closed = (await browse("closed")).rows
  expect(closed.map(t => t.id)).toEqual(["task_3", "task_4", "task_5"])
  expect(closed.map(t => duration(t.opened, t.closed))).toEqual(["2d 2h", "2h 25m", "unknown"])
  expect(displayTask(closed[2], now).details).toContain("Lifetime  unknown")
  expect(JSON.stringify(closed)).not.toContain("private")
  expect(duration(0, 59999)).toBe("<1m")
  expect(duration(10, 5)).toBe("unknown")
  for (const args of ["session_1 ses_test", "open done", "p9", "--scope", "closed; date", "--find"]) {
    expect(parseTasks(args, sessionID)).toBeUndefined()
  }
}))

test.concurrent("both kinds of sessions use scoped evidence and exact ID tokens, including retired offers", () =>
  fixture(async ({ browse, db, storage, database }) => {
    db.exec(`
      insert into session values ('session_1','owner/repo','task_3','Issue ses_fixture','opencode');
      insert into session values ('session_2','other/repo','task_6','Issue ses_fixture','opencode');
      insert into session values ('session_3','owner/repo','task_2','Issue ses_fixture-extra','opencode');
      insert into session values ('session_4','owner/repo','task_2','Issue ses_fixture','cli');
      insert into session values ('session_5','owner/repo','task_2','Issue session_1','opencode');
      insert into link values ('session_1','session','active-task','task_1','task');
      insert into session_file_change values ('session_1','task_4');
      insert into event values (3,'task_5','task','noted',null,'owner/repo#12 session_1 ses_other pane');
      insert into event values (4,'task_2','task','noted',null,'session_10 ses_fixture2');
    `)
    const ids = async query => (await browse(query)).rows.map(t => t.id)
    expect(await ids("session_1 all")).toEqual(["task_1", "task_3", "task_4", "task_5"])
    expect((await browse("session_2")).error).toContain("not found")
    expect(await ids("session")).toEqual(["task_1"])
    expect(await ids("ses_fixture-extra")).toEqual(["task_2"])
    expect(await ids("ses_other all")).toEqual(["task_5"])
    storage.set("offers/ses_fixture/task_2", "another store")
    expect(await ids("session")).toEqual(["task_1"])
    const identity = digest(JSON.stringify([scope, await realpath(database)]))
    storage.set("offers/ses_fixture/task_2", identity)
    storage.set("handled/ses_fixture/task_5", identity)
    expect(await ids("session all")).toEqual(["task_1", "task_2", "task_3", "task_4", "task_5"])
    storage.delete("offers/ses_fixture/task_2")
    storage.set("handled/ses_fixture/task_2", { store: identity, offered: true })
    expect(await ids("session")).toEqual(["task_1", "task_2"])
  }))

test.concurrent("pending checks readiness but only waits for Persistent on pages with automatic offers", () =>
  fixture(async ({ ctx, db, storage, database, settings }) => {
    db.exec(`insert into task(id, priority, labels) values
      ('task_7','P2','["idea"]'), ('task_8','P3','[]'), ('task_9','P1','[]')`)
    storage.set("offers/ses_fixture/task_8", "store")
    storage.set("handled/ses_fixture/task_9", { store: "store", offered: true })
    let checks = 0
    ctx.rpc = () => ({ status: async () => { checks++; return { state: "active", mode: "continuous", access: "read-only" } } })
    const rows = db.query("select id, priority, status from task").all().map(row => ({ ...row, ready: true }))
    const store = { scope, database, identity: "store", queue: async () => ({ rows, more: false }) }
    const reader = taskReader(ctx, settings, id => id, async () => store)
    const page = async priority => (await reader.read({
      sessionID, offset: 0, status: "open", ideas: "pending", priority,
    }, AbortSignal.timeout(4000))).rows.map(task => task.handoff)
    expect(await page()).toEqual([
      "Offered · not started · /idea pickup task_9",
      "Repo idea · manual here · /idea pickup task_7",
      "Manual backlog · /idea pickup task_8",
    ])
    storage.set("offers/ses_fixture/task_7", "store")
    expect(await page("P3")).toEqual(["Manual backlog · /idea pickup task_8"])
    expect(checks).toBe(0)
    expect((await page())[1]).toContain("Waiting · Read-only")
    expect(checks).toBe(1)
  }))

test.concurrent("one scoped aggregate counts beyond a page, including only exact idea labels, and fails closed", () =>
  fixture(async ({ counts, ctx, db, browse, oc, install }) => {
    db.exec(`with recursive n(i) as (select 1 union all select i+1 from n where i<${pageSize + 5})
             insert into task(id, labels) select 'task_'|| (1000+i), '["idea","idea-123"]' from n;
             update task set labels='["other","idea","idea"]' where id in ('task_1','task_3','task_6');
             update task set labels='["idea-123"]' where id='task_4'`)
    ctx.storage.scan = async () => { throw Error("sidebar must not page through session history") }
    const snapshot = await counts()
    expect(snapshot.tasks).toEqual({ doing: 1, done: 1, "not-started": pageSize + 5, failed: 1, canceled: 1, blocked: 1 })
    expect(snapshot.ideas).toEqual({ doing: 1, done: 1, "not-started": pageSize + 5, failed: 0, canceled: 0, blocked: 0 })
    expect((await browse("ideas closed")).rows.map(item => item.id)).toEqual(["task_3"])
    ctx.permission.assert = async () => { throw Error("private") }
    expect((await counts()).error).toContain("denied")
    ctx.permission.assert = async () => {}
    await rm(oc)
    expect((await counts()).error).toContain("ocPath")
    await install()
    expect(await counts()).toEqual(snapshot)
    db.exec(`update task set labels='["id\\u0065a"]' where id='task_4'`)
    expect((await counts()).ideas.failed).toBe(1)
    expect((await browse("ideas closed")).rows.map(item => item.id)).toEqual(["task_3", "task_4"])
    db.exec(`update task set labels='["idea"' where id='task_4'`)
    expect((await counts()).error).toContain("schema")
    expect((await browse("ideas closed")).error).toContain("schema")
  }))

test.concurrent("page boundaries are stable, and --find searches beyond the page as literal text", () =>
  fixture(async ({ db, browse }) => {
    db.exec(`with recursive n(i) as (select 1 union all select i+1 from n where i<${pageSize})
             insert into task(id) select 'task_'|| (1000+i) from n`)
    db.exec("update task set summary='Look for 100%_done' where id='task_3'")
    const first = await browse("all")
    const last = await browse("all", pageSize)
    expect(first.more).toBe(true)
    expect(last.more).toBe(false)
    expect(new Set([...first.rows, ...last.rows].map(t => t.id)).size).toBe(pageSize + 5)
    expect((await browse("all --find 100%_done")).rows.map(t => t.id)).toEqual(["task_3"])
    expect((await browse("all --find ' or 1=1 --")).rows).toEqual([])
  }))

test.concurrent("read errors are distinct from empty results, bounded, private and recoverable without init", () =>
  fixture(async ({ browse, ctx, db, directory, oc, install, database }) => {
    ctx.permission.assert = async () => { throw Error("private reason") }
    expect((await browse("all --find secret")).error).toContain("denied")
    ctx.permission.assert = async () => {}
    db.exec("begin exclusive")
    try {
      expect((await browse("")).error).toContain("busy")
    } finally {
      db.exec("rollback")
    }
    db.exec("update __codememory_migrations set dirty=1")
    expect((await browse("")).error).toContain("schema")
    db.exec("update __codememory_migrations set dirty=0")
    await writeFile(oc + ".fixture", "echo 'private config'\n")
    expect((await browse("")).error).toContain("doctor")
    // Replace the link with a private, non-executable file.
    await rm(oc)
    await writeFile(oc, "", { flag: "wx", mode: 0o600 })
    expect((await browse("")).error).toContain("permission")
    await rm(oc)
    expect((await browse("")).error).toContain("Cannot run oc")
    const { log } = await browse("log")
    expect(log).toContain("denied")
    expect(log).toContain("ocPath")
    for (const text of ["private", directory, "secret", "Build exporter"]) expect(log).not.toContain(text)
    await browse("")
    expect((await browse("log")).log.split("\n\n")).toHaveLength(6)
    await install()
    expect((await browse("open")).rows).toHaveLength(2)
    expect((await readdir(directory)).sort()).toEqual(["oc", "oc.fixture", basename(database)])
  }))
