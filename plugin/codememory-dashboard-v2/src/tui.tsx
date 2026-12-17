/** @jsxImportSource @opentui/solid */

import { isAbsolute } from "node:path"
import { Plugin } from "@opencode/plugin/tui"
import type { Context, PanelInput } from "@opencode/plugin/tui/context"
import { For, Show, createSignal, onCleanup } from "solid-js"
import {
  DashboardProviderError,
  readDashboardSnapshot,
  type DashboardSnapshot,
} from "./provider.ts"

const SUPPORTED_OPENCODE_VERSIONS: ReadonlySet<string> = new Set(["2.4.3", "2.5.1"])
const PANEL_NAME = "my_opencode.codememory-dashboard"
const OPEN_COMMAND_ID = "my_opencode.codememory-dashboard.open"
const CLOSE_COMMAND_ID = "my_opencode.codememory-dashboard.close"
const REFRESH_COMMAND_ID = "my_opencode.codememory-dashboard.refresh"
const DEFAULT_REFRESH_SECONDS = 30
const MIN_REFRESH_SECONDS = 15
const MAX_REFRESH_SECONDS = 300
const OPTION_NAMES = new Set(["ocPath", "configPath", "scope", "refreshSeconds"])

type PanelState =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | {
      kind: "ready"
      snapshot: DashboardSnapshot
      stale: boolean
      refreshing: boolean
      error?: string
    }

function displayText(value: unknown, fallback: string, maxLength = 120): string {
  if (typeof value !== "string") return fallback
  const text = value.replace(/[\u0000-\u001f\u007f]/g, " ").replace(/\s+/g, " ").trim()
  return text ? text.slice(0, maxLength) : fallback
}

function refreshInterval(value: unknown): number | undefined {
  if (value === undefined) return DEFAULT_REFRESH_SECONDS * 1_000
  if (typeof value !== "number" || !Number.isInteger(value)) return undefined
  return Math.min(MAX_REFRESH_SECONDS, Math.max(MIN_REFRESH_SECONDS, value)) * 1_000
}

function updatedLabel(generatedAt: string): string {
  const time = new Date(generatedAt)
  if (Number.isNaN(time.getTime())) return "Updated recently"
  return `Updated ${time.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`
}

function CodememoryPanel(props: { context: Context; panel: PanelInput }) {
  const [state, setState] = createSignal<PanelState>({ kind: "loading" })
  const options = props.context.options
  const intervalMs = refreshInterval(options.refreshSeconds)
  const hasUnknownOption = Object.keys(options).some((name) => !OPTION_NAMES.has(name))
  const optionError = hasUnknownOption
    ? "Codememory dashboard has an unrecognized option."
    : intervalMs === undefined
      ? "refreshSeconds must be an integer."
      : undefined

  let closed = false
  let running = false
  let refreshQueued = false
  let activeController: AbortController | undefined
  let currentDirectory: string | undefined
  let lastSnapshot: DashboardSnapshot | undefined

  const refresh = async () => {
    if (closed) return

    const directory = props.context.data.session.get(props.panel.sessionID)?.location.directory
    if (directory !== currentDirectory) {
      currentDirectory = directory
      lastSnapshot = undefined
      setState({ kind: "loading" })
      activeController?.abort()
    }
    if (optionError) {
      setState({ kind: "error", message: optionError })
      return
    }
    if (!directory || !isAbsolute(directory)) {
      setState({ kind: "error", message: "No local session directory is available." })
      return
    }
    if (running) {
      refreshQueued = true
      return
    }

    running = true
    const controller = new AbortController()
    activeController = controller
    if (lastSnapshot) {
      setState({ kind: "ready", snapshot: lastSnapshot, stale: false, refreshing: true })
    } else {
      setState({ kind: "loading" })
    }

    try {
      const snapshot = await readDashboardSnapshot({
        cwd: directory,
        ocPath: options.ocPath as string | undefined,
        configPath: options.configPath as string | undefined,
        scope: options.scope as string | undefined,
        signal: controller.signal,
      })
      if (closed || controller.signal.aborted) return
      lastSnapshot = snapshot
      setState({ kind: "ready", snapshot, stale: false, refreshing: false })
    } catch (error) {
      if (closed || controller.signal.aborted) return
      const message =
        error instanceof DashboardProviderError
          ? error.message
          : "Codememory refresh failed."
      if (lastSnapshot) {
        setState({
          kind: "ready",
          snapshot: lastSnapshot,
          stale: true,
          refreshing: false,
          error: message,
        })
      } else {
        setState({ kind: "error", message })
      }
    } finally {
      if (activeController === controller) activeController = undefined
      running = false
      if (!closed && refreshQueued) {
        refreshQueued = false
        void refresh()
      }
    }
  }

  const timer = setInterval(() => void refresh(), intervalMs ?? DEFAULT_REFRESH_SECONDS * 1_000)
  onCleanup(() => {
    closed = true
    clearInterval(timer)
    activeController?.abort()
  })

  props.context.keymap.layer(() => ({
    mode: "global",
    commands: [
      {
        id: REFRESH_COMMAND_ID,
        title: "Refresh Codememory dashboard",
        description: "Reload the read-only Codememory snapshot.",
        bind: "r",
        run: () => void refresh(),
      },
    ],
  }))

  void refresh()

  const epics = () => {
    const current = state()
    return current.kind === "ready" ? current.snapshot.epics : []
  }
  const hasSnapshot = () => state().kind === "ready"
  const statusLabel = () => {
    const current = state()
    if (current.kind === "loading") return "Loading"
    if (current.kind === "error") return "Unavailable"
    if (current.refreshing) return "Refreshing"
    if (current.stale) return "Stale"
    return updatedLabel(current.snapshot.generatedAt)
  }
  const scopeLabel = () => {
    const current = state()
    return current.kind === "ready" ? `Scope  ${current.snapshot.scope}` : ""
  }
  const nextTaskLabel = () => {
    const current = state()
    if (current.kind === "loading") return "Loading recommended task…"
    if (current.kind === "error") return "Recommendation unavailable"
    const task = current.snapshot.nextTask
    if (!task) return "No open task recommendation."
    const readiness = task.ready ? "Ready" : "Not ready"
    return `${readiness}  ${displayText(task.id, "Task", 64)}  ${displayText(task.title, "Untitled task")}`
  }
  const nextTaskReason = () => {
    const current = state()
    if (current.kind !== "ready" || !current.snapshot.nextTask || current.snapshot.nextTask.ready) {
      return ""
    }
    return `Why not ready  ${displayText(current.snapshot.nextTask.reason, "No ready task is available.", 160)}`
  }
  const emptyEpics = () => hasSnapshot() && epics().length === 0
  const errorLabel = () => {
    const current = state()
    if (current.kind === "error") return current.message
    if (current.kind === "ready" && current.stale && current.error) {
      return `Showing last successful snapshot. ${current.error}`
    }
    return ""
  }

  return (
    <box gap={1}>
      <box flexDirection="row" justifyContent="space-between">
        <text fg={props.context.theme.text.base}><b>Codememory</b></text>
        <text fg={props.context.theme.text.muted}>{statusLabel()}</text>
      </box>
      <Show when={scopeLabel()}>
        <text fg={props.context.theme.text.muted}>{scopeLabel()}</text>
      </Show>
      <text fg={props.context.theme.text.base}><b>Active epics</b></text>
      <Show when={emptyEpics()}>
        <text fg={props.context.theme.text.muted}>No active epics in this scope.</text>
      </Show>
      <For each={epics()}>
        {(epic) => (
          <text fg={props.context.theme.text.muted}>
            {displayText(epic.status, "active", 24)}  {displayText(epic.id, "Epic", 64)}  {displayText(epic.title, "Untitled epic")}
          </text>
        )}
      </For>
      <text fg={props.context.theme.text.base}><b>Recommended next task</b></text>
      <text fg={props.context.theme.text.muted}>{nextTaskLabel()}</text>
      <Show when={nextTaskReason()}>
        <text fg={props.context.theme.text.muted}>{nextTaskReason()}</text>
      </Show>
      <Show when={errorLabel()}>
        <text fg={props.context.theme.text.feedback.warning.base}>{errorLabel()}</text>
      </Show>
      <text fg={props.context.theme.text.muted}>
        Press r to refresh or use the command palette to close. This panel never changes Codememory.
      </text>
    </box>
  )
}

export default Plugin.define({
  id: "my_opencode.codememory-dashboard-v2",
  setup(context) {
    if (!SUPPORTED_OPENCODE_VERSIONS.has(context.app.version)) {
      context.ui.toast.show({
        variant: "warning",
        message: `Codememory dashboard requires OpenCode ${[...SUPPORTED_OPENCODE_VERSIONS].join(" or ")}; found ${context.app.version}.`,
      })
      return
    }

    context.keymap.layer(() => ({
      mode: "global",
      commands: [
        {
          id: OPEN_COMMAND_ID,
          title: "Open Codememory dashboard",
          description: "View active Codememory epics and the recommended next task.",
          group: "Codememory",
          bind: false,
          palette: true,
          slash: { name: "codememory", aliases: ["cm"] },
          suggested: true,
          run: () => {
            if (!context.ui.panel.open(PANEL_NAME)) {
              context.ui.toast.show({
                variant: "info",
                message: "Open the Codememory dashboard from an active session.",
              })
            }
          },
        },
        {
          id: CLOSE_COMMAND_ID,
          title: "Close Codememory dashboard",
          description: "Close the read-only Codememory dashboard panel.",
          group: "Codememory",
          bind: false,
          palette: true,
          run: () => context.ui.panel.close(),
        },
      ],
    }))

    return context.ui.slot({
      append: "session.panel",
      render: (panel) => (
        <Show when={panel.name === PANEL_NAME}>
          <CodememoryPanel context={context} panel={panel} />
        </Show>
      ),
    })
  },
})
