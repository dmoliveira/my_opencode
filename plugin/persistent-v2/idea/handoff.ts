import type { Plugin } from "@opencode/plugin"
import type { Status } from "../src/mode.ts"
import { Persistent } from "../src/rpc.ts"
import { taskID, type Row } from "./plan.ts"
import type { openStore } from "./store.ts"

export type Store = Awaited<ReturnType<typeof openStore>>
export type Link = "waiting" | "manual" | "offered"

// Older handled/ entries included P3 and closed tasks as well as actual
// offers. Keep them discoverable without claiming the agent saw them.
export async function links(ctx: Plugin.Context, key: string, identity: string, signal: AbortSignal,
                            { waitingOnly, task }: { waitingOnly?: boolean; task?: string } = {}) {
  const tasks = new Map<string, Link>()
  for (const kind of waitingOnly ? ["offers"] : ["offers", "handled"]) {
    const prefix = `${kind}/${key}/`
    const record = (id: string, value: unknown) => {
      if (!taskID(id)) return
      if (value === identity && !tasks.has(id)) tasks.set(id, kind === "offers" ? "waiting" : "manual")
      if (value && typeof value === "object" && "store" in value && value.store === identity &&
          "offered" in value && value.offered === true) tasks.set(id, "offered")
    }
    if (task) {
      signal.throwIfAborted()
      record(task, await ctx.storage.get(prefix + task))
      continue
    }
    let after: string | undefined
    do {
      signal.throwIfAborted()
      const page = await ctx.storage.scan({ prefix, after, limit: 100 })
      for (const { key, value } of page.entries) record(key.slice(prefix.length), value)
      after = page.next
    } while (after)
  }
  return tasks
}

export async function goal(ctx: Plugin.Context, sessionID: string, signal: AbortSignal) {
  // Persistent is optional. An absent or paused goal cannot promise delivery.
  try { return await ctx.rpc(Persistent).status({ sessionID }, { signal }) as Status }
  catch { return undefined }
}

function readOnly(status?: Status) {
  return (status?.access ?? status?.globalAccess) === "read-only"
}

export function continuous(status?: Status) {
  return status?.state === "active" && status.mode === "continuous" && !readOnly(status)
}

export function opportunity(priority: string) {
  return priority === "P0" ? "Next checkpoint" : priority === "P3" ? "Manual backlog" : "Next verified milestone"
}

export function feedback(task: { status: string; priority: string }, row: Row | undefined,
                         link: Link | undefined, status?: Status) {
  if (task.status === "doing") return "In progress"
  if (task.status !== "not-started") return task.status
  if (!row || row.status !== task.status || row.priority !== task.priority) return "Readiness unknown · check oc queue"
  if (!row.ready) return row.wait ?? "Not ready · check oc queue"
  if (link === "offered") return "Offered · not started"
  if (row.priority === "P3") return "Manual backlog"
  if (!link) return "Repo idea · manual here"
  if (link === "manual") return "Manual pickup"
  if (readOnly(status)) return "Waiting · Read-only"
  return continuous(status) ? opportunity(row.priority) : "Waiting · no active Continuous"
}

// The label query only appends missing IDs, so it cannot displace the
// first eligible match. Callers needing every row omit the selector.
export async function ranked(store: Store, needed: readonly string[], { first, select }: {
  first?: { rows: Row[]; more: boolean }
  select?: (rows: Row[]) => Row | undefined | Promise<Row | undefined>
} = {}) {
  const { rows, more } = first ?? await store.queue()
  const selected = await select?.(rows)
  if (!more || selected) return { rows, more, selected }
  const seen = new Set(rows.map(row => row.id))
  // Keep the truncation flag so callers never retire unseen pointers.
  if (needed.every(id => seen.has(id))) return { rows, more, selected }
  const ideas = await store.queue("idea")
  const extra = ideas.rows.filter(row => !seen.has(row.id))
  return { rows: [...rows, ...extra], more, selected: await select?.(extra) }
}
