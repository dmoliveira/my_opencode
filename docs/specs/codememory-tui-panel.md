# Codememory TUI panel contract

Status: implementation contract for `epic_27`. This is a local, opt-in TUI
feature; it does not depend on gateway activation.

## Host and entry point

- Implement a TUI-only V2 plugin at `plugin/codememory-dashboard-v2`, exporting
  `./tui` and using `@opencode/plugin/tui`.
- Start with OpenCode **2.4.3** as the only supported host. The existing
  execution sidebar's qualification on 2.2.6 and 2.3.2 covers its slot API,
  not the `session.panel` API. Add another exact host version only after its
  pinned SDK typecheck and isolated live smoke pass.
- Opt in through the user's global `~/.config/opencode/cli.json` (or the
  `$XDG_CONFIG_HOME/opencode/cli.json` equivalent), using the object plugin form
  to pass options. Do not register this TUI-only package in server/project
  plugin configuration. Do not change user configuration during plugin load
  or install.
- Add an independently selectable `session.panel` contribution, opened by a
  palette command and `/codememory` slash command. Do not claim a default
  keyboard shortcut. The panel is available only inside a session.
- Keep the package and data provider independent of `gateway-core` and the
  execution sidebar. Opening or refreshing the panel must not activate either.

## Read model and CLI boundary

Run the configured `oc` executable from the TUI process with an argument vector
and `shell: false`, using the active session's local directory as its working
directory. Never invoke a shell, read the Codememory database directly, call a
model/MCP API, or make an HTTP request from the plugin. `oc` uses only the
database backend selected by its configuration. The only allowed commands are:

1. `oc current --format json`, only when no scope override was configured.
2. `oc list epic --scope <scope> --status <status> --limit 8 --format json`,
   for each supported active status: `not-started`, `doing`, `in-progress`,
   and `blocked`.
3. `oc next --scope <scope> --limit 5 --format json`.

Add `--config <path>` to each invocation when `configPath` is configured.
Reject unexpected response types, scope mismatches, malformed records, and
non-zero exits; never fall back to a broader query. Merge and de-duplicate
epics across status queries, then display at most 12.

Normalize successful responses to this versioned, in-memory snapshot:

```ts
type DashboardSnapshot = {
  version: 1
  generatedAt: string
  scope: string
  epics: Array<{
    id: string
    title: string
    status: "not-started" | "doing" | "in-progress" | "blocked"
    kind: string
  }>
  nextTask: null | {
    id: string
    title: string
    status: string
    priority: string
    ready: boolean
    reason?: string
    epicId?: string
    epicTitle?: string
  }
}
```

For `nextTask`, prefer a ready `top_task`, then the first ready item in
`queue_preview`. If no task is ready, show the `top_task` with its
`why_not_ready` reason. If the CLI reports no task, use `null`. Do not invent a
recommendation or imply a blocked task is ready.

## Configuration

Accept only these plugin options:

| Option | Default | Contract |
| --- | --- | --- |
| `ocPath` | `oc` | Executable name or path; no shell fragments or extra arguments. |
| `configPath` | unset | Optional Codememory YAML config path, passed as one `--config` argument. |
| `scope` | resolved by `oc current` | Explicit non-empty scope; when set, skip scope discovery. |
| `refreshSeconds` | `30` | Integer clamped to 15–300 seconds. |

Resolve scope from the explicit option first, otherwise from the validated
`scope_key` in `oc current`. If that fails or is empty, show a configuration
error and do not issue scope-less list/next queries. For worktrees whose
Codememory graph is stored elsewhere, configure `configPath` explicitly.

Example user-owned `cli.json` entry (replace paths for the local checkout).
Merge this plugin object into the existing `plugins` array and preserve other
user settings and entries:

```json
{
  "plugins": [
    {
      "package": "/absolute/path/to/my_opencode/plugin/codememory-dashboard-v2",
      "options": {
        "configPath": "/absolute/path/to/my_opencode/.codememory/config.sqlite.yaml",
        "scope": "dmoliveira/my_opencode",
        "refreshSeconds": 30
      }
    }
  ]
}
```

## Bounds, privacy, and UI states

- Fetch once when opened, then at the configured interval; allow an explicit
  refresh. Coalesce refreshes so at most one batch is active. Closing the panel
  cancels timers and child processes.
- Bound each process to a 2-second deadline, 64 KiB stdout, and 4 KiB stderr.
  Bound epic queries to the four statuses and eight rows per status; bound
  `oc next` to five rows and the rendered epic list to 12.
- Strip control characters, collapse whitespace, and clip rendered titles,
  IDs, and reasons. Do not display task summaries, document contents, database
  paths, raw stderr, or arbitrary process output.
- Display loading, empty, blocked/no-ready-task, and error states distinctly.
  On refresh failure, retain the last good snapshot as stale with a short
  error indicator; without a prior snapshot, show a concise actionable error.
- Panel actions may open, refresh, or close the view only. Do not add task or
  epic creation, claiming, editing, lifecycle transitions, or other graph
  writes. Provide a palette close action while the panel is active; closing
  must cancel its refresh timer and any in-flight child processes.

## Qualification

Validate the provider with fixed JSON fixtures and a fake `oc` executable,
including rejected commands, malformed output, timeouts, and output limits.
The isolated no-model TUI smoke must use a disposable HOME/config and a
disposable Codememory store, verify the rendered epics and next-task state, and
confirm the graph is unchanged after refresh and unload. Run it against the
exact pinned OpenCode 2.4.3 host before claiming support.
