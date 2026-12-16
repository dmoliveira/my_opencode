# Experimental execution status in OpenCode V2

The [V2 writer](../plugin/gateway-core/src/v2/execution-status.ts) translates
tool events into per-session status labels. The [sidebar](../plugin/gateway-sidebar-v2/)
reads those labels from `.opencode/gateway-core.state.json` in the project.
The lean profile enables neither component. These are test adapters, not a
record of every operation or an enforcement mechanism.

The reader rejects unsafe files, stale or malformed labels and states
larger than 4 MiB. It parses the shared JSON but validates and retains only
the displayed session’s entry. Changing a title keeps the current watcher;
changing the session ID or directory replaces it. File changes still trigger
a fresh read.

The sidebar supports OpenCode **2.2.6, 2.3.2, 2.4.3 and 2.5.1**. The writer
supports **2.2.5 and 2.2.6**. Run the standalone smoke against any supported
sidebar host, or use 2.2.6 for the integrated test with the writer. Both
terminal tests use a disposable home and a private tmux socket.

```sh
npm --prefix plugin/gateway-core ci --ignore-scripts --no-audit --no-fund
npm --prefix plugin/gateway-sidebar-v2 ci --ignore-scripts --no-audit --no-fund
npm --prefix plugin/gateway-sidebar-v2 run typecheck
npm --prefix plugin/gateway-sidebar-v2 test
npm --prefix plugin/gateway-sidebar-v2 run test:live -- --opencode-bin /path/to/opencode-2.5.1
make gateway-v2-execution-status-live-smoke OPENCODE_BIN=/path/to/opencode-2.2.6
```

The [CI matrix](../.github/workflows/ci.yml) runs the sidebar on each host
before installing development dependencies. The locked SDK typecheck and
unit tests run once, and only the integrated test builds the writer.
The [Codememory sidebar](ideas.md#codememory-sidebar) is a different plugin.
