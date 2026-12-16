---
name: runtime-db-inspection
description: Use when read-only SQLite inspection of the OpenCode runtime database is needed for sessions, messages, parts, tool usage, or safe query patterns.
---

## Goal
Inspect the OpenCode runtime SQLite store safely and extract only the evidence needed for the current question.

## Use When
- the task mentions sqlite, runtime DB, sessions, messages, or parts
- runtime history or tool usage needs evidence
- the question is about stored OpenCode session behavior
- safe read-only query patterns are needed

## Do Not Use When
- Codememory or Git state already answers the question
- the task requires mutating runtime state
- broad data forensics is unnecessary

## First Steps
- Resolve the path with `python3 scripts/session_command.py doctor --json`.
- Prefer `make context` for current-session V2 usage.
- Inspect an isolated copy read-only. Check `.tables` and `.schema` before
  choosing columns in `session_v2`, `session_message` or `session_part`.
- Keep each query bounded and avoid including private contents in reports.

## Evidence / Done
- Queried table and JSON paths are explicit.
- Result set answers the current question directly.
- Read-only posture was preserved.
- Follow-up query need is clear if the first pass was insufficient.

## References
- `docs/runtime-db-schema.md`
- `docs/command-handbook.md`
- `AGENTS.md`
