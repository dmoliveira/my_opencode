# Codememory Conventions

Use these defaults only for explicitly tracked work. Ordinary tasks use worktree Markdown.

## Design goal

Keep Codememory usage consistent, durable, and easy to revise later.
The repo should use a small set of memorable rules instead of many one-off habits.

## Scope key

- default repo `scope_key`: the GitHub repo slug
- recommended value for this repo: `dmoliveira/my_opencode`
- keep worktree and branch variation inside the same repo scope unless a future repo-specific reason requires a split
- prefer a tracked `.codememory/config.sqlite.yaml` fallback with `defaults.scope_key: dmoliveira/my_opencode` so fresh worktrees pick up the repo scope and SQLite backend automatically; reserve local `.codememory/config.yaml` for machine-local overrides when needed

## Tracker split

- Codememory: internal execution state, handoffs, resumable context, durable learnings
- GitHub: issue/PR lifecycle, review, checks, merge state
- `docs/plan/...`: long-form narrative plans, specs, and historical planning artifacts

## Labels

Use short stable labels when they materially help retrieval.

Recommended repo labels:

- `docs`
- `workflow`
- `planning`
- `orchestration`
- `validation`
- `infra`
- `release`
- `agents`

Add narrower labels only when they improve queueing or retrieval enough to justify the extra taxonomy.

## Entity usage rules

### Epic

Use an `epic` for a multi-task outcome such as:

- a larger feature area
- a coordinated docs or workflow initiative
- a multi-step repo migration

Do not create an epic for a one-off small task.

### Task

Use a `task` for one actionable slice that an AI can implement or advance in one focused execution loop.

Attach each tracked slice to one task.

### Session

Use one active `session` per active worktree path.

The session is the execution shell around the active task.
It should reflect real worktree reality, not an abstract plan.

### Memory

Use `memory` only for durable knowledge that should survive context loss.

Common `memory.kind` usage in this repo:

- `decision`: execution or architecture choice
- `constraint`: boundary the AI must respect
- `assumption`: current working assumption that may matter later
- `convention`: recurring repo rule worth reuse
- `idea`: future improvement or enhancement
- `issue`: durable blocker, bug, or execution problem
- `learning`: lesson from completed work
- `note`: small durable fact that does not fit the stronger categories

### Doc

Use `doc` for:

- repo markdown files
- local reference files
- remote URLs
- design notes
- runbooks

Use a linked doc when the information is too large or too structured for a short memory entry.

## What MUST be captured

Capture in Codememory when any of these are created or discovered:

- new epic or task to execute later
- durable blocker affecting execution
- decision that changes future implementation or review
- user preference that should guide later work
- assumption or convention likely to matter on resume
- useful handoff context for another AI

## What SHOULD stay out of Codememory

Avoid writing:

- trivial transient observations
- minute-by-minute progress logs
- duplicate copies of PR descriptions when GitHub already holds them
- large narrative documents that belong in markdown files

Capture the durable summary in Codememory and link the richer doc when needed.

## Human-to-AI handoff patterns

Prefer single-command intake first:

- new task: `oc add task ...`
- new epic: `oc add epic ...`
- idea: `oc report improvement ...`
- problem: `oc report error ...`
- durable rule: `oc add memory ...`
- richer brief or runbook: `oc add doc ...`

Humans do not need to prepare large YAML files for normal repo usage.
Batch imports can remain an optimization for later.

## AI-to-AI handoff patterns

Before stopping, the active AI should ensure:

- the active task exists and is accurate
- the active session reflects the current worktree state
- durable blockers or decisions are stored in Codememory
- any important markdown docs are linked as Codememory docs

For tracked work, use the [single-read recovery flow](codememory-workflow.md) before reading broad history.

## Change management

To update or disable Codememory later with minimal effort:

- keep optional tracking out of shared `AGENTS.md`
- keep command detail in `docs/codememory-workflow.md`
- keep taxonomy detail in this file
- avoid scattering Codememory requirements across unrelated docs unless they are only short references

## SQLite operations

The tracked fallback uses SQLite with `max_connections: 1`. Linked worktrees use the primary checkout's store by default; session bindings still use the invoking path. A local `.codememory/config.yaml` or explicit `--config` can select another store. Independent clones have independent stores. Check `oc config --format json` before moving data or cleaning up an old checkout.

## Multi-worktree synchronization

If a worktree already has a separate SQLite file, select the intended config explicitly. Preserve both graphs until any needed export/import is verified. Never copy a live SQLite file or migrate a store just to resolve a routing error.

## Task-graph export and import

Use `oc batch export` to create a portable task-graph artifact and `oc batch import` only into an intended target scope after inspecting the artifact. Run `oc plan doctor` before and after import. Prefer imports into an inactive worktree and preserve the source graph until the destination is verified.

## Durable graph backup

Back up Codememory through a verified `oc batch export`, not a raw copy of an active SQLite file. Store the artifact with owner-only permissions, checksum it, and test import into a disposable target before relying on it for recovery. Keep a backup before large task-graph migrations or worktree cleanup.
