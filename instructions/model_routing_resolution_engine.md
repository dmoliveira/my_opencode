# Model Routing Resolution Engine

Epic 5 Task 5.2 implements deterministic settings resolution and integration points.

## Precedence order

1. `system_defaults`
2. category defaults (`quick`, `balanced`, `deep`, `critical`, `visual`, `writing`)
3. explicit user overrides
4. availability fallback for `model`

## Deterministic fallback logging

`resolve_model_settings(...)` returns a `trace` array with stable steps:

- `system_default`
- `category_default`
- `user_override`
- `availability_fallback` (when needed)

## Standalone routing

`scripts/model_routing_command.py` provides:

- `status [--json]`
- `set-category <category>`
- `resolve [overrides] [--json]`

The Python workflows read category defaults from `scripts/routing-profiles.data.json`.
The optional `model-routing` check in `scripts/doctor_command.py` runs
`model_routing_command.py doctor --json`. Select native V2 agent models in
`opencode.json`.
