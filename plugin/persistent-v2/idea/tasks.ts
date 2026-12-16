export const states = {
  doing: { mark: "●", label: "Doing", tone: "info" },
  "not-started": { mark: "○", label: "Idle", tone: "muted" },
  blocked: { mark: "!", label: "Blocked", tone: "warning" },
  done: { mark: "✓", label: "Done", tone: "success" },
  failed: { mark: "×", label: "Failed", tone: "error" },
  canceled: { mark: "–", label: "Canceled", tone: "muted" },
} as const
export const stateKeys = Object.keys(states) as (keyof typeof states)[]
export const statuses = ["open", "closed", "all", ...stateKeys]
export const pageSize = 200
export const validSession = (id: string) => /^(ses_[\w-]{1,150}|session_\d{1,20})$/.test(id)
export const validScope = (scope: string) => /^\w[\w./-]{0,199}$/.test(scope)
export const help = ` /tasks                    Open tasks in this repo
 /tasks closed              Done, failed or canceled
 /tasks all p1              Any status, priority P1
 /tasks session             This OpenCode session
 /tasks ideas               Repo tasks labeled idea
 /tasks ses_… all           Another OpenCode session
 /tasks session_42 done     Codememory session
 /tasks --scope org/repo    Scope in the same store
 /tasks all --find export   Search across pages
 /tasks log                 Read and delivery failures

Combine a session, P0–P3 and one status (idle = not-started):
${statuses.join(", ")}.
Put --find last. Enter shows times in your local zone.`

export type Filter = {
  status: string
  priority?: string
  session?: string
  scope?: string
  find?: string
  ideas?: "repo" | "pending"
}

export type Counts = Record<keyof typeof states, number>
export type Snapshot = { tasks: Counts; ideas: Counts } | { error: string } | { unconfigured: true }
export type Overview = Snapshot & { processing: number; retry: number }

export type Task = {
  id: string
  title: string
  description: string
  priority: string
  status: keyof Counts
  opened: number | null
  started: number | null
  closed: number | null
  handoff?: string
}

export type Intake = { ref: string; processing: boolean }
export type Page = { scope: string; rows: Task[]; more: boolean; intake?: Intake[] }
export type Result = Page | { error: string } | { log: string }

export function parseTasks(input: string, current: string): Filter | undefined {
  if (input.length > 600 || /[\u0000-\u001f\u007f]/.test(input)) return
  const args = input.trim().split(/\s+/).filter(Boolean)
  const filter: Partial<Filter> = {}
  if (args.length === 1 && args[0] === "log") return { status: "log" }
  const repo = args[0] === "repo"
  if (repo) args.shift()
  while (args.length) {
    const word = args.shift()!
    const lower = word.toLowerCase()
    if (!filter.status && statuses.includes(lower)) filter.status = lower
    else if (!filter.ideas && lower === "ideas") filter.ideas = "repo"
    else if (!filter.status && lower === "running") filter.status = "doing"
    else if (!filter.status && lower === "idle") filter.status = "not-started"
    else if (!filter.priority && /^p[0-3]$/.test(lower)) filter.priority = word.toUpperCase()
    else if (!repo && !filter.session && lower === "session") filter.session = current
    else if (!repo && !filter.session && validSession(word)) filter.session = word
    else if (!filter.scope && word === "--scope" && validScope(args[0] ?? "")) filter.scope = args.shift()
    else if (word === "--find" && args.length && args.join(" ").length <= 120) {
      filter.find = args.join(" ")
      break
    } else return
  }
  return { status: "open", ...filter }
}

export function duration(start: number | null, end: number | null) {
  if (start == null || end == null || start > end) return "unknown"
  const minutes = Math.floor((end - start) / 60_000)
  const hours = Math.floor(minutes / 60)
  if (hours >= 24) return `${Math.floor(hours / 24)}d ${hours % 24}h`
  if (hours) return `${hours}h ${minutes % 60}m`
  return minutes ? `${minutes}m` : "<1m"
}

function stamp(time: number | null) {
  if (time == null) return "unknown"
  const date = new Date(time)
  const pad = (n: number) => String(n).padStart(2, "0")
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function displayTask(task: Task, now: number, idWidth = 0) {
  const terminal = ["done", "failed", "canceled"].includes(task.status)
  const end = terminal ? task.closed : now
  const age = duration(task.opened, end)
  const running = task.status === "doing"
  const elapsed = duration(task.started, end)
  const { mark, label } = states[task.status]
  const heading = `${mark} ${label} · ${task.priority} · ${task.id}`
  const handoff = task.status === "not-started" ? task.handoff : undefined
  const opened = stamp(task.opened)
  const closed = stamp(task.closed)
  const sameDay = opened.slice(0, 10) === closed.slice(0, 10)
  let range = task.opened == null ? opened : opened.slice(5)
  if (terminal) range += ` → ${task.closed == null ? closed : closed.slice(sameDay ? 11 : 5)}`
  const details = [
    ...(handoff ? [handoff, ""] : []),
    task.title, task.description || "No description recorded.", "",
    `Opened   ${opened}`,
    `Started  ${task.started == null && task.status === "not-started" ? "—" : stamp(task.started)}`,
    `Closed   ${terminal ? closed : "—"}`,
    `${terminal ? "Lifetime" : "Open for"}  ${age}`,
  ]
  if (task.started != null || running) details.push(`${running ? "Running" : "Since start"}  ${elapsed}`)
  return {
    option: {
      title: `${mark} ${label.padEnd(8)}  ${task.priority}  ${task.id.padEnd(idWidth)}  ${task.title}`,
      description: handoff || task.description ? `· ${handoff || task.description}` : "", value: task.id,
      footer: handoff ? age : `${range} · ${running && task.started != null ? `run ${elapsed}` : age}`,
    },
    heading,
    details: details.join("\n"),
  }
}
