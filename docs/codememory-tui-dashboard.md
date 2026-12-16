# Codememory TUI dashboard

Looking for the foldable **Tasks / Ideas** counts? Use the
[Codememory sidebar in the `/idea` plugin](ideas.md#codememory-sidebar).
This page covers the separate epics and next-task panel.

The optional Codememory dashboard is a standalone OpenCode V2 TUI plugin. It
does not require or activate `gateway-core` or the execution sidebar. The
qualified hosts are OpenCode **2.4.3** and **2.5.1**.

The plugin is loaded only from the user's global `cli.json`. It is not
registered in `opencode.json`, a project plugin list, or an installer. Setup
never changes configuration while the plugin loads.

## Setup

Use a stable checkout of this repository because OpenCode loads the plugin from
the configured local path. From the repository root, install the pinned plugin
dependencies:

```sh
npm --prefix plugin/codememory-dashboard-v2 ci
```

Preview the proposed global configuration entry. By default, the helper targets
`$XDG_CONFIG_HOME/opencode/cli.json`, or `~/.config/opencode/cli.json` when
`XDG_CONFIG_HOME` is unset:

```sh
python3 scripts/codememory_tui_config.py \
  --codememory-config /absolute/path/to/my_opencode/.codememory/config.sqlite.yaml \
  --scope dmoliveira/my_opencode
```

The same preview is available as `make codememory-tui-config` with
`TUI_CONFIG_ARGS='--codememory-config /absolute/path/to/config.yaml --scope dmoliveira/my_opencode'`.

Preview is the default and does not read or change `cli.json`. Review the
printed plugin path and options, then opt in explicitly:

```sh
python3 scripts/codememory_tui_config.py \
  --codememory-config /absolute/path/to/my_opencode/.codememory/config.sqlite.yaml \
  --scope dmoliveira/my_opencode \
  --apply
```

Or pass `--apply` through the Make target's arguments:
`make codememory-tui-config TUI_CONFIG_ARGS='--scope dmoliveira/my_opencode --apply'`.

For manual setup, merge this object into the global `cli.json` `plugins` array;
keep existing settings and entries. Replace both paths with absolute paths:

```json
{
  "plugins": [
    {
      "package": "/absolute/path/to/my_opencode/plugin/codememory-dashboard-v2",
      "options": {
        "configPath": "/absolute/path/to/my_opencode/.codememory/config.sqlite.yaml",
        "scope": "dmoliveira/my_opencode"
      }
    }
  ]
}
```

This is a global opt-in. Do not add the TUI-only plugin to project or server
plugin configuration.

Use `--cli-config /path/to/cli.json` to select another global config file.
Applying requires the config's parent directory to exist. The transaction adds
one object-form plugin entry, preserves unrelated settings and plugin entries,
and is idempotent. If the same plugin path already has different options, the
helper refuses to overwrite them. Applying rewrites JSONC as formatted JSON, so
comments and formatting are not preserved.

The helper does not install dependencies or choose a Codememory store. If
`oc`'s default configuration does not select the intended store, provide
`--codememory-config` with its absolute YAML config path. `--scope` is optional;
when omitted, the plugin resolves the scope with read-only `oc current` from the
active session's local directory.

## Configure and use

Supported plugin options:

| Setup flag | Plugin option | Default |
| --- | --- | --- |
| `--oc-path PATH` | `ocPath` | `oc` from `PATH` |
| `--codememory-config PATH` | `configPath` | `oc` configuration discovery |
| `--scope SCOPE` | `scope` | Validated `oc current` result |
| `--refresh-seconds N` | `refreshSeconds` | 30 seconds, clamped to 15–300 |

The display bounds are fixed: four epic statuses, at most eight epics queried
per status, at most 12 displayed epics, and at most five queue-preview tasks.
These are safety bounds, not user settings.

After applying the entry, open a session and use `/codememory`
or `/cm`; the command is also available in the command palette. Press `r` to
refresh, or choose **Close Codememory dashboard** from the palette while the
panel is open. The panel shows active epics, the recommended next task, and
whether a task is ready. An empty list or no-ready-task result is valid data,
not a setup failure. Refresh errors retain the last successful data as stale.
If a query returns malformed data or a different scope, the dashboard cancels
the other reads immediately. Successful refreshes merge epics in status order
even when queries finish out of order.

To disable the panel, remove only the `codememory-dashboard-v2` object from the
global `cli.json` `plugins` array. OpenCode watches this file and unloads the
panel when you save it. Keep the other plugin entries.

## Privacy and troubleshooting

- The panel invokes only bounded, read-only `oc current`, `oc list epic`, and
  `oc next` commands. It does not call a model, MCP server, HTTP endpoint, or
  database directly.
- It displays clipped IDs, titles, statuses, epic kinds, and blocker reasons.
  It does not display task summaries, database paths, raw stderr, or arbitrary
  process output.
- The session directory is used as the `oc` working directory. Set
  `configPath` explicitly when that directory does not discover the intended
  Codememory config.
- If OpenCode reports an unsupported version, the panel API has not been
  qualified on that host. Do not bypass the version check.
- If the panel cannot resolve a scope or reports a read failure, verify that
  the configured `oc` executable is available and that the selected config
  points to the intended scope/store. Do not treat a blocked recommendation as
  ready.

## Qualification

Run the unit suite and pinned-host no-model smoke:

```sh
npm --prefix plugin/codememory-dashboard-v2 run typecheck
npm --prefix plugin/codememory-dashboard-v2 test
make PYTHON=python3.12 OPENCODE_BIN=opencode codememory-tui-live-smoke
```

The live smoke requires OpenCode 2.4.3 or 2.5.1, `oc`, and `tmux`. Set
`OPENCODE_BIN` to the exact host binary you want to test. It creates a disposable
home, configuration, and SQLite graph; it submits no prompt and asserts that no
model request occurs. Unsupported-host rejection is covered by
`test/tui.test.ts`.

### Refresh and preview measurements

In a macOS fixture, one invalid response arrived while another query hung.
Previously the two-second timeout masked the invalid response. Across 12
pairs, the dashboard reported the actual error in 157 ms instead of 2,008 ms
(medians). All child processes exited. The 16 valid pairs retained the same
snapshots and status order, with a median paired wall-time change of +0.3%
versus +0.7% for four same-version controls.

The setup helper loads the configuration writer only for `--apply`. Across
Python 3.11, 3.12 and 3.14, all 48 paired previews improved (35.4 to 26.0 ms,
median paired change −24.4%). Apply times changed by −0.6% across 18 pairs;
18 same-version controls measured +0.2%.
