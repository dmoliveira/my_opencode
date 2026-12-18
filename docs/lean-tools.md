# Lean V2 tools

[Setup](quickstart.md) · [Command cheat sheet](tooling-quick-ref.md) · [Measurements](lean-harness.md) · [All guides](index.md)

| Task | Jump to |
| --- | --- |
| Check a change | [Review](#review-a-change) · [Validation](#validate-a-change) · [Review pilot](#historical-review-pilot) |
| Pass work on | [Handoffs and pickup](#hand-off-work) · [PR verification](#verify-a-pull-request) · [Multiple checkouts](#compare-checkouts) |
| Read less output | [Filter logs](#filter-large-command-results) · [Patch excerpts](#inspect-a-large-diff) · [Search results](#page-through-search-results) |
| Measure session costs | [Context and cache](#context-pressure-and-cache-reuse) · [Profile drift](#compare-the-installed-profile) |
| Find code | [Navigation](#on-demand-code-navigation) · [Search by text](#find-the-owner-of-a-match) · [Definitions](#look-up-a-definition) · [Callers](#references-and-callers) |
| Customize V2 | [Skills](#project-skills) · [Models](#subagent-models) |

## Review a change

`/review` asks one read-only reviewer to find bugs introduced by your edits.
It shows staged, unstaged and non-ignored new files separately. Pick a narrower
scope when you already know what changed.

| Command | Scope |
| --- | --- |
| `/review security` | Local changes, with a specific focus. Also accepts `correctness` or `performance`. |
| `/review staged` | The index only. |
| `/review branch` | Commits since the merge base. Checks local `origin/HEAD`, `origin/main`, `main`, `origin/master`, then `master`, without fetching. |
| `/review commit <sha>` | One commit, relative to the first parent for merges. Use 7–64 hex digits. |
| `/review since <sha>` | That commit to `HEAD`. |
| `/review lane <sha>` | A worker’s verified base to `HEAD`, then each layer of local changes. The base must be an ancestor; resolve conflicts first. |

### Expand a preview

Use `page N` only when the preview header shows `next:`. If a single
tracked file is clipped, look for a `next:` command at the end. It points
to a hunk with an edit missing from the preview. Selecting the same file
again can repeat the preview. File numbers span sections and pages but
can change after edits. Check the path before expanding.

```text
/review page 2
/review file 2
/review staged file 2 hunk 3
/review commit <sha> page 2
/review lane <sha> file 2 hunk 1
```

Previews limit paths, lines and bytes. They skip common credential names,
untracked symlinks and binary files. File/directory replacements can hide an
overlapping path. Each section shows up to 40 safe paths per page, sampling
files before later hunks and sorting generated files and lockfiles last.
For ordinary edits in a multi-file patch, `diff --git` names both paths
once. Use `file N` for the original Git headers, including blob hashes.
In crowded previews, long additions and deletions yield space to later hunks
at a line break. Hard limits can still cut a line. Git provides one line of
context. A clipped hunk marked `[samples]` shows
removed and added lines that may not be adjacent. Use `file N hunk M` to
read the hunk in order. `[selected hunk complete]` applies only to that
hunk. Other hunks or files may still need review. Expansion scans at most
256 KiB per tracked file.
**Check reported gaps** before treating a review as complete.

The helper reads selectors from the child request through the local V2 API;
it never inserts a revision into a shell command. If the service is unavailable,
use `~/.local/bin/opencode-review commit <sha>` for the preview alone.
For a worker handoff, add `--tips` to the parent’s [lane verification](lean-harness.md#verified-writer-tips).
It returns each writer’s full `head`; a nonzero `pending` means the commit
omits local changes.

## Hand off work

**Summarize** with `/handoff`. It uses this conversation without tools.
To include a saved task, `/handoff task_123` adds one bounded Codememory read.
Use `/handoff oc dmoliveira/my_opencode task_123` to override the configured scope.

**Resume** with `/pickup`. It reads the worktree binding, not the last chat
summary. [Choose a task, session or next item](codememory-workflow.md#choose-one-read)
to make one other read instead. Neither shortcut writes tracking data.

**Ask about a saved record.** For an explicitly requested run,
[attach a reviewed text file](lean-harness.md#tool-free-handoff-reader):

```sh
opencode run --standalone --archived --agent handoff-reader \
  --title Handoff --file handoff.txt "What remains?"
```

For the same question across records, [repeat `--file`](lean-harness.md#grouping-handoffs)
and ask for each task ID. For long guides, [select complete sections](#complete-blocks-for-a-handoff).
The reader has no tools. Verify live Git state before editing.

## Validate a change

Start with `/check plan` to see what would run. `/check` checks branch commits,
the index and the working tree separately so that a reversal can’t hide a change.
For uncommitted edits only, use `/check local plan` (or `/check plan local`),
then `/check local`. Run the branch check before delivery.
[Shell equivalents →](tooling-quick-ref.md#review-and-test)

`make check-changed` compares against the merge base with local `origin/main`,
then `main`, then `HEAD`, without fetching. It skips empty whitespace ranges,
selects docs checks, Python tests and affected plugin packages, and uses
already-installed dependencies. Unmapped changes and shared configuration
trigger `make validate`. Changes to `opencode.json` or `scripts/selftest.py`
also run `make selftest`.

For targeted Python changes, `writer inventory` checks edited `scripts/*.py`
files before the tests run. It flags new, changed or missing writer calls,
including read-only `os.open` calls. Use module names such as `os.open`,
`shutil.copy2` and `tempfile.NamedTemporaryFile` so the checker can identify
these calls. It doesn't resolve import aliases. For `Path.rename` and
`Path.replace`, the inventory records `source -> target`. For shared JSON
writes it checks each caller's destination, including repeated writes to
the same path. Changes to the inventory manifest or the checker itself
trigger full validation.

### Read the result

- `Running` counts **files** for `compile` and `unittest`. Use
  `unittest: ran=10, skipped=1` for the observed test count, including skips
  and expected failures. If absent, the count is unknown.
- `check-changed: PASS` confirms the whole selection passed. Use
  `make check-changed CHECK_VERBOSE=1` or `python3 -B scripts/check_changed.py --verbose`
  to see each command start.
- A failure stops the run and prints the command. The checker skips setup
  noise before a complete failure report. If the output is clipped,
  [replay the private log](#replay-a-failure) instead of running the test again.

### How Python tests are selected

For a targeted Python script, the checker follows direct and indirect
imports through `scripts/` and `tests/`, including relative imports,
aliases and imports inside functions. If `pkg/__init__.py` imports the
changed script, tests that import `pkg.client` also depend on it. The
checker considers nested import roots because tests can change `sys.path`.
It uses Python's identifier rules:
`import ſample` can select a test for `sample.py`. It runs affected `test_*.py` files
and same-named tests of affected top-level scripts, including CLI tests.
This includes `tests/benchmark_*.py` entry points that have a matching
offline `test_benchmark_*.py`. Others still trigger full validation.

The checker and `impact` also recognize calls such as
`importlib.import_module("scripts.memory_lifecycle_command")` in files
with `import importlib`. Use a literal absolute module name as the first
argument. Strings keep their exact spelling. Loader aliases, names built
at runtime and changes to `sys.path` can escape this scan.

A test can also run a CLI or inspect its source without importing it.
For each edited script, the checker looks for its filename as a string
literal in `test_*.py`, such as `"git_diff_paths.py"`,
`"scripts/git_diff_paths.py"` or `"./scripts/git_diff_paths.py"`.
A matching name can also select a mock.

For a script that **imports** the edited code, the checker looks for a
Python command such as `[sys.executable, "-B", str(SCRIPT)]` in a test.
It prefers a filename in the script argument. If that argument uses a
variable, it looks for the filename elsewhere in the test file, which
can include unrelated fixtures. A filename alone, `python -c` or
`python -m` does not establish a script launch.
After editing a widely shared module, preview the extra direct and
indirect test counts with `/check local plan`.

The selector takes a [fresh snapshot](lean-harness.md#faster-python-check-selection)
of tracked and non-ignored Python files without importing them. A linked
file or ancestor in the scan, an incomplete read, a parse error in a candidate
or a selector dependency that fails to import triggers full validation
(1,200 files, 1 MiB each, 8 MiB total). Commands that build filenames
at runtime may need additional checks.
Unmerged index entries stop validation until the resolution is staged.

## Historical review pilot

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

## Filter large command results

Use `agent_bash.py` from the [shared checkout](https://github.com/dmoliveira/agents.md)
to preview long output. Resolve it once from the real `AGENTS.md` or set `shared_scripts`
to the `scripts` directory of a trusted checkout. Keep the cwd in the working repository.

```sh
shared_scripts=$(python3 -c 'from pathlib import Path; print(Path("AGENTS.md").resolve(strict=True).parent / "scripts")')
python3 "${shared_scripts}/agent_bash.py" --view checks --max-bytes 2400 -- make validate
python3 "${shared_scripts}/agent_bash.py" --view matches --max-bytes 1200 -- rg --sort path -n --with-filename --no-heading --color never 'changed_files' scripts tests
python3 "${shared_scripts}/agent_bash.py" --view ci-brief --timeout 900 -- gh pr checks 42 --watch --interval 20
```

### Replay a failure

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

### Inspect a large diff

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

### Page through search results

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

### Verify a pull request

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

### Compare checkouts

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

## Context pressure and cache reuse

In an active V2 session, start with `make context BRIEF=1 CACHE=1` or
`python3 scripts/lean_context.py --brief --cache`. One snapshot shows room
until compaction, the cost of the first request and how much uncached input
came from prompt growth versus a gap in reuse. It reads counts, not chat text.

| Question | Run |
| --- | --- |
| How close am I to compaction? | `make context BRIEF=1` |
| Which requests cost the most? | `make context CACHE=1` |
| What did the whole session use? | `make context TOTALS=1` |
| Did my installed profile change? | `make context` |

### Window or session?

The window starts over at compaction. For prompt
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

### Investigate a gap in reuse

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
when counters are missing or invalid. When a step reports both input and
cache writes, their sum must equal the prompt size minus cache reads.
A first step marked `compaction` is the cost of reading the new window,
not of generating its summary.

### Interpret unpaired requests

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

### Compare the installed profile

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

### Compare matched runs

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

For long sessions, OpenCode normally prepares a summary in the background.
This avoids a pause but retains work done while the summary was pending.
If reducing repeated input matters more than latency, set
`"compaction": { "background": false }` in a V2 project config.
See the [local comparison](lean-harness.md#long-sessions) and
[compaction settings](https://opencode.ai/docs/compaction/).

## On-demand code navigation

Run from a Git worktree, pointing at the script in this checkout. No server,
index or model is needed. Pick a starting point:

| What you know | Mode |
| --- | --- |
| A file path | `outline` lists headings or signatures; `impact` finds affected files. |
| A string or CLI option | [`focus`](#find-the-owner-of-a-match) finds the matching lines and their owners. |
| A function or class | [`resolve` or `show`](#look-up-a-definition) prints the definition. |
| A section to share | [`show --whole`](#complete-blocks-for-a-handoff) keeps it intact. |
| A name to trace | [`symbol` or `callers`](#references-and-callers) locates uses or call sites. |

```sh
make code-context MODE=symbol QUERY=changed_files
python3 scripts/code_context.py outline scripts/lean_review.py
python3 scripts/code_context.py impact scripts/check_changed.py --scope tests
python3 scripts/code_context.py outline docs/lean-harness.md
```

### Find the owner of a match

When you know a string but not its owner, use `focus` on Python or
Markdown files. For example, follow a CLI option from its implementation
through its tests and documentation:

```sh
python3 scripts/code_context.py focus scripts/lean_context.py tests/test_lean_context.py docs/lean-tools.md --literal=--cache --literal=--totals
python3 scripts/code_context.py focus scripts/lean_context.py args.cache args.brief --also docs/lean-tools.md BRIEF=1
python3 scripts/code_context.py focus scripts/lean_context.py tests/test_lean_context.py -e cacheRead --context 0
```

`-e` / `--literal` applies each literal to every path. Without it, list
one path and its literals, then use `--also PATH TEXT` for other lookups.
Use up to eight file/literal pairs. Matching is case-sensitive, including
comments and strings. `:` marks hits and `-` marks nearby lines.

`@` labels the enclosing Python definition or nearest Markdown heading.
For Markdown, the number immediately after `@` is the heading line,
followed by the title. For example, `@ 2 42 Queue` means the heading
`42 Queue` starts on line 2. Use `42 Queue` as the title in `show`.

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

### Continue a search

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

### Look up a definition

```sh
python3 scripts/code_context.py resolve cache_share failure_offset --scope scripts
python3 scripts/code_context.py show scripts/check_changed.py changed_files --max-bytes 4096
python3 scripts/code_context.py show tests/test_code_context.py CodeContextTest.run_cli
python3 scripts/code_context.py show scripts/selftest.py run_script run_script_layered run_oc_json
python3 scripts/code_context.py show scripts/code_context.py imports_target --also scripts/check_changed.py importing_tests
python3 scripts/code_context.py show docs/lean-harness.md 'Offline review replay'
python3 scripts/code_context.py show docs/lean-harness.md 'Cache triage' --also scripts/lean_context.py cache_share --max-bytes 4096
```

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

### Complete blocks for a handoff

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

### References and callers

```sh
python3 scripts/code_context.py symbol changed_files --limit 6 --max-bytes 1200
python3 scripts/code_context.py symbol changed_files importing_tests --scope scripts
python3 scripts/code_context.py symbol recent_growth cache_diagnostics usage_report --definitions
python3 scripts/code_context.py callers changed_files --scope tests
python3 scripts/code_context.py callers recent_growth cache_diagnostics usage_report
python3 scripts/code_context.py callers recent_growth usage_report --together --scope tests
```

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
relative Python imports, and conventional test paths. For example,
`impact src/pkg/__init__.py` finds `import pkg.client`,
`from .client import run` inside `pkg` and
[literal `importlib` calls](#how-python-tests-are-selected) such as
`importlib.import_module("pkg.client")`. JS/TS, Rust and Go use the LSP helper's
patterns; `text` is a possible match. Impact stays within the language
family. Verify hits and use the language server for precise types.
Results include eligible tracked and non-ignored new files under the cwd.
Generated paths, common credential names and linked files are excluded.
Scans stop after 1,200 files or approximately 16 MiB, skip sources over
1 MiB and report gaps. Default output is 25 hits / 3,200 bytes.

## Project skills

The global profile includes [`@music-composition` and `@music-rendering`](studio-skills.md#compose-and-render-a-loop).
For game development, scientific studies or delivery, [enable a pair of
Studio skills](studio-skills.md#enable) in the projects that use them.

The lean profile hides the `orca-cli`, `orca-computer-use` and `orchestration`
skills so routine worktree requests don’t invoke `orca skills get`. The
Orca status plugin is independent. Google ADK skills are also opt-in.

For a project that needs one of these skills, append the matching
[skill permission](https://opencode.ai/docs/skills/#permissions) to
`permissions` in the project’s `opencode.jsonc`:

- **Orca** (requires the CLI): `{ "action": "skill", "resource": "orca-cli", "effect": "allow" }`. Use one rule per ID.
- **Google ADK:** `{ "action": "skill", "resource": "google-agents-cli-*", "effect": "allow" }`.

Rules match IDs regardless of source. A deny rule blocks both discovery
and explicit loading. Keep the selection stable across turns.

## Subagent models

For a read-only code search, explicitly ask to use `explore`. The profile
sets `agents.explore.model` to `openai/gpt-6.1-terra#medium` based on the
[matched lookup benchmark](lean-harness.md#model-routing). Check availability
in `/models` before installing. To inherit the parent model instead, remove
the `explore` override from the configuration that sets it.

`general` and the hidden `/review` agent [inherit the parent's model](https://opencode.ai/docs/agents/#model).
The title model is independent. `/check`, `/handoff`, `/pickup` and `/btw`
use the current session model. No extra routing request runs on each prompt.
Use `opencode stats --days 7 --models --cost` for overall usage.

[↑ Back to the tool index](#lean-v2-tools) · [All guides](index.md)
