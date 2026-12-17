# OpenCode V2 ideas, tasks and Codememory sidebar

[Enable](#enable) · [First use](#first-use) · [Check progress](#check-progress) · [Sidebar](#codememory-sidebar) · [Browse tasks](#browse-tasks) · [Recovery](#failures-and-recovery)

The optional [idea plugin](../plugin/persistent-v2/idea/README.md) turns
`/idea` requests into Codememory tasks while you work. Use `/tasks` to
browse without a model call. For an immediate answer about this chat,
use [`/btw`](quickstart.md#side-questions).

## Capture an idea

Send one self-contained request from the session you’re working in:

```text
/idea Add CSV download to the orders page, including the active filters
/idea p1 Investigate why the build cache misses after a worktree move
/idea p0 Fix the import regression blocking today's release
/idea p3 Consider a compact layout for narrow terminals
```

The terminal confirms capture, then shows created or matched task IDs. You
can keep typing while GPT-6 Luna plans. Questions become investigation tasks.
The command accepts plain text up to 2,000 characters; include the relevant
names and constraints because Luna doesn't see the conversation or files.
New work defaults to **P2**. Use `p3` explicitly to keep it in the manual
backlog. Matching a task preserves its existing priority and status.

## Check progress

| Command | What happens |
| --- | --- |
| `/idea pending` | Browse open repo ideas, this session's matches and any intake still processing or needing retry |
| `/idea status` | Quick summary of intake and the next ranked idea linked to this session |
| `/idea pickup` | Ask the agent to take one ready, unoffered idea linked to this idle session, including P3 |
| `/idea pickup task_123` | Choose a ready idea by ID, including an older repo idea or a previous offer |
| `/idea retry` or `/idea retry <ref>` | Retry one saved intake in its original store |
| `/tasks log` | Inspect recent failures, even if `oc` is missing |

In **pending**, each task shows its Codememory status. For idle work, look
for a dependency, gate, claim, manual backlog, or the next eligible Continuous
checkpoint. **Offered · not started** means the session received a prompt or
checkpoint hint, but Codememory still says `not-started`. Use the ID to offer
it again if needed. **Enter** shows details, **Ctrl+R** refreshes and **Ctrl+F**
cycles open, closed and all. Viewing the list never calls a model.

## Codememory sidebar

The right sidebar shows repo-wide totals. Click **▼ Codememory** to fold it
like MCP, or choose **Toggle Codememory details** from **Ctrl+P**. The fold
stays local to this terminal. Click **/tasks** or **/idea pending** below the
counts to open the corresponding list.

```text
▼ Codememory            Tasks   Ideas
● Doing                     2       1
○ Idle                      8       3
! Blocked                   1       ·
✓ Done                     32       6
  /tasks  ·  /idea pending
```

Folded, the same counts read `▶ Codememory    11 open · 4 ideas`. Open
includes Doing, Idle and Blocked. A pending retry or active intake takes the
place of the idea count when folded.

**Tasks** includes all tasks in the configured scope. **Ideas** counts the
subset labeled `idea`, once per task, even if a single submission produced
multiple tasks. Matches without that label still appear in `/idea pending`
in their originating session. **Idle** means `not-started`, including tasks
waiting on dependencies. A faint `·` means zero. Blocked, failed and canceled
appear only when nonzero. **Intake** shows processing and retry counts for
the current session only when there is unfinished intake.

The sidebar uses one read-only aggregate, even for large repos. It refreshes
on session changes, idea notices, task browsing, tracked `oc` shell calls,
session idle and reconnect. After external changes, open `/tasks` or refresh
the list. No polling or model calls. It stays hidden without a configured
store and reports **Unavailable** on read errors instead of displaying zeros.
All commands work with the sidebar hidden.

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
| `/tasks ideas idle` | Ideas still marked `not-started`, including manual backlog |
| `/tasks ideas done` | Completed tasks with the `idea` label |
| `/tasks session all` | Open and closed work recorded for this OpenCode session |
| `/tasks ses_… p1` | Open P1 work for a specific OpenCode session (use its full ID) |
| `/tasks session_42 done` | Completed work linked to a Codememory session |
| `/tasks --scope owner/repo blocked` | Blocked work in another scope **in the same store** |
| `/tasks all --find export` | Literal text in task IDs, titles, summaries or goals across pages |
| `/tasks help` · `/tasks log` | Quick reference · recent read, intake and delivery failures |

Combine one status (`open`, `closed`, `all`, `doing`/`running`, `blocked`,
`not-started`/`idle`, `done`, `failed`, `canceled`), a session and a priority
(`p0`–`p3`). Put `--find` last. Type inside the list to narrow the current
page locally. Select **Next page** or **Previous page** for more than 200
matches. **Ctrl+F** cycles open → closed → all, **Ctrl+R** reads again,
**Enter** shows details, and **Esc** goes back.

Rows show the status, priority, ID, title, short summary (or goal), local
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

### Failures and recovery

Use **Retry** after fixing the reported problem. `/tasks log` works even
when `oc` is missing. It keeps up to six UTC timestamps and diagnoses for
this directory in plugin storage, without search terms, task text, paths,
config or raw process output. Verify the service's `ocPath` and `pythonPath`,
session read access and file permissions. For config or schema failures,
check `oc config --doctor` in the intended checkout.

If a SQLite writer interrupts an `/idea` queue or duplicate check, the plugin
can retry that read once within the original deadline. It checks that the
config and database still point to the same files. This retry never submits
a plan or calls the model.

- **Not captured:** fix the reported problem and resend the idea.
- **Saved for retry:** `/idea pending` shows the reference. Retry that entry
  with `/idea retry <ref>`. No need to retype the request.
- **Pickup not confirmed:** check the session before retrying by task ID.
  An unavailable tracker at a checkpoint leaves the offer for a later pass.
- **Could not save the offer:** the plugin confirmed that the automatic hint
  had no delivery receipt. It kept the idea for a later checkpoint.
- **Could not record delivery:** the session may already have the hint or
  prompt. Check the session before retrying. If the receipt is unreadable,
  the same hint can appear again.

For every page and sidebar refresh, the plugin locates the store with
`oc config --format json` and checks the session's read permission.
`oc` 0.3.1 omits timestamps from `list task`, so a short-lived Python reader
opens a fresh, read-only SQLite snapshot. It uses only the standard library
and skips Python site initialization. Closure comes from `done_at` or the
matching terminal event. Browsing never initializes or migrates a store,
even with `autoInit` enabled.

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
  Among the first 200 ranked open tasks, an exact title match (ignoring
  case) also reuses the task directly. Otherwise, `/idea` gives more
  weight to words that distinguish a task from others in the queue.
  If there's room and exactly one other title matches on two distinct
  words through simple `-s` or `-ing` variations, Luna sees it too.
  Luna decides which of the suggested titles cover the requested work.
  A conflicting title rejects the batch rather than partly writing it.
- After success, only task ID pointers remain for handoff and `/tasks session`.
  Use `/pickup task_123` for details, `/pickup next` to review the project
  queue, or `oc queue --label idea` to browse newly created ideas.

An interrupted write reuses its validated plan and request ID, including the
original priority on plans prepared before the P2 default. `/idea discard <ref>`
removes only a failed intake; it never deletes committed tasks. There are at
most 12 pending submissions per session. Keep secrets out of tracked work.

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
| P2 (default) | Verified milestone, in Codememory queue order |
| P3 | Manual backlog only |

The hint contains the ID, priority and a bounded `oc pickup` instruction.
The agent checks scope, ownership and dependencies before acting. A hint
isn't a claim. Automatic handoff never starts an execution, wakes a resting
goal or changes the current worktree binding. Normal sessions, Goal and
Monitor use manual pickup. Unoffered tasks remain in Codememory.

**Waiting · Read-only** means the session cannot run `oc pickup`. The idea
stays pending for a later eligible checkpoint. A session's
[permission mode](persistent-mode.md#session-permissions) overrides the global choice.

Automatic offers also wait if `shell` is missing from the model's tools.
Load the idea plugin after any plugins that filter tools: OpenCode runs
context hooks in plugin order.

**Explicit pickup starts a main-agent turn.** Use it when the session is idle
and no goal is active or resting. The command checks write and read access,
rechecks the ranked queue and sends an ID-based prompt. It never sends the
stored title or goal as instructions. A named task must be a repo idea or a
match associated with this session. Named pickup checks the task's offer and
receipt directly. If the first 200 ranked open tasks omit a needed ID and
the queue has more rows, the plugin also checks up to 200 labeled ideas.
Outside that window, the browser still lists tasks but cannot confirm
readiness for pickup.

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
prerequisite reaches the next pass. It checks the sidebar, pending reasons,
session filter, timings, missing `oc`, retry and log without another model
call, then confirms that explicitly picking up a P3 starts one turn.
