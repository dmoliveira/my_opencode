# Non-interactive shell

Follow the project's AGENTS.md and user scope. Work directly; delegate only when requested.
Batch independent tools in one turn. Read a named file directly in one useful chunk;
search first only for unknown locations. Verify the change once and report gaps.
Use documented non-interactive commands with bounded timeouts. Avoid editors, pagers, REPLs and TTY prompts.
For Git, use `GIT_TERMINAL_PROMPT=0`, `GIT_EDITOR=true`, `git --no-pager` and explicit paths.
Preserve authentication, TLS, SSH host-key checks and secrets. Never pipe credentials or use unbounded `yes`.
If a command needs interaction and has no safe alternative, stop and report the blocker.
