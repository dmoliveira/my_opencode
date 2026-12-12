# Operator Playbook

These examples assume the optional [V1 commands](command-handbook.md),
specialists and gateway hooks they use are enabled. For the default `build`
workflow, see the [quickstart](quickstart.md). V2 does not run the V1 guards.

## Worktree-first rule

- Start every implementation task in a dedicated git worktree branch created from the current root branch.
- Keep the main project folder on `main`; use it for sync/inspection, not for task edits.
- Never `git checkout` or `git switch` the main project folder onto a task branch.
- The primary project folder on protected branches (`main`, `master`) is edit-blocked by default, and bash there is limited to inspection, validation, safe sync/recovery/cleanup commands, and bootstrap-safe repo wiring such as `date`, `git fetch`, `git fetch --all --prune --quiet`, `git pull --rebase`, `git pull --rebase --autostash`, `git pull --rebase origin main`, `git merge --no-edit <branch>`, `git merge --ff-only <branch>`, `git remote -v|get-url|add|set-url`, `git push -u origin main`, `git worktree add ...`, `git worktree remove ...`, `git branch -d ...`, `git stash push|list|show`, `gh auth status`, `gh pr view|checks`, `gh repo view|create|edit`, `gh api user`, exact non-interactive npm bootstrap forms (`npm install --yes`, `npm ci --yes` with only `--no-audit|--no-fund|--silent|--ignore-scripts`, and `npm init -y`), and `oc current|next|queue|add task|add session|resume|done|end-session` (including scoped/format arguments).
- Run those already-allowed commands directly from protected `main`; do not wrap them with `python3 scripts/worktree_helper_command.py maintenance`, which is only for commands that the guard actually reroutes.
- When the helper receives an already-allowed command, it returns `NOT_EXECUTED` with mode `direct_guidance` and exit code `3`; that report is guidance, not evidence that the command ran.
- Linked worktrees are the normal place for task edits; a linked worktree is only blocked when that worktree itself is on a protected branch.
- Use `docs/parallel-wt-playbook.md` as the checklist before delegating or editing.

## Choose the right surface

- Use `/delivery` for issue ownership, workflow execution, and closeout.
- Use `/workflow` only when you need direct engine validation, resume, or template control beneath `/delivery`.
- Use `/autopilot` for open-ended autonomous execution that is not centered on a workflow file.
- Use `/autoflow` for deterministic execution of a plan artifact; treat legacy `/start-work` references as backend history, not the recommended surface.

## When parallel work is requested

- Start with read-only fan-out when discovery, sequencing, or ambiguity is the main unknown.
- Use `explore` for codebase mapping, `strategic-planner` for sequencing, `ambiguity-analyst` when acceptance criteria or assumptions are still fuzzy, and `experience-designer` for browser-first UX/UI audits or polish passes.
- Fan back in to one writer for implementation by default.
- Only open parallel writer lanes when reservations are explicit and the target paths are disjoint.
- Finish with `verifier`, then `reviewer`; add `experience-designer` before those gates when product experience quality needs a dedicated pass, and add `plan-critic` when plan feasibility or missing gates is the main risk.

Canonical command mental model:

- `/autopilot` and `/autoflow` are orchestration siblings over the same shared task-graph surface.
- `/autopilot` is the open-ended objective runner.
- `/autoflow` is the deterministic plan-file runner.

For a reusable external delivery-policy reference, search your local `agents.md` clone first when available, then use the public `agents.md` playbook docs (`AGENTS.md`, `docs/index.md`, `docs/validation-policy.md`) when you need canonical shareable links.

Gateway runtime tuning is layered: `~/.config/opencode/my_opencode/gateway-core.config.json` provides global defaults, the active project `.opencode/gateway-core.config.json` overrides them, and explicit plugin options apply last. `MY_OPENCODE_GATEWAY_CONFIG_PATH` deliberately replaces the automatic sidecar layers. Arrays replace lower-layer values, nested objects merge, and a malformed layer clears itself and lower-precedence sidecar state before any later valid override is applied. The opt-in `codememoryMilestoneBridge` records compact delegation, validation, PR, and merge milestones through `oc event noted`; it never creates tasks/sessions or changes task status, and it fails open when Codememory is unavailable.

### Durable intent ingress

`intentIngressOutbox` is disabled by default. Enable metadata-only capture in a
gateway sidecar, then restart OpenCode:

```json
{
  "intentIngressOutbox": {
    "enabled": true,
    "captureContent": false
  }
}
```

The default state directory is
`~/.config/opencode/my_opencode/runtime/intent-coordinator`. Metadata mode
stores source IDs, project and content digests, character count, and timestamp,
but not the raw prompt. Set `captureContent` only when a bounded, configured
secret-redacted preview is needed. Defaults are 65,536 input characters, 1,000
preview characters, 16 KiB per envelope, and 1,000 pending entries. Capacity is
soft and global to the state directory: new identities are dropped when full,
while duplicate identities can still be recognized. Disabling the hook stops
new capture but does not delete existing pending envelopes.

## Flow 1: Claim -> Deliver -> Close

```text
git worktree add ../my_opencode-wt-<task> -b feat/<task> HEAD
/workflow template init ship --json
/delivery start --issue issue-900 --role coder --workflow <workflow.json> --execute --json
/delivery status --json
/delivery close --issue issue-900 --json
```

Use this when one owner should complete the work end-to-end.

## Flow 2: Claim -> Handoff -> Accept

```text
/claims claim issue-901 --by agent:orchestrator --json
/claims handoff issue-901 --to human:alex --json
/claims accept-handoff issue-901 --json
```

Use this when ownership transfers between humans/agents.

## Flow 3: Workflow Reliability Loop

```text
/workflow validate --file <workflow.json> --json
/workflow run --file <workflow.json> --execute --json
/workflow resume --run-id wf-YYYYmmddHHMMSS --execute --json
```

Use this when a workflow fails and you need deterministic resume from the last failed step.

## Flow 4: Open-ended autonomous execution

```text
/autopilot go --goal "finish current objective" --json
/continuation-stop --reason "manual checkpoint" --json
```

Use this when the task is not driven by a workflow file and you want one autonomous loop with guardrails.

## Flow 5: Plan artifact execution

```text
/autoflow start <plan.md> --json
/autoflow status --json
/autoflow report --json
```

Use this when work is already captured as a plan file and you want deterministic execution and resume behavior.

## Flow 6: Reconciliation and Hygiene

`/doctor`, `/doctor status`, and `/doctor run` access the background job store
and its lock. Do not run them on live state that must be preserved; see the
safety hold in `docs/command-handbook.md`.

```text
/daemon tick --claims-hours 24 --json
/claims expire-stale --hours 48 --apply --json
```

Use this to keep stale claims and runtime state from drifting.

## Flow 7: Shared-memory retention

```text
/memory-lifecycle export --path <private-export.json> --json
/memory-lifecycle import --path <verified-export.json> --conflict skip --json
/memory-lifecycle cleanup --older-days 30 --scope repo --dry-run --json
/memory-lifecycle cleanup --older-days 30 --scope repo --json
/memory-lifecycle restore --id <memory-id> --json
```

Import validates the full export before opening or changing the store, publishes the pre-import export atomically, then holds one writer transaction for all row writes. Responses include `transaction_outcome`, `commit_attempted`, and `backup_path`; use the backup path when the outcome is unknown. Use `--conflict skip` to retain existing source-backed or ID-only records; omit it for overwrite behavior. Use the same validated scope and exact namespace for preview and apply. Candidate samples contain local IDs and are not share-safe. Cleanup/compression soft-archive in one transaction and never create an automatic export; restore one ID explicitly, or import the verified pre-operation export for full rollback. If `transaction_outcome` is `unknown`, do not retry blindly: inspect and export current state first because the commit may already be durable.

## Incident Checklist

`/agent-pool health` invokes background status; `/doctor`, `/doctor status`,
and `/doctor run` include a background check. Avoid them on live state that
must be preserved; rejecting an observed unsafe lock does not make the rest of
the store access safe. Some swarm lane operations can also read untrusted job
records.

```text
/delivery status --json
/workflow status --json
/claims status --json
/daemon summary --json
```

If an operation fails repeatedly:

1. capture failing command output in JSON
2. use a targeted diagnostic that does not access the live background store
3. review its proposed fix before applying any changes
4. re-run the failing command only when it is safe

For a reusable reliability/E2E validation plan that connects hooks, slash commands, tmux/bg flows, session handoff, and SQLite investigation, use `docs/plan/opencode-reliability-review-runbook.md`.
