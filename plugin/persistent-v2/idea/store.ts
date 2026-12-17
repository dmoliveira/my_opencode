import { execFile } from "node:child_process"
import type { BigIntStats } from "node:fs"
import { lstat, mkdir, mkdtemp, realpath, rename, rm, stat, writeFile } from "node:fs/promises"
import { homedir, tmpdir } from "node:os"
import { dirname, isAbsolute, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"
import { digest, IdeaError, taskID, type Plan, type Row } from "./plan.ts"

const exec = promisify(execFile)
const unavailable = "Could not read the project store. Check `oc config --doctor`."
const limit = 200

export type Settings = { cwd: string; oc: string; python: string; initRoot?: string }
export class Unconfigured extends IdeaError {}
class ValidationFailure extends IdeaError {}

// A missing file or symlink can't establish that a retry targets the same store.
async function snapshot(path: string) {
  const file = await lstat(path, { bigint: true }).catch(() => undefined)
  if (file?.isFile()) return file
}

const sameFile = (a: BigIntStats, b: BigIntStats) => a.dev === b.dev && a.ino === b.ino

// Never echo the config, task text, stderr or model response in a notice.
async function run(settings: Settings, args: string[], signal: AbortSignal) {
  try {
    const { stdout } = await exec(settings.oc, [...args, "--format", "json"], {
      cwd: settings.cwd, timeout: 2500, maxBuffer: 512 * 1024, signal,
    })
    return JSON.parse(stdout)
  } catch (error) {
    const failure = error as NodeJS.ErrnoException & { stderr?: string; killed?: boolean }
    if (failure.code === "EACCES" || failure.code === "EPERM") {
      throw new IdeaError("Cannot run oc. Check execute permission on oc and access to the project directory.")
    }
    if (failure.code === "ENOENT") {
      throw new IdeaError("Cannot run oc. Check the plugin's ocPath and project directory.")
    }
    if (signal.aborted || failure.killed) throw new IdeaError("Codememory timed out. Check `oc config --doctor`.")
    if (failure.stderr) {
      let body
      try { body = JSON.parse(failure.stderr) } catch {}
      if (body?.type === "error" && body.ok === false) {
        if (args[0] === "config" && body.error?.code === "config_not_found") return undefined
        if (body.error?.code === "config_validation") throw new ValidationFailure(unavailable)
      }
    }
    throw new IdeaError(unavailable)
  }
}

// Build a fresh, private SQLite store off to the side. Only publish a complete
// directory; never run init or migrate against a project's existing files.
async function initialize(settings: Settings, root: string, signal: AbortSignal) {
  const temp = await mkdtemp(join(root, ".idea-"))
  const stage = { ...settings, cwd: temp }
  const dir = join(temp, ".codememory")
  const path = join(dir, "config.yaml")
  try {
    await mkdir(dir, { mode: 0o700 })
    await writeFile(join(dir, ".gitignore"), "/.gitignore\n/config.yaml\n/codememory.sqlite3*\n", { flag: "wx" })
    const init = await run(stage, ["init", "--backend", "sqlite"], signal)
    if (init?.type !== "init_result" || init.created !== true || init.backend !== "sqlite" ||
        init.config_path !== path || init.database_path !== ".codememory/codememory.sqlite3") throw new IdeaError(unavailable)
    const migration = await run(stage, ["--config", path, "db", "migrate"], signal)
    if (migration?.type !== "db_migrate" || migration.status !== "ok") throw new IdeaError(unavailable)
    signal.throwIfAborted()
    await rename(dir, join(root, ".codememory")).catch(error => {
      // A concurrent first submission can win the rename. Rediscover through oc.
      if (error.code !== "EEXIST" && error.code !== "ENOTEMPTY") throw error
    })
  } finally {
    await rm(temp, { recursive: true, force: true })
  }
}

type OpenOptions = { create?: boolean; browse?: boolean }

async function discover(settings: Settings, signal: AbortSignal, { create, browse }: OpenOptions) {
  const config = await run(settings, ["config"], signal)
  if (config !== undefined) return config
  if (browse) throw new Unconfigured("No Codememory config. Check the project and `oc config --doctor`.")
  if (!settings.initRoot) {
    throw new IdeaError("No Codememory config. Run `oc init --backend sqlite` then `oc db migrate` at the project root.")
  }
  const root = await realpath(settings.initRoot)
  if (root === dirname(root) || root === homedir()) throw new IdeaError("Open a project directory to set up Codememory.")
  const target = join(root, ".codememory")
  const exists = await lstat(target).catch(error => {
    if (error.code !== "ENOENT") throw new IdeaError(unavailable)
  })
  if (!exists) {
    if (!create) throw new IdeaError("No Codememory store yet. Your first /idea <text> sets up SQLite.")
    try { await initialize(settings, root, signal) }
    catch { throw new IdeaError("Could not set up SQLite. Check project write access and `oc config --doctor`.") }
  }
  const current = await run(settings, ["config"], signal)
  if (current?.config_path !== join(target, "config.yaml") || current?.database?.path !== join(target, "codememory.sqlite3")) {
    throw new IdeaError("Check the existing .codememory directory with `oc config --doctor`.")
  }
  return current
}

export async function openStore(settings: Settings, signal: AbortSignal, options: OpenOptions = {}) {
  const config = await discover(settings, signal, options)
  const path = config?.config_path
  const scope = config?.defaults?.scope_key
  const db = config?.database?.path
  if (config?.database?.backend === "postgres") throw new IdeaError("This project uses PostgreSQL. The plugin requires SQLite.")
  if (config?.type !== "config" || config.database?.backend !== "sqlite" ||
      typeof path !== "string" || !isAbsolute(path) || typeof db !== "string" || !isAbsolute(db) ||
      typeof scope !== "string" || !/^[\w][\w./-]{0,199}$/.test(scope)) throw new IdeaError(unavailable)
  const file = await stat(db, { bigint: true }).catch(error => {
    if (error.code === "ENOENT") throw new IdeaError("Configured SQLite file missing. Check the project and `oc config --doctor`.")
    if (error.code === "EACCES" || error.code === "EPERM") throw new IdeaError("Cannot access the configured SQLite file. Check directory permissions.")
    throw new IdeaError(unavailable)
  })
  if (!file.isFile()) throw new IdeaError(unavailable)
  const database = await realpath(db)
  const identity = digest(JSON.stringify([scope, database]))

  async function query(command: "queue" | "list", ...args: string[]) {
    const read = () => run(settings, ["--config", path, command, ...args, "--scope", scope], signal)
    const [source, before] = await Promise.all([snapshot(path), snapshot(db)])
    try {
      return await read()
    } catch (error) {
      // oc 0.3.1 also reports config_validation for a changing SQLite
      // snapshot. Check the journal first in case the writer is finishing.
      if (!(error instanceof ValidationFailure) || signal.aborted) throw error
      if (!source || !before || !sameFile(file, before)) throw error
      const [checked, journal] = await Promise.all([snapshot(path), snapshot(db + "-journal")])
      if (!checked || !sameFile(source, checked) || source.ctimeNs !== checked.ctimeNs || source.size !== checked.size) throw error
      const current = await snapshot(db)
      if (!current || !sameFile(before, current) || signal.aborted) throw error
      if (!journal && current.mtimeNs === before.mtimeNs && current.size === before.size) throw error
      return read()
    }
  }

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
      // Never forward oc's free-form diagnostics, which may include paths.
      const wait = item.claim_stale ? "Stale claim" : item.claim_ambiguous ? "Ambiguous claim"
        : item.claimed_by_active_session ? "Claimed" : item.blocked_by_open_dependency ? "Waiting for dependency"
        : item.blocked_by_gate ? "Waiting for gate" : item.blocked_by_link ? "Blocked by link" : undefined
      rows.push({
        id: item.id, title: item.title, priority: item.priority, status: item.status,
        wait, ready: !wait && item.ready === true && item.status === "not-started" && item.claimed_by_active_session === false &&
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

  return { identity, scope, database, queue, existing, apply }
}
