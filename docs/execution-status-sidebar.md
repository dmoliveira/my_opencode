# Experimental execution status in OpenCode V2

The [V2 writer](../plugin/gateway-core/src/v2/execution-status.ts) translates
tool events into per-session status labels. The [sidebar](../plugin/gateway-sidebar-v2/)
reads those labels from `.opencode/gateway-core.state.json` in the project.
The lean profile enables neither component. These are test adapters, not a
record of every operation or an enforcement mechanism.

The reader rejects unsafe files, stale or malformed labels and states
larger than 4 MiB. It reads only the selected session’s status for display.
The writer supports OpenCode 2.2.5 and 2.2.6. The integrated terminal smoke
uses **2.2.6**, Bun, Node.js, npm, Python and tmux in a disposable home.

```sh
npm --prefix plugin/gateway-core ci --ignore-scripts --no-audit --no-fund
npm --prefix plugin/gateway-sidebar-v2 ci --ignore-scripts --no-audit --no-fund
npm --prefix plugin/gateway-sidebar-v2 run typecheck
npm --prefix plugin/gateway-sidebar-v2 test
make gateway-v2-execution-status-live-smoke OPENCODE_BIN=/path/to/opencode-2.2.6
```

See the [CI matrix](../.github/workflows/ci.yml) for separate sidebar checks.
The [Codememory sidebar](ideas.md#codememory-sidebar) is a different plugin.
