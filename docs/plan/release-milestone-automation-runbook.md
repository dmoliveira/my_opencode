# Release Milestone Automation Runbook

Use this runbook to create milestone changelog docs, generate release-note drafts, and publish docs-first milestone releases in a consistent way.

## Scope

This runbook targets release-documentation milestones where code is already merged and the release slice mainly packages prior PRs.

## Inputs

- target milestone release version (for example `v0.4.5`)
- release date in `YYYY-MM-DD`
- set of milestone PRs that should be included
- prior milestone changelog files under `docs/plan/`

## Canonical Workflow

1) Create milestone changelog document

- Add `docs/plan/vX.Y.Z-flow-milestones-changelog.md`
- Include a timeline table with: milestone, scope, PR link, merged timestamp, merge commit
- Source merge metadata from `gh pr view <number> --json number,title,mergedAt,mergeCommit,url`

2) Generate release-notes draft from milestone sources

- Run the release rollup from the checkout:

```bash
python3 scripts/release_train_command.py rollup \
  --title "Release Notes Draft (YYYY-MM-DD) - vX-Y-Z" \
  --milestone docs/plan/vX.Y.Z-flow-milestones-changelog.md \
  --write docs/plan/release-notes-YYYY-MM-DD-vX-Y-Z.md
```

- Ensure `## Milestone Sources`, `## Included PRs`, and `## Validation Evidence` sections are present.
- [Update the release links](#keep-the-release-version-current) once both documents exist.

3) Run validation gates before publishing docs

```bash
make validate
make selftest
make install-test
npm --prefix plugin/gateway-core run lint
pre-commit run --all-files
```

If release-train readiness reports plan hygiene findings, run:

```bash
python3 scripts/plan_hygiene_check.py --json
```

For archived/legacy plan files that should not block current-wave readiness, use scoped ignores explicitly:

```bash
python3 scripts/plan_hygiene_check.py --json --ignore-plan "*v0.9-claude-flow-upgrades-plan.md"
```

Add closure evidence links (for example `#123` or full PR URLs) to stale done worklog rows before re-running:

```bash
python3 scripts/release_train_command.py doctor --json
python3 scripts/release_train_command.py prepare --version X.Y.Z --json
```

When the doctor recommends a wave completion artifact, generate the completion doc scaffold from merged PR metadata:

```bash
python3 scripts/update_wave_completion_doc.py --wave v2.2 --pr 373 --pr 374 --json
```

Equivalent make helper:

```bash
make wave-completion-update WAVE=v2.2 PRS="373 374"
```

Release-note artifact hygiene checker:

```bash
python3 scripts/release_note_validation_check.py
```

Release-note quality score triage:

```bash
python3 scripts/release_note_quality_check.py --json
```

Interpreting regressions:

- `average_score` drops usually indicate missing lint evidence or missing validation headings in newly generated notes.
- `release_note_missing_lint_evidence` means add `npm --prefix plugin/gateway-core run lint` under `## Validation Evidence`.
- `release_note_quality_below_threshold` means at least one note lacks core quality signals (sections or PR entries).

4) Open small PR for release docs

- Branch naming: `feat/vX-Y-Z-release-docs`
- Keep diff scoped to release changelog and release-notes docs
- Merge only after CI checks are green

5) Confirm GitHub Pages readiness for docs automation

```bash
python3 scripts/pages_readiness_check.py --json
```

- If the checker reports `github_pages_site_uninitialized`, bootstrap Pages once with:

```bash
gh api -X POST repos/<owner>/<repo>/pages -f build_type=workflow
```

- This is mainly needed once per repository before the docs automation workflow can deploy successfully.

6) Publish release tag and notes

Recommended path (auto-resolves the canonical versioned release-notes file from `docs/plan/`):

```bash
python3 scripts/release_train_command.py publish \
  --version X.Y.Z \
  --profile runtime \
  --confirm \
  --json
```

Direct manual path:

```bash
gh release create vX.Y.Z \
  --title "vX.Y.Z" \
  --notes-file docs/plan/release-notes-YYYY-MM-DD-vX-Y-Z.md
```

7) Optional release-train dry-run verification (no publish side effects)

```bash
python3 scripts/release_train_command.py publish \
  --version X.Y.Z \
  --create-tag \
  --create-release \
  --notes-file docs/plan/release-notes-YYYY-MM-DD-vX-Y-Z.md \
  --allowed-branch-re ".*" \
  --dry-run \
  --json
```

- This check is useful for validating deterministic reason codes and publish planning behavior.
- For docs-only release repackaging where changelog/version gates are intentionally not advanced, direct `gh release create` or `gh release edit --notes-file ...` remains the canonical publish path.

Release rollup artifacts now include a `## Provenance` block (`generated_by`, `generated_at_utc`, source counts).
Downstream consumers should treat this as additive metadata and avoid strict section-order assumptions in parsers.

Profile presets for publish planning:

- `--profile docs-only`: preconfigures tag planning without release creation
- `--profile runtime`: preconfigures tag + release planning (use `--notes-file`)
- Explicit `--create-tag` / `--create-release` flags override profile defaults when needed

## Lightweight Checklist (Docs-Only Milestones)

- milestone changelog file added and reviewed
- release-notes draft generated from milestone sources
- full validation gates passed (`validate`, `selftest`, `install-test`, `pre-commit`)
- docs PR merged to `main`
- release tag published with release-notes file
- local `main` synced and clean after publish

## Keep the release version current

1. **Draft.** Start the notes with `# vX.Y.Z · Short plain-text highlight`.
   Open with the problem the release solves and who benefits. Put upgrade
   steps first if existing users need to act. Use **Added**, **Changed**,
   **Removed**, **Fixed** and, when useful, **Security** or **Performance**.
   Skip empty sections. For a documentation-only tag, say so and link the
   relevant edit. End the GitHub body with the source and comparison links.
   Keep draft headings, internal paths and validation checklists out of the
   public copy. Use absolute, tag-pinned links on GitHub.
   List the PRs that landed between tags. A planning milestone can reference
   work that shipped earlier. Use `git tag --sort=version:refname --contains <sha>`
   to find tags containing a merge. Check the first stable tag against
   [GitHub releases](https://github.com/dmoliveira/my_opencode/releases).
2. **Prepare the candidate.** Before `make release-check VERSION=X.Y.Z`, the
   tip commit must update `CHANGELOG.md`. Add `## vX.Y.Z - candidate`
   above **Published highlights** and link the version to its dated notes
   in the [README](../../README.md). Label it a candidate until published.
   Keep drafts out of the published summary.
   For a major change, describe the **Breaking change** in that version’s
   section and pass `BREAKING_CHANGE=1` to `make release-check` and `make release`
   (or `--breaking-change` to `prepare` and `publish`). The check reads the
   target section, so a past migration does not block the next patch.
3. **Check publication.** Run `gh release view vX.Y.Z --json tagName,url,publishedAt,isDraft,isPrerelease`.
   For a published stable release, put
   `[GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/vX.Y.Z)`
   above the first section of its notes, using the actual tag. The offline
   checks use that matching link to distinguish published notes from drafts.
4. **Update the guides.** Move the entry under [Published highlights](../../CHANGELOG.md#published-highlights)
   and replace `candidate` with the UTC publication date. Leave any changes
   outside the tag under **Unreleased**. Update **What’s new** in the README
   and keep the badges pointed at GitHub.
5. **Regenerate.** The [publishing summary](docs-automation-summary.md) counts
   dated `release-notes-YYYY-MM-DD-vX-Y-Z.md` files for every published series.
   Run `make release-index-update` only when editing the [v0.4.x archive](v0.4-release-index.md).

```bash
make docs-automation-summary-update
make docs-automation-check
git --no-pager diff -- docs/plan/docs-automation-summary.md
```

Submit the updates to `main` via a PR. Compare `gh release view --json tagName,url`
with the live README and verify its notes link. Check the
[deployment run](https://github.com/dmoliveira/my_opencode/actions/workflows/docs-automation.yml)
and the [live guide](https://dmoliveira.github.io/my_opencode/#releases). The
summary checks local configuration; the optional Wiki sync runs only when
the wiki repository is available.

`build-pages` checks the guide and uploads a separate artifact per build attempt.
`deploy-pages` uses the name from that build. If deployment alone fails, retry
the failed job while the artifact is available. Rerun the whole workflow for
a new build if the artifact has expired.

## Close a release wave

[Dry-run example](release-train-dry-run-verification-2026-03-01.md) · [Rollup template](release-wave-rollup-template.md) · [Closure checklist](wave-closure-checklist-template.md)

Wave-transition policy:

- Close current wave only after all planned checklist items are complete and validation evidence is recorded.
- Publish a closure artifact before opening the next minor plan scaffold.
- Start the next wave in a fresh plan doc (for example `v2.1-...`) to avoid mixing scope across waves.

Wave linkage integrity check:

```bash
python3 scripts/wave_linkage_check.py --json
```

Wave transition handoff summary helper:

```bash
python3 scripts/wave_handoff_summary.py --json
```

Use `findings_by_reason` and `reason_code_map` from `wave_linkage_check.py` output for remediation drilldowns (severity/hint plus grouped paths/messages).

Open the next-wave scaffold only after the linkage check passes and the current wave completion artifact is committed on `main`.

These examples model the expected flow: consolidate merged PR milestones first, then generate release notes, validate, merge docs PR, and publish the milestone tag.
