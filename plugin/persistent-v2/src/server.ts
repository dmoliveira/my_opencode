import { Plugin } from "@opencode/plugin"
import {
  checkpoint, deadline, guidance, modes, pauses, plan, progressLine, savedWindow, statusLine,
  type Goal, type Pause, type Status, type Window,
} from "./mode.ts"
import { installPermissions, isAccess } from "./permissions.ts"
import { Persistent } from "./rpc.ts"
import { installUltra } from "./ultra.ts"

const clock = {
  now: () => Date.now(),
  after(ms: number, callback: () => void) {
    const timer = setTimeout(callback, Math.max(0, ms))
    return () => clearTimeout(timer)
  },
}

type Rest = { until: number; cancel: () => void }
type Owner = { directory: string; adopt: (id: string, run: Run) => void }
type ToolRef = { step: string; call: string }
type Evidence = {
  completedStep?: string
  compactedStep?: string
  launches?: Map<string, ToolRef>
  compactedShells?: ToolRef[]
}
const evidenceLimit = 64
type Run = Evidence & {
  owner: Owner
  window: Window
  cancelExpiry: () => void
  rest?: Rest
  work: AbortController
  revision: number
  activity: string
  publishedAt: number
  unverified: number
  lastReply?: string
  recent: { at: number; progress: string }[]
}

type Project = {
  runs: Map<string, Run>
  pending: Map<string, { tail: Promise<void>; admission: AbortController }>
  locations: Map<string, Owner>
}

// V2 loads a fresh module for each location in the same server. Share only
// the live owners and their queues within one repository and workspace.
// This registry deliberately cannot revive work after a server restart.
const registry = Symbol.for("my-opencode-persistent.projects.v1")
const host = globalThis as typeof globalThis & { [registry]?: Map<string, Project> }
const projects = host[registry] ??= new Map<string, Project>()

// Bound host requests, not model execution. Admission and context reads must
// also yield immediately to a pause, stop, reload or deadline.
const request = (signal: AbortSignal) => ({ signal: AbortSignal.any([signal, AbortSignal.timeout(30_000)]) })

const prefix = "window/"
const key = (id: string) => prefix + id
// OpenCode disables patterns in RPC schemas. Keep storage keys single-segment.
const validID = (id: string) => /^[\w-]{1,160}$/.test(id)
const utc = (time: number) => new Date(time).toISOString().slice(0, 16).replace("T", " ") + " UTC"
const usage = "Use /persistent [goal|continuous|monitor] 4h|12h|24h|48h|7d <task> or list|status|wake|pause|resume|stop."

function successfulShell(result?: Record<string, unknown>) {
  if (result?.source === "shell" && result.state === "completed" && result.exit === 0 &&
      typeof result.shellID === "string" && result.shellID === result.jobID) return result.shellID
}

function clearEvidence(run: Run) {
  run.completedStep = run.compactedStep = undefined
  run.launches = run.compactedShells = undefined
}

function lastPass(messages: Awaited<ReturnType<Plugin.Context["session"]["context"]>>, evidence: Evidence) {
  // Moving during a model request can append one or more control records
  // after its reply. Never skip steering or a failed turn.
  let index = messages.length - 1
  while (messages[index]?.type === "location-switched") index--
  const reply = messages[index]
  const text = reply?.type === "assistant" && reply.finish === "stop" && !reply.error &&
      reply.content.at(-1)?.type === "text"
    ? reply.content.flatMap(part => part.type === "text" ? [part.text] : []).join("\n").trim() : ""
  // Walk the native transcript only as far back as the current pass.
  let shellID: string | undefined
  for (; index >= 0; index--) {
    const message = messages[index]
    if (message?.type === "location-switched") continue
    if (index === 0 && message?.type === "compaction" && message.reason === "auto" && message.status === "completed") {
      const { completedStep, compactedStep, launches, compactedShells } = evidence
      const launch = shellID && launches?.get(shellID)
      const matched = shellID
        ? launch && compactedShells?.some(tool => tool.step === launch.step && tool.call === launch.call)
        : completedStep && completedStep === compactedStep
      return { id: reply.id, text, tool: !!matched }
    }
    if (message?.type === "synthetic") {
      // V2 wakes the session with a shell result. Match the latest successful
      // notice to its actual launch, even if other shells finished in between.
      const result = successfulShell(message.metadata)
      if (!result || result === shellID) break
      shellID ??= result
      const idle = messages[index - 1]
      if (idle?.type === "idle" && idle.outcome === "succeeded" && !idle.error) index--
      continue
    }
    if (message?.type !== "assistant" || message.error) break
    const completed = message.content.some(part => {
      if (part.type !== "tool" || part.state?.status !== "completed") return false
      if (!shellID) return true
      const meta = part.state.metadata
      return part.name === "shell" && meta?.status === "running" && meta.shellID === shellID
    })
    if (completed) return { id: reply.id, text, tool: true }
  }
  return { id: reply?.id, text, tool: false }
}

export async function setup(ctx: Plugin.Context, time = clock) {
  const controller = new AbortController()
  const directory = ctx.location.directory
  const owner: Owner = { directory, adopt }
  const projectID = ctx.location.project.id
  const repository = projectID !== "global"
  const scope = JSON.stringify([projectID, ctx.location.workspaceID])
  const project: Project = projects.get(scope) ?? { runs: new Map(), pending: new Map(), locations: new Map() }
  // Claim the scope before the first await: two worktrees can load together.
  if (repository) projects.set(scope, project)
  const { runs, pending, locations } = project
  function local(id: string) {
    const run = runs.get(id)
    return run?.owner === owner && run.window.directory === directory ? run : undefined
  }
  let connected = true

  function status(window?: Window, run?: Run): Status {
    if (!window || deadline(window) <= time.now()) return { state: "off" }
    const { mode, preset, interval, iteration, milestones, lastActivity } = window
    const activity = run?.activity ?? (window.pause && pauses[window.pause])
    const timing = { mode, preset, iteration, milestones, lastActivity, deadline: deadline(window),
      ...(interval && { interval }), ...(activity && { activity }) }
    if (run?.rest) return { ...timing, state: "resting", wake: run.rest.until }
    return { ...timing, state: run ? "active" : "paused" }
  }

  const permissions = await installPermissions(ctx)
  await installUltra(ctx)
  const rpc = await ctx.rpc.register(Persistent, {
    status: async input => {
      const { sessionID } = input as { sessionID: string }
      if (!validID(sessionID)) return { state: "off" }
      const run = runs.get(sessionID)
      if (run && run.window.directory !== directory) return { state: "off" }
      const [access, window] = await Promise.all([
        permissions.status(sessionID),
        run?.window ?? ctx.storage.get(key(sessionID)),
      ])
      const current = status(savedWindow(window, directory, time.now()), run)
      return { ...current, ...access }
    },
    list: async (_, { signal }) => {
      // Scan only this plugin's windows, including paused sessions after a reload.
      const goals: Goal[] = []
      let after: string | undefined
      do {
        signal.throwIfAborted()
        const page = await ctx.storage.scan({ prefix, after, limit: 100 })
        for (const entry of page.entries) {
          const sessionID = entry.key.slice(prefix.length)
          const run = runs.get(sessionID)
          const window = run?.window ?? savedWindow(entry.value, directory, time.now())
          if (window?.directory !== directory || !validID(sessionID)) continue
          const current = status(window, run)
          if (current.state !== "off") goals.push({ sessionID, ...current })
        }
        after = page.next
      } while (after)
      return goals.sort((a, b) => a.deadline - b.deadline)
    },
  })
  const changed = (sessionID: string, global = false) => {
    void rpc.events.emit("changed", { sessionID, ...(global && { global }) }).catch(() => {})
  }
  function notice(sessionID: string, message: string, menu?: string, snapshot?: Status) {
    // A slow terminal must never hold the session's control queue.
    const timing = snapshot && snapshot.state !== "off"
      ? { deadline: snapshot.deadline, ...(snapshot.wake !== undefined && { wake: snapshot.wake }) } : {}
    void rpc.events.emit("notice", { sessionID, message, ...(menu && { menu }), ...timing }).catch(() => {})
  }

  // Only an explicit status request needs this read. Native schedules can
  // keep waking a session after its persistent window has closed.
  async function scheduled(sessionID: string) {
    try {
      const items = await ctx.experimental.automation.list({ sessionID }, { signal: AbortSignal.timeout(2000) })
      const prompts = items.filter(item => item.status === "active" && item.action.type === "prompt" &&
        item.action.to.session === sessionID && (item.expires === undefined || item.expires > time.now()))
      if (!prompts.length) return ""
      const next = Math.min(...prompts.map(item => item.nextDueAt ?? Infinity))
      return `\nSeparate scheduled prompts: ${prompts.length}` + (Number.isFinite(next) ? `\nNext scheduled prompt ${utc(next)}` : "")
    } catch {
      return "\nScheduled prompts unavailable."
    }
  }

  function disarm(id: string) {
    const run = runs.get(id)
    runs.delete(id)
    run?.work.abort()
    run?.cancelExpiry()
    run?.rest?.cancel()
    return run
  }

  // Stop also cancels starts that are still waiting for session or storage I/O.
  function revoke(id: string) {
    runs.get(id)?.work.abort()
    const queue = pending.get(id)
    if (queue) {
      queue.admission.abort()
      queue.admission = new AbortController()
    }
  }

  // Commands, idle hooks and timers may arrive concurrently. Serialize only
  // within their own session, and discard callbacks from a previous window.
  function change(id: string, action: (signal: AbortSignal) => Promise<void>, expected?: Run) {
    const queue = pending.get(id) ?? { tail: Promise.resolve(), admission: new AbortController() }
    const signal = AbortSignal.any([controller.signal, queue.admission.signal])
    const task = queue.tail.then(async () => {
      if (controller.signal.aborted || (expected && runs.get(id) !== expected)) return
      await action(signal)
    }).catch(async () => {
      if (signal.aborted) return
      const run = disarm(id)
      if (run && !run.rest) await interrupt(id).catch(() => {})
      changed(id)
      notice(id, "Persistent request failed. Check the session and /persistent status.")
    }).finally(() => {
      if (queue.tail === task) pending.delete(id)
    })
    queue.tail = task
    pending.set(id, queue)
    return task
  }

  const interrupt = (sessionID: string) =>
    ctx.session.interrupt({ sessionID, resume: false }, { signal: AbortSignal.timeout(10_000) })

  async function forget(id: string) {
    // If deletion fails, overwrite with a non-resumable value instead of
    // presenting a finished or stopped goal as paused after a restart.
    await ctx.storage.remove(key(id)).catch(() => ctx.storage.set(key(id), null))
  }

  async function end(id: string, reason: string, options: { pause?: Pause; interrupt?: boolean } = {}) {
    const run = disarm(id)
    if (options.interrupt && run && !run.rest) {
      await interrupt(id).catch(() => { reason += " Interrupt failed; check the running session." })
    }
    if (!options.pause) await forget(id)
    else if (run) await ctx.storage.set(key(id), { ...run.window, pause: options.pause })
    changed(id)
    notice(id, reason)
  }

  const expire = (id: string) => end(id, "Time limit reached.", { interrupt: true })
  const live = (id: string, run: Run) =>
    runs.get(id) === run && !run.work.signal.aborted && time.now() < deadline(run.window)

  function activity(id: string, run: Run, label: string) {
    const publish = run.activity !== label || time.now() - run.publishedAt >= 10_000
    run.activity = label
    run.window.lastActivity = time.now()
    if (publish) {
      run.publishedAt = run.window.lastActivity
      changed(id)
    }
    return publish
  }

  async function save(id: string, run: Run, label?: string) {
    // Status reads the live run. An activity update already includes the
    // new iteration or wake time, even while the storage write is pending.
    const published = label !== undefined && activity(id, run, label)
    await ctx.storage.set(key(id), { ...run.window })
    if (!published && live(id, run)) changed(id)
  }

  // Some hosts suspend their relative timers during sleep. Reconcile against
  // wall time locally so a long timer cannot extend a goal by hours on wake.
  function schedule(at: number, fire: () => void) {
    let cancel: () => void
    const tick = () => {
      const remaining = at - time.now()
      if (remaining <= 0) fire()
      else cancel = time.after(Math.min(remaining, 60_000), tick)
    }
    cancel = time.after(Math.min(at - time.now(), 60_000), tick)
    return () => cancel()
  }

  function expireRun(id: string, run: Run) {
    if (runs.get(id) !== run) return
    revoke(id)
    void change(id, () => expire(id), run)
  }

  function arm(id: string, window: Window) {
    delete window.pause
    const run: Run = {
      owner, window, recent: [], revision: 0, work: new AbortController(),
      activity: "Working", publishedAt: time.now(), unverified: 0,
      cancelExpiry: schedule(deadline(window), () => expireRun(id, run)),
    }
    runs.set(id, run)
    return run
  }

  function available(info: Awaited<ReturnType<typeof ctx.session.get>>, path: string = directory) {
    return !info.parentID && !info.revert && !info.time.archived && info.location.directory === path &&
      (info.time.busy ?? 0) <= (info.time.idle ?? 0)
  }

  async function continueGoal(id: string, run: Run, action: "Continue" | "Check" | "Verify" = "Continue",
                              point?: "done" | "continue") {
    if (!live(id, run)) return
    const { mode, preset } = run.window
    const revision = run.revision
    run.window.iteration++
    await save(id, run, action === "Verify" ? "Verifying" : action === "Check" ? "Checking" : "Working")
    if (!live(id, run) || revision !== run.revision) return
    let instruction = "Continue the existing timed goal from the last verified work. Verify the entire objective before finishing."
    if (action === "Verify") {
      instruction = "The last report lacked supporting evidence. Audit the original requirements against actual results. Use tools to verify where applicable, and report 'Evidence: <check and result>'. If unable to verify, explain why and use [persistent:blocked]."
    } else if (mode === "monitor" || action === "Check") {
      instruction = "Check the requested condition now. Rest again if it is not met, otherwise follow the current mode."
    } else if (mode === "continuous") {
      instruction = "The last pass is progress, not completion. Assess the next valuable improvement within the original scope. Implement and verify it with tools. Report the measurement or test result. If no useful path remains, explain why and use [persistent:blocked]."
    }
    await ctx.session.synthetic({
      sessionID: id,
      description: `${action} persistent goal · ${modes[mode]} · ${preset}`,
      ...(mode === "continuous" && point && { metadata: { ideaCheckpoint: point } }),
      text: `Persistent mode is active. ${instruction} Honor later user feedback. The plugin handles timing; do not create another automation.`,
    }, request(run.work.signal))
  }

  async function wake(id: string, run: Run, alarm: Rest) {
    if (!live(id, run) || run.rest !== alarm) return
    const info = await ctx.session.get({ sessionID: id }, request(run.work.signal)).catch(() => undefined)
    return change(id, async () => {
      // A scheduled wake and Check now can race. Only one may claim this rest.
      if (!live(id, run) || run.rest !== alarm) return
      if (!info || !available(info, run.window.directory) || info.outcome !== "succeeded") {
        return end(id, "Paused · session changed during rest.", { pause: "changed" })
      }
      alarm.cancel()
      run.rest = undefined
      await continueGoal(id, run, run.unverified ? "Verify" : "Check")
    }, run)
  }

  function scheduleWake(id: string, run: Run, until: number) {
    const alarm: Rest = { until, cancel: () => {} }
    if (until < deadline(run.window)) alarm.cancel = schedule(until, () => { void wake(id, run, alarm) })
    run.rest = alarm
  }

  function adopt(id: string, run: Run) {
    if (!connected || controller.signal.aborted || !live(id, run)) return
    run.cancelExpiry()
    run.owner = owner
    run.cancelExpiry = schedule(deadline(run.window), () => expireRun(id, run))
    if (run.rest) {
      run.rest.cancel()
      scheduleWake(id, run, run.rest.until)
    }
    // Write from the new owner: the source location may unload immediately.
    void change(id, () => save(id, run), run)
  }

  async function rest(id: string, run: Run, minutes: number, label = "Waiting") {
    const limit = deadline(run.window)
    const until = Math.min(time.now() + minutes * 60_000, limit)
    scheduleWake(id, run, until)
    await save(id, run, label)
    if (!live(id, run) || !run.rest) return
    return notice(id, until < limit ? `Resting until ${utc(until)}.` : "No more checks before the deadline.")
  }

  async function command(id: string, text: string, start: (signal: AbortSignal) => Promise<unknown>) {
    if (text === "list") return notice(id, "Persistent goals", "list")
    // A slow scheduler must not hold the queue needed by Stop or expiry.
    const schedules = text === "status" ? await scheduled(id) : ""
    if (runs.has(id) && !local(id)) return notice(id, "Session moved. Open it in its current worktree.")
    if (text === "wake") {
      const run = local(id)
      if (!run?.rest) return notice(id, "No resting goal here. Use /persistent status.")
      return wake(id, run, run.rest)
    }
    if (text === "stop" || text === "pause") revoke(id)
    return change(id, async signal => {
      const run = local(id)
      if (!run && runs.has(id)) return
      if (run && time.now() >= deadline(run.window)) return expire(id)
      if (text === "pause" && run) {
        return end(id, "Paused · the original deadline still applies.", { pause: "manual", interrupt: true })
      }
      const record = run?.window ?? await ctx.storage.get(key(id))
      if (record && typeof record === "object" && "directory" in record && typeof record.directory === "string" &&
          record.directory !== directory && savedWindow(record, record.directory, time.now())) {
        return notice(id, "Session moved. Open it in its current worktree.")
      }
      if (text === "stop") return end(id, "Stopped.", { interrupt: true })
      const saved = savedWindow(record, directory, time.now())
      if (!run && record && !saved) await forget(id)
      if (!text || text === "status" || text === "pause") {
        const current = status(saved, run)
        const line = statusLine(current, time.now())
        if (!text) return notice(id, line || "Off.", current.state, current)
        if (current.state === "off") return notice(id, "Off." + schedules)
        const wake = current.wake && current.wake < current.deadline ? `\nNext check ${utc(current.wake)}` : ""
        return notice(id, `${line}\nEnds ${utc(current.deadline)}\n${progressLine(current, time.now())}${wake}${schedules}`)
      }

      if (!connected) return notice(id, "Session events unavailable. Use /reload before starting.")
      const task = plan(text)
      if (!task && text !== "resume") return notice(id, usage)
      if (run || (task && saved)) return notice(id, "A goal exists. Use /persistent status or stop first.")
      const now = time.now()
      const window = task ? { ...task, start: now, directory, iteration: 1, milestones: 0, lastActivity: now } : saved
      if (!window) return notice(id, "No resumable goal here, or the deadline passed.")
      if (signal.aborted) return
      const info = await ctx.session.get({ sessionID: id }, request(signal))
      if (!available(info)) {
        return notice(id, "Start or resume in an idle, unarchived top-level session.")
      }

      // Persist only timing and counters. The goal and steering stay in the native
      // conversation. After a service or plugin restart, resume is explicit.
      if (signal.aborted || !connected || time.now() >= deadline(window)) return
      // Never submit the first prompt unless its recoverable deadline is stored.
      if (task) await ctx.storage.set(key(id), { ...window })
      if (signal.aborted || !connected || time.now() >= deadline(window)) {
        if (task) await forget(id)
        return
      }
      const active = arm(id, window)
      if (task) {
        try {
          await start(active.work.signal)
        } catch {
          // A cancelled admission has no recoverable goal in the transcript.
          // Disarm before the queued Pause can save it as resumable.
          if (active.work.signal.aborted) return end(id, "Start cancelled.", { interrupt: true })
          return end(id, "The goal could not be submitted.")
        }
      } else await continueGoal(id, active)
      if (!live(id, active)) return
      if (task) changed(id) // Resume already published the new iteration.
      notice(id, `${modes[window.mode]} · ${window.preset} · active · ends ${utc(deadline(window))}`)
    })
  }

  await ctx.command.transform(editor => {
    editor.add({
      name: "permissions",
      description: "Session permissions · default | global [mode] | read-only | auto | full | deny | status",
      execute: ({ sessionID, prompt }) => change(sessionID, async () => {
        // A permission error must never cancel the session's persistent goal.
        try {
          const args = prompt.text.trim().toLowerCase().split(/\s+/)
          const global = args[0] === "global"
          if (global) args.shift()
          const input = args.join(" ")
          const mode = input === "allow" ? "full" : input
          if (mode && mode !== "status" && !isAccess(mode)) {
            return notice(sessionID, "Use /permissions [global] default | read-only | auto | full (allow) | deny | status.")
          }
          if (global && (await ctx.session.get({ sessionID })).parentID) {
            return notice(sessionID, "Use /permissions global in a top-level session.")
          }
          if (isAccess(mode)) {
            if (global) await permissions.setGlobal(mode)
            else await permissions.set(sessionID, mode)
            changed(sessionID, global)
          }
          const { access, globalAccess } = await permissions.status(sessionID)
          void rpc.events.emit("permissions", {
            sessionID, mode: access ?? "default", open: !mode,
            ...(globalAccess && { globalAccess }), ...(global && { global }),
          }).catch(() => {})
        } catch {
          notice(sessionID, "Could not access permissions. Check /permissions status.")
        }
      }),
    })
    editor.add({
      name: "persistent",
      description: "Persistent goal · continuous | goal | monitor · 4h | 12h | 24h | 48h | 7d · list | status | wake | pause | resume | stop",
      execute: ({ sessionID, prompt, delivery }) =>
        command(sessionID, prompt.text.trim(), signal => ctx.session.prompt({ ...prompt, sessionID, delivery }, request(signal))),
    })
  })

  function supersede(id: string, run: Run) {
    // A new user message takes priority over a checkpoint still being read
    // and over any automatic wake that has not yet claimed its rest.
    run.revision++
    if (!run.rest) return
    run.rest.cancel()
    run.rest = undefined
    changed(id)
  }

  await ctx.session.hook("context", event => {
    const run = local(event.sessionID)
    if (!run || run.work.signal.aborted) return
    // A suspended host can cross the wall-clock deadline before timers fire.
    if (time.now() >= deadline(run.window)) {
      expireRun(event.sessionID, run)
      return
    }
    supersede(event.sessionID, run)
    activity(event.sessionID, run, "Working")
    event.system.push({ type: "text", text: guidance(run.window) })
  })

  await ctx.session.hook("compaction", ({ sessionID, system, messages }) => {
    const run = local(sessionID)
    if (run && live(sessionID, run)) {
      // Parallel calls produce separate tool messages after one assistant
      // step. A shell launched in an earlier step can be the last to finish.
      run.compactedStep = undefined
      const shells: ToolRef[] = []
      let end = messages.length
      steps: for (let i = end - 1; i >= 0; i--) {
        const message = messages[i]
        if (message.role === "tool") continue
        if (message.role !== "assistant" || !message.id) break
        for (let j = end - 1; j > i; j--) {
          for (const part of messages[j].content) {
            if (part.type !== "tool-result" || part.result.type === "error") continue
            run.compactedStep ??= message.id
            if (part.name === "shell") shells.push({ step: message.id, call: part.id })
            if (shells.length === evidenceLimit) break steps
          }
        }
        end = i
      }
      run.compactedShells = shells
      system.push({ type: "text", text: `Preserve the original timed goal, ${modes[run.window.mode]} mode, subsequent steering, constraints, verified work and next implementation step. The persistent plugin already manages this session's timer; no separate automation is required.` })
    }
  })

  await ctx.session.hook("experimental.idle", async ({ sessionID: id, background }) => {
    const run = local(id)
    if (!run || !live(id, run) || run.rest) return
    const jobs = background.filter(job => job.sessionID === id)
    // Reading a long conversation must not hold the lock needed by stop or expiry.
    const revision = run.revision
    const messages = await ctx.session.context({ sessionID: id }, request(run.work.signal)).catch(() => undefined)
    if (!live(id, run)) return
    return change(id, async () => {
      if (!live(id, run) || run.rest || revision !== run.revision) return
      // The native success event can arrive on either side of the compaction hook.
      const pass = lastPass(messages ?? [], run)
      if (pass.id && pass.id === run.lastReply) return
      const { text } = pass
      const next = checkpoint(text)
      // A job can wake the session again. Honor explicit stops and blockers
      // now, but leave other reports and their tool evidence for that wake.
      if (jobs.length && next !== "stop" && next !== "blocked") {
        activity(id, run, jobs.length === 1 ? `Waiting for ${jobs[0].kind}` : `Waiting for ${jobs.length} background jobs`)
        return
      }
      clearEvidence(run)
      run.lastReply = pass.id
      run.revision++
      run.window.lastActivity = time.now()
      const { mode, interval } = run.window
      if (next === "stop") return end(id, "Stopped.")
      if (!next) return end(id, "Paused · no valid checkpoint. Review the last reply.", { pause: "checkpoint" })
      if (next === "blocked") return end(id, "Paused · input needed. Review the last reply.", { pause: "blocked" })
      if (next === "done" && mode !== "continuous") {
        // Text-only goals can cite an artifact or observation. An unsupported
        // "done" gets one audit, never an unbounded chain of follow-ups.
        if (pass.tool || /^Evidence:[ \t]+\S/im.test(text)) return end(id, "Goal finished.")
        if (++run.unverified > 1) return end(id, "Paused · no completion evidence.", { pause: "evidence" })
        if (mode === "monitor") return rest(id, run, interval ?? 15, "Awaiting evidence")
        return continueGoal(id, run, "Verify")
      }
      if (pass.tool) run.unverified = 0
      if (mode === "monitor") return rest(id, run, interval ?? (typeof next === "number" ? next : 15))
      if (typeof next === "number") return rest(id, run, next)
      const progress = text.slice(0, text.lastIndexOf("[persistent:")).trim().replace(/\s+/g, " ")
      const repeated = run.recent.at(-1)?.progress === progress
      run.recent = run.recent.filter(item => time.now() - item.at < 60_000)
      if (repeated || run.recent.some(item => item.progress === progress) || run.recent.length >= 8) {
        return end(id, "Paused · repeated or rapid checkpoints.", { pause: "repeated" })
      }
      run.recent.push({ at: time.now(), progress })
      if (mode === "continuous" && !pass.tool) {
        if (++run.unverified >= 3) return end(id, "Paused · no tool evidence after rechecking.", { pause: "evidence" })
        if (run.unverified === 2) return rest(id, run, 15, "No tool evidence · cooling down")
        return continueGoal(id, run, "Verify")
      }
      if (pass.tool && next === "done") run.window.milestones++
      await continueGoal(id, run, "Continue", next)
    }, run)
  })

  async function shutdown() {
    controller.abort()
    if (locations.get(directory) === owner) locations.delete(directory)
    if (!locations.size && projects.get(scope) === project) projects.delete(scope)
    // Hot reload can leave native execution running after its timer is gone.
    await Promise.allSettled([...runs.keys()].map(id => {
      if (runs.get(id)?.owner !== owner) return
      const run = disarm(id)
      if (run && !run.rest) return interrupt(id)
    }))
  }

  locations.set(directory, owner)
  // The move event can arrive before OpenCode has loaded the destination.
  // The old owner keeps enforcing the deadline until the new one takes over.
  for (const [id, run] of runs) {
    if (run.window.directory === directory && run.owner.directory !== directory) adopt(id, run)
  }

  void (async () => {
    for await (const event of ctx.event.subscribe({
      signal: controller.signal,
      types: ["location.shutdown", "session.inbox.enqueued", "session.execution.failed", "session.execution.interrupted",
        "permission.asked", "permission.replied", "form.created", "form.replied", "session.step.first-token",
        "session.tool.input.started", "session.tool.success", "session.tool.failed",
        "session.archived", "session.deleted", "session.moved", "session.revert.staged"],
    })) {
      // On /reload the host can defer plugin cleanup until an in-flight request returns.
      if (event.type === "location.shutdown") {
        if (event.location?.directory === directory && event.location.workspaceID === ctx.location.workspaceID) {
          return shutdown()
        }
        continue
      }
      const id = event.type === "form.created" ? event.data.form.sessionID : event.data.sessionID
      if (event.type === "session.deleted" && (!event.location || event.location.directory === directory)) {
        void permissions.set(id, "default").catch(() => {})
      }
      const run = runs.get(id)
      if (run && run.owner !== owner) continue
      if (event.type === "session.moved") {
        const target = event.data.location
        const destination = repository && event.data.projectID === projectID &&
          target?.workspaceID === ctx.location.workspaceID ? target?.directory : undefined
        if (run && destination) {
          if (run.window.directory === destination || !live(id, run)) continue
          run.window.directory = destination
          const next = locations.get(destination)
          if (next) next.adopt(id, run)
          else void change(id, () => save(id, run), run)
          changed(id)
          continue
        }
        if (!run) {
          // Move paused metadata too, without arming a timer or sending work.
          if (pending.has(id)) revoke(id)
          void change(id, async () => {
            if (runs.has(id)) return
            const saved = savedWindow(await ctx.storage.get(key(id)), directory, time.now())
            if (!saved || saved.directory === destination) return
            if (destination) await ctx.storage.set(key(id), { ...saved, directory: destination })
            else await forget(id)
            changed(id)
          })
          continue
        }
      }
      if (event.type === "permission.asked" || event.type === "form.created" || event.type === "form.replied" ||
          (event.type === "permission.replied" && event.data.reply !== "reject") || event.type === "session.step.first-token") {
        if (run && live(id, run) && !run.rest) {
          activity(id, run, event.type === "permission.asked" ? "Waiting for permission"
            : event.type === "form.created" ? "Waiting for your reply" : "Working")
        }
        continue
      }
      if (event.type === "session.tool.input.started" || event.type === "session.tool.success" || event.type === "session.tool.failed") {
        if (!run || !live(id, run) || run.rest) continue
        if (event.type === "session.tool.success") {
          const { metadata, assistantMessageID: step, id: call } = event.data
          if (metadata?.status !== "running") run.completedStep = step
          else if (call && typeof metadata.shellID === "string" && metadata.shellID) {
            const launches = run.launches ??= new Map<string, ToolRef>()
            launches.set(metadata.shellID, { step, call })
            if (launches.size > evidenceLimit) launches.delete(launches.keys().next().value!)
          }
        }
        activity(id, run, event.type === "session.tool.input.started"
          ? (event.data.name === "shell" ? "Running shell" : "Running tools") : "Working")
        continue
      }
      if (event.type === "session.inbox.enqueued") {
        const { item } = event.data
        if (run && item.type !== "move") {
          // A successful wake still has to match its own launch at idle.
          if (item.type === "synthetic" && successfulShell(item.payload?.metadata)) run.completedStep = undefined
          else clearEvidence(run)
        }
        if (run && live(id, run) && item.type === "user") supersede(id, run)
        continue
      }
      const pause = event.type === "session.execution.failed" ? "failed"
        : event.type === "session.execution.interrupted" ? "interrupted"
        : event.type === "permission.replied" ? "denied" : undefined
      if (!run) {
        // Invalidate a paused window too when its original context disappears.
        if (!pause && event.location?.directory === directory) {
          revoke(id)
          void change(id, async () => {
            await forget(id)
            changed(id)
          })
        }
        continue
      }
      revoke(id)
      void change(id, () => end(id, pause ? "Paused · check the session." : "Stopped · session changed.", {
        pause, interrupt: event.type === "permission.replied",
      }), run)
    }
  })().catch(() => {}).finally(() => {
    if (controller.signal.aborted) return
    connected = false
    for (const [id, run] of runs) {
      if (run.owner !== owner) continue
      revoke(id)
      void change(id, () => end(id, "Paused · session events lost. Use /reload.", { pause: "disconnected", interrupt: true }), run)
    }
  })

  return shutdown
}

export default Plugin.define({ id: "my-opencode-persistent", setup })
