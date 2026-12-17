import { Plugin } from "@opencode/plugin/tui"
import { Ideas } from "./rpc.ts"
import { installSidebar } from "./sidebar.tsx"
import { displayTask, help, pageSize, parseTasks, type Result } from "./tasks.ts"

async function browse(ctx: Plugin.Context, input: string, signal: AbortSignal, refreshCounts: () => void, intake?: string) {
  const { dialog, router } = ctx.ui
  const route = router.current()
  if (route.type !== "session") return
  const { sessionID } = route
  const directory = ctx.data.session.get(sessionID)?.location.directory
  const sameSession = () => {
    const current = router.current()
    return current.type === "session" && current.sessionID === sessionID &&
      ctx.data.session.get(sessionID)?.location.directory === directory
  }
  const here = () => !signal.aborted && sameSession()
  const filter = parseTasks(input, sessionID)
  if (!filter) return dialog.alert({ title: input.trim() === "help" ? "Codememory tasks" : "Check /tasks filters", message: help })
  const ideas = intake !== undefined
  if (ideas) filter.ideas = "pending"
  if (!directory) return ctx.ui.toast.show({ message: "Session directory unavailable. Reopen /tasks." })

  const api = ctx.client.rpc(Ideas)
  let offset = 0
  let current: string | undefined
  while (here()) {
    const result = await api.tasks({ sessionID, ...filter, offset }, {
      location: { directory }, signal: AbortSignal.any([signal, AbortSignal.timeout(10_000)]),
    }).catch(() => ({ error: "Could not reach the task plugin. Check the service and /reload." })) as Result
    if (!sameSession()) return
    if (signal.aborted) {
      // A pending notice still needs its refresh if another dialog took over.
      if (intake) refreshCounts()
      return
    }
    if ("log" in result) return dialog.alert({ title: "Codememory failures · this directory", message: result.log })
    refreshCounts()
    if ("error" in result) {
      if (!await dialog.confirm({
        title: "Tasks unavailable", message: `${intake ? intake + "\n" : ""}${result.error}\nRecent failures: /tasks log`,
        label: { confirm: "Retry", cancel: "Close" },
      })) return
      continue
    }

    const { rows, more, scope } = result
    const saved = result.intake ?? []
    const waiting = saved.filter(item => !item.processing).length
    const range = more || offset ? `${offset + 1}–${offset + rows.length}${more ? "+" : ""}` : String(rows.length)
    const count = rows.length ? ` (${range})` : ""
    const next = filter.status === "open" ? "closed" : filter.status === "closed" ? "all" : "open"
    const session = filter.session === sessionID ? "this session" : filter.session
    const label = ideas
      ? [filter.status, saved.length > waiting && `${saved.length - waiting} processing`, waiting && `${waiting} to retry`]
      : [filter.status, filter.ideas && "ideas", filter.priority, session, filter.find && "filtered", scope]
    const title = `${ideas ? "Ideas" : "Tasks"}${count} · ${label.filter(Boolean).join(" · ")}`
    const idWidth = Math.min(12, Math.max(0, ...rows.map(task => task.id.length)))
    const statuses = new Map(rows.map(task => [task.id, task.status]))
    while (here()) {
      const now = Date.now()
      const tasks = rows.map(row => displayTask(row, now, idWidth))
      const options = [
        ...saved.map(({ ref, processing }) => ({
          title: `${processing ? "● Processing" : "! Retry needed"}  ${ref}`,
          value: ref, description: processing ? "Triage in progress" : `/idea retry ${ref} · /idea discard ${ref}`,
        })),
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
        title,
        placeholder: options.length ? `Search ${more || offset ? "page · type next or prev to jump" : ideas ? "ideas" : "tasks"} · Enter for details`
          : ideas ? "No matching ideas" : filter.session ? "No recorded matches · try /tasks all" : "No matching tasks",
        current, options,
        search: (query, items) => {
          const words = query.toLowerCase().trim().split(/\s+/)
          return items.filter(item => {
            const text = `${item.value} ${statuses.get(item.value) ?? ""} ${item.title} ${item.description ?? ""}`.toLowerCase()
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
      const item = saved.find(item => item.ref === selected)
      if (item) {
        await dialog.alert({
          title: `Idea intake · ${item.ref}`,
          message: item.processing ? "Triage in progress. Use Ctrl+R to refresh." :
            `Retry: /idea retry ${item.ref}\nDiscard intake only: /idea discard ${item.ref}\nDiagnostics: /tasks log`,
        })
        continue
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
    const sidebar = installSidebar(ctx, view => {
      void open(view === "log" ? "log" : "", view === "pending" ? "" : undefined)
    })
    async function open(input: string, intake?: string) {
      active?.abort()
      const controller = active = new AbortController()
      try { await browse(ctx, input, controller.signal, sidebar.refresh, intake) }
      catch {
        if (!controller.signal.aborted) ctx.ui.toast.show({ variant: "error", message: "Cannot display tasks. Try /reload." })
      }
    }
    ctx.keymap.layer(() => ({
      mode: "global",
      commands: [{
        id: "my-opencode-idea.tasks", title: "Browse Codememory tasks", group: "Codememory",
        description: "Open by default · closed | all | session | ideas | help | log",
        palette: true, bind: false, slash: { name: "tasks", arguments: true },
        enabled: () => ctx.ui.router.current().type === "session",
        run: input => open(input ?? ""),
      }, {
        id: "my-opencode-idea.toggle", title: "Toggle Codememory details", group: "Codememory",
        palette: true, bind: false, enabled: () => ctx.ui.router.current().type === "session",
        run: sidebar.toggle,
      }],
    }))
    const unsubscribe = ctx.client.rpc(Ideas).events.on("notice", ({ data, location }) => {
      const { sessionID, message, error } = data
      if (typeof sessionID !== "string" || typeof message !== "string") return
      const route = ctx.ui.router.current()
      if (data.pending && route.type === "session" && route.sessionID === sessionID &&
          ctx.data.session.get(sessionID)?.location.directory === location.directory) {
        void open("", message)
        return
      }
      ctx.ui.toast.show({
        sessionID, title: "Ideas · Codememory", message,
        variant: error ? "error" : "info", duration: error ? 9000 : 5000,
      })
    })
    return () => {
      active?.abort()
      sidebar.dispose()
      unsubscribe()
    }
  },
})
