import { execFile } from "node:child_process"
import { mkdtemp, realpath, rm, stat, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { dirname, isAbsolute, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"
import { digest, IdeaError, taskID, type Plan, type Row } from "./plan.ts"

const exec = promisify(execFile)
const unavailable = "Check oc, the project's Codememory SQLite config and database."
const limit = 200

export type Settings = { cwd: string; oc: string; python: string }

// Never echo the config, task text, stderr or model response in a notice.
async function read(settings: Settings, args: string[], signal: AbortSignal) {
  try {
    const { stdout } = await exec(settings.oc, [...args, "--format", "json"], {
      cwd: settings.cwd, timeout: 2500, maxBuffer: 512 * 1024, signal,
    })
    return JSON.parse(stdout)
  } catch { throw new IdeaError(unavailable) }
}

export async function openStore(settings: Settings, signal: AbortSignal) {
  const config = await read(settings, ["config"], signal)
  const path = config?.config_path
  const scope = config?.defaults?.scope_key
  const db = config?.database?.path
  if (config?.type !== "config" || config.database?.backend !== "sqlite" ||
      typeof path !== "string" || !isAbsolute(path) || typeof db !== "string" || !isAbsolute(db) ||
      typeof scope !== "string" || !/^[\w][\w./-]{0,199}$/.test(scope) ||
      !(await stat(db).catch(() => undefined))?.isFile()) throw new IdeaError(unavailable)
  const identity = digest(JSON.stringify([scope, await realpath(db)]))
  const query = (...args: string[]) => read(settings, ["--config", path, ...args, "--scope", scope], signal)

  async function queue(label?: string) {
    const data = await query("queue", "--limit", String(limit), ...(label ? ["--label", label] : []))
    if (data?.type !== "queue" || data.scope_key !== scope || !Array.isArray(data.items) ||
        data.count !== data.items.length || data.count > limit || (label && data.label_filter !== label)) {
      throw new IdeaError(unavailable)
    }
    const rows: Row[] = []
    for (const item of data.items) {
      if (!taskID(item?.id) || typeof item.title !== "string" || typeof item.priority !== "string" ||
          !/^P[0-3]$/.test(item.priority)) throw new IdeaError(unavailable)
      rows.push({
        id: item.id, title: item.title, priority: item.priority, status: item.status,
        ready: item.ready === true && item.status === "not-started" && item.claimed_by_active_session === false &&
          item.blocked_by_link === false && item.blocked_by_open_dependency === false && item.blocked_by_gate === false,
      })
    }
    return { rows, more: data.has_more !== false }
  }

  async function existing(fingerprint: string): Promise<string[]> {
    const data = await query("list", "task", "--label", `idea-${fingerprint.slice(0, 32)}`, "--limit", "4")
    if (data?.type !== "list_result" || data.entity_type !== "task" || data.scope_key !== scope ||
        !Array.isArray(data.items) || data.count !== data.items.length || data.count > 3 ||
        !data.items.every((item: { id?: unknown }) => taskID(item?.id))) throw new IdeaError(unavailable)
    return data.items.map((item: { id: string }) => item.id)
  }

  async function apply(plan: Plan): Promise<string[]> {
    const source = await realpath(fileURLToPath(import.meta.url))
    const script = resolve(dirname(source), "../../../scripts/intent_coordinator_command.py")
    const temp = await mkdtemp(join(tmpdir(), "opencode-idea-"))
    try {
      const file = join(temp, "proposal.json")
      await writeFile(file, JSON.stringify(plan.value), { flag: "wx", mode: 0o600 })
      // The same proposal ID and validated plan are reused on uncertain writes.
      // The existing coordinator owns locking, title checks and oc batch plan.
      const { stdout } = await exec(settings.python, ["-I", "-B", script, "apply", "--file", file, "--json"], {
        cwd: settings.cwd, signal, timeout: 25_000, maxBuffer: 128 * 1024,
        env: { ...process.env, MY_OPENCODE_CODEMEMORY_BIN: settings.oc, MY_OPENCODE_CODEMEMORY_CONFIG: path },
      })
      const result = JSON.parse(stdout)
      if (result.result !== "PASS" || result.scope !== scope || result.proposal_id !== plan.value.proposal_id ||
          result.receipt_status !== "applied" || result.records?.length !== plan.value.records.length) {
        throw new Error()
      }
      const ids: string[] = result.records.filter((r: { entity_type: string }) => r.entity_type === "task")
        .map((r: { id: string }) => r.id)
      if (!ids.length || !ids.every(taskID)) throw new Error()
      return ids
    } catch (error) {
      if (error && typeof error === "object" && "stdout" in error && typeof error.stdout === "string" &&
          error.stdout.includes('"intent_title_collision"')) {
        throw new IdeaError("Existing title overlaps this plan. Check /pickup next before resubmitting.")
      }
      throw new IdeaError("Could not confirm the write. Check Python 3.11+, the coordinator and oc.")
    } finally {
      await rm(temp, { recursive: true, force: true })
    }
  }

  return { identity, scope, queue, existing, apply }
}
