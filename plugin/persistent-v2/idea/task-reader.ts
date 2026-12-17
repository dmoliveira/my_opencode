import { execFile } from "node:child_process"
import { fileURLToPath, pathToFileURL } from "node:url"
import { promisify } from "node:util"
import type { Plugin } from "@opencode/plugin"
import { feedback, goal, links, ranked, type Store } from "./handoff.ts"
import { digest, IdeaError } from "./plan.ts"
import { openStore, Unconfigured, type Settings } from "./store.ts"
import { pageSize, validScope, validSession, type Filter, type Result, type Snapshot, type Task } from "./tasks.ts"

const exec = promisify(execFile)
const reader = fileURLToPath(new URL("./tasks.py", import.meta.url))
const invalid = "Unreadable task data or schema. Check `oc --version` and `oc config --doctor`."
type Request = Filter & { sessionID: string; offset: number }

// oc list omits descriptions and timestamps. Keep SQLite and its lock waits
// off the server event loop. Neither the query nor any task text goes in argv.
async function query(settings: Settings, database: string, input: object, signal: AbortSignal) {
  try {
    const uri = pathToFileURL(database).href
    const child = exec(settings.python, ["-I", "-S", "-B", reader], {
      cwd: settings.cwd, timeout: 3000, killSignal: "SIGKILL", signal, maxBuffer: 512 * 1024,
    })
    child.child.stdin?.on("error", () => {}).end(JSON.stringify({ ...input, uri, limit: pageSize + 1 }))
    return JSON.parse((await child).stdout)
  } catch (error) {
    const failure = error as { code?: string | number; killed?: boolean }
    if (signal.aborted || failure.killed) throw new IdeaError("Task read timed out. Check store access and retry.")
    switch (failure.code) {
      case 10: throw new IdeaError(invalid)
      case 11: throw new IdeaError("Codememory session not found in this scope. Check the ID and repo.")
      case 12: throw new IdeaError("Codememory is busy. Retry when the writer finishes.")
      case 13: throw new IdeaError("Cannot open the Codememory store. Check file and directory permissions.")
      default: throw new IdeaError("Task reader unavailable. Check Python 3.11+, sqlite3 and the plugin's pythonPath.")
    }
  }
}

export function taskReader(ctx: Plugin.Context, settings: Settings, sessionKey: (id: string) => string,
                           connect = openStore) {
  const { project, workspaceID, directory } = ctx.location
  const logKey = `tasks/log/${digest(JSON.stringify([project.id, workspaceID, directory]))}`
  const history = async () => {
    const saved = await ctx.storage.get(logKey)
    return Array.isArray(saved) ? saved.filter((line): line is string => typeof line === "string").slice(0, 6) : []
  }

  // Use only fixed diagnoses. Never keep paths, input, output or raw errors.
  let tail = Promise.resolve()
  function failure(source: string, error: unknown, fallback: string) {
    const message = error instanceof IdeaError ? error.message : fallback
    const text = `${source} · ${message}`
    const entry = `${new Date().toISOString()} · ${text}`
    let saved = true
    tail = tail.then(async () => {
      const previous = await history()
      if (!previous[0]?.endsWith(text)) await ctx.storage.set(logKey, [entry, ...previous.slice(0, 5)])
    }).catch(() => {
      saved = false
      console.warn("Codememory:", entry)
    })
    return tail.then(() => saved ? message : `${message} Could not save /tasks log.`)
  }

  async function session(sessionID: string, signal: AbortSignal) {
    if (!sessionID.startsWith("ses_") || !validSession(sessionID)) throw new IdeaError("Invalid session. See /tasks help.")
    const info = await ctx.session.get({ sessionID }, { signal })
    if (info.location.directory !== directory) throw new IdeaError("Session moved. Run /tasks in its current directory.")
  }

  async function access(sessionID: string, store: Store, background = false) {
    await ctx.permission.assert({
      sessionID, action: "read", resources: [store.database], metadata: { codememoryPassive: background },
    }).catch(() => {
      throw new IdeaError("Store read denied. Check session read permissions for the Codememory database.")
    })
  }

  async function overview(sessionID: string, signal: AbortSignal): Promise<Snapshot> {
    try {
      await session(sessionID, signal)
      const store = await connect(settings, signal, { browse: true })
      await access(sessionID, store, true)
      signal.throwIfAborted()
      const data = await query(settings, store.database, { counts: true, scope: store.scope }, signal)
      if (!data?.tasks || !data.ideas) throw new IdeaError(invalid)
      return { tasks: data.tasks, ideas: data.ideas }
    } catch (error) {
      if (error instanceof Unconfigured) return { unconfigured: true }
      if (signal.aborted) return { error: "Read canceled." }
      return { error: await failure("Sidebar", error, "Could not load counts. Check the session and plugin storage.") }
    }
  }

  async function read(input: Request, signal: AbortSignal): Promise<Result> {
    try {
      const { sessionID, session: target } = input
      // OpenCode 2.5.1 disables JSON Schema patterns for RPCs.
      const pending = input.ideas === "pending"
      if ((target !== undefined && !validSession(target)) || (input.scope !== undefined && !validScope(input.scope)) ||
          (pending && (target || input.scope))) {
        return { error: "Invalid session or scope. See /tasks help." }
      }
      await session(sessionID, signal)
      if (input.status === "log") return { log: (await history()).join("\n\n") || "No recorded failures here." }
      const store = await connect(settings, signal, { browse: true })
      await access(sessionID, store)
      const scope = input.scope ?? store.scope
      const linked = pending || (target?.startsWith("ses_") && scope === store.scope)
        ? await links(ctx, sessionKey(target ?? sessionID), store.identity, signal) : new Map()
      signal.throwIfAborted()
      const page = await query(settings, store.database, { ...input, scope, links: [...linked.keys()] }, signal)
      if (!Array.isArray(page?.rows) || page.rows.length > pageSize || typeof page.more !== "boolean") {
        throw new IdeaError(invalid)
      }
      const rows: Task[] = page.rows
      const waiting = pending ? rows.filter(task => task.status === "not-started") : []
      if (waiting.length) {
        // Only a waiting automatic offer can display Continuous or read-only feedback.
        const needsGoal = waiting.some(task => task.priority !== "P3" && linked.get(task.id) === "waiting")
        const [queue, status] = await Promise.all([
          ranked(store, waiting.map(task => task.id)),
          needsGoal ? goal(ctx, sessionID, signal) : undefined,
        ])
        const byID = new Map(queue.rows.map(row => [row.id, row]))
        for (const task of rows) {
          const row = byID.get(task.id)
          const why = feedback(task, row, linked.get(task.id), status)
          task.handoff = row?.ready && task.status === row.status && task.priority === row.priority
            ? `${why} · /idea pickup ${task.id}` : why
        }
      }
      return { scope, rows, more: page.more }
    } catch (error) {
      return { error: await failure("/tasks", error, "Task read failed. Check the session and plugin storage.") }
    }
  }
  return { read, overview, access, failure }
}
