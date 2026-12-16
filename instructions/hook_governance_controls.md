# Hook Governance Controls

Epic 4 Task 4.3 defines operational controls for the initial safety hooks.

## Config controls

`hooks` section in layered config:

```json
{
  "hooks": {
    "enabled": true,
    "disabled": ["truncate-safety"]
  }
}
```

- `hooks.enabled`: global switch for hook execution
- `hooks.disabled`: per-hook opt-out list

## Standalone hook controls

Run `python3 scripts/hooks_command.py` with one of these subcommands:

- `enable`
- `disable`
- `disable-hook <hook-id>`
- `enable-hook <hook-id>`
- `status`

## Telemetry-safe audit logging

Hook executions append JSON lines to:

- default: `~/.config/opencode/hooks/actions.jsonl`
- override: `MY_OPENCODE_HOOK_AUDIT_PATH`

Audit rows include only metadata (timestamp, hook id, category, triggered, exit_code).
Raw `stdout`/`stderr`/payload text are intentionally excluded.

## Health checks

- `python3 scripts/hooks_command.py doctor --json` validates config, audit log shape, and raw-output safety.
- `make doctor` includes an optional `hooks` check when `hooks_command.py` is present.
