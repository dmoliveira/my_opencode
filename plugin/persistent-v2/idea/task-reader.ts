import { execFile } from "node:child_process"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"
import type { Plugin } from "@opencode/plugin"
import { digest, IdeaError, taskID } from "./plan.ts"
import { openStore, type Settings } from "./store.ts"
import { pageSize, validScope, validSession, type Filter, type Result } from "./tasks.ts"

const exec = promisify(execFile)
const reader = fileURLToPath(new URL("./tasks.py", import.meta.url))
const invalid = "Unreadable task data or schema. Check `oc --version` and `oc config --doctor`."
type Request = Filter & { sessionID: string; offset: number }

// oc list omits descriptions and timestamps. Keep SQLite and its lock waits
// off the server event loop. Neither the query nor any task text goes in argv.
async function query(settings: Settings, input: Request, database: string, ideas: string[], signal: AbortSignal) {
  try {
    const child = exec(settings.python, ["-I", "-B", reader], {
      cwd: settings.cwd, timeout: 3000, killSignal: "SIGKILL", signal, maxBuffer: 512 * 1024,
    })
    child.child.stdin?.on("error", () => {}).end(JSON.stringify({ ...input, database, ideas, limit: pageSize + 1 }))
    const data = JSON.parse((await child).stdout)
    if (!Array.isArray(data?.rows) || data.rows.length > pageSize || typeof data.more !== "boolean") throw Error()
    return { rows: data.rows, more: data.more }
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

async function ideaIDs(ctx: Plugin.Context, key: string, identity: string, signal: AbortSignal) {
  const ids = new Set<string>()
  for (const prefix of [`offers/${key}/`, `handled/${key}/`]) {
    let after: string | undefined
    do {
      signal.throwIfAborted()
      const page = await ctx.storage.scan({ prefix, after, limit: 100 })
      for (const entry of page.entries) {
        const id = entry.key.slice(prefix.length)
        if (entry.value === identity && taskID(id)) ids.add(id)
      }
      after = page.next
    } while (after)
  }
  return [...ids]
}

export function taskReader(ctx: Plugin.Context, settings: Settings, sessionKey: (id: string) => string,
                           connect = openStore) {
  const { project, workspaceID, directory } = ctx.location
  const logKey = `tasks/log/${digest(JSON.stringify([project.id, workspaceID, directory]))}`
  const history = async () => {
    const saved = await ctx.storage.get(logKey)
    return Array.isArray(saved) ? saved.filter((line): line is string => typeof line === "string").slice(0, 6) : []
  }

  return async (input: Request, signal: AbortSignal): Promise<Result> => {
    try {
      const { sessionID, session } = input
      // OpenCode 2.5.1 disables JSON Schema patterns for RPCs.
      if (!sessionID.startsWith("ses_") || !validSession(sessionID) ||
          (session !== undefined && !validSession(session)) || (input.scope !== undefined && !validScope(input.scope))) {
        return { error: "Invalid session or scope. See /tasks help." }
      }
      const info = await ctx.session.get({ sessionID }, { signal })
      if (info.location.directory !== directory) throw new IdeaError("Session moved. Run /tasks in its current directory.")
      if (input.status === "log") return { log: (await history()).join("\n\n") || "No recorded read failures here." }
      const store = await connect(settings, signal, { browse: true })
      await ctx.permission.assert({ sessionID, action: "read", resources: [store.database] }).catch(() => {
        throw new IdeaError("Store read denied. Check session read permissions for the Codememory database.")
      })
      const scope = input.scope ?? store.scope
      const ideas = session?.startsWith("ses_") && scope === store.scope
        ? await ideaIDs(ctx, sessionKey(session), store.identity, signal) : []
      signal.throwIfAborted()
      const page = await query(settings, { ...input, scope }, store.database, ideas, signal)
      return { scope, ...page }
    } catch (error) {
      // Keep only fixed, operator-facing diagnoses. Never persist the query,
      // paths, config, task data, process output or an exception's raw message.
      const message = error instanceof IdeaError ? error.message : "Task read failed. Check the session and plugin storage."
      const entry = `${new Date().toISOString()} · ${message}`
      try {
        await ctx.storage.set(logKey, [entry, ...(await history()).slice(0, 5)])
      } catch {
        console.warn("Codememory /tasks:", entry)
        return { error: `${message} Could not save /tasks log.` }
      }
      return { error: message }
    }
  }
}
