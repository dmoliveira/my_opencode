# Gateway Core Operating Plan

`gateway-core` is the V1 gateway. Its default selection contains the critical
guards and their supporting hooks. The rest of the hook registry is opt-in;
see [gateway settings](quickstart.md#v1-gateway-settings). V2 does not run
this plugin.

## Current architecture

- plugin runtime: `plugin/gateway-core`
- config entry: `file://{env:HOME}/.config/opencode/my_opencode/plugin/gateway-core/dist/index.js`
- command bridge: Python command scripts in `scripts/`
- hook orchestration: TypeScript hooks under `plugin/gateway-core/src/hooks/`
- direct built entry: OpenCode `1.18.18` loads it without a standalone Bun executable

## Locked decisions

- keep Python for slash-command orchestration and diagnostics
- keep TypeScript for event-driven hook execution
- do not maintain separate plugin packages for autopilot loop behavior
- keep deterministic reason-code reporting for runtime routing and guardrails

## Shared agent skills

- Keep reusable, host-neutral skills canonical in the sibling `agents_md/.agents/skills/` tree. This repository exposes them through the root `.agents` symlink; do not copy them into `.opencode/skills/`.
- Keep the OpenCode-specific reference skills under `optional/skills/` outside automatic discovery.
- OpenCode [discovers both `.agents/skills/` and `.opencode/skills/`](https://opencode.ai/v2/docs/skills); its documented source precedence places project `.opencode/skills/` after `.agents/skills/`, so native same-ID overrides win. The gateway concise-mode hook follows that source order and keeps sibling-repository fallbacks for command use outside normal discovery.
- The optional concise-mode hook only injects deterministic context and compacts a fingerprint-matched canonical body. Lifecycle, TUI, session, and permission enforcement remain in native OpenCode/plugin paths; shared skills do not add enforcement, and MCP is not a substitute for synchronous host enforcement.

## Quality gates

- `make validate`
- `npm --prefix plugin/gateway-core run lint`
- `npm --prefix plugin/gateway-core run test`
- `make selftest`
- `make install-test`

## Backlog

1. tighten hook performance budgets for long sessions
2. add gateway-core dist parity checks into install smoke output summary
3. document hook-level troubleshooting recipes by reason code
4. keep command surface minimal; add aliases only when they reduce repeated friction
