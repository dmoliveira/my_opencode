import type { Access } from "./permissions.ts"

export const hours = { "4h": 4, "12h": 12, "24h": 24, "48h": 48, "7d": 168 } as const
export type Preset = keyof typeof hours
export const modes = {
  continuous: "Continuous",
  goal: "Goal",
  monitor: "Monitor",
} as const
export type Mode = keyof typeof modes
export const pauses = {
  manual: "Paused by user",
  blocked: "Input needed",
  checkpoint: "Missing or invalid checkpoint",
  evidence: "Missing evidence",
  repeated: "Repeated or rapid checkpoints",
  changed: "Session changed during rest",
  interrupted: "Execution interrupted",
  failed: "Execution failed",
  denied: "Permission denied",
  disconnected: "Session events lost",
} as const
export type Pause = keyof typeof pauses
type Plan = { preset: Preset; mode: Mode; interval?: number }
type Progress = { iteration: number; milestones: number; lastActivity: number }
export type Window = Plan & Progress & { start: number; directory: string; pause?: Pause }
type Timing = Plan & Progress & {
  state: "active" | "paused" | "resting"
  deadline: number
  wake?: number
  activity?: string
}
export type Status = ({ state: "off" } | Timing) & { access?: Access }
export type Goal = { sessionID: string } & Timing

export function plan(text: string): Plan | undefined {
  // Only an explicit prefix changes the policy. Keep duration-first goals
  // (including "12h monitor ...") compatible with earlier versions.
  const match = /^(?:(goal|continuous|monitor)\s+)?(4h|12h|24h|48h|7d|7\s+days)\s+(\S[\s\S]*)$/i.exec(text.trim())
  if (!match) return
  const mode = (match[1]?.toLowerCase() ?? "goal") as Mode
  const preset = (match[2].startsWith("7") ? "7d" : match[2].toLowerCase()) as Preset
  if (mode === "monitor" && /^every\b/i.test(match[3])) {
    const every = /^every\s+([1-9]\d{0,4})m\s+\S/i.exec(match[3])
    if (!every || Number(every[1]) < 5) return
    return { mode, preset, interval: Number(every[1]) }
  }
  return { mode, preset }
}

export function deadline(window: Window) {
  return window.start + hours[window.preset] * 3_600_000
}

function remaining(ms: number) {
  if (ms < 60_000) return "<1m"
  const minutes = Math.ceil(ms / 60_000)
  const d = Math.floor(minutes / 1440)
  const h = Math.floor(minutes / 60) % 24
  const m = minutes % 60
  return [d && `${d}d`, h && `${h}h`, m && `${m}m`].filter(Boolean).join(" ")
}

export function countdown(status: Timing, now: number) {
  const parts = [`${remaining(status.deadline - now)} left`]
  if (status.wake !== undefined) {
    parts.push(status.wake < status.deadline ? `check in ${remaining(status.wake - now)}` : "no auto-check")
  }
  return parts.join(" · ")
}

export function statusLine(status: Status, now: number) {
  if (status.state === "off" || status.deadline <= now) return ""
  const parts = [modes[status.mode], status.preset, status.state, countdown(status, now)]
  if (status.state === "paused") parts.push("/persistent resume")
  return parts.join(" · ")
}

export function progressLine(status: Status, now: number) {
  if (status.state === "off") return ""
  const age = Math.max(0, Math.floor((now - status.lastActivity) / 1000))
  const elapsed = age < 60 ? `${age}s` : age < 3600 ? `${Math.floor(age / 60)}m` : `${Math.floor(age / 3600)}h`
  const parts = [`${status.mode === "monitor" ? "Check" : "Iteration"} ${status.iteration}`]
  if (status.milestones) parts.push(`${status.milestones} milestone${status.milestones === 1 ? "" : "s"}`)
  if (status.activity) parts.push(status.activity)
  parts.push(`Last activity ${elapsed} ago`)
  return parts.join(" · ")
}

export function savedWindow(value: unknown, directory: string, now: number): Window | undefined {
  if (!value || typeof value !== "object") return
  const saved = value as Partial<Window>
  if (saved.directory !== directory || typeof saved.preset !== "string" || !Object.hasOwn(hours, saved.preset) ||
      typeof saved.start !== "number" || !Number.isSafeInteger(saved.start) || saved.start > now) return
  const mode = saved.mode ?? "goal"
  if (typeof mode !== "string" || !Object.hasOwn(modes, mode)) return
  const interval = saved.interval
  if (interval !== undefined && (mode !== "monitor" || !Number.isSafeInteger(interval) || interval < 5 || interval > 99999)) return
  const iteration = saved.iteration ?? 1
  const milestones = saved.milestones ?? 0
  const lastActivity = saved.lastActivity ?? saved.start
  if (!Number.isSafeInteger(iteration) || iteration < 1 || !Number.isSafeInteger(milestones) ||
      milestones < 0 || milestones > iteration || !Number.isSafeInteger(lastActivity)) return
  const pause = saved.pause
  if (pause !== undefined && (typeof pause !== "string" || !Object.hasOwn(pauses, pause))) return
  const window = { preset: saved.preset, start: saved.start, directory, mode, iteration, milestones, lastActivity,
    ...(pause && { pause }), ...(interval && { interval }) }
  if (deadline(window) > now) return window
}

export function guidance(window: Window) {
  // The system prefix precedes the entire conversation. Keep changing counters
  // in status so a new iteration doesn't invalidate an otherwise reusable prefix.
  const policy = {
    goal: "Goal: finish early only after checking every requirement against the results. A milestone is not the full objective.",
    continuous: "Continuous improvement. Treat a completed milestone as progress, not the end. Choose the next useful in-scope improvement, implement it, and verify it with tools. Compare measurements on matched inputs and check for regressions. Do not invent work or repeat a failed approach to fill time. If no useful path remains, report why and block.",
    monitor: `Monitor. Inspect the requested condition now. Act only on relevant changes. Until the user's stop condition is verified, rest between checks${window.interval ? ` for ${window.interval} minutes` : ""}.`,
  }
  return `Persistent mode (${window.preset}, deadline ${new Date(deadline(window)).toISOString()}).
This plugin owns continuation, rest and expiry, including across worktrees in this project. An empty automation list does not mean the goal is inactive. Do not schedule a separate automation or timer.
Follow the original timed request, later corrections and normal permissions. ${policy[window.mode]}
Report progress and the next step if any. Before claiming completion, include a line "Evidence: <what you checked and the concrete result>". State any remaining gaps. End each final answer with exactly one of these lines:
[persistent:done] ${window.mode === "continuous" ? "for a verified milestone; the next iteration follows" : "only when the full requested outcome is verified"}
[persistent:stop] when the user asks to stop
[persistent:blocked] if progress needs a decision, access, or a change of plan
[persistent:continue] after concrete progress with a useful next step
[persistent:wait 15m] when waiting for an external condition (replace 15 with whole minutes, minimum 5).`
}

// Only the final line of a successful assistant reply can request more work.
export function checkpoint(text: string) {
  const lines = text.trimEnd().split("\n")
  const match = /^\[persistent:(done|stop|blocked|continue|wait ([1-9]\d{0,4})m)\]$/.exec(lines.pop()!)
  if (!match) return
  if (lines.some(line => line.trimStart().startsWith("[persistent:"))) return
  if (match[1] === "stop" || match[1] === "blocked") return match[1]
  if (!lines.some(line => line.trim())) return
  if (match[1] === "done" || match[1] === "continue") return match[1]
  const minutes = Number(match[2])
  if (minutes >= 5) return minutes
}
