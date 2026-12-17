---
name: Pages Release Proof
description: Verify a GitHub Pages deployment, deliver incremental public releases or diagnose a missing live feature or version.
---

## Establish what should be visible

Identify the change, canonical repository, intended revision, Pages source,
URL including its path prefix and the action that proves the change is present.
Check active worktrees if edits span branches. Respect the current publishing
scope and repository rules. A visibility check alone is read-only.

## Follow the revision to the browser

1. Run relevant checks and open the production build under its deployment
   prefix. Exercise the changed behaviour. Start a game and try the new
   action, make a measurement in a lab, or filter a report chart and compare
   it with the underlying data.
2. When requested, make coherent feature-sized commits and publish at usable
   milestones. Keep version displays, release notes and tags consistent with
   what shipped. Check the intended branch and required CI before integration.
   Treat branch cleanup as a separate task.
3. Match the deployment run to the expected source revision. A push, merge,
   green build and successful deployment are distinct events. Use bounded
   status checks. Report pending work accurately.
4. Open the real URL in a fresh browser context. Verify a build identifier,
   content hash or uniquely changed asset and perform the same action.
   Look for missing assets, stale service workers, wrong base paths and
   console errors. Also test prior cached state if an upgrade matters.

Return **usable link → what to try → revision and deployment evidence →
remaining gaps**. If only the local preview works, identify it as local
and give the command or URL.
