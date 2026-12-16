/** @jsxImportSource @opentui/solid */

import { Plugin } from "@opencode/plugin/tui"
import { createEffect, createMemo, createSignal, onCleanup, Show } from "solid-js"
import { indicatorReader } from "./indicator.ts"
import { countdown, hours, modes, progressLine, statusLine, type Goal, type Mode, type Status } from "./mode.ts"
import { accessModes, isAccess, type Access } from "./permissions.ts"
import { Persistent } from "./rpc.ts"

// Let the terminal's time zone (including DST on the target date) win even
// when the OpenCode service is running on a different machine.
const localTime = new Intl.DateTimeFormat("en-AU", {
  day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZoneName: "short",
})

function localNotice(message: string) {
  // Existing servers send notices with a UTC timestamp rather than an epoch.
  return message.replace(/\b(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) UTC\b/g, (original, date, time) => {
    const instant = Date.parse(`${date}T${time}:00Z`)
    return Number.isFinite(instant) ? localTime.format(instant) : original
  })
}

function Indicator(props: { ctx: Plugin.Context; sessionID: string }) {
  const [status, setStatus] = createSignal<Status>({ state: "off" })
  const [now, setNow] = createSignal(Date.now())
  const directory = createMemo(() => props.ctx.data.session.get(props.sessionID)?.location.directory)

  // Read once on session change, then only on server invalidation. Ticks are local.
  createEffect(() => {
    const sessionID = props.sessionID
    const path = directory()
    setStatus({ state: "off" })
    if (!path) return
    const api = props.ctx.client.rpc(Persistent)
    const reader = indicatorReader(signal => api.status({ sessionID }, {
      location: { directory: path }, signal,
    }) as Promise<Status>, setStatus)
    const unsubscribe = api.events.on("changed", event => {
      if (event.data.global || (event.data.sessionID === sessionID && event.location.directory === path)) {
        reader.invalidate()
      }
    })
    const reloaded = props.ctx.data.on("plugin.updated", event => {
      if (!event.location || event.location.directory === path) void reader.refresh()
    })
    const reconnected = props.ctx.data.on("server.connected", () => { void reader.refresh() })
    void reader.refresh()
    onCleanup(() => {
      reader.dispose()
      unsubscribe()
      reloaded()
      reconnected()
    })
  })

  createEffect(() => {
    const value = status()
    if (value.state === "off") return
    const tick = () => {
      const current = Date.now()
      if (current >= value.deadline) setStatus({ state: "off", access: value.access, globalAccess: value.globalAccess })
      else setNow(current)
    }
    const timer = setInterval(tick, 10_000)
    onCleanup(() => clearInterval(timer))
    tick()
  })

  const label = createMemo(() => {
    const current = status()
    const line = statusLine(current, now())
    return line && current.state !== "off" ? `${line} · ends ${localTime.format(current.deadline)}` : ""
  })
  const color = () => status().state === "paused" ? props.ctx.theme.text.feedback.warning.base : props.ctx.theme.text.muted
  const access = createMemo(() => status().access ?? status().globalAccess)
  return (
    <>
      <Show when={access()}>{mode =>
        <text fg={props.ctx.theme.text.muted}>Permissions · <b>{accessModes[mode()].title}</b>{status().access ? "" : " (global)"} · /permissions</text>
      }</Show>
      <Show when={label()}>
        <text fg={color()}><b>∞ </b>{label()}</text>
        <text fg={color()}>{progressLine(status(), now())}</text>
      </Show>
    </>
  )
}

async function showPermissions(ctx: Plugin.Context, sessionID: string, directory: string,
                               mode: Access, globalMode: Access, global: boolean) {
  const current = global ? globalMode : mode
  const options = (Object.keys(accessModes) as Access[]).map(value => {
    const { title, description } = accessModes[value]
    const follow = value === "default" && !global && globalMode !== "default"
    return { value, title, description: follow ? `Follow global: ${accessModes[globalMode].title}` : description }
  })
  const selected = await ctx.ui.dialog.select<Access | "global">({
    title: global ? "Global permissions · all projects" : "Permissions · this session",
    current,
    options: global ? options : [...options, {
      value: "global", title: "Global permissions", description: `All projects · ${accessModes[globalMode].title}`,
    }],
  })
  if (!selected || selected === current) return
  const here = () => {
    const route = ctx.ui.router.current()
    return route.type === "session" && route.sessionID === sessionID &&
      ctx.data.session.get(sessionID)?.location.directory === directory
  }
  if (!here()) return
  const status = await ctx.client.rpc(Persistent).status({ sessionID }, { location: { directory } }) as Status
  if (!here()) return
  if ((status.access ?? "default") !== mode || (status.globalAccess ?? "default") !== globalMode) {
    ctx.ui.toast.show({ sessionID, message: "Permissions changed. Reopen /permissions." })
    return
  }
  await ctx.client.session.command({ sessionID, name: "permissions", text: global ? `global ${selected}` : selected })
}

async function showGoals(ctx: Plugin.Context) {
  const route = ctx.ui.router.current()
  const current = route.type === "session" ? route.sessionID : undefined
  const stillHere = () => {
    const next = ctx.ui.router.current()
    return next.type === route.type && (next.type !== "session" || next.sessionID === current)
  }
  const directory = current ? ctx.data.session.get(current)?.location.directory : ctx.data.location.default().directory
  if (!directory) return
  const goals = await ctx.client.rpc(Persistent).list({}, { location: { directory } }).catch(() => undefined)
  if (!stillHere()) return
  if (!Array.isArray(goals)) {
    ctx.ui.toast.show({ variant: "error", message: "Could not load persistent goals. Try /reload." })
    return
  }
  // Resolve native session titles locally; the plugin keeps no copy of a goal or title.
  const categories = { active: "Active", resting: "Resting", paused: "Paused" }
  const rows = await Promise.all((goals as Goal[]).map(async goal => {
    const { sessionID } = goal
    const session = ctx.data.session.get(sessionID) ?? await ctx.client.session.get({ sessionID }).catch(() => undefined)
    if (!session || session.time.archived || session.revert || session.location.directory !== directory) return
    const title = session.title?.replace(/[\u0000-\u001f\u007f]/g, " ").trim()
    if (goal.deadline <= Date.now()) return
    return {
      title: title || `Session ${sessionID.slice(-6)}`,
      value: sessionID,
      category: categories[goal.state],
      description: `${modes[goal.mode]} · ${goal.preset}`,
      footer: countdown(goal, Date.now()),
    }
  }))
  if (!stillHere()) return
  const options = rows.filter(row => row !== undefined)
  if (!options.length) {
    ctx.ui.toast.show({ title: "Persistent goals", message: "None in this directory. Start one with /persistent." })
    return
  }
  const sessionID = await ctx.ui.dialog.select({
    title: `Persistent goals · ${options.length}`, placeholder: "Find a session", options, current,
  })
  if (!sessionID || sessionID === current || !stillHere()) return
  if (!ctx.ui.tabs.focus(sessionID)) ctx.ui.router.navigate({ type: "session", sessionID })
}

export default Plugin.define({
  id: "my-opencode-persistent-tui",
  setup(ctx) {
    ctx.keymap.layer(() => ({
      mode: "global",
      commands: [{
        id: "my-opencode-persistent.list", title: "Show persistent goals", group: "Persistent mode",
        palette: true, bind: false, run: () => showGoals(ctx),
      }, {
        id: "my-opencode-persistent.permissions", title: "Change session permissions", group: "Session",
        palette: true, bind: false,
        enabled: () => ctx.ui.router.current().type === "session",
        run: async () => {
          const route = ctx.ui.router.current()
          if (route.type !== "session") return
          await ctx.client.session.command({ sessionID: route.sessionID, name: "permissions", text: "" })
        },
      }],
    }))
    const remove = ctx.ui.slot({
      append: "session.composer.top",
      render: input => <Indicator ctx={ctx} sessionID={input.sessionID} />,
    })
    const current = (id: string) => {
      const route = ctx.ui.router.current()
      return route.type === "session" && route.sessionID === id
    }
    const api = ctx.client.rpc(Persistent)
    const unsubscribePermissions = api.events.on("permissions", ({ data, location }) => {
      const { sessionID, mode, open, globalAccess = "default", global = false } = data
      if (typeof sessionID !== "string" || !current(sessionID) || !isAccess(mode) || !isAccess(globalAccess)) return
      if (!open) {
        const inherited = mode === "default" && globalAccess !== "default"
        const { title, description } = accessModes[global || inherited ? globalAccess : mode]
        const scope = global ? "Global" : "Session"
        const detail = global && mode !== "default" ? `\nThis session overrides it: ${accessModes[mode].title} · /permissions default to follow`
          : !global && !inherited ? `\nGlobal: ${accessModes[globalAccess].title}` : ""
        ctx.ui.toast.show({
          sessionID, title: `${scope} permissions · ${title}${!global && inherited ? " (global)" : ""}`,
          message: description + detail,
        })
        return
      }
      void showPermissions(ctx, sessionID, location.directory, mode, globalAccess, global === true).catch(() => {
        if (current(sessionID)) ctx.ui.toast.show({ sessionID, variant: "error", message: "Check /permissions status." })
      })
    })
    async function manage(sessionID: string, message: string, menu: string, directory: string,
                          deadline: unknown, wake: unknown) {
      if (menu === "list") return showGoals(ctx)
      const start = menu === "off"
      const options = start
        ? Object.entries(hours).map(([value, n]) => ({ title: value === "7d" ? "7 days" : `${n} hours`, value }))
        : [
            ...(menu === "resting" ? [{ title: "Check now", value: "wake" }] : []),
            menu === "paused" ? { title: "Resume", value: "resume" } : { title: "Pause", value: "pause" },
            { title: "Stop", value: "stop" },
          ]
      const selection = await ctx.ui.dialog.select({
        title: start ? "Persistent mode · maximum duration" : message,
        options: [...options, { title: "Show persistent goals", value: "list", description: "/persistent list" }],
      })
      if (!selection || !current(sessionID)) return
      if (selection === "list") return showGoals(ctx)
      let text = selection
      if (start) {
        const mode = await ctx.ui.dialog.select<Mode>({
          title: `Persistent mode · ${selection} · choose a mode`,
          options: [
            { title: modes.continuous, value: "continuous", description: "Keep improving and verifying until the deadline" },
            { title: modes.goal, value: "goal", description: "Finish when the requested outcome is verified" },
            { title: modes.monitor, value: "monitor", description: "Check, rest and repeat until a condition is met" },
          ],
        })
        if (!mode || !current(sessionID)) return
        const goal = await ctx.ui.dialog.prompt({
          title: `${modes[mode]} · ${selection}`,
          placeholder: mode === "continuous" ? "What should improve, and how should it be measured?"
            : mode === "monitor" ? "Every 15m check … and stop when …" : "What should be true when the task is done?",
        })
        if (!goal?.trim() || !current(sessionID)) return
        text = `${mode} ${selection} ${goal.trim()}`
      } else {
        // Another client or the rest timer can replace the goal behind this dialog.
        const latest = await api.status({ sessionID }, { location: { directory } }).catch(() => undefined) as Status | undefined
        if (!current(sessionID)) return
        if (!latest || latest.state === "off" || latest.state !== menu ||
            latest.deadline !== deadline || latest.wake !== wake) {
          ctx.ui.toast.show({ sessionID, message: "Goal changed or unavailable. Reopen /persistent." })
          return
        }
      }
      await ctx.client.session.command({ sessionID, name: "persistent", text })
    }
    const unsubscribe = api.events.on("notice", ({ data, location }) => {
      const { sessionID, message, menu } = data
      if (typeof sessionID !== "string" || typeof message !== "string" || !current(sessionID)) return
      if (typeof menu !== "string") {
        ctx.ui.toast.show({ sessionID, title: "Persistent mode", message: localNotice(message), duration: 6000 })
        return
      }
      // RPC event handlers are serial. Keep receiving state changes while a dialog is open.
      void manage(sessionID, message, menu, location.directory, data.deadline, data.wake).catch(() => {
        if (current(sessionID)) ctx.ui.toast.show({ sessionID, variant: "error", message: "Persistent command failed. Check the session." })
      })
    })
    return () => {
      unsubscribePermissions()
      unsubscribe()
      remove()
    }
  },
})
