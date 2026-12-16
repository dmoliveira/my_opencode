---
name: tmux-sandbox
description: Use when persistent tmux sessions are needed to run, inspect, or validate live CLI services and long-running terminal workflows.
---

## Goal
Use tmux as a persistent sandbox for live-state validation, service inspection, and recoverable terminal workflows.

## Use When
- a service must stay running during testing
- logs or terminal state must be observed over time
- a CLI workflow is long-running or multi-step
- the task needs resumable terminal context

## Do Not Use When
- a one-shot command is enough
- static inspection answers the question
- browser-first validation is the real need

## First Steps
- `python3 scripts/tmux_command.py doctor --json`
- `python3 scripts/tmux_command.py status --json`
- Use a clear session name such as `ai-oc-<task>`.

## Working Rules
- Keep panes focused by role: app, logs, tests, shell.
- Prefer non-interactive commands inside panes when possible.
- Capture useful pane output before cleanup.
- Avoid leaving stale sessions behind.
- Make the persistence vs cleanup decision explicit before finishing.

## Evidence / Done
- Session name is known.
- Running process or service state was observed.
- Relevant pane output was captured.
- Cleanup or keep-alive status was stated.

## References
- `docs/iterative-testing-workflow.md`
- `docs/quickstart.md`
- `docs/parallel-wt-playbook.md`
- https://man.openbsd.org/tmux
- https://raw.githubusercontent.com/wiki/tmux/tmux/Advanced-Use.md
