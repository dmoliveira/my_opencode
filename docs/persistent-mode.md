# Persistent mode for OpenCode V2

**Persistent plugin** · [Enable](#enable) · [Permissions](#session-permissions) · [Steer](#steer-and-track-progress) · [Switch goals](#switch-between-goals) · [Recover](#interruptions-and-recovery)

Use this plugin when a task needs more than one pass or a wait between
checks. [GPT Ultra](#gpt-ultra) and permission controls also work without a running goal.

## Start a run

Use `/persistent` in an idle top-level session. Pick **4h, 12h, 24h, 48h
or 7d**, choose a mode and describe the task. The first pass starts
immediately. The deadline is a wall-clock limit including pauses and rest.
It doesn't set a token or cost budget.

| Mode | Use it for | When a pass finishes |
| --- | --- | --- |
| **Continuous** | Optimization, game development, ongoing improvements | A completed milestone leads to the next useful improvement within scope. |
| **Goal** | A specific deliverable | Finish early once the requested outcome is supported by evidence. |
| **Monitor** | CI, long jobs, external conditions | Rest between checks. Finish when the specified condition is met. |

```text
/persistent continuous 12h Reduce token use on the same benchmark without losing accuracy. Check for regressions after each change.
/persistent goal 4h Fix the failing parser test. Preserve CLI output and run the parser suite.
/persistent monitor 7d every 30m Check CI for PR 42. Report the first failure or green build, then stop.
```

**Continuous** comes first in the picker. The shorthand `/persistent 12h <task>`
and windows saved by older versions use **Goal**. To keep iterating after the
first successful result, put `continuous` **before** the duration. `7 days`
also works. For Monitor, `every 30m` sets a fixed rest after each check
(whole minutes, minimum 5). Without it, the model can request a rest;
the default is 15 minutes.

## Enable

Tested on **OpenCode 2.5.1**. Add the absolute path to `plugin/persistent-v2`
to the `plugins` array of your global or project `opencode.json(c)`. For example,
merge this entry using the path of a checkout you intend to keep:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "plugins": ["/absolute/path/to/my_opencode/plugin/persistent-v2"]
}
```

OpenCode loads the server and terminal parts together. No npm install or
build is needed to use the plugin. The lean profile leaves it off by default.
Update or remove the plugin when goals are idle: a reload pauses goals and
can interrupt active work.

## GPT Ultra

In **Build**, choose an eligible OpenAI model with `/models`, then press
**Ctrl+T** until `ultra` appears. Cycle again to leave Ultra. You can also
select it for one run:

```sh
opencode run --model 'openai/gpt-6.3-astra#ultra' \
  'Use parallel agents to review the parser and the cache independently. Reconcile the findings.'
```

This is an OpenCode adaptation of [Codex Ultra](https://developers.openai.com/codex/models#know-when-to-use-max-or-ultra).
It gives the top-level agent guidance to split substantial independent work,
use the fewest useful workers (up to eight), isolate writers and verify results.
Ask for parallel work explicitly where required. OpenCode's delegation rules,
permissions and project instructions still apply. With no subagent tool, in a
child session or outside Build, only the underlying reasoning preset applies.
Parallel work can use more tokens. For a hard sequential task, choose `max`.

| OpenAI model | Reasoning sent for `#ultra` |
| --- | --- |
| GPT-6.3 Astra, GPT-6.2 Astra and Sol, GPT-6.1 Terra and Sol, GPT-6 Astra | `xhigh` |
| GPT-6 Sol | `max` |

The plugin uses the visible Ultra presets from `codex debug models` (0.177.4)
and [Codex's effort mapping](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/openai_models/reasoning_effort.rs).
It requires an enabled, active OpenAI Responses model with tools and the
matching preset. Fast and Ultrafast entries keep their existing speed tier.
Luna, other providers and unverified aliases get no new variant.
Ultra uses OpenCode workers; it doesn't enable the separate
[Responses Multi-agent beta](https://developers.openai.com/api/docs/guides/tools-multi-agent)
or start a persistent goal.

## Session permissions

To choose once for all projects, type `/permissions global` or select
**Global permissions** in `/permissions`. The choice is saved across restarts
and applies on the next permission check in open and new top-level sessions
that use this plugin on the same OpenCode service. Enable the plugin in your
global config to cover every project.

```text
/permissions global allow
/permissions global deny
/permissions global status
/permissions global default
```

`allow` is another name for **Full access**. `deny` rejects requests that
would otherwise ask you. `global default` clears the saved global choice.
You can also put `global` before any of the modes below.

**A session choice takes priority.** Use `/permissions` or **Ctrl+P → Change
session permissions** for one session. Pick **Default** to follow the global
choice again. `/permissions status` shows which mode applies and the global
setting. The indicator above the prompt marks inherited access with `(global)`.
These controls work with or without a goal and make no model calls.

| Command | Effect on new tool calls in this session |
| --- | --- |
| `/permissions default` | Remove this session's override. Follow the global choice, or OpenCode's rules and client settings if none is set. |
| `/permissions read-only` | Allow inspection with read, glob, grep, web fetch, web search and questions, subject to the usual rules. Block edits, shell, code execution, subagents and other tools. |
| `/permissions auto` | Approve read, glob, grep, edit and shell requests. Leave external-directory, `.env` file read/edit and integration prompts to OpenCode. |
| `/permissions full` | Approve all permission requests, including external directories and integrations. Explicit denials and enforced policies still apply. |
| `/permissions deny` | Reject permission prompts automatically. Actions already allowed by OpenCode can still run. |

For example, choose `/permissions auto` in a coding session, then start
`/persistent goal 12h Fix the flaky tests and verify the suite`. A separate
session can use `/permissions read-only` for research. Auto approves **all**
shell requests that reach it; the file prompt exceptions don't restrict what a
shell command can do. To handle remaining prompts manually, keep OpenCode's
[terminal setting](https://opencode.ai/docs/cli/config/) on **prompt**.

Session overrides survive reloads and same-project worktree moves, including
after a goal stops or expires. The plugin doesn't rewrite agent rules, grant
access to child sessions, answer requests already on screen or interrupt tools
already running.

## Steer and track progress

Use one goal per session. Switch tabs or use `/new` for parallel work;
give concurrent writers [different worktrees](parallel-wt-playbook.md).
When a session moves between worktrees of the same OpenCode project and
workspace, its mode, progress, original deadline and pending wake follow it.
The move doesn't send a new prompt. A paused goal stays paused.
Ordinary follow-ups in the goal session steer that goal and wake it if resting.
If a correction arrives while the plugin is reading the last reply, it
discards the old checkpoint and lets the correction take priority.
Use `/btw` for a side question.
Use the optional [`/idea` plugin](ideas.md) for follow-up work. In Continuous
mode it can offer one ready task at an existing progress or milestone checkpoint.

Above the prompt, the terminal shows the mode, time left, activity and last
update. Deadlines and wake notifications use the terminal's local time zone,
even when connected to a remote server. For example:

```text
∞ Continuous · 12h · active · 8h 42m left · ends 14 Dec at 6:33 am AEDT
Iteration 14 · 9 milestones · Running shell · Last activity 38s ago
```

An iteration counts a pass, including checks or resumes. A Continuous
milestone counts a completion report with a completed tool call in that
pass. It isn't an independent verdict on the quality of the result. Check
the session for measurements, tests, artifacts and remaining gaps. The
indicator also shows waits for permission, user input or background work.

Continuous and Monitor keep the changing iteration number in status.
The plugin sends the same system instructions on each pass of a goal,
including its original deadline and any Monitor interval. In a
[matched cache test](lean-harness.md#persistent-progress-labels) this
helped reuse a large tool result, with mixed timing and token totals.

The countdown runs locally. It disappears when the goal finishes, stops or
expires. A paused goal keeps counting down and highlights `/persistent resume`.
OpenCode's **interrupted** time is the length of the last execution. Check
the **∞** line or `/persistent status` for the goal's own clock.

`/persistent status` also reports separate active native scheduled prompts
targeting this session and their next due time, even if persistence is off.
Those prompts and OpenCode's background jobs can wake a session on their
own. Persistent controls don't create, cancel or reschedule them.

## Switch between goals

Use `/persistent list` or **Ctrl+P → Show persistent goals** to see this
directory's active, resting and paused sessions. Search by session title
and press Enter to switch. The picker shows the time left and next check.
Opening a session doesn't wake it or send a prompt. From Home, use the
command palette to browse without creating a session.

If a second terminal changes a goal or a check runs while the controls are
open, reopen `/persistent` to act on the latest state.

In a resting session, choose **Check now** from `/persistent` or type
`/persistent wake`. This uses one immediate check in place of the scheduled
wake. The original deadline still applies.

| Command | Effect in this session |
| --- | --- |
| `/persistent` | Pick a duration and mode or manage the current goal. |
| `/persistent list` | Find and open a goal in this directory. |
| `/persistent status` | Show activity or pause reason, next check, deadline and separate schedules. |
| `/persistent wake` | End a rest and check now. |
| `/persistent pause` | Cancel the wake, request interruption of active work, and keep the deadline. |
| `/persistent resume` | Continue a paused goal immediately, within the original window. |
| `/persistent stop` | Clear the window and request interruption of active work. |

Starting, waking and resuming send a model prompt using the session's model,
agent and selected permissions.

## Interruptions and recovery

- **Pause, Stop and expiry** cancel pending prompt preparation and request a
  native session interrupt for active work. An interrupt cannot undo work
  already dispatched or stop an independent process.
- **Sleep** counts against the deadline. Keep the machine awake for on-time
  checks. While a goal is running, the plugin reconciles its timers against
  the wall clock at least once a minute when the server can run. After sleep,
  it makes at most one overdue check and skips it if the goal expired.
  These timer checks do not call the model.
- **Plugin update, reload or restart** pauses automatic work. Use `/persistent list` to
  find the paused goal, review the last reply, then use `/persistent resume`
  in that session before the original deadline.
- **Moving outside the project or workspace**, archiving, deleting or staging
  a revert ends persistence. The shared `global` project for non-repository
  directories doesn't qualify for a worktree transfer.

## How it works

[Codex Persistent mode](https://developers.openai.com/codex/long-running-work)
can iterate in one turn, accept steering and rest until another check is due.
This plugin implements those behaviors with OpenCode's
[server plugin API](https://opencode.ai/docs/build/plugins/server/) and the
experimental `experimental.idle` hook in `@opencode/plugin` 2.5.1. The hook
is in the SDK types and isn't yet documented in the server guide.
OpenCode 2.5.1's Responses provider doesn't expose the combination of a
hosted `clock` tool and `reasoning.experimental.persistent.deadline` required
by [native Astra persistent reasoning](https://developers.openai.com/api/docs/guides/persistent-reasoning).
The plugin manages the timer for all five durations and uses the session's
selected model.

The model reports progress and ends a successful reply with a checkpoint:

- `[persistent:continue]` requests the next step in the same execution.
  Monitor rests first. The plugin defers to the session's own running
  background work. When a background shell wakes the session, its zero-exit
  result counts as tool evidence if OpenCode can match it to the shell call
  in this pass. If automatic compaction removes a tool result, the plugin
  checks its step ID against a successful tool event. For a background
  shell, the call and job IDs must also match. The plugin keeps IDs for
  up to 64 recent launches and 64 compacted shell calls in memory. Summary
  text alone never counts. A new user instruction or goal prompt starts a
  fresh pass.
- `[persistent:wait 15m]` schedules one wake (minimum 5 minutes). No model
  calls are made by the plugin during rest. The next check uses tokens.
  If it would reach or exceed the deadline, no further check is scheduled.
- `[persistent:done]` requires a report. Goal and Monitor accept a completed
  tool in the current pass or an `Evidence: <check and result>` line. Without
  either, the plugin requests one review, then pauses if still unsupported.
  Monitor waits for the next check before that review.
- In **Continuous**, `done` means a milestone. Both `done` and `continue`
  request another pass. Without a completed tool, the plugin asks for
  verification, rests 15 minutes after a second unsupported report, and
  pauses after a third. If no useful in-scope work remains, the model is
  instructed to explain why and block.
- `[persistent:stop]` acknowledges a user's stop request and ends the goal.
  `[persistent:blocked]` pauses it for input. Both take effect even while
  background jobs are running. A later job result can wake OpenCode, but
  it won't restart the goal.

Once background work finishes, a missing or malformed checkpoint pauses
automatic work. Repeated progress reports or more than eight immediate
continuations in a minute also pause it.

Model support for those instructions affects how reliably a goal continues.
Execution failure, interruption or a rejected permission pauses the goal.
If the connection to session events fails, automatic work pauses. Use
`/reload` before resuming.
Plugin storage holds the mode, timing, directory, progress counters and
pause reason. The goal, steering and checkpoint text stay in the session.
The plugin asks OpenCode to preserve the goal and corrections during compaction.

## Verify locally

From the repo root with Node, Bun, Python 3.11+, OpenCode 2.5.1 and tmux:

```sh
npm ci --prefix plugin/persistent-v2 --ignore-scripts --no-audit --no-fund
npm --prefix plugin/persistent-v2 run typecheck
npm --prefix plugin/persistent-v2 test
npm --prefix plugin/persistent-v2 run test:live -- --tui
npm --prefix plugin/persistent-v2 run test:live -- --parallel --tui
npm --prefix plugin/persistent-v2 run test:live -- --worktree
npm --prefix plugin/persistent-v2 run test:live -- --permissions
npm --prefix plugin/persistent-v2 run test:live -- --ultra
npm --prefix plugin/persistent-v2 run test:live -- --recovery
npm --prefix plugin/persistent-v2 run test:live -- --accelerated
```

The tests advance a simulated clock through all five deadlines. The smoke
test starts a private server with temporary data and a localhost model.
It selects 24 hours and Goal in the terminal, checks same-session continuation
and early completion, then checks Monitor through rest, pause and resume.
Omit `--tui` to drive the initial command over the API without tmux.
The parallel run switches from an active session to a resting one and uses
**Check now**. It then reloads with the terminal open and verifies the pause
indicator, preserved deadlines and interruption of only the in-flight session.
The worktree run executes a local shell fixture, checks that Continuous
advances after `done`, moves the session mid-request, then verifies a single
wake, a visible blocker and an independent native schedule.
The permissions run checks the picker and palette, shell and external-directory
approvals, explicit denials, a switch to Read-only mid-request and restoration
of the original prompt. It then checks global inheritance after a restart,
live updates across projects and rejection of a stale picker selection.
The Ultra run checks the actual requests for both reasoning presets, ordinary
Max and a project-defined `ultra` against a local Responses endpoint.
The recovery run holds an incoming prompt while Stop cancels it, steers a
resting goal, restarts the private server, and verifies the original deadline
and explicit resume after an incomplete reply.
The accelerated run injects a 6,000× clock in the temporary plugin copy
to test an automatic wake and interruption of an in-flight model request.
