# Async ideas for OpenCode V2

Send a self-contained request from the session you're working in:

```text
/idea Add CSV download to the orders page, including the active filters
/idea p1 Investigate why the build cache misses after a worktree move
/idea p0 Fix the import regression blocking today's release
/idea p3 Consider a compact layout for narrow terminals
/idea status
```

The terminal confirms capture, then shows created or matched task IDs. You
can keep typing while GPT-6 Luna plans. Use `/btw` instead for an immediate
answer about the chat. `/idea` turns questions into investigation tasks.
The command accepts plain text up to 2,000 characters; include the relevant
names and constraints because Luna doesn't see the conversation or files.

## Enable

Use OpenCode 2.5.1, Python 3.11+, the standalone `oc` CLI and **GPT-6 Luna**
in `/models`. By default the plugin uses an existing [project SQLite
store](codememory-workflow.md). Enable `autoInit` as below to set up new
projects on the first submission.

Add the absolute path of `plugin/persistent-v2/idea` to `plugins` in a project
`opencode.json(c)` or your global config. Use a stable checkout of this repo:
the plugin resolves the intent coordinator from it. No build or npm install
is required. If the service can't find `oc` or `python3`, supply absolute paths:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "plugins": [
    {
      "package": "/absolute/path/to/my_opencode/plugin/persistent-v2/idea",
      "options": {
        "autoInit": true,
        "ocPath": "/absolute/path/to/oc",
        "pythonPath": "/absolute/path/to/python3"
      }
    }
  ]
}
```

Alternatively, link that package into an idle project's `.opencode/plugins/`
directory. Check `/idea status` after loading. Plugin/config reloads can pause
active persistent goals. Choose a location and time when those goals are idle.
The command checks the session's `idea` permission for `codememory` writes.
The [persistent plugin](persistent-mode.md) is optional for intake.

## First use

`/idea status` checks the store without creating it or calling Luna. With
`autoInit: true`, the first authorized `/idea <text>` in an unconfigured
project creates a Git-ignored `.codememory/` in the project root. Linked
worktrees share the primary checkout's store. Setup uses `oc init --backend
sqlite` and `oc db migrate` in a private staging directory, then publishes
the new store. Status, retries and checkpoint pickup never initialize it.

Existing configs and databases take precedence. For a missing SQLite file,
broken config or unexpected `.codememory/`, inspect `oc config --doctor` in
the project. A working store reports `runtime_ready: true`. The plugin
doesn't replace a PostgreSQL config or migrate an existing store. If capture
failed before **Captured**, resend the idea after fixing setup.

## What gets saved

- OpenCode plugin storage holds the submitted text until delivery, including
  after a reload or failure. The project store is checked again before writing.
- One tool-free `openai/gpt-6-luna#low` request receives the idea, priority
  and up to five matching open task titles and IDs. No child session, chat
  replay or main-model turn. The planning request itself uses tokens.
- The [intent coordinator](specs/intent-control-plane.md) validates and
  applies one `oc batch plan`: up to three tasks with acceptance goals,
  an epic for multiple tasks and dependencies. Tasks carry the `idea` label.
  A match reuses the ID without changing the existing priority or lifecycle.
- Repeating identical text checks its fingerprint before calling Luna.
  Nearby matches are best effort over the first 200 ranked open tasks.
  A conflicting title rejects the batch rather than partly writing it.
- After success, only task ID pointers remain in plugin storage for handoff.
  Use `/pickup task_123` for details, `/pickup next` to review the project
  queue, or `oc queue --label idea` to browse newly created ideas.

`/idea status` uses no model. It shows this session's processing count and
pending retries plus up to three ready project ideas. `/idea retry` retries
one pending item in the original store. An interrupted write reuses its
validated plan and request ID. `/idea discard <ref>` removes a failed intake
by its status reference; it never deletes committed tasks. There are at most
12 pending submissions per session. Keep secrets out of tracked work.

## When the main agent sees a task

In the same session, [Continuous mode](persistent-mode.md) considers one
ready, unclaimed task on an existing continuation. For example:

```text
/persistent continuous 4h Improve the order export workflow. Verify each milestone.
/idea p1 Preserve the filter selection when downloading CSV
```

| Priority | Earliest opportunity |
| --- | --- |
| P0 (explicit) | Next progress checkpoint or verified milestone |
| P1 | Next verified milestone, ahead of normal work |
| P2 | Verified milestone, in Codememory queue order |
| P3 | Manual backlog only |

The hint contains the ID, priority and a bounded `oc pickup` instruction.
The agent checks scope, ownership and dependencies before acting. A hint
isn't a claim. The plugin never starts an execution, refreshes on a timer,
wakes a resting goal or changes the current worktree binding. Normal sessions,
Goal and Monitor use manual pickup. Unoffered tasks remain in Codememory.

## Verify

From the checkout, with `oc`, `tmux`, OpenCode and Python available:

```sh
npm ci --prefix plugin/persistent-v2 --ignore-scripts --no-audit --no-fund
npm --prefix plugin/persistent-v2 run typecheck
npm --prefix plugin/persistent-v2 test
python3 -B plugin/persistent-v2/test/idea_smoke.py
```

The smoke test runs a private server and terminal with two localhost model
fixtures, the real coordinator and a temporary SQLite database. It holds a
Continuous pass open, submits repeated ideas and verifies that only the ready
prerequisite reaches the next pass.
