/** @jsxImportSource @opentui/solid */

import type { Plugin } from "@opencode/plugin/tui"
import { createEffect, createMemo, createSignal, onCleanup, Show } from "solid-js"
import { Ideas } from "./rpc.ts"
import type { Counts, Overview } from "./tasks.ts"

function table(data: Overview) {
  if ("unconfigured" in data) return ""
  if ("error" in data) return "Unavailable · /tasks log"
  const line = (label: string, key: keyof Counts) =>
    label.padEnd(10) + String(data.tasks[key]).padStart(6) + String(data.ideas[key]).padStart(7)
  const rows = [line("Doing", "doing"), line("Idle", "not-started"), line("Done", "done")]
  for (const key of ["blocked", "failed", "canceled"] as const) {
    if (data.tasks[key]) rows.push(line(key[0].toUpperCase() + key.slice(1), key))
  }
  if (data.processing || data.retry) rows.push(`Here: ${data.processing} triage · ${data.retry} retry`)
  return rows.join("\n")
}

function Sidebar(props: { ctx: Plugin.Context; sessionID: string; revision: () => number }) {
  const { ctx } = props
  const [snapshot, setSnapshot] = createSignal<Overview>()
  const directory = createMemo(() => ctx.data.session.get(props.sessionID)?.location.directory)
  createEffect(() => {
    const sessionID = props.sessionID
    const path = directory()
    setSnapshot(undefined)
    if (!path) return
    const api = ctx.client.rpc(Ideas)
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | undefined
    let loading = false
    let dirty = false
    // Coalesce related events, including a quick capture + match. One read
    // at a time, and at most one follow-up if something changed during it.
    function refresh() {
      if (controller.signal.aborted) return
      if (loading) { dirty = true; return }
      if (timer) return
      timer = setTimeout(async () => {
        timer = undefined
        loading = true
        const data = await api.overview({ sessionID }, {
          location: { directory: path }, signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
        }).catch(() => ({ error: "Unavailable", processing: 0, retry: 0 })) as Overview
        if (controller.signal.aborted) return
        setSnapshot(data)
        loading = false
        if (dirty) { dirty = false; refresh() }
      }, 180)
    }
    createEffect(() => { props.revision(); refresh() })
    const commands = new Set<string>()
    const unsubscribe = [
      api.events.on("notice", event => { if (event.location.directory === path) refresh() }),
      ctx.data.on("plugin.updated", event => { if (!event.location || event.location.directory === path) refresh() }),
      ctx.data.on("server.connected", refresh),
      ctx.data.on("session.idle", event => { if (event.data.sessionID === sessionID) refresh() }),
      ctx.data.on("session.tool.called", ({ data }) => {
        if (data.sessionID === sessionID && typeof data.input.command === "string" &&
            /\b(?:oc|codememory)\s/.test(data.input.command)) commands.add(data.id)
      }),
      ctx.data.on("session.tool.success", ({ data }) => { if (commands.delete(data.id)) refresh() }),
      ctx.data.on("session.tool.failed", ({ data }) => { if (commands.delete(data.id)) refresh() }),
    ]
    onCleanup(() => {
      controller.abort()
      clearTimeout(timer)
      for (const stop of unsubscribe) stop()
    })
  })
  const body = createMemo(() => {
    const data = snapshot()
    return data && table(data)
  })
  return (
    <Show when={body()}>
      <box>
        <text fg={ctx.theme.text.base}><b>{"Repo       Tasks  Ideas"}</b></text>
        <text fg={ctx.theme.text.muted}>{body()}</text>
        <text fg={ctx.theme.text.muted}>/tasks · /idea pending</text>
      </box>
    </Show>
  )
}

export function installSidebar(ctx: Plugin.Context) {
  const [revision, update] = createSignal(0)
  const dispose = ctx.ui.slot({
    append: "sidebar.content",
    render: input => <Sidebar ctx={ctx} sessionID={input.sessionID} revision={revision} />,
  })
  return { dispose, refresh: () => update(n => n + 1) }
}
