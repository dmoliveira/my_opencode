# Docs Index

Start with the [quickstart](quickstart.md) for the built-in `build` workflow.
Use the guides below as needed.

## Core workflow

- `../AGENTS.md`: project instructions
- `parallel-wt-playbook.md`: worktree setup, cleanup and optional parallel work
- `github-cli.md`: automation-safe `gh` patterns used in this repo
- `validation-policy.md`: validation-definition gate, key-gate validation, and review budget
- `iterative-testing-workflow.md`: optional live-state and sandbox testing guidance
- `concise-communication-workflow.md`: optional concise/terse communication guidance
- `tooling-quick-ref.md`: quick commands and local reference map
- [Lean harness measurements](lean-harness.md): matched tasks, plugin overhead and validation

## Optional workflows

- [Persistent mode](persistent-mode.md): Continuous, Goal and Monitor modes and per-session permissions in OpenCode V2
- [Codememory sidebar and ideas](ideas.md): `/idea pending`, task browsing with `/tasks`, pickup and recovery in OpenCode V2
- [Codememory workflow](codememory-workflow.md): task/session tracking and handoffs
- `codememory-conventions.md`: repo-specific Codememory scope and capture rules
- `agents-playbook.md`: V1 specialist pack
- `orchestration-advanced.md`: advanced sequencing, concurrency, and pressure-mode controls
- `operator-playbook.md`: V1 workflows and incident handling
- `command-handbook.md`: V1 slash-command catalog

## Runtime/operator docs

- `execution-status-sidebar.md`: opt-in V1 Goal/Last/Next sidebar
- `codememory-tui-dashboard.md`: opt-in V2 Codememory epics and next-task panel setup, use, and privacy
- `agent-browser.md`: browser-owned blocker workflow for consent, re-auth, scope upgrade, and final visual verification
- `dependency-security-workflow.md`: audit-bound locked Python setup, supported inputs, fail-closed limits, and activation checks
- `playwright-ux-scenarios.md`: scenario templates for website, dashboard, resilience, and browser-game UX testing
- `silent-first-command-defaults.md`: JSON-first and low-noise command defaults
- `runtime-db-schema.md`: read-only SQLite/runtime inspection notes
- `portkey-provider-quickstart.md`: optional Portkey provider env + smoke-model setup

## Planning and review

- `plan/opencode-reliability-review-runbook.md`: reusable reliability/E2E review campaign runbook
- `specs/e8-plan-handoff-continuity-mapping.md`: continuity and handoff semantics
- `specs/opencode-v2-owner-admission-proposal.md`: non-operational owner-bound execution requirements
- `specs/opencode-v2-auxiliary-redaction-probe.md`: bounded synthetic measurement of four V2 request kinds
- `specs/background-artifact-authority.md`: design-only no-clobber and provenance requirements for background state
- `plugin-gateway-plan.md`: gateway/plugin architecture and follow-up planning
- `readme-deep-notes.md`: deeper architecture and release-history notes

## Publishing/docs output

- `pages/index.html`: generated docs hub for static browsing
- `upstream-divergence-registry.md`: intentional local vs upstream behavior differences

## Support

- `../README.md`: top-level project overview and install notes
