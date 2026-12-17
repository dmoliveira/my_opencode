/** @jsxImportSource @opentui/solid */

import type { Plugin } from "@opencode/plugin/tui"
import { createEffect, createMemo, createSignal, For, onCleanup, Show } from "solid-js"
import { Ideas } from "./rpc.ts"
import { stateKeys, states, type Counts, type Overview } from "./tasks.ts"

type Ready = Extract<Overview, { tasks: Counts }>
type Open = (view: "tasks" | "pending" | "log") => void

function summary(data: Ready) {
  const open = (counts: Counts) => counts.doing + counts["not-started"] + counts.blocked
  const tasks = open(data.tasks)
  const ideas = open(data.ideas)
  const note = data.retry ? `${data.retry} to retry` : data.processing ? `${data.processing} processing`
    : ideas ? `${ideas} ${ideas === 1 ? "idea" : "ideas"}` : ""
  const line = [tasks && `${tasks} open`, note].filter(Boolean).join(" · ")
  return line.length > 24 ? `${tasks} open` : line || "No open tasks"
}

function Shortcut(props: { ctx: Plugin.Context; label: string; run: () => void }) {
  const [hover, setHover] = createSignal(false)
  return (
    <text selectable={false} fg={hover() ? props.ctx.theme.text.feedback.info.base : props.ctx.theme.text.muted}
      onMouseOver={() => setHover(true)} onMouseOut={() => setHover(false)}
      onMouseUp={event => { if (event.button === 0 && !event.isDragging) props.run() }}>
      {props.label}
    </text>
  )
}

function Counters(props: { ctx: Plugin.Context; data: Ready; open: Open }) {
  const text = () => props.ctx.theme.text
  const cell = (value: number) => String(value || "·").padStart(6)
  return (
    <box>
      <For each={stateKeys}>{key => {
        const { mark, label, tone } = states[key]
        const tasks = () => props.data.tasks[key]
        const ideas = () => props.data.ideas[key]
        const color = () => tone === "muted" ? text().muted : text().feedback[tone].base
        const number = () => tone === "muted" || tone === "success" ? text().base : color()
        return (
          <Show when={tasks() || key === "doing" || key === "not-started" || key === "done"}>
            <box flexDirection="row" justifyContent="space-between">
              <text fg={tasks() ? text().base : text().muted}>
                <span style={{ fg: tasks() ? color() : text().faint }}>{mark}</span> {label}
              </text>
              <text fg={text().faint}>
                <span style={{ fg: tasks() ? number() : text().faint }}>{cell(tasks())}</span>
                {"  "}
                <span style={{ fg: ideas() ? number() : text().faint }}>{cell(ideas())}</span>
              </text>
            </box>
          </Show>
        )
      }}</For>
      <Show when={props.data.processing || props.data.retry}>
        <text paddingLeft={2} fg={text().muted}>
          {"Intake  "}
          <span style={{ fg: text().feedback.info.base }}>{props.data.processing ? `${props.data.processing} processing` : ""}</span>
          {props.data.processing && props.data.retry ? " · " : ""}
          <span style={{ fg: text().feedback.warning.base }}>{props.data.retry ? `${props.data.retry} to retry` : ""}</span>
        </text>
      </Show>
      <box flexDirection="row" paddingLeft={2}>
        <Shortcut ctx={props.ctx} label="/tasks" run={() => props.open("tasks")} />
        <text fg={text().faint}>{"  ·  "}</text>
        <Shortcut ctx={props.ctx} label="/idea pending" run={() => props.open("pending")} />
      </box>
    </box>
  )
}

function Sidebar(props: {
  ctx: Plugin.Context; sessionID: string; revision: () => number; collapsed: boolean; toggle: () => void; open: Open
}) {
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
    const debounce = 180
    let timer: ReturnType<typeof setTimeout> | undefined
    let pendingUntil: number | undefined
    let loading = false
    let dirty = false
    // Coalesce related events, including a quick capture + match. One read
    // at a time, and at most one follow-up if something changed during it.
    function refresh(delay = debounce) {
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
      }, delay)
    }
    createEffect(() => {
      props.revision()
      refresh(pendingUntil === undefined ? debounce : Math.max(0, pendingUntil - performance.now()))
      pendingUntil = undefined
    })
    const commands = new Set<string>()
    const unsubscribe = [
      api.events.on("notice", ({ location, data }) => {
        if (location.directory !== path) return
        // The pending dialog refreshes counts when its page settles. Start
        // its debounce window now without racing the page with a second read.
        if (data.pending && data.sessionID === sessionID) pendingUntil ??= performance.now() + debounce
        else refresh()
      }),
      ctx.data.on("plugin.updated", event => { if (!event.location || event.location.directory === path) refresh() }),
      ctx.data.on("server.connected", () => refresh()),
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
  const [hover, setHover] = createSignal(false)
  const ready = createMemo(() => {
    const data = snapshot()
    return data && "tasks" in data ? data : undefined
  })
  const visible = createMemo(() => {
    const data = snapshot()
    return data && !("unconfigured" in data)
  })
  const heading = createMemo(() => {
    const data = ready()
    if (!data) return "Unavailable"
    return props.collapsed ? summary(data) : "Tasks   Ideas"
  })
  return (
    <Show when={visible()}>
      <box>
        <box flexDirection="row" justifyContent="space-between"
          onMouseOver={() => setHover(true)} onMouseOut={() => setHover(false)}
          onMouseUp={event => { if (event.button === 0 && !event.isDragging) props.toggle() }}>
          <text selectable={false} fg={hover() ? ctx.theme.text.feedback.info.base : ctx.theme.text.base}>
            <b>{props.collapsed ? "▶" : "▼"} Codememory</b>
          </text>
          <text selectable={false} fg={!ready() || (props.collapsed && ready()?.retry)
            ? ctx.theme.text.feedback.warning.base : ctx.theme.text.muted}>
            {heading()}
          </text>
        </box>
        <Show when={!props.collapsed}>
          <Show when={ready()} fallback={
            <box flexDirection="row" paddingLeft={2}>
              <Shortcut ctx={ctx} label="/tasks log" run={() => props.open("log")} />
            </box>
          }>{data => <Counters ctx={ctx} data={data()} open={props.open} />}</Show>
        </Show>
      </box>
    </Show>
  )
}

export function installSidebar(ctx: Plugin.Context, open: Open) {
  const [revision, update] = createSignal(0)
  // Keep the fold local to this terminal, including across plugin reloads.
  const [view, setView] = ctx.storage.memory("sidebar", { initial: { collapsed: false } })
  const toggle = () => setView(draft => { draft.collapsed = !draft.collapsed })
  const dispose = ctx.ui.slot({
    append: "sidebar.content",
    render: input => <Sidebar ctx={ctx} sessionID={input.sessionID} revision={revision}
      collapsed={view.collapsed} toggle={toggle} open={open} />,
  })
  return { dispose, toggle, refresh: () => update(n => n + 1) }
}
