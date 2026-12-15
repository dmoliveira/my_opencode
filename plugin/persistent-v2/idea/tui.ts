import { Plugin } from "@opencode/plugin/tui"
import { Ideas } from "./rpc.ts"
import { displayTask, help, pageSize, parseTasks, type Result } from "./tasks.ts"

async function browse(ctx: Plugin.Context, input: string, signal: AbortSignal) {
  const { dialog, router } = ctx.ui
  const route = router.current()
  if (route.type !== "session") return
  const { sessionID } = route
  const directory = ctx.data.session.get(sessionID)?.location.directory
  const here = () => {
    const current = router.current()
    return !signal.aborted && current.type === "session" && current.sessionID === sessionID &&
      ctx.data.session.get(sessionID)?.location.directory === directory
  }
  const filter = parseTasks(input, sessionID)
  if (!filter) return dialog.alert({ title: input.trim() === "help" ? "Codememory tasks" : "Check /tasks filters", message: help })
  if (!directory) return ctx.ui.toast.show({ message: "Session directory unavailable. Reopen /tasks." })

  const api = ctx.client.rpc(Ideas)
  let offset = 0
  let current: string | undefined
  while (here()) {
    const result = await api.tasks({ sessionID, ...filter, offset }, {
      location: { directory }, signal: AbortSignal.any([signal, AbortSignal.timeout(10_000)]),
    }).catch(() => ({ error: "Could not reach the task plugin. Check the service and /reload." })) as Result
    if (!here()) return
    if ("log" in result) return dialog.alert({ title: "Task read failures · this directory", message: result.log })
    if ("error" in result) {
      if (!await dialog.confirm({
        title: "Tasks unavailable", message: `${result.error}\nRecent failures: /tasks log`,
        label: { confirm: "Retry", cancel: "Close" },
      })) return
      continue
    }

    const { rows, more, scope } = result
    const count = rows.length && (more || offset) ? `${offset + 1}–${offset + rows.length}${more ? "+" : ""}` : String(rows.length)
    const next = filter.status === "open" ? "closed" : filter.status === "closed" ? "all" : "open"
    const session = filter.session === sessionID ? "this session" : filter.session
    const label = [filter.status, filter.priority, session, filter.find && "filtered", scope].filter(Boolean).join(" · ")
    while (here()) {
      const now = Date.now()
      const tasks = rows.map(row => displayTask(row, now))
      const options = [
        ...tasks.map(task => task.option),
        ...(more ? [{ title: "Next page →", value: "next" }] : []),
        ...(offset ? [{ title: "← Previous page", value: "prev" }] : []),
      ]
      let refresh = false
      const reload = () => {
        refresh = true
        dialog.clear()
      }
      const pending = dialog.select({
        title: `Tasks (${count}) · ${label}`,
        placeholder: rows.length ? `Search ${more || offset ? "page · type next or prev to jump" : "tasks"} · Enter for times and details`
          : filter.session ? "No recorded matches · try /tasks all" : "No matching tasks",
        current, options,
        search: (query, items) => {
          const words = query.toLowerCase().trim().split(/\s+/)
          return items.filter(item => {
            const text = `${item.value} ${item.title} ${item.description ?? ""}`.toLowerCase()
            return words.every(word => text.includes(word))
          })
        },
        actions: [
          { bind: "ctrl+f", selection: "none", title: `Show ${next}`, onTrigger: () => {
            filter.status = next
            offset = 0
            current = undefined
            reload()
          } },
          { bind: "ctrl+r", selection: "none", title: "Refresh", onTrigger: reload },
        ],
      })
      dialog.set({ size: "xlarge" })
      const selected = await pending
      if (!here()) return
      if (refresh) break
      if (!selected) return
      if (selected === "prev" || selected === "next") {
        offset += selected === "next" ? pageSize : -pageSize
        current = undefined
        break
      }
      const task = tasks.find(row => row.option.value === selected)
      if (!task) return
      current = selected
      await dialog.alert({ title: `${task.heading} · local time`, message: task.details })
    }
  }
}

export default Plugin.define({
  id: "my-opencode-idea-tui",
  setup(ctx) {
    let active: AbortController | undefined
    ctx.keymap.layer(() => ({
      mode: "global",
      commands: [{
        id: "my-opencode-idea.tasks", title: "Browse Codememory tasks", group: "Codememory",
        description: "Open by default · closed | all | session | help | log",
        palette: true, bind: false, slash: { name: "tasks", arguments: true },
        enabled: () => ctx.ui.router.current().type === "session",
        run: async input => {
          active?.abort()
          const controller = active = new AbortController()
          try { await browse(ctx, input ?? "", controller.signal) }
          catch {
            if (!controller.signal.aborted) ctx.ui.toast.show({ variant: "error", message: "Cannot display tasks. Try /reload." })
          }
        },
      }],
    }))
    const unsubscribe = ctx.client.rpc(Ideas).events.on("notice", ({ data }) => {
      const { sessionID, message, error } = data
      if (typeof sessionID !== "string" || typeof message !== "string") return
      ctx.ui.toast.show({
        sessionID, title: "Ideas · Codememory", message,
        variant: error ? "error" : "info", duration: error ? 9000 : 5000,
      })
    })
    return () => {
      active?.abort()
      unsubscribe()
    }
  },
})
