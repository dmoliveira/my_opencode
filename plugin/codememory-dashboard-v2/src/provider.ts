import { spawn } from "node:child_process"
import { isAbsolute } from "node:path"

const EPIC_STATUSES = ["not-started", "doing", "in-progress", "blocked"] as const
const PROCESS_TIMEOUT_MS = 2_000
const MAX_STDOUT_BYTES = 64 * 1024
const MAX_STDERR_BYTES = 4 * 1024
const EPIC_QUERY_LIMIT = 8
const NEXT_QUERY_LIMIT = 5
const MAX_DISPLAYED_EPICS = 12

type EpicStatus = (typeof EPIC_STATUSES)[number]

export type DashboardEpic = {
  id: string
  title: string
  status: EpicStatus
  kind: string
}

export type DashboardTask = {
  id: string
  title: string
  status: string
  priority: string
  ready: boolean
  reason?: string
  epicId?: string
  epicTitle?: string
}

export type DashboardSnapshot = {
  version: 1
  generatedAt: string
  scope: string
  epics: DashboardEpic[]
  nextTask: DashboardTask | null
}

export type DashboardProviderErrorKind =
  | "aborted"
  | "configuration"
  | "command-unavailable"
  | "command-failed"
  | "timeout"
  | "output-limit"
  | "invalid-response"

const ERROR_MESSAGES: Record<DashboardProviderErrorKind, string> = {
  aborted: "Codememory refresh cancelled.",
  configuration: "Check the Codememory CLI path, config path, and scope.",
  "command-unavailable": "Codememory CLI could not be started. Check its path.",
  "command-failed": "Codememory read failed. Check its configuration and permissions.",
  timeout: "Codememory query timed out.",
  "output-limit": "Codememory response exceeded the size limit.",
  "invalid-response": "Codememory returned an unexpected response.",
}

export class DashboardProviderError extends Error {
  constructor(readonly kind: DashboardProviderErrorKind) {
    super(ERROR_MESSAGES[kind])
    this.name = "DashboardProviderError"
  }
}

export type DashboardProviderOptions = {
  cwd: string
  ocPath?: string
  configPath?: string
  scope?: string
  signal?: AbortSignal
}

type ChildCommandOptions = {
  executable: string
  args: string[]
  cwd: string
  signal?: AbortSignal
}

function fail(kind: DashboardProviderErrorKind): never {
  throw new DashboardProviderError(kind)
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

function hasControlCharacters(value: string): boolean {
  return /[\u0000-\u001f\u007f]/.test(value)
}

function validateOptions(options: DashboardProviderOptions): Required<
  Pick<DashboardProviderOptions, "cwd" | "ocPath">
> &
  Pick<DashboardProviderOptions, "configPath" | "scope" | "signal"> {
  if (typeof options !== "object" || options === null) return fail("configuration")
  if (
    typeof options.cwd !== "string" ||
    !isAbsolute(options.cwd) ||
    hasControlCharacters(options.cwd)
  ) {
    return fail("configuration")
  }

  const ocPath = options.ocPath ?? "oc"
  if (
    typeof ocPath !== "string" ||
    ocPath.length === 0 ||
    ocPath.length > 4_096 ||
    ocPath.trim().length === 0 ||
    hasControlCharacters(ocPath)
  ) {
    return fail("configuration")
  }

  const configPath = options.configPath
  if (
    configPath !== undefined &&
    (typeof configPath !== "string" ||
      configPath.trim().length === 0 ||
      configPath.length > 4_096 ||
      configPath.startsWith("-") ||
      hasControlCharacters(configPath))
  ) {
    return fail("configuration")
  }

  const scope = options.scope === undefined ? undefined : validateScope(options.scope)

  if (
    options.signal !== undefined &&
    (typeof options.signal !== "object" ||
      options.signal === null ||
      typeof options.signal.aborted !== "boolean" ||
      typeof options.signal.addEventListener !== "function" ||
      typeof options.signal.removeEventListener !== "function")
  ) {
    return fail("configuration")
  }

  return {
    cwd: options.cwd,
    ocPath,
    configPath,
    scope,
    signal: options.signal,
  }
}

function validateScope(value: unknown): string {
  if (
    typeof value !== "string" ||
    value.length === 0 ||
    value.length > 200 ||
    value.trim() !== value ||
    value.startsWith("-") ||
    hasControlCharacters(value)
  ) {
    return fail("configuration")
  }
  return value
}

function commandArgs(configPath: string | undefined, command: string[]): string[] {
  return configPath ? ["--config", configPath, ...command] : command
}

function runReadCommand(options: ChildCommandOptions): Promise<string> {
  if (options.signal?.aborted) return Promise.reject(new DashboardProviderError("aborted"))

  return new Promise((resolve, reject) => {
    let child: ReturnType<typeof spawn>
    try {
      child = spawn(options.executable, options.args, {
        cwd: options.cwd,
        shell: false,
        stdio: ["ignore", "pipe", "pipe"],
        windowsHide: true,
      })
    } catch {
      reject(new DashboardProviderError("command-unavailable"))
      return
    }

    let stdoutBytes = 0
    let stderrBytes = 0
    const stdout: Buffer[] = []
    let settled = false

    const cleanup = () => {
      clearTimeout(timer)
      options.signal?.removeEventListener("abort", onAbort)
    }

    const stop = (kind: DashboardProviderErrorKind) => {
      if (settled) return
      settled = true
      cleanup()
      if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL")
      reject(new DashboardProviderError(kind))
    }

    const onAbort = () => stop("aborted")
    const timer = setTimeout(() => stop("timeout"), PROCESS_TIMEOUT_MS)
    options.signal?.addEventListener("abort", onAbort, { once: true })

    child.stdout?.on("data", (chunk: Buffer) => {
      if (settled) return
      stdoutBytes += chunk.length
      if (stdoutBytes > MAX_STDOUT_BYTES) {
        stop("output-limit")
        return
      }
      stdout.push(Buffer.from(chunk))
    })

    child.stderr?.on("data", (chunk: Buffer) => {
      if (settled) return
      stderrBytes += chunk.length
      if (stderrBytes > MAX_STDERR_BYTES) stop("output-limit")
    })

    child.once("error", () => stop("command-unavailable"))
    child.once("close", (code) => {
      if (settled) return
      settled = true
      cleanup()
      if (code !== 0) {
        reject(new DashboardProviderError("command-failed"))
        return
      }
      resolve(Buffer.concat(stdout).toString("utf8"))
    })
  })
}

function parseJson(output: string): Record<string, unknown> {
  let value: unknown
  try {
    value = JSON.parse(output)
  } catch {
    return fail("invalid-response")
  }
  if (!isRecord(value)) return fail("invalid-response")
  return value
}

function responseScope(response: Record<string, unknown>, expectedScope: string): void {
  if (response.scope_key !== expectedScope) fail("invalid-response")
}

function safeText(value: unknown, maxLength: number): string {
  if (typeof value !== "string") return fail("invalid-response")
  const text = value
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
  if (!text) return fail("invalid-response")
  return text.slice(0, maxLength)
}

function optionalText(value: unknown, maxLength: number): string | undefined {
  if (value === undefined || value === null) return undefined
  return safeText(value, maxLength)
}

function resolveScopeResponse(output: string): string {
  const response = parseJson(output)
  if (
    (response.type !== "current_context" && response.type !== "session_context") ||
    typeof response.scope_key !== "string"
  ) {
    return fail("invalid-response")
  }
  return validateScope(response.scope_key)
}

function parseEpicList(output: string, scope: string, status: EpicStatus): DashboardEpic[] {
  const response = parseJson(output)
  if (
    response.type !== "list_result" ||
    response.entity_type !== "epic" ||
    !Array.isArray(response.items) ||
    response.items.length > EPIC_QUERY_LIMIT
  ) {
    return fail("invalid-response")
  }
  responseScope(response, scope)

  return response.items.map((raw): DashboardEpic => {
    if (!isRecord(raw)) return fail("invalid-response")
    return {
      id: safeText(raw.id, 100),
      title: safeText(raw.display, 160),
      status,
      kind: safeText(raw.kind, 80),
    }
  })
}

function parseTask(raw: unknown): DashboardTask | null {
  if (raw === null) return null
  if (!isRecord(raw) || typeof raw.ready !== "boolean") return fail("invalid-response")
  const reason = optionalText(raw.why_not_ready, 160)
  const epicId = optionalText(raw.epic_id, 100)
  const epicTitle = optionalText(raw.epic_title, 160)
  return {
    id: safeText(raw.id, 100),
    title: safeText(raw.title, 160),
    status: safeText(raw.status, 80),
    priority: safeText(raw.priority, 40),
    ready: raw.ready,
    ...(reason ? { reason } : {}),
    ...(epicId ? { epicId } : {}),
    ...(epicTitle ? { epicTitle } : {}),
  }
}

function parseNextTask(output: string, scope: string): DashboardTask | null {
  const response = parseJson(output)
  if (
    response.type !== "next_action" ||
    !Object.hasOwn(response, "top_task") ||
    !Array.isArray(response.queue_preview) ||
    response.queue_preview.length > NEXT_QUERY_LIMIT
  ) {
    return fail("invalid-response")
  }
  responseScope(response, scope)

  const topTask = parseTask(response.top_task)
  const preview = response.queue_preview.map((raw) => parseTask(raw))
  return topTask?.ready ? topTask : preview.find((task) => task?.ready) ?? topTask
}

function parseEpicResponses(
  responses: Array<{ status: EpicStatus; output: string }>,
  scope: string,
): DashboardEpic[] {
  const epics: DashboardEpic[] = []
  const seen = new Set<string>()
  for (const { status, output } of responses) {
    for (const epic of parseEpicList(output, scope, status)) {
      if (seen.has(epic.id)) return fail("invalid-response")
      seen.add(epic.id)
      epics.push(epic)
    }
  }
  return epics.slice(0, MAX_DISPLAYED_EPICS)
}

export async function readDashboardSnapshot(
  input: DashboardProviderOptions,
): Promise<DashboardSnapshot> {
  const options = validateOptions(input)
  if (options.signal?.aborted) fail("aborted")

  let scope = options.scope
  if (!scope) {
    const output = await runReadCommand({
      executable: options.ocPath,
      args: commandArgs(options.configPath, ["current", "--format", "json"]),
      cwd: options.cwd,
      signal: options.signal,
    })
    scope = resolveScopeResponse(output)
  }
  if (options.signal?.aborted) fail("aborted")

  const batch = new AbortController()
  const abortBatch = () => batch.abort()
  options.signal?.addEventListener("abort", abortBatch, { once: true })
  try {
    const epicQueries = EPIC_STATUSES.map(async (status) => ({
      status,
      output: await runReadCommand({
        executable: options.ocPath,
        args: commandArgs(options.configPath, [
          "list",
          "epic",
          "--scope",
          scope!,
          "--status",
          status,
          "--limit",
          String(EPIC_QUERY_LIMIT),
          "--format",
          "json",
        ]),
        cwd: options.cwd,
        signal: batch.signal,
      }),
    }))
    const nextQuery = runReadCommand({
      executable: options.ocPath,
      args: commandArgs(options.configPath, [
        "next",
        "--scope",
        scope,
        "--limit",
        String(NEXT_QUERY_LIMIT),
        "--format",
        "json",
      ]),
      cwd: options.cwd,
      signal: batch.signal,
    })

    const [epicResponses, nextOutput] = await Promise.all([
      Promise.all(epicQueries),
      nextQuery,
    ])
    return {
      version: 1,
      generatedAt: new Date().toISOString(),
      scope,
      epics: parseEpicResponses(epicResponses, scope),
      nextTask: parseNextTask(nextOutput, scope),
    }
  } catch (error) {
    batch.abort()
    if (error instanceof DashboardProviderError) throw error
    return fail("invalid-response")
  } finally {
    options.signal?.removeEventListener("abort", abortBatch)
  }
}
