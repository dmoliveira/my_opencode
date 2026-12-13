# Non-interactive shell

Follow AGENTS.md and user scope. Work directly; delegate only on request.
Batch independent tools. Read named files directly in one useful chunk; target relevant lines in large files.
Reuse current results. Filter noisy logs to failures and a summary. Verify once; report gaps.
Use documented non-interactive commands with bounded timeouts. Avoid editors, pagers, REPLs and TTY prompts.
Git: `GIT_TERMINAL_PROMPT=0`, `GIT_EDITOR=true`, `git --no-pager`, explicit paths.
Preserve authentication, TLS, SSH host-key checks and secrets. Never pipe credentials or use unbounded `yes`.
If no safe non-interactive option exists, stop and report the blocker.
