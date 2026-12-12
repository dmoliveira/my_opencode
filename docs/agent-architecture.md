# Agent Architecture

This document describes the optional V1 specialist pack. The default install
uses the built-in `build` agent without a delegation workflow.

## Inventory

| Agent | Mode | Can Edit | Cost Tier | Default Category | Primary Use |
| --- | --- | --- | --- | --- | --- |
| `build` | primary | yes | cheap | `balanced` | direct implementation for clear, scoped work |
| `orchestrator` | primary | yes | expensive | `balanced` | end-to-end multi-step execution |
| `tasker` | primary | contract-only | cheap | `writing` | Codememory-backed planning capture without implementation |
| `explore` | subagent | no | free | `quick` | internal codebase discovery |
| `librarian` | subagent | no | cheap | `balanced` | external docs/upstream lookup |
| `oracle` | subagent | no | expensive | `critical` | architecture/risk advisory |
| `verifier` | subagent | no | cheap | `quick` | test/lint/build diagnostics |
| `reviewer` | subagent | no | expensive | `critical` | final quality/risk review |
| `release-scribe` | subagent | no | cheap | `quick` | PR/changelog/release drafting |
| `experience-designer` | subagent | no | cheap | `visual` | browser-first UX/UI audit and polish guidance |
| `strategic-planner` | subagent | no | cheap | `deep` | sequencing and milestone planning |
| `ambiguity-analyst` | subagent | no | cheap | `deep` | assumptions/unknowns analysis |
| `plan-critic` | subagent | no | expensive | `critical` | feasibility and testability critique |

Metadata source of truth: `agent/specs/*.json`.

## Modes

- `primary`: user-facing lead agent; capabilities depend on its tool surface, so some primaries execute code while others stay planning-focused by contract.
- `subagent`: read-only specialist used for focused discovery/research/review/verification.

## Execution Workflow

1. Select lead agent (`tasker` for planning capture, `orchestrator` for complex execution).
2. Set routing category by effort (`quick|balanced|deep|critical|visual|writing`).
3. Either capture/update planning artifacts only (`tasker`) or delegate focused subagents for execution work (`orchestrator`).
4. Implement and validate in small increments when the selected primary is an execution agent.
5. Run verifier + reviewer gates before completion for implementation work.
6. Produce release communication artifacts when needed.

Task-graph-aware default:

- fan out read-only discovery and planning first
- fan back in to one writer for implementation by default
- use the shared task graph to inspect ready lanes, blocked reasons, and resumable work before opening more execution paths

## Delegation Guidance

- Discovery unknowns: `explore`
- External behavior uncertainty: `librarian`
- Hard architecture/debug tradeoffs: `oracle`
- Check execution/failure triage: `verifier`
- Final correctness/safety pass: `reviewer`
- Release text and summaries: `release-scribe`
- Browser-first UX/UI review and polish guidance: `experience-designer`
- Planning and sequence design: `strategic-planner`
- Assumption and ambiguity surfacing: `ambiguity-analyst`
- Plan risk and missing gates: `plan-critic`

## Delegation Context Contract

- Keep task `description` caller-authored, concise, and suitable for a child-session title. Gateway routing, tool, session, worktree, trace, retry, and policy context belongs in `prompt` or structured delegation metadata, never duplicated into `description`.
- Treat gateway header names as reserved. When legacy generated headers are found in a description, remove them before routing and preserve the remaining caller text.
- The prompt trace is authoritative when prompt and description carry conflicting legacy trace IDs. Migrate a description-only trace into the prompt and structured metadata.
- Upsert generated prompt lines and focus blocks by stable header identity so rerouting or changed failure statistics replace stale context instead of accumulating copies.
- Keep stable role/routing/focus guidance ahead of volatile session, worktree, and trace values to maximize provider prefix-cache reuse.

## Tasker Planning Protocol

Tasker can collect bounded read-only research before persisting a scoped graph.
Its mandatory gateway binds the backend working directory and artifact
provenance, verifies native inspection/revision evidence, and consumes mutation
proofs. Lifecycle transitions remain execution-agent work. The exact contract,
reconciliation decisions and runtime validation are in
[`docs/specs/tasker-planning-protocol.md`](specs/tasker-planning-protocol.md).

## Tool Restriction Contract

Read-only agents must keep write/edit disabled and must not be granted escalation via delegation loops.
Canonical contract and per-agent deny lists: `docs/agent-tool-restrictions.md`.

## Handoff Contract

- The gateway adds one compact, idempotent reminder to delegated prompts: return findings, evidence, confidence, affected paths, next action, and validation; omit the child transcript.
- This is best-effort guidance for context and token control, not a schema parser. Specialists keep role-specific deliverables while using the shared fields when applicable.

Structured Tasker research packets are immutable. They retain only an inert
native trace header and the gateway-controlled read-only boundary; optional
routing and focus hints do not rewrite the explicit role or packet.

## Model Routing Contract

Model allocation and fallback policy is documented in `docs/model-allocation-policy.md`.
