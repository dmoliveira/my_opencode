# Quickstart

## Default workflow

Use the built-in `build` agent. No bootstrap prompt, routing step, memory
session, network service or post-session job is required. The project's
`AGENTS.md` is discovered automatically. Work on a task branch in a linked
worktree; keep the primary checkout on `main` for inspection and sync.

## Native V2 profile

`make lean-v2-config` renders `profiles/lean-v2.json` with the provider,
model and MCP catalog from the repository. It preserves environment references
and disables all seven MCP servers. The V1 installer and setup scripts refuse V2.
The [migration inventory](plan/doing/opencode-v2-migration.md) covers the V1
worktree, dependency and redaction guards that native permissions do not provide.

For a **new** standard global setup, from the repository root:

```sh
mkdir -p "$HOME/.config/opencode"
mkdir -p "$HOME/.local/bin"
install -m 755 scripts/lean_review.py "$HOME/.local/bin/opencode-review"
cp -n instructions/shell_strategy.md "$HOME/.config/opencode/lean-shell.md"
make lean-v2-config > "$HOME/.config/opencode/lean-v2.json"
ln -s lean-v2.json "$HOME/.config/opencode/opencode.json"
opencode debug agents --standalone
```

For an existing standard installation, [preview the workflow update](#preview-a-workflow-refresh)
first. Before applying any changes, back up the original config and link targets.
For a manual merge, render to a fresh file and merge local settings before changing the
active link. Do not redirect output through an existing `opencode.json`
symlink: it may point into a separate checkout. Review the external-directory
exception for `~/Codes/Projects/**`. OpenCode reloads config changes live;
use `/reload` to refresh explicitly. Check from a neutral directory as well
as your project, since project settings layer over the global profile.

To update just the prompt-cache settings, merge
`"compatibility": { "cacheFormat": "anthropic" }` into
`providers.portkey-claude` in the native profile. If you copied `lean-shell.md`,
compare it with `instructions/shell_strategy.md` for the latest guidance on
large files and logs.

OpenCode runs without Orca. The lean profile hides three globally discovered
skills (`orca-cli`, `orca-computer-use`, `orchestration`) that call the Orca
CLI, so routine worktree or handoff requests don't trigger `orca skills get`.
The Orca status plugin is independent. To opt in for a project with the CLI
available, add a later [skill permission](https://opencode.ai/docs/skills/#permissions)
for each ID you need, for example
`{ "action": "skill", "resource": "orca-cli", "effect": "allow" }` in the
project's `permissions` array. Rules match IDs regardless of the skill's source.

The lean profile also scopes Google ADK skills to projects that need them.
In an ADK project's `opencode.jsonc`, append
`{ "action": "skill", "resource": "google-agents-cli-*", "effect": "allow" }`
to `permissions`. A deny rule blocks explicit loads as well as advertisement.
Keep this selection stable across turns.

The profile uses the built-in agents, one short instruction file and a
220-line / 12,000-byte tool output limit. Its four shortcuts are opt-in:

- `/review` runs one read-only child. Its preview separates staged, unstaged
  and non-ignored untracked files. `/review security` focuses that review.
  `/review staged` isolates the index. `/review branch` compares committed
  changes against the merge base with local `origin/HEAD`, `origin/main`,
  `main`, `origin/master` or `master` in that order, without fetching.
  `/review correctness` and `/review performance` focus local reviews.
  `/review commit <sha>` shows one commit (first parent for merges);
  `/review since <sha>` compares that commit to `HEAD`. Use 7–64 hex digits.
  In a worker's checkout, `/review lane <sha>` shows the difference from
  its verified base to `HEAD`, then staged, unstaged and untracked changes
  separately. A reversal in one layer won't hide another. The base must
  be an ancestor of `HEAD`; resolve conflicts first. Use the same base
  when expanding, e.g. `/review lane <sha> file 2 hunk 1`.
  For a handoff, add `--tips` to the parent's [lane verification](lean-harness.md#verified-writer-tips).
  It returns each writer's full `head` and pending path count. A nonzero
  `pending` means the commit alone does not include all local changes.
  The helper reads the selector from the child request via the local V2 API
  so no revision is interpolated into a shell command. If the service is
  unavailable, run `~/.local/bin/opencode-review commit <sha>` directly.
  Previews cap paths, lines and bytes, omit common credential filenames and
  skip untracked symlinks and binary files. File/directory replacements can
  omit an overlapping path to avoid expanding a directory into excluded files.
  For large patches the helper samples files before later hunks. Generated
  paths and lockfiles sort last. Each page takes up to 40 safe paths **per
  section**. The `next:` hint includes the full command with its scope, e.g.
  `/review page 2` locally or `/review commit <sha> page 2` for history.
  File numbers span all sections and pages. Use `/review staged file 2 hunk 3` to expand
  one excerpt, `/review file 2` for a local file or `/review commit <sha>
  file 2` for history. Numbers refer to the current selection, not stable IDs:
  verify the path again after edits. Hunks use one line of Git context.
  Expansion scans at most 256 KiB per tracked file. Check reported gaps;
  a sampled hunk is not a complete review.
- `/handoff` summarizes the conversation without tools. `/handoff task_123`
  adds one [bounded pickup](codememory-workflow.md) using the configured
  scope. `/handoff oc dmoliveira/my_opencode task_123` overrides that scope.
  Answer questions from the record when possible. For an explicitly
  requested run, [attach a reviewed text file](lean-harness.md#tool-free-handoff-reader)
  with `opencode run --standalone --archived --agent handoff-reader --title Handoff --file handoff.txt "What remains?"`.
  For the same question across reviewed records, [repeat `--file`](lean-harness.md#grouping-handoffs)
  and ask for each task ID. The reader has no tools and cannot verify live state.
  For a long guide, [select complete sections](#complete-blocks-for-a-handoff) first.
  Verify live Git state before editing.
- `/pickup` shows the current worktree binding, just like `/pickup current`.
  `/pickup task_123`, `/pickup session_123` and `/pickup next` each request
  one Codememory read. No new session or tracking writes.
- `/check` validates branch and local changes. `/check plan` explains
  broad checks without running them. On a long-running branch use
  `/check local` or `/check local plan` (also `/check plan local`) for **uncommitted edits only**,
  then run the branch check before delivery. Without a model, use
  `make check-changed CHECK_BASE=HEAD` or
  `python3 -B scripts/check_changed.py --base HEAD --plan` locally.
  Omit the base override to include committed branch changes.
  The `Running` line summarizes the selected commands. `compile` and
  `unittest` count **files**, not individual tests. A separate
  `unittest: ran=10, skipped=1` line reports the observed run count,
  including skips and expected failures. Use it in handoffs without
  rerunning the tests. If absent, the count is unknown. Only the final
  `check-changed: PASS` confirms the whole selection ran successfully.
  On failure the checker prints the exact failing command and stops.
  Use `make check-changed CHECK_VERBOSE=1` or
  `python3 -B scripts/check_changed.py --verbose` for every command as it
  starts. A plan always shows the commands without running them.
  For noisy failures, the checker skips setup output before a complete
  unittest failure report or a failed check's bullet list. A clipped
  failure prints a private temporary log path. Use it with `--from-log`
  below to see the diagnostics without repeating the check.

For a targeted Python script, the checker follows direct and indirect
imports through `scripts/` and `tests/`, including relative imports,
aliases and imports inside functions. It uses Python's identifier rules:
`import ſample` can select a test for `sample.py`. It runs affected `test_*.py` files
and same-named tests of affected top-level scripts, including CLI tests.
This includes `tests/benchmark_*.py` entry points that have a matching
offline `test_benchmark_*.py`. Others still trigger full validation.
After editing a widely shared module, preview the extra direct and
indirect test counts with `/check local plan`.

The selector takes a [fresh snapshot](lean-harness.md#faster-python-check-selection)
of tracked and non-ignored Python files without importing them. A linked
file or ancestor in the scan, an incomplete read or a parse error in a candidate
selects full validation (1,200 files, 1 MiB each, 8 MiB total). Dynamic
loading and subprocess calls without a matching test name may need additional checks.
Unmerged index entries stop validation until the resolution is staged.

### Historical review pilot

Opt in **only in this checkout**. If there is no local `.opencode/opencode.json(c)`:

```sh
mkdir -p .opencode
cp -n optional/eval-v2.json .opencode/opencode.json
```

Otherwise merge just `commands.eval` from `optional/eval-v2.json` into
the existing `.opencode` config. Keep the template path relative to that
directory. The CLI works without installing the command.

`/eval discover` lists six pinned PRs and possible fixes
to investigate. `/eval review` runs the current reviewer six times; `/eval compare`
runs 12 reviews, alternating the current and experimental instructions. Each
review also has a tool-free parent. Both commands use the connected
`openai/gpt-6.3-astra#low` model and private local grading files. Use
`/eval report ID` for an existing run. The [CLI and scoring guide](lean-harness.md#historical-review-pilot)
covers other models, individual cases and offline reports.

### Filter large command results

With the updated shared checkout, the portable runner supports opt-in
output views. Resolve it once from the real `AGENTS.md` or set `shared_scripts`
to the `scripts` directory of a trusted checkout. Keep the cwd in the working repository.

```sh
shared_scripts=$(python3 -c 'from pathlib import Path; print(Path("AGENTS.md").resolve(strict=True).parent / "scripts")')
python3 "${shared_scripts}/agent_bash.py" --view checks --max-bytes 2400 -- make validate
python3 "${shared_scripts}/agent_bash.py" --view matches --max-bytes 1200 -- rg --sort path -n --with-filename --no-heading --color never 'changed_files' scripts tests
python3 "${shared_scripts}/agent_bash.py" --view ci-brief --timeout 900 -- gh pr checks 42 --watch --interval 20
```

Views preserve the exit code. A successful `checks` view that shows
every line within budget needs no replay path. Failed or shortened
checks keep the original log, and a timeout returns a PID and log.
To inspect a saved failure, set `log` to its path and choose the command
that fits the question:

```sh
python3 "${shared_scripts}/agent_bash.py" --from-log "$log" --view checks --max-bytes 1200
python3 "${shared_scripts}/agent_bash.py" --from-log "$log" --view unittest --max-bytes 1200
python3 "${shared_scripts}/agent_bash.py" --from-log "$log" --failure 2 --max-bytes 1200
```

- `checks` includes setup, compiler and test diagnostics. Add `--since-log PATH`
  to compare against a previous run. If the command printed a
  [nested log path](lean-harness.md#recovering-a-mixed-check), the preview
  puts it first. For a clipped inner report, set `log` to that file and
  list its failures before using its numbers.
- [`unittest`](lean-harness.md#isolating-unittest-reports) shows the Python
  reports alone. Use it when passing tests print expected errors. It keeps
  subtest labels and run totals. An `OK` here covers only that suite.
- If the titles overflow, follow `[more: --failure-start N]` on the same
  log. For example, `--failure-start 8` lists failures starting at #8.
  Use `--failure-start 1` for the index alone (at least 128 bytes per page).
- `--failure 2` opens the second `FAIL:` or `ERROR:` block, including captured
  output, using the same numbering in both views.

Replay reads the saved log without rerunning the command. Its exit status
describes rendering only. The focused views require logs up to 4 MiB.
For an explicitly requested OpenCode run about a short, reviewed preview,
[attach that preview with `--file`](lean-harness.md#one-request-handoffs)
to avoid a separate read.

For a Git patch, `diff` samples up to four changes per hunk. In a
[partial sample](lean-harness.md#two-sided-git-samples), `[#5@12; 8 more]`
means eight changed lines are hidden. Use `--diff-file 5 --diff-hunk 12`
on the saved log to see that hunk directly. A mixed sample shows both
signs, but the lines may not be adjacent. Check the hunk before drawing
conclusions that depend on context.

For a crowded Git patch, `diff` switches from change samples to a
[file index](lean-harness.md#indexed-git-diffs). Save the printed log
path as `log`. In the example below, the second hunk starts at patch
row 12 within file 5. Its old and new source lines start at 13 and 15.

```text
#5 profiles/queue.toml +4 -2 | 5:-1,3 +1,5; 12:-13,3 +15,3
```

```sh
python3 "${shared_scripts}/agent_bash.py" --view diff --max-bytes 1200 -- git --no-pager diff --no-color --no-ext-diff --no-textconv -- .
python3 "${shared_scripts}/agent_bash.py" --from-log "$log" --diff-file 5 --diff-hunk 12 --max-bytes 1200
```

`--diff-hunk 12` stops before the next hunk. Follow `[more: --diff-start N]`
with the same file and hunk selectors to continue within it. To read the
rest of the file patch instead, use `--diff-file 5 --diff-start 12`.
Without a file selector, `--diff-start 1` requests the index even when
the samples fit.
See the shared execution contract for supported patch formats and JSON views.

For a crowded search, `matches` switches from samples to a numbered file
index. Each entry shows the first matching line and hit count. Set `log`
to the saved search log and use the numbers from that same preview:

```sh
python3 "${shared_scripts}/agent_bash.py" --from-log "$log" --match-file 2 --max-bytes 1200
python3 "${shared_scripts}/agent_bash.py" --from-log "$log" --match-file 2 --match-start 10 --max-bytes 1200
```

Follow the `--match-start` hint to continue by hit, or omit `--match-file`
to continue by file. Replay reads only the local log. For a saved GitHub
watch, `ci-brief` shows counts and exceptions, including jobs that passed
after failing or being cancelled. `...` marks rows that did not fit.
Use `--from-log "$log" --view ci` for all observed job names and durations,
with failures first. Inspect the original exit code before acting on a snapshot.

For a single PR handoff with exact revisions and review state:

```sh
fields=number,state,isDraft,mergeStateStatus,reviewDecision,baseRefName,baseRefOid,headRefName,headRefOid,statusCheckRollup
python3 "${shared_scripts}/agent_bash.py" --view pr --max-bytes 1200 -- gh pr view 42 --json "$fields,mergeCommit,changedFiles,files,commits"
```

The fields after `$fields` are optional. `...` means rows were omitted;
replay with `--from-log "$log" --view pr` and a larger budget. The
[snapshot](lean-harness.md#pull-request-snapshots) describes the returned
checks. Refresh live facts before acting on them.

For [file verification](lean-harness.md#capturing-file-digests), run this
from the tested Git root before activation. Set `proof` to a new directory
outside both checkouts. `../main` is the destination checkout.

```sh
python3 "${shared_scripts}/capture_digests.py" --preserve ../main "$proof" -- cli.py tests/test_cli.py
```

After a two-parent merge and local update, reuse the full JSON log from
the open PR above and the host's merge ID for an [offline check](lean-harness.md#checking-an-activated-merge):

```sh
python3 "${shared_scripts}/check_merge.py" ../main "$log" "$merge" --digests "$proof/tested.json" --preserve "$proof/kept.json"
```

This checks the branch, local upstream, ordered parents, tree, changed
paths and file contents. Omit `--preserve` for a clean destination with
no untracked files, and `--digests` if you didn't capture tested bytes.

For a [local handoff across repositories](lean-harness.md#local-checkout-handoffs),
give the shared helper up to eight Git roots:

```sh
python3 "${shared_scripts}/checkout_summary.py" . ../client ../docs
```

Each numbered row reports the branch, full HEAD, local upstream position
and pending path counts. `+1 -2` means one ahead and two behind; `?` means
unknown. A path with changes in both the index and worktree counts in both.
The command skips filenames and does not fetch.

To [check for stale tracking refs](lean-harness.md#live-remote-handoffs),
add `--remote origin` before the roots. Pass linked worktrees together:
the helper can check their branches in one remote listing when they
share the same configuration and absolute URL.
`+0 -0 clean tracking=stale live=…`
means the local checkout matches its cached ref but the remote advertises
a different tip. `tracking=current` checks the tracking ref, not HEAD.
`remote=unlisted` and `remote=skipped` do not confirm a match.

### Context pressure and cache reuse

For both questions at once, use `make context BRIEF=1 CACHE=1` or
`python3 scripts/lean_context.py --brief --cache`. One text-free snapshot
shows room until compaction, the cost of the first request, and how much
uncached input came from prompt growth versus a prior-size gap.

**Window or session?** The window starts over at compaction. For prompt
totals across the entire current session, use `make context TOTALS=1`
or `python3 scripts/lean_context.py --totals`. This reads the session
record once and prints only prompt counts: cache reads and their share,
plus uncached input including writes. It does not fetch messages.

Use `make context CACHE=1 TOTALS=1` to compare the window with the
session. Add `BRIEF=1` for headroom. These views read the two endpoints
concurrently. The session already includes the window; don't add them.
The reads can straddle a step, so a subtraction is not an exact count
for earlier windows. If one view fails, the other is still shown and the
command exits nonzero.

If a single follow-up has a prior-size gap of at least 2,048 tokens,
`Peak gap` identifies the largest one. Both cache views show the previous
and current prompt sizes and the reported read for that step. `next read`
is the immediately following step's read, including zero. It is omitted
at the end of the window or across a shrink, checkpoint, invalid boundary
or missing count. Compare [the two reads](lean-harness.md#locating-a-large-gap)
before treating one drop as a continuing problem.

`Growth by primary` groups uncached growth across comparable follow-ups
by the step's primary category. It shows the largest three known categories
and groups the rest, including unknowns, under `other`. A step can mix
several tools, so `shell` here is a reason to check command output sizes,
not an exact count of tokens from the shell.

Inside an active session, `make context BRIEF=1` or `python3 scripts/lean_context.py --brief`
uses one text-free V2 usage request. It reports the measured window,
compaction headroom, cache share and largest context categories without
loading the profile, skill catalog or plugin list.

For cache triage use `make context CACHE=1` or `python3 scripts/lean_context.py --cache`.
This also makes one text-free read. It includes short follow-ups and
counts a reported zero read even when the session has no hits. For each
comparable pair, it splits input excluding cache reads (including writes)
into two parts: uncached growth up to the prompt increase and a **prior-size
gap** when reads fall below the previous prompt. Reads beyond the previous
prompt reduce uncached growth. A gap is not proof of eviction or a measured
loss against another run. Peaks use positions in the returned steps,
starting at one. `Window uncached` covers all measured steps returned by
the service. It includes the **first** request, which may carry a large
checkpoint, plus comparable follow-ups and any **unpaired** requests
such as shrinking prompts or later compactions. Those unpaired requests
do not count toward growth or gaps. `Known uncached` marks a partial sum
when counters are missing or invalid. A first step marked `compaction`
is the cost of reading the new window, not of generating its summary.

If `unpaired` is large, check the `Unpaired input` line before attributing
cost to tool output. Both cache views group measured costs into `shrink`
(any verified prompt decrease), `compaction` (a later step marked as such)
and `other` (missing or inconsistent adjacent counters). The peak gives
the most expensive unpaired step and its cache read. A category like
`chat` describes that step; it does not identify why reuse changed.
See the [two-turn comparison](lean-harness.md#shrinking-requests-and-resumed-sessions).

When a prompt shrinks and costs at least 2,048 uncached tokens,
`After shrinks` shows how often the **very next** request was comparable.
For example, `2/2 comparable; max gap 3 after step 25` means both next
reads came within three tokens of the reduced prompt size or exceeded it.
The gap is already included in `Follow-ups`. `0/1 comparable` means
there is no usable next read, not a zero read. See the
[measured example](lean-harness.md#cache-reads-after-a-shrink).

Both forms of `BRIEF=1` compare up to eight consecutive steps ending at the last
measurement. The recent line distinguishes prompt growth from input
excluding cache reads. It stops at a reset, missing measurement or
inconsistent delta. The peak category comes from V2 when recognized.
If another increase that large would hit the trigger, consider a narrower
read or `/handoff`. This is a comparison, not a prediction of turns left.

Use `make context` to see the measured model and variant, live subagent
defaults, and compare commands, reviewer permissions and installed helper
against this checkout. Differences name the affected profile fields, e.g.
`/check: template` or `reviewer: system`. Personal commands are counted
without triggering drift warnings. For visible ADK skills, the report
distinguishes a missing profile deny rule from a later override. A project
opt-in can be intentional. Missing agent permission data is reported as
unavailable. It uses the current
`OPENCODE_SESSION_ID` for the last measured window, distance to the service's
compaction trigger, the three largest estimated context categories, and the
estimated instruction and skill catalog cost. The system estimate already
includes guidance; tool schema estimates are separate from the guidance
budget. Cache read share is reads divided by input plus cache reads and writes.
With two or more measured steps, compare the last read with the previous
prompt size. Large new tool results can lower the share even with excellent
[prefix reuse](lean-harness.md#prompt-cache). Missing or empty cache counts
do not imply a zero hit rate. Before the first measured step, including after a
compaction, the report labels any available estimate and omits headroom.
`CONTEXT_BUDGET=3200` sets the default guidance threshold; exceeding it returns
nonzero. Other warnings are informational.

`make context` also reports window input excluding cache reads, including writes.
For adjacent available steps with at least 4,096 prompt tokens each, it
flags reads below 75% of the **smaller** prompt with a gap of at least
2,048 tokens. Pairs crossing a compaction, a non-increasing event sequence
or a contradictory prompt delta are excluded. The full report counts
shrinks over 20% separately in that estimate. This is a
diagnostic estimate, not lost billing credit or proof of eviction. The API
may return only recent steps. Check resets and compaction first, then idle
time, model switches and changes to instructions, skills and tools. Keep
variable task data in the user request, after stable instructions. Compare
uncached input on matched tasks; a growing thread can have a higher hit
rate and still use more input. Warming makes extra provider calls and
remains opt-in.

For fresh OpenAI sessions, keep the default session key. Check what the
client sends with `python3 tests/benchmark_lean_prompt.py --cache-key`
using a loopback provider. The [matched comparison](lean-harness.md#fresh-openai-sessions)
measures first-request and post-tool reads separately.

If you already know which facts you need from the same files, ask for
them together. For example: “For `quiet_period`, name the implementation
method, test and guide section. Compare the code default, tested override
and documented default.” This also works as a single brief for a requested
reviewer. If the next question depends on the answer, wait for it.
[See the matched timing comparison](lean-harness.md#grouping-known-questions).

When a benchmark saves turns, fewer cache reads can mean fewer requests.
In the shared evaluator's `--brief` verdict, compare `paired` steps within
a message and `resumed` requests at the start of later messages. `extra`
and `extra_resume` count requests present on only one side. See the
[two-message example](lean-harness.md#cache-reads-across-user-messages).

### Preview a workflow refresh

Use the commit you originally installed as the base. The example below
assumes `7f53c4b1`. Run the first command to see the update list. Add
`--stage` to prepare a private candidate for inspection:

```sh
make lean-refresh BASE=7f53c4b1
python3 -B scripts/lean_refresh.py --base 7f53c4b1 --stage
```

This expects the standard `~/.config/opencode/opencode.json` symlink to
the adjacent regular `lean-v2.json`, plus `lean-shell.md` and the installed
`~/.local/bin/opencode-review`. Use a local commit with all four commands
and both helper files. For redirected config, JSONC overlays or a different
link layout, use the manual merge instructions above.

The comparison reads the original workflow, installed files and this
checkout. It updates changed command, reviewer and `handoff-reader` fields,
unmodified helper files and new skill denies in an intact permission prefix.
An existing personal agent with the same name blocks adding the reader. Local
exceptions stay last; provider settings, MCP choices, models and personal
commands carry over. Overlapping edits block staging and name the components
to merge. Exit codes: `0` ready, `1` conflicts, `2` unavailable.

`--stage` prints a fresh temporary home containing the candidate profile,
instruction file and executable. The directory can contain private settings.
To test it, set `candidate` to the printed path and run from that directory
so project overrides do not affect the result:

```sh
cd "$candidate"
env -i HOME="$candidate" PATH="$PATH" opencode debug agents --standalone
```

Review the files locally before transferring any changes to the installed
targets. Staging never swaps the active link. Remove the temporary home
after inspection.

### On-demand code navigation

Run from a Git worktree, pointing at the script in this checkout. No server,
index or model is needed. Start with a signature or candidate and read only
the relevant region. For example:

```sh
make code-context MODE=symbol QUERY=changed_files
python3 scripts/code_context.py outline scripts/lean_review.py
python3 scripts/code_context.py impact scripts/check_changed.py --scope tests
python3 scripts/code_context.py symbol changed_files --limit 6 --max-bytes 1200
python3 scripts/code_context.py symbol changed_files importing_tests --scope scripts
python3 scripts/code_context.py symbol recent_growth cache_diagnostics usage_report --definitions
python3 scripts/code_context.py resolve cache_share failure_offset --scope scripts
python3 scripts/code_context.py callers changed_files --scope tests
python3 scripts/code_context.py callers recent_growth cache_diagnostics usage_report
python3 scripts/code_context.py callers recent_growth usage_report --together --scope tests
python3 scripts/code_context.py show scripts/check_changed.py changed_files --max-bytes 4096
python3 scripts/code_context.py show tests/test_code_context.py CodeContextTest.run_cli
python3 scripts/code_context.py show scripts/selftest.py run_script run_script_layered run_oc_json
python3 scripts/code_context.py show scripts/code_context.py imports_target --also scripts/check_changed.py importing_tests
python3 scripts/code_context.py outline docs/lean-harness.md
python3 scripts/code_context.py show docs/lean-harness.md 'Offline review replay'
python3 scripts/code_context.py show docs/lean-harness.md 'Cache triage' --also scripts/lean_context.py cache_share --max-bytes 4096
```

When you know a string but not its owner, use `focus` on Python or
Markdown files. For example, follow a CLI option from its implementation
through its tests and documentation:

```sh
python3 scripts/code_context.py focus scripts/lean_context.py tests/test_lean_context.py docs/quickstart.md --literal=--cache
python3 scripts/code_context.py focus scripts/lean_context.py tests/test_lean_context.py docs/quickstart.md --literal=--cache --literal=--totals
python3 scripts/code_context.py focus scripts/lean_context.py args.cache args.brief --also docs/quickstart.md BRIEF=1
python3 scripts/code_context.py focus scripts/lean_context.py tests/test_lean_context.py -e cacheRead --context 0
```

`-e` / `--literal` applies each literal to every path. Without it, list
one path and its literals, then use `--also PATH TEXT` for other lookups.
Use up to eight file/literal pairs. Matching is case-sensitive, including
comments and strings. `@` labels the enclosing Python definition or
nearest Markdown heading. `:` marks hits and `-` marks nearby lines
within that owner.

The default page shares 25 matching lines and 3,200 bytes across files.
It starts with one neighboring line on each side. On a crowded page it
can drop neighbors in individual files to fit more matches. For example,
the [two-flag lookup](lean-harness.md#fitting-more-matches-on-one-page)
above can show both the option definitions and their uses in one call.
Use `--context 1` when you need adjacent code such as the next line's
default value. An explicit `--context` (0–8) fixes the requested radius;
`--context 0` shows only hits and their owners.

If you just need to know **which tests, functions or sections** mention a
literal, use `--owners`:

```sh
python3 scripts/code_context.py focus scripts/lean_context.py tests/test_lean_context.py -e cacheRead --owners
```

`50: x1 @ 49 cache_share` means the first matching line is 50, one line
matched, and `cache_share` starts at 49. A line matching several literals
counts once. Nested definitions keep their own hits. Markdown uses the
nearest heading, distinguishing repeated titles by line. Owners appear in
first-hit order. To see the actual lines, drop `--owners` and use
`--line 50` on that file. `--owners` and `--context` are mutually exclusive.

Repeat a single file's search with its suggested `--line N` to resume at
the next hit. Adjacent context can overlap pages. If an excerpt is clipped,
increase `--max-bytes` or use `--context 0` to prioritize matching lines.

When several files have more hits, repeat the search with `--resume` and
one next line per **distinct file**, in first-request order. For example,
if the first page ends at `--line 264` and `--line 385`:

```sh
python3 scripts/code_context.py focus scripts/check_changed.py tests/test_check_changed.py --literal=--
python3 scripts/code_context.py focus scripts/check_changed.py tests/test_check_changed.py --literal=-- --resume 264 385
```

Use `0` for a finished file, keeping its position on later pages. For
example, `--resume 0 412` reads only the second file. Each positive line
must still match a requested literal. Repeat the first search if the
sources change; matching line numbers don't guarantee a stable snapshot.
The remaining files share the page limits. For two dense tails,
`--limit 50 --max-bytes 6400` gives the batch the combined capacity of two
default pages. See [the measured tradeoff](lean-harness.md#resuming-several-files).
With `--owners`, `--limit` counts owners and each continuation points to
the first hit of the next owner. Owners already shown stay off later pages,
even when their bodies contain more hits after a nested definition.

When you know Python names but not their files, use `resolve NAME [NAME ...]`
to find and print up to eight functions, methods or classes in one scan.
Qualify nested names as `Class.method` or narrow the search with `--scope PATH`.
Each name must identify a single definition in the eligible Python sources.
Missing or ambiguous names, unreadable files, unparseable candidates and
scan limits fail the whole request before any source is printed. Use
`--line N` to continue one unique result, not to choose between files.

When you know the Python file and name, `show` skips the search and prints
only that function, method or class, including decorators and source line
numbers. It never imports the target. Use `Class.method` or `--line N` to
resolve a duplicate name. For a large body, repeat with the suggested
absolute `--line N` to continue. The default is 100 source lines and 3,200
bytes. A clipped single line is marked; use a larger byte budget to see more.

For related definitions, list names from the first file together and add
`--also PATH NAME` for each other lookup. Up to eight names share the
line and byte budgets. In paged output, short results return spare room to longer ones;
allow at least one source line and 128 bytes per distinct definition.
The helper lists eligible paths once, parses each file once and returns
results in request order, collapsing duplicate definitions. If any name
is ambiguous or unavailable, the whole batch fails before printing source.
Use `--line` with a single name to resolve or continue just that result.

For `.md` and `.markdown` files, `outline` lists `#` through `######`
headings. Use the exact title without the leading hashes in `show`, keeping
inline markup. A section includes its subheadings and stops before the next
heading at the same or higher level. Use `--line` to select a repeated
title. Fenced code, standalone HTML comments and initial `---` front matter
are skipped when finding headings. This is a line-based lookup, not a full
Markdown parser. Document and Python selections can share one budget.
Only explicitly requested documents are read; code searches skip them.

#### Complete blocks for a handoff

For a short record, send it once with the question. When you already know
which parts of a longer file matter, use `--whole` with `show` or `resolve`
before sending the question:

```sh
python3 scripts/code_context.py show docs/lean-harness.md 'Markdown sections' --whole
python3 scripts/code_context.py resolve cache_share --scope scripts --whole
```

Each block keeps its path, line range and name. The body has no line
prefixes. If the selection exceeds 100 source lines or 3,200 bytes including
headers, the command exits nonzero with **no source on stdout**. Narrow
the selection or raise `--limit` (up to 200) or `--max-bytes` (up to 12000).
With `--whole`, `--line N` selects a containing block from its start; use
ordinary paged output for a continuation.

Review the successful output and include it once. In the [matched guide
comparison](lean-harness.md#whole-sections-or-a-full-attachment), attaching
two sections instead of all 18 saved 35.1% of uncached input. Asking the
model to fetch them added a request in every trial.

#### References and callers

Use `symbol NAME [NAME ...]` for definitions and references or
`callers NAME [NAME ...]` for Python functions and tests that call them.
Both accept up to eight names in a single scan with shared result and
byte limits. Duplicate names collapse. Python treats equivalent spellings
such as `read` and `ｒead` as one name, including for `--together`.
Other languages use the spelling you typed. Rows alternate in request order,
with definitions first for each name, then tests, then other references.
The same line can match several names, including both an imported name
and its alias. Limit unrelated matches with `--scope PATH`.

Add `--definitions` to `symbol` when looking for declarations across
unknown files. This skips references and imports before ranking and
counting. Python includes function and class signatures and simple module
and class bindings; other supported languages use the outline patterns.
Use `show` for the body once you know the file and name.

In `callers` mode, each row gives the first call line, qualified owner and number of static
call sites, including repeated calls on one line. Pass a named owner to
`show` to inspect its body. Calls in lambdas and comprehensions count
toward the enclosing owner; defaults and decorators count toward the
defining scope. `<module>` means top-level code. This is a name search:
`obj.NAME()` can match unrelated methods, and calls via dynamically
assigned names can be missed. Use `symbol` for non-call references.

When looking for tests or functions that call **every** requested name,
add `--together`. Each matching owner appears once, with the earliest
call line and counts in request order. Calls in separate branches of
one function count; calls in a nested function belong to that function.

Python uses the AST for signatures, module and class bindings, imports and
possible references. Import aliases follow nested functions and respect
local parameter shadowing. `impact` matches explicit imports, including
relative Python imports, and conventional test paths. It can miss dynamic
loading and runtime name changes. JS/TS, Rust and Go use the LSP helper's
patterns; `text` is a possible match. Impact stays within the language
family. Verify hits and use the language server for precise types.
Results include eligible tracked and non-ignored new files under the cwd.
Generated paths, common credential names and linked files are excluded.
Scans stop after 1,200 files or approximately 16 MiB, skip sources over
1 MiB and report gaps. Default output is 25 hits / 3,200 bytes.

### Side questions

In an open terminal session use [the native `/btw`](https://opencode.ai/docs/cli/tui/#side-questions):

```text
/btw Which of those tests exercises the fallback?
```

It uses the current model and context for one answer, without tools. Press
**C** in the dialog to copy it. The question and answer stay out of subsequent
prompts. This serves the quick-question use of Codex `/side`. For follow-ups,
`/fork` starts another conversation from a selected message. Use `/new` for a
clean context. These are TUI actions, separate from the four prompt templates.

For a task that needs multiple passes or time between checks, the optional
[persistent mode plugin](persistent-mode.md) adds `/persistent`. Choose
**Continuous** to improve across multiple milestones, **Goal** to finish
once the task is verified, or **Monitor** to rest between checks. Pick a
4h, 12h, 24h, 48h or 7d limit. Use `/persistent list` to switch sessions
and `/persistent wake` to check a resting goal early.

The same plugin adds [permission controls](persistent-mode.md#session-permissions).
Use `/permissions global` to save a default for open and future projects.
Use `/permissions` to override it in one session, or `/permissions default`
to follow the global choice again. These work with or without a goal.

For independent parallel work, the plugin also adds [GPT Ultra](persistent-mode.md#gpt-ultra).
In **Build**, select a supported OpenAI model with `/models`, cycle to `ultra`
with **Ctrl+T**, and ask for parallel work. Use `max` for single-agent depth.

For long sessions, OpenCode normally prepares a summary in the background.
This avoids a pause but retains work done while the summary was pending.
If reducing repeated input takes priority over latency, V2 supports
`"compaction": { "background": false }` in a project config. See the
[local comparison](lean-harness.md#long-sessions) and
[compaction settings](https://opencode.ai/docs/compaction/).

### Subagent models

For a read-only code search, explicitly ask to use `explore`. The profile
sets `agents.explore.model` to `openai/gpt-6.1-terra#medium` based on the
[matched lookup benchmark](lean-harness.md#model-routing). Check availability
in `/models` before installing. To inherit the parent model instead, remove
the `explore` override from the configuration that sets it.

`general` and the hidden `/review` agent [inherit the parent's model](https://opencode.ai/docs/agents/#model).
The title model is independent. `/check`, `/handoff`, `/pickup` and `/btw`
use the current session model. No extra routing request runs on each prompt.
Use `opencode stats --days 7 --models --cost` for overall usage.

## V1 installation

Run `./install.sh --non-interactive` with Git, Python 3.11+ and
a verified OpenCode V1 binary. The installer checks the tracked gateway build
and links `~/.config/opencode/opencode.json`. Add `--full-self-check` to check
the optional agent definitions, command catalog and configuration writers.
Neither check starts tasks or edits session state.
The installer refuses unrelated config files and links. If `my_opencode` is
already a symlink to a development checkout, update that checkout directly.

For local V1 development, use `./scripts/setup_local_dev_symlinks.sh` instead.
It links the main checkout, configuration and shared project instructions
from `../agents_md/AGENTS.md` (or `../agents.md/AGENTS.md`).
The version probes use disposable homes and test the executable on `PATH`,
not a separate running service.

## Upgrading and optional features

Check `~/.config/opencode/my_opencode` and `~/.config/opencode/opencode.json`
for links to a different checkout. Old global agent copies and links under
`~/.config/opencode/agent/` and the V1 sidebar entry in `tui.json` remain
user-managed. Remove only entries you recognize from an earlier install.

The [handbook](command-handbook.md) documents the optional V1 command catalog.
For direct use, run the corresponding script instead of installing templates:

```sh
python3 scripts/mcp_command.py status
python3 scripts/mcp_command.py enable google-drive
python3 scripts/mcp_command.py profile minimal
```

All managed MCPs start disabled. The helper targets the legacy config and
refuses native `mcp.servers` layouts. For V2 use `opencode mcp list` and the
native MCP controls.

## Safety holds for optional tools

**Playwright CLI safety hold:** Do not run live `/devtools install playwright-cli`
or retry it. Preserve the existing Playwright CLI cache, npm config files, and
attestations until cache-write authority is qualified. Synthetic symlink and
hardlink tests showed that installer writes can affect files outside the cache.
See `docs/command-handbook.md`.

**Safety hold:** Do not run live ast-grep installation, retries, recovery, or
version probes, including `/devtools install ast-grep` and
`/devtools install all`, until process containment, bounded draining, and
recovery ownership and cleanup are qualified. Preserve existing ast-grep
journals and staged files.
`/devtools status` and `/devtools doctor` inspect managed state and may still
recommend installation; avoid them on live state that must be preserved or
remain unaccessed, and disregard that recommendation. Auto-slash can also route
an unspecified devtools install request to `install all`; do not execute it while
the hold applies. See `docs/command-handbook.md`.

Run `/digest run --reason manual` only after excluding other digest and index
writers for the entire operation. Leave automatic digest-on-exit disabled until
concurrency is controlled.

**Background safety hold:** Do not run live `/bg` mutations or use `/bg read`
or `/bg status <id>` on untrusted job records. Stored paths can cause file
truncation or disclosure, and process signals remain racy. Avoid `/bg`
diagnostics and listing commands on live state that must be preserved: store
access and noncooperating-writer races remain unsafe even though observed unsafe
locks are refused.
`/doctor`, `/doctor status`, and `/doctor run` include a background check, and
`/agent-pool health` invokes background status, so they share this risk.
Health refreshes and some swarm operations can also read background records;
avoid them when those records are untrusted. See
`docs/command-handbook.md` before using these flows.

## V1 gateway settings

The gateway reads `~/.config/opencode/my_opencode/gateway-core.config.json`,
then `.opencode/gateway-core.config.json` in the project, then plugin options.
`MY_OPENCODE_GATEWAY_CONFIG_PATH` replaces the two file layers. Objects merge
and arrays replace earlier values.

Omit `hooks.order` to use the guard set. Enable an individual hook with its
settings block, e.g. `{"executionStatus":{"enabled":true}}` for the
[optional sidebar](execution-status-sidebar.md). A custom order replaces the
default selection, including guards. An explicit empty order selects the
legacy full pipeline.
