# Async ideas for OpenCode V2

Send a self-contained request from the session you're working in:

```text
/idea Add CSV download to the orders page, including the active filters
/idea p1 Investigate why the build cache misses after a worktree move
/idea p0 Fix the import regression blocking today's release
/idea p3 Consider a compact layout for narrow terminals
/idea status
/tasks session
```

The terminal confirms capture, then shows created or matched task IDs. You
can keep typing while GPT-6 Luna plans. Use `/btw` instead for an immediate
answer about the chat. `/idea` turns questions into investigation tasks.
The command accepts plain text up to 2,000 characters; include the relevant
names and constraints because Luna doesn't see the conversation or files.

## Enable

Use OpenCode 2.5.1, Python 3.11+ with SQLite and the standalone `oc` CLI.
Submitting new ideas also needs **GPT-6 Luna** in `/models`. By default the
plugin uses an existing [project SQLite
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

## Browse tasks

In an active OpenCode terminal session, type `/tasks` or choose **Browse
Codememory tasks** in the palette. The same plugin provides both commands.
The browser works while the agent is busy and in read-only mode. It never
submits a prompt or sends task text to a model.

| Command | Shows |
| --- | --- |
| `/tasks` or `/tasks repo` | Open in the configured repo, running and blocked first |
| `/tasks closed` | Done, failed and canceled, newest closures first |
| `/tasks session all` | Open and closed work recorded for this OpenCode session |
| `/tasks ses_… p1` | Open P1 work for a specific OpenCode session (use its full ID) |
| `/tasks session_42 done` | Completed work linked to a Codememory session |
| `/tasks --scope owner/repo blocked` | Blocked work in another scope **in the same store** |
| `/tasks all --find export` | Literal text in task IDs, titles, summaries or goals across pages |
| `/tasks help` · `/tasks log` | Quick reference · recent read failures |

Combine one status (`open`, `closed`, `all`, `doing`/`running`, `blocked`,
`not-started`, `done`, `failed`, `canceled`), a session and a priority
(`p0`–`p3`). Put `--find` last. Type inside the list to narrow the current
page locally. Select **Next page** or **Previous page** for more than 200
matches. **Ctrl+F** cycles open → closed → all, **Ctrl+R** reads again,
**Enter** shows details, and **Esc** goes back.

Rows show the ID, priority, status, title, short summary (or goal), local
opening and closing times and elapsed time. **Run** counts from the recorded
start for `doing`; other rows show age from creation to now or to closure.
Details include full dates, lifetime and time since start when available.
These are wall-clock intervals, including pauses. A missing close time is
`unknown`; a closed task never keeps counting.

OpenCode session filters use `/idea` IDs (including matches), exact IDs
in `oc event noted` task notes and `opencode` session titles. Codememory
session filters use active claims, last task, file-change links and those
notes. `oc done` can drop a claim before `oc end-session`. Old tasks without
surviving evidence, including offers consumed before this update, can still
be found with `/tasks all`. For hand-tracked work, record the relevant IDs
in a task note when linking the work.

### Read failures

Use **Retry** after fixing the reported problem. `/tasks log` works even
when `oc` is missing. It keeps the last six UTC timestamps and diagnoses for
this directory in plugin storage, without search terms, task text, paths,
config or raw process output. Verify the service's `ocPath` and `pythonPath`,
session read access and file permissions. For config or schema failures,
check `oc config --doctor` in the intended checkout.

The browser uses `oc config --format json` to locate the existing store.
`oc` 0.3.1 omits timestamps from `list task`, so the plugin checks session
read permission and runs a bounded, read-only SQLite query per page. Closure
comes from `done_at` or the matching terminal event. No initialization,
migration or periodic refresh occurs, even with `autoInit` enabled.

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
- After success, only task ID pointers remain for handoff and `/tasks session`.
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
prerequisite reaches the next pass. It then checks the task list, session
filter, timing details, missing `oc`, retry and log without another model call.
