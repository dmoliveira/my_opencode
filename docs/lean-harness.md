# Lean harness measurements

Looking for commands? Start with the [quick reference](tooling-quick-ref.md).
This notebook records how the workflows were tested and what the results mean.
Measurements for the V1 installer, gateway and command templates refer to the
[historical integration](https://github.com/dmoliveira/my_opencode/tree/v1.0.0).

| Question | Evidence |
| --- | --- |
| How do I reproduce a comparison? | [Paired runs](#paired-flow-benchmark) · [Matched coding tasks](#matched-coding-tasks) · [Model routing](#model-routing) |
| Which checks and reviews save time? | [Local checks](#local-check-selection) · [Review pilot](#historical-review-pilot) · [Read-only routing](#read-only-routing) |
| How do I spend fewer tokens? | [Prompt cache](#prompt-cache) · [Cache triage](#cache-triage) · [Long sessions](#long-sessions) |
| When should I split work? | [Overlapping waits](#overlapping-waits) · [Worker review](#worker-verification-and-review) · [Checkout handoffs](#local-checkout-handoffs) |
| What do integrations cost? | [CLI startup](#session-cli-startup) · [Codememory](#opt-in-codememory-integration) · [Plugins](#standalone-plugin-overhead) · [Runtime checks](#runtime-checks) |

## Paired flow benchmark

Use the updated shared checkout (override `shared` for a separate worktree).
The first command checks capabilities. Only the benchmark uses authenticated
model calls. Specify cases explicitly. It runs archived standalone sessions,
with isolated homes, existing OpenCode credential storage, disposable Git
fixtures and task-specific tool permissions. Reports contain counts, not
answers, code or commands.

```sh
shared=$(python3 -c 'from pathlib import Path; print(Path("AGENTS.md").resolve(strict=True).parent)')
make integration-check SHARED_TOOLS="$shared"
python3 tests/benchmark_lean_flow.py --shared "$shared" --model 'openai/gpt-6.3-astra#low' \
    --case review --case checks --case traceback --case outline --case definition --case related --case callers --case skills --case parallel > flow.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --compact --input flow.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input flow.json
```

Review compares a sequential staged preview with the new helper on two
seeded boundary errors. Checks, outline and definition compare raw versus selected
evidence. `report` compares [mixed diagnostics and a unittest-only summary](#isolating-unittest-reports)
from one failed run. `compact-report` compares [two complete views](#keeping-middle-failures-visible)
of seven subtest failures. `mixed-report` and `mixed-file` measure
[filtering and delivery](#recovering-a-mixed-check) separately.
`traceback` compares the full log with just the fourth failure replayed
from it. `callers` compares two reference lists
and a file outline with a batch of caller lookups. Substitute `--case together`
for `--case callers` to use `--together` on the same question. These are two
presentations of one task, not independent accuracy samples. Skills uses seven
unrelated synthetic descriptions. `--case cache` compares the compact JSON
and brief text verdicts for the same strict cache regression. `--case reuse`
compares those views when one run saves a turn. `--case turn-cache`
asks which changes occurred [after a tool and on resumption](#cache-reads-across-user-messages).
`handoff` and `inline-cache` compare [supplying small records in the first
request](#one-request-handoffs) with a separate file read.
`reader` and `reader-pr` hold the attachment fixed and compare
[`build` with `handoff-reader`](#tool-free-handoff-reader).
`reader-batch` holds the reader fixed and [groups three records](#grouping-handoffs).
`lane-tips` compares [two reports about the same four writers](#verified-writer-tips).
`checkout-summary` compares [three local checkout reports](#local-checkout-handoffs)
with Git's file-by-file status for the same roots.
`checkout-remote` compares [live tracking checks](#live-remote-handoffs)
with a local summary and two lists of refs.
`merge-check` compares [one verified merge receipt](#checking-an-activated-merge)
with PR, Git and digest evidence for the same checkout.
`ci-brief` holds the reader fixed and compares [two CI handoffs](#compact-ci-handoffs).
`doctor-brief` compares [detailed and brief readiness JSON](#doctor-handoff-evidence)
with the same four checks and reader.
`diff-index` compares all change samples with a [file index and one hunk](#indexed-git-diffs).
`diff-hunk` compares [two replays from the same patch row](#reviewing-one-git-hunk).
`diff-sides` compares a full patch with [two-sided samples](#two-sided-git-samples).
`--case ci`, `--case actions`, `--case actions-report` and `--case matches`
replay an entire saved log versus a job summary, [failed step excerpts](#failed-actions-steps)
or a file index. `--case pr` and `--case pr-file` measure
[pull request snapshots](#pull-request-snapshots) and their delivery.
These tasks measure model consumption of
one evidence file; local preparation is outside the model timer.
The [guide cases](#whole-sections-or-a-full-attachment) include the time
to select sections, either before attachment or in a shell call. The
evidence and direct lookup pairs reuse the same project and home paths,
rebuilding the private home for each arm. `related` compares three individual `show`
commands with one batch, timing the actual tool calls and checking that
both return identical source. `resolve` uses the same question without
providing the file paths. `symbols` compares three reference searches
with one declaration-only scan, also timing the actual tool calls.
`focus` compares reading three complete files with a single
[literal lookup](#focused-excerpts) across the same files.
`focus-fit` compares [one adaptive page](#fitting-more-matches-on-one-page)
with fixed one-line context and the requested continuations.
`focus-resume` measures [three remaining reads](#resuming-several-files)
separately and in one call, with identical evidence.
`focus-owners` compares [owner counts](#finding-owners-without-excerpts)
with matching lines alone when the task needs names and counts.
`continue` splits that question over two messages in the same archived
session. `group` and `group-full` [vary the message boundary](#grouping-known-questions)
while keeping the evidence fixed. `shrink` compares a step table with
a [cache breakdown](#shrinking-requests-and-resumed-sessions).
`shrink-recovery` checks [the very next read](#cache-reads-after-a-shrink)
and distinguishes the worst subsequent gap from an unrelated one.
`triage` compares two session diagnostics with a single combined call
against the same [checkpoint counters](#one-snapshot-for-pressure-and-cache).
`gap` checks whether the [largest individual gap](#locating-a-large-gap)
can be distinguished from a larger shrink and a smaller, later gap.
`totals` compares two commands with one for the same
[window and session counters](#window-and-session-totals).
`receipt` runs [the same local validation](#concise-check-results) with
and without the command trace.
Runs alternate which side goes first;
`--candidate-first` reverses that order.

For a balanced comparison, `--both-orders` on `benchmark_lean_flow.py` or
`benchmark_lean_v2.py` runs each pair again in the opposite order. This
doubles the model calls. A single report contains distinct `:baseline-first`
and `:candidate-first` task IDs, ready for strict evaluation. Each task
reuses the same absolute paths with fresh runtime state. Evidence cases
generate their inputs once across all four calls. The two observations
are repeats of one task, not two independent accuracy samples.

Add `--by-order` to the shared evaluator for these paired results. It
matches full task IDs before the order suffix and shows signed changes
for baseline-first, then candidate-first. `opposite` counts tasks whose
deltas switched sign before aggregation. See [reading both orders](#reading-both-orders).

For `callers`, `traceback`, `cache` and `matches`, one balanced run built
four evidence fixtures instead of eight. Five alternating local trials
after warm-up took 922 → 479 ms median for preparation and grading with
model calls stubbed out. The number of model calls stays the same.

Lookup cases also prepare one repository per case. Each arm gets a
fresh copy at the same path, so an earlier attachment, generated file
or index change cannot reach the next trial. Independent read-only
preflight commands run up to four at once. Their results and failures
are consumed in command order. The measured model requests still run
in sequence, and `guide-excerpt` still times the actual extraction.

On macOS with Python 3.12, four alternating comparisons against `b9f10794`
covered `symbols`, `resolve`, `related`, `focus-resume`, the four `guide-*`
cases and `receipt` in both orders. With the model stubbed out, median
preparation and grading time fell from 7.337 to 3.271 s. Fixture commands
fell from 62 to 32. All 36 prompts, configuration files, source contents
and attachments matched.

The same 39 offline flow, V2 and prompt tests took 16.709 → 12.774 s
median across four alternating pairs. The lookup fixtures launched
108 → 77 commands, with identical output for all 28 distinct Python
probes. The `receipt` test alone was slower (3.033 → 3.495 s median);
it runs the checker four times in fresh copies of a committed repository.

`parallel` explicitly launches two restricted
writer CLIs in different worktrees, verifies their paths and uses a
separate parent CLI for integration review. It sums all three sessions'
usage once, and measures wall time including setup and integration against
one direct implementation. Both must produce the exact expected files.
The parallel fixture uses the same model in every role to isolate overhead.

Prefer a new default only with no lost cases or unexplained extra turns
and at least 15% less uncached input or 20% faster completion. Compare
individual tasks, not just aggregate savings.
`--strict-tasks` fails on task-level increases in tokens, uncached input,
time or tool calls even when other tasks compensate. Drop `--compact` to
find the affected IDs in the saved results. Inspect timing and cache
variance before drawing conclusions.

Both V2 benchmarks record the first request's prompt and cache-read
counts within the totals. The updated shared evaluator reports
`comparison.prompt_delta_by_phase`: `initial` covers the first request
of each session, `followup` the rest. For parallel work, each writer
and the parent contribute one initial request. The detailed report shows
`tasks.<id>.delta.prompt_by_phase`. Earlier runs without these fields
still compare normally; don't mix instrumented and older rows in one file.

### Local evidence (OpenCode 2.5.1, macOS, 2026-12-13)

One alternating run on `openai/gpt-6.3-astra#low`, with `review`, `checks`,
`outline`, `parallel` in that order. Uncached input includes writes. Prices
were unavailable. Each row is a small fixture, not an average across projects.

| Case | Pass | Turns | Total tokens | Uncached input | Seconds |
| --- | --- | --- | --- | --- | --- |
| Two boundary defects | no → yes | 2 → 2 | 3,864 → 2,775 | 2,684 → 1,587 | 5.037 → 4.848 |
| Failure surrounded by progress | yes → yes | 2 → 2 | 3,498 → 2,544 | 2,422 → 1,464 | 4.410 → 5.366 |
| Python signature lookup | yes → yes | 2 → 2 | 4,203 → 2,561 | 4,144 → 1,475 | 5.223 → 4.795 |
| Two constant edits vs parallel writers + review | yes → yes | 3 → 8 | 5,943 → 14,047 | 2,339 → 5,772 | 8.220 → 13.274 |

The first three together used 11,565 → 7,880 total tokens, with six
turns on either side. Elapsed time increased 0.339 s. Including parallel
work, the evaluator flagged five extra turns, three extra calls, 4,419 more
tokens and 5.393 s more elapsed. Replaying that saved report with
`--strict-tasks` also flagged **3,433 more uncached input tokens** on
`parallel`, hidden by a **1,291-token reduction** across all four tasks.
The separate two-trial `skills` report passed the strict check even though
the cache hit rate fell in one trial. Keep direct work as the default. The
parallel flow is for explicitly requested independent work, not tiny edits.

With `7f53c4b1` as the tip, replaying the last 50 first-parent commit
previews showed at least one changed line in 160 → 295 of 440 eligible
file/commit pairs. All eligible files had such a line in 17 → 49 commits;
combined preview bytes fell from 380,702 to 312,031. The 40-path cap still
matters. This measures breadth, not completeness or general defect recall.

### Overlapping waits

Use [background execution](parallel-wt-playbook.md#visible-jobs) when there
is independent work to do. tmux adds a visible terminal. The extra model
turns in the two-edit experiment above came from delegation and review.

On macOS with tmux 3.8a, two Python processes each printed 100 progress
lines, waited 250 ms and exited with 0 and 7 respectively. Six alternating
trials returned both statuses: median **545 ms serial, 273 ms concurrent,
308 ms in two detached panes**. The tmux arm included starting a private
server, waiting on `pane-died` hooks and listing the exit codes.

For a worker activity check, `scripts/lean_panes.sh "$group"` queried
`/api/session/active` once instead of launching four concurrent
`opencode api get /api/session/$id` commands. With four idle sessions on
a private OpenCode 2.5.1 service and two windows of stand-in terminals,
both identified all four as inactive. Six alternating trials after warm-up,
including the tmux lookup, took 65.5 → 63.3 ms median. The benefit was
fewer service calls. Neither local experiment called a model or measured
billed tokens.

### Worker verification and review

Two disposable writer worktrees at the parent's commit, nine alternating
measurements after warm-up on macOS. Times include Git operations inside
the shared lane checker, excluding Python startup. Output counts matched.

| Check | Git calls | Median ms (`11ad41d` → `483a434` in agents_md) |
| --- | ---: | ---: |
| Clean preflight | 20 → 6 | 118.0 → 36.2 |
| Verify pending edits | 22 → 6 | 112.2 → 32.6 |
| Verify commits plus pending edits | 22 → 10 | 99.3 → 46.7 |

An inherited parent index previously hid a worker's staged out-of-scope
edit when the worktree had reverted it. The new checker rejects redirected
indexes and duplicate writer branches. Use `--verify` before reviewing
the worker diff; a preview cannot establish path ownership.

In the mixed fixture, `opencode-review lane <base>` kept all six change
markers in one call. Median CLI time was 87.5 ms versus 112.4 ms for
`since <base>` and a local preview separately, with 952 vs 932 output
bytes. In a disposable OpenCode 2.5.1 service with a loopback provider,
the same comparison used two vs four reviewer requests and 6,049 vs
11,180 serialized message bytes. This measures request size, not billed
tokens or review accuracy. On 41 files per layer, page two reached all
four last files, and `file 164` isolated the last untracked file.

### Local checkout handoffs

Use `python3 "$shared/scripts/checkout_summary.py" . ../client ../docs`
for local revisions and pending work across repositories or linked worktrees.
The command reads up to eight roots in argument order, with at most four
concurrent Git calls. `clean` refers to the index and worktree, independent
of divergence. `vs origin/main +0 -0` refers to the local tracking ref.
`?` means the distance is unknown; `no-upstream` means Git reported none.
An unborn HEAD appears as `(initial)`. Zero change counts are omitted.
Conflicts have a separate count. Renames count as deletion and addition.
Use [lane verification](#verified-writer-tips) for writer ownership and ancestry.

The comparison used `git status --porcelain=v2 --branch --ahead-behind -z`
with renames disabled, all untracked files and submodule changes included.
Each row agreed with independent branch, revision, ahead/behind, diff and
untracked-file queries on Python 3.12 and 3.14.

| Checkouts | Git bytes | Summary bytes | Parallel Git ms | Summary CLI ms |
| --- | ---: | ---: | ---: | ---: |
| Five local roots | 1,485 | 431 | 28.10 | 77.46 |
| Eight disposable worktrees | 7,071 | 739 | 28.39 | 84.23 |

These are medians from 12 alternating pairs on macOS with Python 3.12.
The CLI includes interpreter startup; the parallel Git probes used an
existing process. The smaller handoff cost about 50 ms extra per batch.

```sh
python3 tests/benchmark_lean_flow.py --case checkout-summary --both-orders --model 'openai/gpt-6.3-astra#low' > checkouts.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input checkouts.json
```

The reader fixture uses three checkouts of two disposable repositories.
One branch diverged and a staged change was reversed in the worktree.
The attachment used numbered, newline-delimited status reports or the
corresponding summary (841 → 241 bytes). OpenCode 2.5.1 returned four
exact answers, one turn each, with no tools or cache reads. Uncached input
fell from 1,774 to 1,332 tokens (24.9%), and total tokens from 1,816 to
1,374. Elapsed time fell from 5.417 to 5.022 seconds. **Strict evaluation
failed** on per-task latency: −0.456 s baseline-first, +0.061 s candidate-first.

### Live remote handoffs

The local `+0 -0` counts can stay unchanged after someone pushes.
Use the shared helper from `2be33bb6` to check the named remote without
fetching or moving any local ref:

```sh
python3 "$shared/scripts/checkout_summary.py" --remote origin . ../client ../docs
```

`tracking=current` means the tracking ref matches the advertised tip.
HEAD can still be ahead or behind. `tracking=stale live=OID` gives the
different advertised tip. `tracking=unknown live=OID` means Git reported
no local distance. `target=` shows the remote branch when it differs
from the local label. `remote=unlisted` means the exact branch was not
advertised. `remote=skipped` means this checkout had no matching upstream
branch. A failed lookup stops the batch without a partial report.

From `0390f03b`, pass linked worktrees together to share one listing
when Git reports the same common config and a single absolute remote
URL. Each worktree keeps its own status and tracking comparison. Separate
clones, relative targets, includes, URL rewrites and worktree overrides
use independent queries. No listing carries over to the next invocation.

Across eight disposable worktrees on macOS, the previous local summary
plus upstream mappings, tracking IDs where needed and remote listings
took 1,553 bytes (1,133 with mappings known). The new report took 885
bytes. Both mapped workflows made six remote queries. Ten alternating
Python 3.12 pairs took 96.83 → 95.07 ms median using file transport.

```sh
python3 tests/benchmark_lean_flow.py --case checkout-remote --both-orders --model 'openai/gpt-6.3-astra#low' > checkout-remote.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input checkout-remote.json
```

The reader fixture has five worktrees with one known local remote. The
baseline attaches the local summary, `show-ref` tracking IDs and one
`ls-remote` branch list. With the original independent checks, preparing
those reports outside the model timer took 63.67 → 92.94 ms median in ten
alternating pairs.

OpenCode 2.5.1 returned four exact answers in one request each, with no
tools or cache reads. Evidence fell from 979 to 564 bytes and uncached
input from 1,978 to 1,534 tokens (22.4%). Total tokens fell from 2,006
to 1,562. Elapsed time fell from 6.285 to 5.010 s, but **strict evaluation
failed** on one latency regression: −1.299 s baseline-first and +0.024 s
candidate-first.

#### Shared remote listing cost

Against `2be33bb6`, five disposable worktrees tracking the same GitHub
branch over HTTPS took 1,176.59 → 674.68 ms median (−42.7%). All four
alternating pairs were faster. Each CLI run returned the same 705 bytes.
These measurements include Python startup and network time.

On file transport, the extra local config probes cost slightly more than
the saved queries. In 12 alternating pairs per case on macOS/Python 3.12:

| Workload | Remote listings | Median CLI ms | Report bytes |
| --- | ---: | ---: | ---: |
| Five linked reader fixtures | 5 → 1 | 86.15 → 88.18 | 564 |
| Eight mixed worktrees | 6 → 1 | 94.24 → 95.14 | 885 |
| Eight offline | 0 → 0 | 44.58 → 44.90 | 620 |
| One remote check | 1 → 1 | 50.12 → 50.33 | 143 |

Git traces on Python 3.12 and 3.14 agreed on query counts. Both reader
attachments, the question and expected answer stayed byte-identical.

### Verified writer tips

When collecting a handoff from explicitly requested writers, add `--tips`
to the existing verification. Use the original lane order, shared paths
and full preflight SHA. For example:

```sh
python3 "$shared/scripts/check_lanes.py" --lane ../parser src/parser --lane ../tests tests/parser --shared docs Makefile --verify "$base" --tips
```

The first line counts distinct changed paths. Each numbered lane gives
the observed full `head` and the path counts for `committed` (base to
head) and `pending` (index, worktree and non-ignored new files). A path
can appear in both. Check the actual diffs before integrating; repeat
verification if a writer moves.

The shared checker already collects these facts. Against verification
followed by bounded parallel status and diff reads, `--tips` returned
identical reports with fewer Git calls. Eight alternating pairs per size,
Python 3.12 on macOS, excluding interpreter startup:

| Writers | Git calls | Median ms |
| ---: | ---: | ---: |
| 1 | 8 → 6 | 42.53 → 30.54 |
| 2 | 14 → 10 | 46.91 → 35.29 |
| 4 | 23 → 16 | 50.66 → 36.98 |
| 8 | 47 → 32 | 110.58 → 68.73 |

```sh
python3 tests/benchmark_lean_flow.py --case lane-tips --both-orders --model 'openai/gpt-6.3-astra#low' > tips.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input tips.json
```

This case creates four disposable worktrees without launching workers.
It attaches either the ordinary summary with Git status and path lists
or the verified tips to `handoff-reader`. One writer has two committed
and two pending paths but only three distinct changes. All four answers
were exact on OpenCode 2.5.1, one request each, no tools or cache reads.
Evidence fell from 769 to 362 bytes, uncached input from 1,718 to 1,366
(20.5%), total tokens from 1,758 to 1,406 and elapsed time from 5.133
to 4.760 s. Strict evaluation passed.

### Offline review replay

Run from the repository root with local history. The first command measures
the default preview; the second follows up to four pages of one large commit.
Neither calls a model.

```sh
python3.12 -B tests/benchmark_review.py --tip 7f53c4b1
python3.12 -B tests/benchmark_review.py --tip 0629111ee --count 1 --pages 4
```

On the same 50 first-parent commits, comparing `a02530ca` to batched Git
reads on macOS reduced Git calls from 499 to 202 (worst preview 44 → 5).
Median in-process preview time was 47.6 → 21.7 ms, maximum 268.9 → 32.0 ms.
First-page output was nearly flat (312,031 → 312,179 bytes). The replay
counts file sections with a visible `+` or `-` line, excluding `+++ ` and
`--- ` headers. Using that same counter on both versions gave 294 → 320
file/commit pairs and 3,485 → 3,495 changed lines. This counter differs
from the earlier exploratory comparison above.

The four-page run showed changed lines for all 160 eligible files in
`0629111ee`, with 16 Git calls and 35,252 bytes across four bounded results.
A disposable OpenCode 2.5.1 service with a local test provider also confirmed
`/review staged page 2` returned only file 41 from a 41-file fixture.

### Historical review pilot

`benchmark_review.py` counts visible lines, not findings. After #861 changed
the `next:` hint, its four-page example stopped at 40 files. Reading the
page counters instead restored 160 files, 389 changed lines and 16 Git calls
on `0629111ee`. The historical reviewer benchmark below measures whether the
actual `/review` child diagnoses the introduced defect.

Run from a full local clone with Python 3.11+ and OpenCode V2:

```sh
python3 -B tests/benchmark_review_history.py discover
python3 -B tests/benchmark_review_history.py compare --model 'openai/gpt-6.3-astra#low'
```

`discover` lists curated cases and up to 12 new leads. It examines up to 32
fix, revert or rollback subjects among the last 200 first-parent commits.
For each fix it traces one replaced Python line. `prior` is the commit
that last changed that line. `comparison` is a separate change from the
same file's recent history, or `-` if none qualifies. Both revisions must
pass the snapshot's file and mode checks across **all** changed paths.
Discovery reads local Git history without checking out revisions.

Neither suggestion is a label: a consumer can break when a different file
changes. Inspect the fix and verify the behavior on historical revisions
before adding a `Case`. Never show the fix or the grading key to the
reviewer. The pilot has one finding per positive:

| PR | What qualifies | Verification |
| --- | --- | --- |
| #832 | Byte filtering drops equivalent Python imports from test selection | #876 identifier regression |
| #834 | Uncached input omits the first or unpaired request | #836 window accounting regression |
| #861 | Scoped continuation hints stop multi-page benchmark replay | Four-page example above |

Controls #874, #860 and #868 cover check receipts, batched lookups and
handoff configuration. They have no known introduced defect for this pilot.
They are not guaranteed bug-free.

Before adding the two opt-in cases below, we compared discovery on four
overlapping 200-commit windows ending at `3c96cf53`, `439aa13d`,
`c00a41f5` and `d41d34ef`. The original 12-fix search returned 48 rows.
Only two were new, distinct owners within their window that passed the
original snapshot builder. Batching and screening returned 15 usable rows
(seven unique revisions) and six possible same-file comparisons. The
median combined time rose from 552 ms to 1,136 ms. Widening the old
search to the same 32-fix limit found the same owners in 124 rows,
took 1,463 ms and used 318 Git calls versus 122. These are offline
discovery costs over six runs per window, not reviewer performance.

Two **opt-in positives** came from the same-file search. To review
only these revisions:

```sh
python3 -B tests/benchmark_review_history.py review --case 575 --case 540 --model 'openai/gpt-6.3-astra#low'
```

- **#575** targets intermediate commit `5cb0a47e`, fixed in `adff2fa6`
  before merge. The historical `ox_command.py ux --json` lost both
  `recommended_mcp_profiles` (`playwright`, `web`) while still recommending
  browser setup. Clearing the design profiles alone was intentional.
- **#540** (`faf2cad1`) looked like a possible comparison until replay
  exposed a separate regression. More `ox-review` keywords increased the
  scoring denominator. With an empty config, the historical auto-slash
  detector scored `review and improve` at 0.7929 on the parent,
  0.6346 on the change (below 0.75), then 0.8492 after #551. The old
  end-to-end self-test still matched because it hit two phrases.

`review` runs only the baseline. `compare` alternates which arm goes first,
changing just one instruction: on partial previews, inspect changed code
and check boundaries and consumers. The pilot costs **6 or 12 reviews**
respectively, plus one tool-free parent per review. Repeat `--case 832`
with other numbers for a subset. `compare --both-orders` doubles the calls;
the two orders are repeated observations, not independent bugs.

Each trial runs a private V2 server, the profile's `/review commit SHA`
command and the current helper. The shallow local repository contains the
merge and its parents. Only regular source/test context and approved changed
files are checked out. Local edits, later history and historical OpenCode
configuration stay out of the workspace. OpenCode uses its own live credential
store; parent and reviewer sessions are archived. The benchmark times server
startup through the parent response and counts both sessions once, including
denied tool attempts. Snapshot construction and grading are outside the timer.

The CLI prints a new `runtime/eval-ID` directory (or specify a fresh `--out`).
Keep `reviews.json` private: answers can quote source. Grade the randomized
entries **before** reading `key.json`. Set `caught` to a boolean: require the
actual cause and impact, not just a matching path. Set `noise` to the number
of unsupported findings on a control. Check unexpected findings against that
revision; exclude real bugs and coverage notices. Leave unresolved grades
null. Incomplete or mismatched sets cannot produce a verdict.

```sh
run=runtime/eval-ID  # substitute the printed directory
python3 -B tests/benchmark_review_history.py report "$run"
python3 -B tests/benchmark_review_history.py report "$run" --pairs > "$run/pairs.json"
shared=$(python3 -c 'from pathlib import Path; print(Path("AGENTS.md").resolve(strict=True).parent)')
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input "$run/pairs.json"
```

`--pairs` is for `compare` only. Add `--by-order` to the evaluator for
both orders. A positive passes if caught; a control passes at zero noise.
Report recall and noise separately: aggregate passes can hide lost bugs.
`visible` means a specific changed line appeared in a successful tool result,
not that the model understood it or saw all relevant context.

`failed_by_tool` breaks down failed calls by tool name. `failed_only_turns`
counts turns that attempted tools but got no successful result. Two failed
calls in one turn count once; a failed shell call alongside a successful
read counts as a failure but not a lost turn. Both fields are `null` for
older runs that recorded only the total.

This is a pilot, not a default-selection gate. Grow toward 20 verified
introducing PRs and 20 comparable controls. Reserve about a third outside
tuning, repeat the unchanged baseline to estimate variability, then compare
on the held-out set before promoting a rule.

#### First matched run (OpenCode 2.5.1, macOS, 2026-12-15)

One alternating `compare` run on `openai/gpt-6.3-astra#low` with the six
cases above. All twelve reviews reported no confirmed defect. Coverage notes
were not counted as findings. Zero noise here is compatible with a reviewer
that never flags anything.

| Metric | Current | Extra instruction |
| --- | ---: | ---: |
| Known defects caught | 0/3 | 0/3 |
| Defect lines seen | 0/3 | 2/3 |
| Unsupported findings per control | 0 | 0 |
| Model turns | 26 | 37 |
| Tool calls (failed) | 14 (6) | 34 (6) |
| Uncached input | 25,608 | 57,675 |
| Total tokens | 60,788 | 166,924 |
| Seconds | 97.141 | 142.443 |

The candidate saw the target lines for #834 and #861 but missed both
defects. Strict evaluation failed: 11 more turns, 20 more calls, 106,136
more tokens and 45.302 more seconds at the same 3/6 passes. Uncached
input rose on every case. Prices were unavailable. Keep the rule experimental.

Replaying the 12 archived trials identified six denied shell calls per
arm. Each occupied a separate turn without a successful tool result.
Eleven attempted Git commands and one attempted `ls` and `sed`. All 24
`read` calls succeeded. The replay reproduced the usage and scores above.

#### Reviewer tool and continuation checks (2026-12-17)

For an isolated prompt comparison, `benchmark_lean_v2.measure` ran the
reviewer instructions and permissions in archived standalone sessions
with `openai/gpt-6.3-astra#low` on OpenCode 2.5.1. Both sides received
identical helper output from `3c96cf53` and the same snapshot paths. This
measures the model's tool choices without child dispatch or a parent turn.

Simply directing follow-ups to `read` eliminated five denied shell calls
but raised uncached input from 27,105 to 41,849 tokens. A second trial
reversed the order, limited reads to checking specific suspected defects
and asked for a `next:` hint or a scoped file expansion. Replaying the
five partial reviews' suggestions produced **1 → 5** usable `/review`
commands. Both arms still missed all three labeled defects.

| Matched inputs | Turns | Failed calls | Total tokens | Uncached input | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Six historical snapshots | 18 → 14 | 3 → 0 | 56,243 → 35,249 | 25,496 → 21,514 | 79.108 → 83.614 |
| Six fresh scope fixtures | 12 → 12 | 0 → 0 | 15,180 → 15,389 | 12,600 → 8,634 | 56.139 → 59.134 |

The fresh cases covered staged edits, local focus, branch, pagination,
commit file selection and lane. Both arms found four seeded boundary bugs,
kept three controls clean and chose the correct helper in every case.
Usable continuations fell from 3/3 to 2/3 on the fresh partial previews:
the new prompt noted the other file in the selected commit but gave no
command for it. Across both sets the count rose from 4/8 to 7/8.
The strict evaluator flagged latency and individual token increases.
All four saved turns came from #832; total tokens rose in the other 11
cases. Cache reads explain the fresh fixtures' lower uncached input.
The evidence supports more reliable tool selection, not faster reviews.

### Local navigation

Five alternating CLI runs per version on the same checkout, comparing the
scripts from `1d76482c` with scoped Git listings, shared symbol patterns
and the revised Python traversal. Times are median wall time, including
Python startup, with `python3.12 -B scripts/code_context.py` on macOS.

| Arguments | Before | After |
| --- | ---: | ---: |
| `symbol changed_files` | 142.6 ms | 102.8 ms |
| `impact scripts/check_changed.py` | 100.0 ms | 58.3 ms |
| `outline scripts/selftest.py` | 170.4 ms | 120.5 ms |
| `symbol main` | 1,359.6 ms | 741.1 ms |

In a two-package fixture, `impact product/engine.py` found the same two
real importers and removed three false positives: a parameter called
`engine` and two imports of `unrelated.engine`. The outline kept 25 of
34 signatures in view; adding return types grew it from 1,827 to 2,120
bytes. These are local CLI times, not model latencies.

For a known Python definition, `show PATH NAME --max-bytes 4096` returned
all 153 source lines across these five requests in 8,272 bytes, including
headers and line numbers: `lean_review.batch_patches`, `check_changed.changed_files`,
`selftest.run_script`, `lsp_command._extract_symbols` and
`lean_context.cache_diagnostics` under `scripts/`. The default 3,200-byte
budget split `changed_files` across two reads. Following the suggested
line reproduced the larger result without gaps or repeated source.

In a separate `--case definition` pair on `openai/gpt-6.3-astra#low`,
the prompt asked for three boundary outcomes of `WarmWindow.accepts` in
a synthetic module with a similarly named method. Both answers passed
using one read and two turns. The evidence file shrank from 6,018 to
153 bytes. Total tokens were 4,893 → 2,600, uncached input 3,715 → 1,422
and elapsed time 5.131 → 4.558 s. One pair cannot establish typical savings.

### Finding and reading Python definitions

```sh
python3 scripts/code_context.py resolve failure_offset cache_share check_shared
python3 tests/benchmark_lean_flow.py --both-orders --case resolve --model 'openai/gpt-6.3-astra#low' > resolve.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input resolve.json
```

When the file is unknown, `resolve` collects the requested bodies during
discovery. It requires a unique match for every name. Across 314 Python
files in the three checkouts, 814 file-scoped batches (5,449 names) and
28 repository-wide batches (212 names) matched `show` from `17322bdd` byte
for byte, including clipped output. Another 17 ambiguous queries failed
without returning source.

On macOS with Python 3.12, six timed CLI runs per arm after warm-up,
alternating order. The baseline found files with `symbol --definitions`
then called `show` once with those paths. Each batch returned identical
bodies. The one-pass scan only opens Python files.

| Names | Median ms | Source reads | Python parses |
| --- | ---: | ---: | ---: |
| `cache_followups model_label cache_share` | 130.24 → 65.71 | 615 → 296 | 2 → 1 |
| `failure_offset cache_share check_shared` | 140.74 → 70.19 | 617 → 296 | 7 → 4 |
| `run_script run_script_layered run_oc_json` | 322.90 → 154.38 | 615 → 296 | 2 → 1 |

On OpenCode v2.5.1, the `resolve` fixture required the model to discover
the paths before running `show` in the baseline. Both arms received the
same 338 bytes of source; discovery added 138 bytes. All four answers
were exact. Per run, two calls became one and three turns became two.
Time fell from 5.980 → 4.322 s and 7.481 → 3.510 s (41.8% overall).
Total tokens fell 9,736 → 6,190. Each pair saved 37 initial and 1,698
follow-up prompt tokens.

Strict evaluation **flagged uncached input**. The two baseline runs
read 2,816 and 1,408 cached tokens; neither candidate recorded a read.
Uncached input changed by +1,081 and −327 tokens (5,354 → 6,108 overall).
The shorter interaction saved a turn, but cache reuse varied even with
the same baseline prompt lengths.

### Markdown sections

```sh
python3 scripts/code_context.py outline docs/lean-harness.md
python3 scripts/code_context.py show docs/lean-harness.md 'Search and CI replay' 'Cache triage' --max-bytes 6000
python3 tests/benchmark_lean_flow.py --both-orders --case sections --model 'openai/gpt-6.3-astra#low' > sections.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input sections.json
```

Across 294 tracked documents in the OpenCode, shared instructions and
Antigravity checkouts, all 2,217 top-level ATX heading positions and
levels matched Pandoc 3.14 (`--sandbox -f gfm+sourcepos -t json`). This
was an independent check, not a runtime dependency. Reading sections by
title, with `--line` for duplicates, returned the expected source ranges.

Reading `Offline review replay`, `Local prompt replay` and `Worker
verification and review` from this document in one batch gave the same
4,646 bytes as separate calls (46,967 bytes in the full file at the time).
Five alternating trials after warm-up took 115.7 → 39.0 ms median including
CLI startup, with `--limit 200 --max-bytes 12000`.

The `sections` fixture asks for retry counts and waits from two of 18
policies, including a retired example in a code fence. The evidence was
4,561 → 646 bytes. All four answers were exact with one read and two
turns each. Every initial prompt had 1,258 tokens and zero reads; every
follow-up reused 1,152 tokens. The two pairs saved 1,177 prompt tokens
each, so uncached input fell 41.9% (5,614 → 3,260) with no cache variation.
Total elapsed time fell from 10.618 to 9.558 s. Strict evaluation still
flagged the candidate-first trial for a 158 ms latency increase.

### Whole sections or a full attachment

Use the short record directly. If a longer guide contains a few known
sections, select them locally with [`--whole`](lean-tools.md#complete-blocks-for-a-handoff)
and include the reviewed result once. This keeps the source ranges and
omits per-line numbers. An oversized selection fails before printing any
source, so a partial section cannot be mistaken for the complete one.

At `dee1ba48`, the 232 files matching `scripts/*.py` and `docs/*.md`
had 3,765 unique qualified definitions and unambiguous titled sections.
Default paged output matched the previous helper in every comparison.
With 100 source lines and 3,200 bytes, 3,402 → 3,462 selections fit
completely. For the 3,402 that fit both ways, output fell from 2,895,002
to 2,600,064 bytes (10.2%). Each selection was measured separately.

```sh
python3 tests/benchmark_lean_flow.py --both-orders --model 'openai/gpt-6.3-astra#low' \
    --case guide-2 --case guide-6 --case guide-18 --case guide-excerpt > guides.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input guides.json
```

The baseline attaches the full guide. The first three candidates run
`show --whole` in one shell call. `guide-excerpt` runs that command
locally and attaches its output instead. The two current policies, line
ranges, retired example, question and shell permission stay fixed. Only
unrelated policies are appended as the guide grows. A loopback replay
confirmed one tool catalog and both current answers in each final request.

All 16 OpenCode 2.5.1 runs returned the four exact values. Each row sums
both orders; candidates used the same 562 bytes of selected evidence.

| Case | Full guide | Model requests | Uncached input | Elapsed |
| --- | ---: | ---: | ---: | ---: |
| `guide-2` | 587 B | 2 → 4 | 3,086 → 4,780 | 5.317 → 11.225 s |
| `guide-6` | 1,571 B | 2 → 4 | 3,480 → 4,756 | 5.038 → 10.373 s |
| `guide-18` | 4,561 B | 2 → 4 | 4,728 → 3,484 | 5.172 → 10.821 s |
| `guide-excerpt` | 4,561 B | 2 → 2 | 4,732 → 3,070 | 5.118 → 5.180 s |

Strict evaluation flagged every live lookup case for extra requests,
calls, tokens and latency. Only the 18-policy lookup saved uncached input
in **both** orders. Both follow-ups read 1,280 cached tokens. With six
policies, the follow-up that read 1,280 saved just two uncached tokens;
the one with zero reads cost 1,278 more. File size alone gives no stable
cutoff.

Preselection saved 35.1% of uncached input and reduced total tokens from
4,754 to 3,092 without another request. Strict evaluation **flagged
latency**: 62 ms longer overall, including 44 and 43 ms of local selection
(`preparation_seconds`). The two trials were 135 ms faster and 197 ms
slower. Compare within rows: independent fixture paths can tokenize
differently, even for the same guide.

### Focused excerpts

In one V2 usage snapshot, eight `sed` calls and one `cat` accounted for
19,585 estimated tokens among the ten largest shell results. For eight
identifiable repository reads at `dddae7dd`, a local replay compared the
original line ranges with `focus` on the same files. Two literals per
read were chosen retrospectively. The original ranges contained 47 of
80 matching lines. The lookup returned all 80 with the original line
numbers, including a CLI branch beyond a 390-line read.

| Read strategy | Output bytes | Calls |
| --- | ---: | ---: |
| Original ranges | 64,251 | 8 |
| Focus, one adjacent line per side | 13,925 | 9 |
| Same, `--max-bytes 6000` | 13,866 | 8 |
| Focus, `--context 0` | 7,884 | 8 |

These are stdout bytes before host truncation. Following the one default
continuation cost an extra call. Batching three separate `focus` requests
for `args.cache`, `Window uncached:` and `CACHE=1` returned identical
1,352-byte results in 120.9 → 42.7 ms median over eight alternating
pairs after warm-up (macOS, Python 3.12).

```sh
python3 tests/benchmark_lean_flow.py --case focus --both-orders --model 'openai/gpt-6.3-astra#low' > focus.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input focus.json
```

The fixture asks for two method names, a guide heading, the tested
override and the differing code and guide defaults. Both `cat` and
`focus` gave exact answers in both orders, one shell call and two turns
each. Output fell from 2,660 to 596 bytes. The shared `-e quiet_period`
form saved 403 uncached tokens in each pair with identical cache reads:
4,386 → 3,580 overall (18.4%). Total tokens fell from 7,032 to 6,250.
Strict evaluation **flagged latency**: 10.091 → 10.309 s across the
two pairs (−150 and +368 ms). The earlier `--also` version at `3c2383c1`
returned identical bytes but repeated the key in the command. It saved
385 uncached tokens per pair and was slower in both (+364 and +332 ms).
Use `focus` for smaller anchored reads; `cat` has lower startup overhead.

### Fitting more matches on one page

`focus` starts with one neighboring line on each side. When space is
tight, it can omit neighbors in some files to keep all selected matches.
If those still won't fit, each file gets its share of the budget and
drops context only if that shows more hits. Unused bytes from shorter
excerpts can fit extra matches in longer ones. If a neighbor is too long,
`focus` can still show the owner and the complete matching line together.
`[excerpt clipped]` can mean a neighbor or part of the matching line was
omitted. For a hit late on a long line, `focus` can use spare bytes to
show `...queue.refresh(item)` instead of `...refresh(item)`. The matching
text and its suffix take priority. Results and `--resume` positions stay
in request order. Use explicit `--context N` when the answer is *beside*
the literal.

```sh
python3 scripts/code_context.py focus scripts/lean_context.py tests/test_lean_context.py docs/lean-tools.md --literal=--cache --literal=--totals
```

At `772784a1` (when these examples lived in `docs/quickstart.md`), this
lookup showed 12 of 14 matching lines in 3,052 bytes.
The adaptive page kept all 14 in 2,763 bytes. On the same revision, 430
nonempty lookups covered Python returns and assertions, Markdown command
examples, paired implementations and tests, and CLI flags across files.
The 25-hit limit allowed 7,046 first-page matches across those lookups.

| Page budget | Complete first-page hits | First-page bytes |
| ---: | ---: | ---: |
| 512 | 1,230 → 2,200 | 182,734 → 187,645 |
| 1,200 | 3,097 → 5,023 | 415,313 → 404,524 |
| 2,400 | 5,638 → 6,848 | 735,103 → 651,860 |
| 3,200 | 6,474 → 7,020 | 855,109 → 794,668 |

At 512 bytes the extra hits used 2.7% more output. At the default 3,200,
following every `--line` continuation returned the same 15,336 matching
lines in 977 → 888 pages and 2,088,480 → 1,705,884 bytes (18.3% less).
No lookup needed more pages or bytes. This compares matching lines;
the neighboring text can differ.

```sh
python3 tests/benchmark_lean_flow.py --case focus-fit --both-orders --model 'openai/gpt-6.3-astra#low' > focus-fit.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input focus-fit.json
```

The fixture has 21 matching lines. `--context 1` reproduced the old
output byte for byte: 19 matches and two continuations, supplied up front.
One default call returned all 21 (3,466 → 2,632 bytes). In 12 alternating
local pairs after warm-up, sequential CLI time including startup fell
from 344.665 to 116.941 ms median (macOS, Python 3.12).

All four model runs gave the exact six values. Shell calls fell from
six to two, with four model requests per arm. Elapsed time fell from
23.037 to 16.107 s (30.1%) and total tokens from 8,384 to 7,372. Strict
evaluation **flagged uncached input**, 5,268 → 5,970. Both pairs saved
417 prompt tokens. In baseline-first order the candidate read 1,408
fewer cached tokens (+991 uncached); in reverse order it read 128 fewer
(−289 uncached).

### Resuming several files

`focus --resume N ...` takes the next matching line for each file in the
original order. A zero skips a finished file. All active files share one
Git lookup. The command checks each starting line before printing results.
At `f0e7895a`, searching `scripts/check_changed.py` and
`tests/test_check_changed.py` for `--` left eight of 33 hits for the next
page. `--resume 264 385` returned exactly the 1,541 bytes of the two
separate `--line` commands.

Of 144 multi-file queries on that revision, 24 had two or three files
with continuations. All strategies returned the same 2,142 matching lines
including the 588 first-page hits. The table counts only follow-ups:

| Strategy | CLI calls | File parses | Output bytes |
| --- | ---: | ---: | ---: |
| One file per call | 94 | 94 | 176,494 |
| One shared page per call | 75 | 125 | 163,127 |
| One page of capacity per active file | 47 | 80 | 174,758 |

The default is **25 hits and 3,200 bytes per call**. Sharing that budget
can cause another parse of a long file even when it saves a command.
Across four alternating sweeps, median CLI time for the first two rows
was 18.655 → 17.741 s (macOS, Python 3.12). Eighteen queries got faster,
six slower. Eight returned more bytes. With `--context 0` in both arms,
follow-up bytes increased from 137,261 to 140,080.

If you need all remaining hits, the last row uses `--limit 50 --max-bytes
6400` for two active files and `--limit 75 --max-bytes 9600` for three.
No query needed more parses that way, but six returned more bytes and the
largest individual result grew from 3,177 to 9,341 bytes.

```sh
python3 tests/benchmark_lean_flow.py --case focus-resume --both-orders --model 'openai/gpt-6.3-astra#low' > focus-resume.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input focus-resume.json
```

This fixture derives the three starting lines from a common first page
of 12 hits before timing either arm. Three separate commands and one
`--resume 20 23 21` returned the same 1,498 bytes. The combined call was
faster in all 12 alternating local pairs after warm-up (688 → 179 ms
median including startup).

All four model runs gave the exact nine values. Shell calls fell from
six to two, with four model requests per arm. Elapsed time fell from
20.213 to 17.738 s and total tokens from 7,182 to 6,838. Strict evaluation
**flagged uncached input**: 4,096 → 4,124. Each pair saved 114 prompt
tokens but read 128 fewer cached tokens, a net increase of 14 uncached.

### Finding owners without excerpts

`focus --owners` returns one row per enclosing definition or heading,
including the first hit and count of matching lines. Use ordinary `focus`
to inspect values or control flow. Both views use the same owner boundaries
and recognize decorators, nested definitions and fenced Markdown examples.

On `2138990c` ten single-file lookups compared `--context 0` with `--owners`,
following every continuation at 25 results and 3,200 bytes per page. Both
Python 3.12 and 3.14 returned the same 88 owners in first-hit order with
the same first lines and counts for 310 matching lines. All ten results
shrank. The ordinary excerpts stayed byte-identical to the old CLI.

| Scope and literal | Matching lines | Owners | Pages | Output bytes |
| --- | ---: | ---: | ---: | ---: |
| `scripts/lean_context.py` · `cache` | 55 | 11 | 3 → 1 | 4,135 → 343 |
| [V1 `gateway_command.py`](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/scripts/gateway_command.py) · `usage()` | 51 | 4 | 3 → 1 | 1,939 → 166 |
| `tests/test_lean_context.py` · `cacheRead` | 71 | 16 | 3 → 1 | 7,045 → 1,639 |
| All ten lookups | 310 | 88 | 18 → 10 | 28,419 → 7,590 |

The remaining literals were `install_wizard`, `keeper.`, `_run_lease_job`,
`unittest`, `check_changed.`, `--view` and `--context` in their respective
test, implementation or guide files. In six alternating pairs per lookup
on macOS with Python 3.12, the sum of median CLI times fell from 1,860.7
to 1,023.7 ms. Nine got faster. The one-page `keeper.` lookup took
118.7 → 123.3 ms.

```sh
python3 tests/benchmark_lean_flow.py --case focus-owners --both-orders --model 'openai/gpt-6.3-astra#low' > owners.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input owners.json
```

The fixture asks which test and guide section have the most `retry_limit`
matches and how many each contains. Both commands fit on one page.
OpenCode 2.5.1 returned four exact answers, each with one shell call and
two turns. The tool result fell from 2,018 to 246 bytes. Across the two
orders, uncached input fell from 4,158 to 3,170 tokens (23.8%), including
1,264 → 280 on the follow-ups. Both follow-ups in each arm had cache
reads. Total tokens fell from 7,147 to 6,150 and elapsed time from 12.148
to 10.193 s (−1.639 and −0.316 s by order). Strict evaluation passed.

### Batched symbol lookup

`python3 scripts/code_context.py symbol NAME [NAME ...]` uses one source
scan for up to eight names. Pass `--definitions` when only declarations
matter. Across 27 names in eight groups, all 7,225 hits, including 165
declarations, matched individual searches from `65639ce3`. This comparison
covered 875 file/group combinations before clipping, with 841 ranked rows
also checked under a 200-result budget.

Five alternating CLI trials per group after warm-up, Python 3.12 on macOS:

| Names | Separate → batch, median ms | Files read | Python parses |
| --- | ---: | ---: | ---: |
| `recent_growth usage_report cache_diagnostics` | 262.0 → 87.0 | 1,842 → 614 | 6 → 2 |
| `changed_files importing_tests` | 187.8 → 102.2 | 1,228 → 614 | 7 → 5 |
| `run_script run_script_layered run_oc_json` | 563.3 → 190.8 | 1,842 → 614 | 3 → 1 |

Single-name controls were 743.5 → 729.0 ms for `main` and 101.0 →
99.9 ms for `changed_files`. With the declaration filter, the three
batches above shrank from 1,216 / 917 / 1,255 bytes to 308 / 202 / 393
bytes. The first filtered batch took 94.3 vs 93.4 ms unfiltered; the
filter is useful for reducing output even when it does not save time.

```sh
python3 tests/benchmark_lean_flow.py --both-orders --case symbols --model 'openai/gpt-6.3-astra#low' > symbols.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input symbols.json
```

The task asks for the files and line numbers defining three names across
TypeScript, Go and Python. The model executed each permitted command once
and returned exact locations in all four runs. Tool output fell from
1,022 to 152 bytes, calls from three to one per run, with two turns per
run throughout. Both pairs were faster (5.501 → 4.280 s and 5.874 →
4.407 s). Total tokens fell from 6,780 to 5,980, including 18 fewer
initial and 326 fewer follow-up prompt tokens per pair.

Strict evaluation **flagged uncached input**: the baseline read 1,408
cached tokens in both trials, the candidate zero and 1,280. Uncached
input rose by 1,064 in the first trial and fell by 216 in the other
(3,756 → 4,604 overall). Reduced tool calls and latency did not
guarantee lower uncached input.

### Python callers

`symbol changed_files` included two unrelated variable reads alongside a
definition and nine calls. `callers changed_files` identified the three
enclosing functions and all nine call sites in 347 bytes. Counts are
static, not runtime traces. On the `7516f8f7` checkout, 2,200 Python
symbol/file lookups across 17 names matched the reference results from
`ed0bd191`, and 1,705 caller rows matched individual searches.

Seven alternating CLI trials after warm-up on macOS, including Python 3.12
startup. Each group returned the same caller rows as sequential lookups
using `f3ed3c5e`, with one shared footer. Times are medians.

| Names | Rows | Separate → batch |
| --- | ---: | ---: |
| `changed_files`, `importing_tests` | 5 | 208.7 → 106.1 ms |
| `recent_growth`, `usage_report`, `cache_diagnostics` | 7 | 236.8 → 93.9 ms |
| `run_script`, `run_script_layered`, `run_oc_json` | 3 | 595.4 → 206.9 ms |

The three-name batches read 294 Python files once instead of 882 file
reads. For the context helpers, AST parses fell from six to two. The
self-test helpers needed one parse instead of three.

Two `--case callers` pairs on `openai/gpt-6.3-astra#low`, one in each
order, asked for the three tests calling both stock operations and the
counts for each. Both arms answered exactly in one read and two turns per
trial. Evidence fell from 1,091 to 705 bytes and uncached input from
3,524 to 3,226 tokens across both trials (8.5%). Initial prompts and cache
reads matched within each pair. Times were 6.257 → 5.706 s and 5.329 →
5.358 s. The second trial failed strict evaluation by 29 ms. The batch
improves local lookup time; the model trials alone do not meet the
threshold for changing defaults.

With `--case together`, the candidate returned only the three owners with
both operations. Evidence fell from 1,091 to 244 bytes. All four answers
were exact, with one read and two turns per arm. The follow-up prompt was
275 tokens smaller in each trial. The first candidate lost 1,152 cache
reads and **failed strict evaluation** by 877 uncached tokens. In reverse
order, cache reads matched and uncached input fell by 275. Across these
two trials total tokens fell from 5,922 to 5,372, elapsed time from 10.397
to 9.599 s, and uncached input **rose** from 3,524 to 4,126. Use the filter
when the caller intersection is the question; prompt size alone does not
predict cache reuse.

### Related definitions

Five alternating local CLI trials per group after warm-up, comparing
three sequential calls from `a7e355c8` with one batch (Python 3.12,
macOS). Output was byte-identical, including headers and line numbers.

| Definitions | Source lines | Bytes | Median, separate → batch |
| --- | ---: | ---: | ---: |
| `selftest`: `run_script`, `run_script_layered`, `run_oc_json` | 49 | 2,123 | 544.5 → 193.5 ms |
| `lean_review`: `names`, `local_paths`, `new_file` | 30 | 1,718 | 159.2 → 54.0 ms |
| `lean_context`: `cache_share`, `cache_diagnostics` plus `ContextTests.test_growth_excludes_resets_stale_snapshots_and_unknown_cache_counts` | 51 | 3,144 | 166.9 → 55.3 ms |

Two `--case related` pairs (`openai/gpt-6.3-astra#low`), one per run
order. Both sides answered all four retry-policy cases correctly in two
turns, using three calls versus one. Each returned the same 338 bytes.

| First side | Total tokens | Cache reads | Uncached input | Seconds |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 3,235 → 3,063 | 1,408 → 1,280 | 1,722 → 1,736 | 12.174 → 9.122 |
| Candidate | 3,239 → 3,067 | 1,408 → 0 | 1,726 → 3,020 | 7.548 → 6.177 |

Both batches sent 114 fewer prompt tokens. **Both failed the strict
uncached-input check**: cache reads fell by 128 and 1,408 tokens, more
than the prompt savings. These results support an optional shortcut for
related lookups; they do not establish cache or billing savings.

### Command output size

In separate disposable fixtures with 400 repeated lines and a final marker
in a second file, raw Git diff / search output was 5,422 / 9,517 bytes.
RTK 1.3.0 returned 1,607 / 682 and the shared views returned 152 / 113
stdout bytes. All retained the marker. The shared Python CLI was slower:
44 / 41 ms vs RTK 21 / 12 ms (three warm median samples). These are
different previews, not interchangeable full results. No RTK dependency
or command interception is required.

With the updated shared runner, an actual failing `python3.12 -B -m
unittest discover` fixture with 300 warnings retained `ValueError` and
the innermost `test_decode.py:6` location in a 480-byte preview of an
8,091-byte log. `--from-log` reproduced that preview byte-for-byte. A
second fixture placed a compiler error between two groups of 550 warnings.
The ordinary clipped output missed it. Replaying the 21,287-byte private
`check_changed.py` log with `--view checks --max-bytes 400` recovered
both the error and the totals without rerunning the failed command.

Three saved `make check-changed` failures exposed two gaps in the
1,200-byte `checks` view: the missing script under a `: FAIL` heading and
the missing target in a multiline `AssertionError`. The updated view kept
eight of eight diagnostic markers, up from six. For a log with four
unittest errors/failures, the 1,169-byte index showed every test name,
location and final count. `--from-log "$log" --failure N --max-bytes 1200`
returned each block separately in 514–1,159 bytes (median CLI time 44 ms).

Replaying those three logs through the native check runner with the same
nonzero exits reduced output from 19,936 to 4,706 bytes including the
private log paths. All ten checked markers (paths, test names, frames,
missing items and totals) survived. The runner only looks for redundant
setup output on failures between 2,400 bytes and 4 MiB and retains the
original when it trims a report. Exact sizes depend on local paths.

Two `--case traceback` pairs used `openai/gpt-6.3-astra#low` in opposite
orders. All four answers identified the right profile and both differing
set items in order, using one read and two turns. Total tokens fell from
7,479 to 5,503; elapsed time was 10.902 vs 9.720 s.

| First side | Prompt tokens | Cache reads | Uncached input |
| --- | ---: | ---: | ---: |
| Baseline | 3,716 → 2,725 | 1,152 → 1,152 | 2,564 → 1,573 |
| Candidate | 3,705 → 2,720 | 1,152 → 0 | 2,553 → 2,720 |

Uncached input fell 16.1% overall, but the second trial **failed the
strict check** by 167 tokens. The archived usage counts showed identical
initial inputs within each pair (1,263 and 1,261 respectively), all with
zero reads. The entire difference came after reading the evidence.

### Complete check receipts

With the shared runner at `de81d6dc` or newer, `--view checks` and
`--view auto` when it selects `checks` omit the log path for successful
output that fits the budget and matches the original bytes apart from
one final newline. Failures, shortened or reformatted output and
`--since-log` comparisons still keep a private log.

Against `a835c55f`, replaying 38 local logs with a 1,200-byte budget
produced identical stdout. Including stderr, ten complete receipts
fell from 2,475 to 1,525 bytes (38.4%). The 26 summarized successes and
two failures kept their replay paths. In 12 alternating pairs on macOS,
six Bash launches took 23.19 → 22.42 ms median on Python 3.12 and
23.15 → 23.74 ms on 3.14. The saving is in output size and stored logs.

For a separate handoff comparison, the [receipt fixture](#concise-check-results)
supplied four scopes: branch, local, one changed test file and a clean
local checkout. Both arms attached all four results to `handoff-reader`
and asked for each scope's changed paths, selected files and tests run.
The baseline included a synthetic replay path for each result. The
candidate omitted those four headers. Evidence fell from 945 to 577 bytes.

On OpenCode 2.5.1 with `openai/gpt-6.3-astra#low`, all four answers were
exact, each in one request with no tools or cache reads. Uncached input
fell from 1,648 to 1,408 tokens (14.6%) and total tokens from 1,714 to
1,474. Elapsed time fell from 6.032 to 5.835 s overall. Strict evaluation
**flagged latency**: +0.019 s baseline-first and −0.216 s candidate-first.

### Isolating unittest reports

`--view unittest` is useful when tests print expected failures while
exercising error paths. It shows completed Python reports with the same
failure numbers as `--view checks`. Use `checks` for a mixed build where
compiler or setup diagnostics also matter. Both support live commands and
[saved log replay](lean-tools.md#replay-a-failure).

In one 14,370-byte validation log, `checks` included five unrelated lines
from setup and test fixtures. With the same 2,400-byte budget, `unittest`
reduced the preview from 1,535 to 327 bytes. It kept the method, both
compared values, file and line, test count, failure and skip totals, and
added the failing subtest label (`hang`). `--failure 1` replayed the
608-byte traceback. Twelve alternating pairs after warm-up took 34.30
and 34.05 ms median (Python 3.12 on macOS).

```sh
python3 tests/benchmark_lean_flow.py --case report --both-orders --model 'openai/gpt-6.3-astra#low' > report.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input report.json
```

The benchmark runs four tests once. A passing test prints 16 errors and
16 warnings; the others produce one actual error, a failure and a skip.
Both views contain all six requested facts. All four OpenCode 2.5.1 runs
identified the two methods, their messages and both counts exactly, with
one read and two model requests each.

Evidence fell from 1,975 to 459 bytes per run. Initial prompts were
1,241 tokens with no reads. Each follow-up read 1,152 cached tokens
and the focused prompt was 354 tokens shorter. Across both orders,
uncached input fell from 3,808 to 3,100 (18.6%) and total tokens from
6,182 to 5,474. Strict evaluation **flagged latency**: 10.725 → 10.893 s
(+170 ms baseline-first, −2 ms candidate-first). These times measure model
consumption of precomputed evidence.

### Keeping middle failures visible

When a `unittest` preview overflows, it can show a shared location once
and shorten set-difference labels to `first only` and `second only`.
If space is still tight, numbered titles and totals take priority over
tracebacks. Use `--from-log "$log" --failure-start 1` for the title index.
Follow `--failure-start N` to continue or use `--failure N` for details.

At 1,200 bytes the earlier view (`c105bf2`) showed failures 1, 2, 3 and 7
of a seven-subtest run. The new preview fit all seven profiles and both
set differences for each in 928 bytes. At 480 bytes it showed all seven
titles and totals in 371 bytes. At 190 bytes, four pages recovered the
titles in order. Across 160 generated logs a 1,200-byte first page showed
2,164 of 2,164 failure numbers, up from 884. Coverage improved on 137 logs
and declined on none.

```sh
python3 tests/benchmark_lean_flow.py --case compact-report --both-orders --model 'openai/gpt-6.3-astra#low' > compact-report.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input compact-report.json
```

The model comparison uses a **complete** 1,976-byte baseline and the
928-byte compact view of the same log. All four OpenCode 2.5.1 trials
returned the nine values for failures 2, 4 and 6 in order, with one file
read and two model requests each. Initial requests used 1,243 tokens and
had no cache reads. Each follow-up read 1,152 cached tokens and used
376 fewer prompt tokens with the compact view.

Across both orders, uncached input fell from 4,180 to 3,428 (18.0%) and
total tokens from 6,554 to 5,802. Strict evaluation **flagged latency**:
9.793 → 9.843 s (+81 ms baseline-first, −31 ms candidate-first). These
times exclude local rendering. Ten alternating pairs after warm-up took
42.81 ms median for full replay and 38.87 ms for compact replay on
macOS with Python 3.12.

### Recovering a mixed check

`--view checks` puts complete nested log references first, using up to
half the preview budget. It does not open the paths it finds. For example,
`make check-changed` may have its own `Partial failure; full log:` inside
the shared runner's output. Read that inner log for the original report.
Failure numbers belong to the file being viewed.

When a report overflows, `checks` reserves room for independent errors,
skips verbose progress lines that repeat actual failure titles and can
abbreviate locations to `.../file:line`. Use `--failure N` for detail or
follow a `--failure-start N` hint on the same log.

In 180 generated mixed logs at 1,200 bytes, compared with `0f47e6f`:

| Visible on the first page | Before | After |
| --- | ---: | ---: |
| Nested log path | 8 | 180 |
| Both setup and cleanup errors | 19 | 180 |
| Numbered failures (2,285 total) | 752 | 2,282 |

One extra page recovered the other three failures. At 480 bytes, visible
numbers increased from 400 to 1,164, but fewer exception details fit.
At 256 bytes, 53 logs lost first-page numbers. Prefer 1,200 bytes or
more for mixed failures.

```sh
python3 tests/benchmark_lean_flow.py --case mixed-report --both-orders --model 'openai/gpt-6.3-astra#low' > mixed-report.json
python3 tests/benchmark_lean_flow.py --case mixed-file --both-orders --model 'openai/gpt-6.3-astra#low' > mixed-file.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input mixed-report.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input mixed-file.json
```

Each case runs the real checker once in a disposable repository. Seven
subtest failures follow noisy setup. Two synthetic errors surround the
checker transcript. The benchmark verifies both complete previews before
inference. All eight OpenCode 2.5.1 trials returned the exact log basename,
two outside error codes, failure count, fourth profile and both set items.

| Two orders per comparison | Requests | Total tokens | Uncached input | Elapsed |
| --- | ---: | ---: | ---: | ---: |
| `mixed-report`: read 2,216 vs 1,132 bytes | 4 → 4 | 6,794 → 6,030 | 4,398 → 4,786 | 11.456 → 12.651 s |
| `mixed-file`: read vs attach the same 1,132 bytes | 4 → 2 | 6,026 → 3,256 | 3,632 → 3,204 | 13.607 → 6.436 s |

Strict evaluation **flagged latency and uncached input** for `mixed-report`.
Both follow-up prompts shrank by 382 tokens. One compact follow-up read
zero cached tokens instead of 1,152, increasing uncached input by 770 in
that pair. Rendering was timed separately: 37.67 vs 37.83 ms median over
12 alternating pairs after warm-up on macOS with Python 3.12.

`mixed-file` **passed** strict evaluation. Attaching the reviewed
preview increased initial input by 698 tokens across both orders and
eliminated two reads and their follow-ups (1,126 uncached tokens).
Elapsed time fell 52.7%. These are separate matched comparisons with
separate temporary paths; the timings exclude preparation and review.

### Search and CI replay

Nine saved searches of `scripts`, `tests` and `docs` used sorted
`path:line:text` output and a 1,200-byte preview each. Compared with the
`matches` view at shared revision `85b8848`, the first pages showed 131
instead of 61 file entries in 7,974 instead of 9,335 bytes. For `validate`
alone that was 25 instead of 7 of 196 files. Following `--match-start`
recovered all 559 file entries across 30 pages. Selecting the busiest file
in each search with `--match-file` reproduced all 269 of its combined hits.
Three real `gh pr checks --watch` logs contained 47,228 bytes before
clipping. The `ci` summaries used 827 bytes and kept the last observed
state of all eight jobs in each log.

```sh
python3 tests/benchmark_lean_flow.py --model 'openai/gpt-6.3-astra#low' \
    --case ci --case matches > replay.json
python3 "$shared/scripts/evaluate_efficiency.py" --brief --strict-tasks --zero-cost-unknown --input replay.json
```

Two runs, the second with `--candidate-first`, asked for two failed jobs
and their IDs or the first matching lines and hit counts in two files.
All eight answers were exact, with one read and two turns per answer.
These comparisons use **complete raw logs** as the baseline. They measure
reading a presentation, excluding local formatting and any watch time.

| Case | Evidence bytes | Prompt delta per pair | Uncached input, both pairs | Elapsed seconds |
| --- | ---: | ---: | ---: | ---: |
| `matches` | 3,920 → 701 | −979 | 5,444 → 3,486 | 9.790 → 9.909 |
| `ci` | 4,005 → 215 | −1,283 | 5,506 → 5,244 | 10.203 → 10.874 |

Initial usage matched in every pair. Search retained all cache reads and
used 36% less uncached input. Both CI candidates lost 1,152 follow-up
reads, leaving a 4.8% uncached saving. Both cases **failed strict latency
checks**. A generic `checks` view also found both failures in this fixture
in 118 bytes; use `ci` when the status of each job matters. The old
1,200-byte search preview missed both requested files.

### Indexed Git diffs

For a multi-file or multi-hunk Git patch, `--view diff` keeps change
samples when they fit and switches to an index when they would be clipped.
Each hunk has a patch row followed by its old and new Git ranges.
Use [the file number and patch row](lean-tools.md#inspect-a-large-diff)
to inspect a change in the saved log, even after the checkout moves on.

On the last 20 first-parent merges through `0e266501`, the same 1,200-byte
budget per patch showed 95 instead of 38 file names and 242 instead of 75
hunk locations. Preview size fell from 22,205 to 10,502 bytes (−52.7%).
The three fitting previews were identical. The other 17 listed ranges
instead of sample lines. All 242 jumps reached the corresponding Git
header, and paging each file recovered all 5,059 normalized patch lines.
Median in-process rendering time for the 20 patches rose from 0.86 to
1.75 ms on Python 3.12.

```sh
python3 tests/benchmark_lean_flow.py --case diff-index --both-orders --model 'openai/gpt-6.3-astra#low' > diff-index.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input diff-index.json
```

The benchmark changes two settings groups in each of eight profiles.
The old clipped preview missed both requested values. For an answerable
baseline, the reader gets all hunk samples. The candidate combines the
index with the requested hunk from a second local replay of the same log.
Preparing the evidence took 35.48 versus 70.95 ms median in eight
alternating pairs on macOS, outside the model timer.

Both orders returned all six facts exactly with one `handoff-reader`
request per arm and no tool calls. The attachment shrank from 1,483 to
629 bytes. Across both orders, uncached input fell from 2,362 to 1,780
tokens (−24.6%), total tokens from 2,392 to 1,810 and elapsed time from
4.710 to 4.201 s. Neither arm reported cache reads. Strict evaluation passed.

### Two-sided Git samples

With the shared runner from `cdb4fd7c`, a partial `diff` sample shows
the first three changes and reserves the fourth slot for the other sign
if the first four are all additions or all deletions. At budgets of at
least 128 bytes, a verified partial Git sample includes a jump:

```text
#1 export.toml
@@ -1,9 +1,9 @@ [#1@5; 12 more]
-capacity = 37
-delay = 1
-threads = 2
+capacity = 52
```

Twelve changed lines are hidden. `--from-log "$log" --diff-file 1
--diff-hunk 5` opens that exact hunk without an index lookup. The
marker identifies the file and the row of the header in its patch.
The four lines are examples, not necessarily adjacent edits.

At 1,200 bytes per file in the 95 patches above, both signs were visible
in 44 → 50 of 50 mixed samples. All 75 partial samples marked their
omissions. Numbered headings reduced total preview bytes from 44,021 to
42,967. All 81 fitting previews still fit. At the exact byte lengths
of the previous samples, one of 115 file and merge previews needed the
index for a longer replacement.

For each of the 61 affected files, read the sample and locate the
partial hunks. Across both orders on macOS, the direct markers reduced
CLI calls from 244 to 122, evidence from 80,160 to 63,664 bytes and
time from 56.902 to 29.373 s. The first preview alone rose from 191 to
207 ms median under varying load. The saving comes from skipping
`--diff-start 1`; opening the hunk itself is a separate operation.

```sh
python3 tests/benchmark_lean_flow.py --case diff-sides --both-orders --model 'openai/gpt-6.3-astra#low' > diff-sides.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input diff-sides.json
```

`diff-sides` asks for old and new capacities from three configuration
files. Both attachments use the same Git log and 1,200-byte budget.
The previous four-line sample omitted all three new values. The full
patch and the marked sample yielded four exact `handoff-reader` answers,
one request each. Evidence fell from 1,017 to 305 bytes and uncached
input from 1,916 to 1,294 tokens (32.5%), with no tools or cache reads.
Strict evaluation **flagged latency**: 10.036 → 12.278 s, up 1.106 and
1.136 s in the two orders. Local replay, outside the model timer, took
71.34 → 73.76 ms median across 12 alternating pairs.

### Reviewing one Git hunk

When the file number and patch row are already known, use `--diff-file F
--diff-hunk ROW` to read only that change. For a long hunk, keep both
selectors and add the printed `--diff-start N` to continue. The cursor
must stay inside that hunk. Use `--diff-file F --diff-start ROW` instead
when the rest of the file patch matters.

Across the same 20 patches, 111 of 242 file jumps at 1,200 bytes also
showed later changes. Hunk selection reduced that to zero. First pages
shrank from 253,500 to 191,095 bytes (−24.6%), with 179 instead of 177
complete targets. Paging recovered all 4,677 hunk lines in 336 pages.

```sh
python3 tests/benchmark_lean_flow.py --case diff-hunk --both-orders --model 'openai/gpt-6.3-astra#low' > diff-hunk.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input diff-hunk.json
```

Both reports start at row 14 of one six-hunk Git patch. The reader
needs the second hunk's four changed values and one unchanged setting.
Stopping before the third hunk cut the attachment from 686 to 144 bytes.
Each report takes one local replay (38.58 vs 38.33 ms median over 12
alternating pairs on macOS), outside the model timer.

All four `handoff-reader` answers were exact with one request each,
no tools and no reported cache reads. Across both orders, uncached input
fell from 1,608 to 1,174 tokens (−27.0%), total tokens from 1,634 to
1,200 and elapsed time from 5.899 to 4.260 s (−27.8%). Strict evaluation
passed. This measures one targeted review, not a review of all six changes.

### Compact CI handoffs

Use `--view ci-brief` for counts and exceptions. It keeps previously failed
or cancelled jobs that later passed. For all job names and durations, replay
the same log with `--from-log PATH --view ci`. A snapshot reports observed
rows; check the command exit code separately.

At 1,200 bytes per watch, 79 saved `gh pr checks` logs (890,577 bytes)
used 19,433 bytes with `ci` and 3,692 with `ci-brief` (−81.0%, excluding
replay paths). Of 536 observed jobs, 523 routine passes were counted without
individual rows. All 13 failed or pending rows remained. At 160 bytes per
watch the number of complete failed-job links rose from zero to six of six.
Seven pending rows needed replay at that budget; `...` marks omitted rows.

```sh
python3 tests/benchmark_lean_flow.py --case ci-brief --both-orders --model 'openai/gpt-6.3-astra#low' > ci-brief.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input ci-brief.json
```

The benchmark attaches one reviewed record covering two synthetic PRs.
Both arms use `handoff-reader` with one request and no tools per run. All
four answers gave both pass counts and the failed, pending and recovered
job IDs, including two jobs named `package`. Evidence fell from 529 to
277 bytes. Across both orders, uncached input fell from 1,520 to 1,298
tokens (−14.6%) and total tokens from 1,546 to 1,324. Neither arm reported
cache reads. Strict evaluation **flagged latency**: elapsed time rose from
6.034 to 6.758 s (−0.266 s baseline-first, +0.990 s candidate-first).

### Pull request snapshots

Use `--view pr` for a single `gh pr view --json` response when a handoff
needs the revisions, review state and checks together. At 1,200 bytes per
PR, the preview kept all returned base, head and merge SHAs, commit IDs,
paths and check names in 14 of 14 snapshots across three repositories.
Raw previews kept them all in two. Full JSON occupied 44,175 bytes in
total, the new previews 8,763. In 96 generated queues of 8, 24 or 64
checks, showing failures before pending jobs kept the failed job link in
96 previews instead of 36 in source order.

```sh
python3 tests/benchmark_lean_flow.py --case pr --both-orders --model 'openai/gpt-6.3-astra#low' > pr.json
python3 tests/benchmark_lean_flow.py --case pr-file --both-orders --model 'openai/gpt-6.3-astra#low' > pr-file.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input pr.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input pr-file.json
```

Both cases use a synthetic PR with a passing and a failing job of the
same name, plus a pending external check. Both orders gave all eight
requested values exactly in every run.

- **Filtering (`pr`):** one read of full JSON versus one read of the
  preview, 3,092 → 565 bytes. Total tokens fell from 7,104 to 5,612 and
  uncached input from 4,704 to 3,212. Both arms read 2,304 cached tokens;
  each follow-up used 746 fewer prompt tokens. Strict evaluation flagged
  **higher latency**, 10.450 → 12.110 s across the two orders.
- **Delivery (`pr-file`):** one read versus attaching the same reviewed
  565-byte record with `--file`. Strict evaluation passed. Requests fell
  from four to two, reads from two to zero, time from 10.397 to 6.183 s,
  total tokens from 5,620 to 2,986 and uncached input from 5,524 to 2,928.
  Initial prompts grew by 432 tokens in total; eliminating the follow-ups
  saved 3,028. Neither arm reported cache reads in this separate comparison.

### Capturing file digests

Before activation, use the shared helper from `4a190577` to record tested
bytes and the destination's pre-existing untracked files together. From
the tested Git root, set `proof` to a **new** directory outside both
checkouts with an existing parent:

```sh
python3 "$shared/scripts/capture_digests.py" --preserve ../main "$proof" -- cli.py tests/test_cli.py
```

`tested.json` covers the named files in the current worktree (or
`--root DIR`), including new non-ignored files. Use literal root-relative
paths. `kept.json` covers all non-ignored untracked files Git lists in
`../main`. Omit `--preserve` for tested files alone, or omit the paths
for the untracked map alone. Both maps use lowercase SHA-256 hex digests
of regular files. The helper rejects linked files, overlapping names and
existing output directories. The receipt gives counts without filenames.
Keep both worktrees idle while recording their contents.

In 44 disposable merge replays, the maps matched 183 tested paths and
168 synthetic untracked files. All 11 saved release maps (48 paths)
matched; the remaining tested bytes were compared with PR head blobs.
Both versions of `check_merge.py` accepted all 44 pairs of maps.

Compared with one inline Python program, total command text fell from
47,768 to 8,476 bytes (82.3%). The inline version assumed valid roots
and files. With Git and path checks, median time rose from 35.17 to
50.87 ms, slower in all 44 pairs. For six tested and twelve untracked
files, one combined capture took 45.96 ms median versus 87.67 ms for two
separate invocations, faster in all 12 alternating pairs (macOS/Python 3.12).

### Checking an activated merge

Keep the raw JSON from the [open PR snapshot](lean-tools.md#verify-a-pull-request)
with `changedFiles` and `files`. After a two-parent merge and local update,
pass the full merge ID from the host to the shared checker from `aa42cdfe`:

```sh
python3 "$shared/scripts/check_merge.py" . before.json "$merge"
```

The checkout must be on the PR base branch, with HEAD and the local
upstream at the merge. The stored parents must be the reviewed base and
head, in order. The merge tree must match the head's tree, the changed
paths must match the PR list, and the checkout must be clean. A rename
counts as deletion and addition. A clipped or differently represented
file list fails the check. Verify CI and review separately before merging.
For live tracking use [the remote check](#live-remote-handoffs).

If you [captured file digests](#capturing-file-digests), add
`--digests "$proof/tested.json"` for the tested PR files and
`--preserve "$proof/kept.json"` for all pre-existing untracked files.
The checker reads regular files and reports counts without filenames.

In disposable clones, 42 pre-merge snapshots from three repositories
covered 174 changed paths. Nine had saved release digests; the others
used digests from PR head blobs. Each of 13 shared-checkout cases also
had 12 synthetic untracked files. All receipts matched on Python 3.12
and 3.14. The same check against a live checkout rejected 30 mutated
inputs without emitting a receipt.

Compared with an inline Python verifier producing the same receipt,
the command with both maps shrank from 1,595 to 153 bytes. Git calls
fell from six to four. On macOS/Python 3.12 the median across 42
alternating pairs fell from 70.88 to 55.52 ms (21.7%), with 39 faster.
Baseline-first medians were 70.78 → 54.91 ms, candidate-first
72.56 → 55.81 ms. These are local verification times.

```sh
python3 tests/benchmark_lean_flow.py --case merge-check --both-orders --model 'openai/gpt-6.3-astra#low' > merge-check.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input merge-check.json
```

The reader fixture has four changed paths including a deletion, two
tested files and three preserved drafts. OpenCode 2.5.1 returned all
five requested values in each of four runs, one request each with no
tools or cache reads. Evidence fell from 810 to 136 bytes, uncached
input from 1,676 to 1,126 tokens (32.8%) and total tokens from 1,708
to 1,158. **Strict evaluation failed on latency:** 5.359 → 5.483 s
(+0.119 s baseline-first, +0.005 s candidate-first).

#### Disposable Git setup

The `merge-check` fixture now captures both maps from separate linked
worktrees, checks each map against known bytes before merging, then
collects the Git evidence and receipt concurrently. Both attachments,
the question and answer stayed byte-identical. The measurements above
still describe the original reader runs. Outside the reader timer, setup
took 210.55 → 214.06 ms median over 12 alternating pairs, six faster.

Fixture Git commands set `maintenance.auto=false` for their own process.
On macOS/Python 3.12 the four comparisons below took 8.843 → 7.975 s
total, with 28 of 32 pairs faster. Git traces on 3.12 and 3.14 agreed
on the maintenance runs removed per fixture. All evidence matched.

| Fixture | Maintenance runs | Median setup ms (8 pairs) |
| --- | ---: | ---: |
| `review` | 1 → 0 | 96.55 → 85.85 |
| `lane-tips` | 4 → 0 | 367.89 → 330.00 |
| `checkout-summary` | 5 → 0 | 185.75 → 159.28 |
| `checkout-remote` | 9 → 0 | 454.74 → 407.37 |

### Failed Actions steps

After `gh pr checks` identifies a failed run, use the run ID to get the
failing steps. For an earlier attempt, add `--attempt N` to `gh run view`.
The first command keeps the original log locally. Use the printed path to
expand the preview without another network request.

```sh
python3 "$shared/scripts/agent_bash.py" --view auto --max-bytes 1200 -- gh run view "$run_id" --log-failed
python3 "$shared/scripts/agent_bash.py" --from-log "$log" --view actions --max-bytes 2400
```

The `actions` view looks for timestamped `##[error]` annotations. For an
adjacent Python traceback, it shows the preceding `>` command when present,
the exception and the last two frames. An arrow links locations in the
same file. `ci` is for watching check status; `actions` is for reading the
failure. The annotation count is not a test count.

On two actual failures, neither 1,200-byte `checks` preview included the
failing invocation or the calling function. `actions` kept both, the
exception, the caller and helper line numbers and the exit code in 381
and 302 bytes. The first log came from `gh run view --log-failed` and
included the job and step. The second was a raw single-job log. Replaying
the first from its saved 35,412 bytes returned the same excerpt.

Across 216 generated logs with 432 errors, the same 1,200-byte limit
preserved all those details (plus job and step where supplied) for 24
errors with raw head/tail previews, 12 with `checks` and 432 with
`actions`. Total preview bytes fell from 257,894 with `checks` to 117,720.
At 512 bytes, all 432 exit markers fit but only 252 complete excerpts did.
Replay with more space when `...` hides the cause.

```sh
python3 tests/benchmark_lean_flow.py --case actions --both-orders --model 'openai/gpt-6.3-astra#low' > actions.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input actions.json
```

The model comparison uses one **synthetic two-job log**. Both arms got
all 12 values right in both orders with one read per run. The complete
log was 8,146 bytes and the preview 531. Across the two pairs, uncached
input fell 8,638 → 3,132 (63.7%), total tokens 11,036 → 5,530 and elapsed
time 9.915 → 9.119 s. Strict evaluation passed. The initial requests
matched, and both arms read 2,304 cached tokens. The saving came from
2,753 fewer prompt tokens on each follow-up. The timer excludes log
retrieval and local formatting.

### Reports behind a Make exit

When the failed step ends with a report followed by Make errors, the
`actions` preview can recover the failed tests or the top-level `problems`
of a failed JSON check. In two historical 423,191-byte installer logs,
even a 12,000-byte raw preview missed the problem. The earlier `actions`
preview showed the footer and exit in 192 bytes; the updated preview kept
the problem as well in 321. Median local time to preview both logs rose
from 81.3 to 95.0 ms over eight alternating pairs. Adding Actions prefixes
to five local test reports recovered 14 of 14 failed test names and
locations, previously zero, at 1,200 bytes per log.

```sh
python3 tests/benchmark_lean_flow.py --case actions-report --both-orders --model 'openai/gpt-6.3-astra#low' > reports.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input reports.json
```

This case wraps a disposable failing `unittest` run and a synthetic JSON
check in two steps. Both orders reuse one generated log. All four answers
had the exact eight values with one read each. Evidence fell from 8,278 to
649 bytes, total tokens from 11,026 to 5,642 and uncached input from 9,794
to 3,258. The follow-ups used 5,384 fewer prompt tokens and read 1,152
more cached tokens in aggregate. Elapsed time fell from 9.685 to 8.026 s,
but strict evaluation **flagged one 45 ms latency regression**.

### Profile refresh

`python3.12 -B scripts/lean_refresh.py --base 7f53c4b1` identified three
changed commands, the reviewer, the permission prefix and the helper.
The preview returned 82 bytes in 140.2 ms median over five runs. Staging
this installation produced the same JSON values as `make lean-v2-config`.
The installed files and active link were identical before and after.

With OpenCode 2.5.1, standalone `debug agents` in isolated homes gave
the following results against the same 15 registered skills. The staged
review helper also returned the expected marker from a staged Git change.

| Profile | Permitted descriptions | ADK skills visible | Description characters |
| --- | ---: | ---: | ---: |
| Original | 11 | 7 | 4,747 |
| Staged | 4 | 0 | 786 |
| Staged with project opt-in | 11 | 7 | 4,747 |

These are character counts for the catalog, not billed prompt tokens.

### Local prompt replay

Run `python3.12 -B tests/benchmark_lean_prompt.py` with OpenCode V2 on
`PATH`. Four standalone sessions use a disposable project, independent
runtime stores, the seven synthetic descriptions from `--case skills`
and a loopback provider. The report contains counts and comparisons only.

On OpenCode 2.5.1, two requests with the same instruction path had
identical system messages. The scoped catalog exposed zero fixture
skills (7,641 system text bytes); the project opt-in exposed all seven
(12,392 bytes). All four tool lists matched, including schema order.
Moving the home changed only the instruction path, ending the common
system-text prefix at byte 6,141. Paths affect the exact sizes. This
measures request content, not provider cache keys, reads or billing.

`tests/benchmark_lean_v2.py` therefore gives each pair a private root and
rebuilds the home at the same absolute path for the second arm. Edits,
config files and temporary state from the first home are discarded. Each
new task gets a different root. Run order alternates; `--candidate-first`
reverses it for a second trial without changing the report labels.

Across five pairs with model calls stubbed, matching home and project
paths went from 0/5 to 5/5. All ten prompts and input file checksums
matched the previous version. With the same model and profile on both
sides of `--task refs`, the loopback provider saw a common system-text
prefix of 1,240/2,524 bytes before and 2,539/2,539 after. Tool schemas
matched in both comparisons.

### Prompt reuse

In two separate matched `skills` trials (reversed order on the second),
scoping seven synthetic ADK descriptions reduced prompt tokens from
9,738 to 6,242. All four answers passed with a single read each. Uncached
input fell from 7,434 to 3,426, but one baseline run had no reported cache
reads. The reduction in prompt size is more repeatable than that cache delta.

In two three-turn synthetic sessions, changing a revision in `AGENTS.md`
between requests still produced cache reads on both follow-ups. They used
293 non-read input tokens vs 104 with stable guidance and the revision in
the request. This does not establish how often the host reloads guidance
or prove eviction. Follow [prompt prefix guidance](https://developers.openai.com/api/docs/guides/prompt-caching/)
and use `make context` to investigate rather than forcing cache warming.
Session warming makes additional requests even when the user never returns.

## Matched coding tasks

The original measurements used OpenCode 2.5.1 on macOS,
`openai/gpt-6.3-astra#low` and the old profile at `0eb16bbd`. New runs
compare against the first native V2 profile (`0629111e`) by default.
Use `--baseline <revision>` to choose another native V2 snapshot.
The opt-in benchmark alternates the order of the two profiles on five
disposable fixtures: a bug fix, refactor, documentation edit, code review and
repository lookup. It uses the authenticated CLI in standalone mode, archives
the sessions and reports counts, not prompts. Both profiles use the same
restricted file tools, with no external plugins, MCP servers or shell. The
review task tests the regular `build` agent, not the `/review` shortcut.
Both benchmark modes require local Git history through `0eb16bbd` for the
original `changes_command.py` exercise. The production parser has since been
fixed. Fixture setup does not fetch missing history.

Check the reporting tools before making model requests. `make integration-check`
reports missing options separately from basic instruction and skill links.
Passing `SHARED_TOOLS` requires those options and checks the named checkout
without executing its scripts or changing the links. If the linked checkout is
older, set `shared` to the updated checkout for all examples below.

```sh
shared=$(python3 -c 'from pathlib import Path; print(Path("AGENTS.md").resolve(strict=True).parent)')
make integration-check SHARED_TOOLS="$shared"
```

These runs used zero as a pricing placeholder. `--zero-cost-unknown` keeps
unpriced totals `null`; omit the flag for measured free usage. Older evaluators
can miss extra turns on individual tasks, tool calls and latency.

```sh
python3 tests/benchmark_lean_v2.py --model 'openai/gpt-6.3-astra#low' > runs.json
python3 "$shared/scripts/evaluate_efficiency.py" --zero-cost-unknown --input runs.json
```

If the shared evaluator lists `--compact` in `--help`, append it for a
one-line summary. It retains totals, regression codes and exit status.
Rerun the evaluator without the flag for task IDs; this reuses `runs.json`
without making model requests.

| Final matched run | Baseline | Lean |
| --- | ---: | ---: |
| Fixture checks passed | 5/5 | 5/5 |
| Model turns | 14 | 14 |
| Tool calls | 10 | 11 |
| Prompt tokens, including cache reads | 62,738 | 49,626 |
| Total tokens | 63,357 | 50,262 |
| Prompt cache hit rate | 49.4% | 56.2% |
| Elapsed time | 37.04 s | 38.92 s |

Two earlier instruction drafts each used one extra turn (14 → 15 and
15 → 16) with all five tasks passing. The final draft asks for a direct
read of a named file. Its measured token reduction was 20.7%; this small
sample did not demonstrate an end-to-end model speedup. The expanded
evaluator flags both the extra tool call and 1.875 s of additional latency.

The harness now reads the historical profile in one archive and reuses its
bytes across disposable homes. With model calls stubbed, the five-pair setup
went from 72 Git invocations to 3 and 449.56 to 49.70 ms (median of seven
alternating trials after warm-up, including input hashing). All ten homes had
identical input checksums before and after. This setup time is outside the
per-request timings in the tables.

## Local check selection

`make validate-static PYTHON=python3.12` ran in 2.29 s on this branch.
Full `make validate` now runs those checks before discovery. A dry-run
comparison retained all 16 commands once and extended syntax checks to
`tests/benchmark*.py`, which discovery does not run.

The first missing `lean_refresh.py` entry point surfaced after 197.6 s
of passing unit tests. Removing the same entry point in a disposable
checkout now failed in 1.31 s; a syntax error in `benchmark_lean_prompt.py`
failed in 0.45 s (medians of three runs each, no test discovery). This
shortens feedback for invalid builds; passing builds still run the suite.

`make check-changed` can also select offline tests for a top-level
`tests/benchmark_*.py` with a corresponding `test_benchmark_*.py`.
The two matched-run entry points previously triggered full validation.
Selecting those two files, compiling them and running their seven offline
tests took 276 ms median after warm-up in three local trials. A disposable
benchmark with a passing direct test still failed validation when a
downstream CLI divided by zero. Benchmarks without named tests retain the
full fallback. Selection never launches a paid benchmark.

Replaying one changed script at a time against 92 test files in the
`35d6d0a5` checkout yielded 26 targeted plans. Adding direct importers
increased script/test pairs from 26 to 44 across the same plans. Nine
scripts gained coverage. Median in-process selection was 13.8 ms (max
26.1 ms, Python 3.12 on macOS). A disposable regression fixture passed
its same-named test but failed a client test importing the script under
an alias. The expanded plan caught the failure. A real Git merge fixture
also rejected an unmerged index after conflict markers had been removed.

On this branch, four uncommitted Python/test/doc edits took 0.572 s with
`make check-changed CHECK_BASE=HEAD PYTHON=python3.12`. The full 22-file
branch plan also selected validation and self-test. These scopes are
different; the local run is an iteration aid. In disposable standalone
sessions (`openai/gpt-6.3-astra#low`) the first local-plan prompt needed
three calls. With explicit single-command instructions both `local plan`
and `local` took one successful shell call each. The former only printed
the plan. An invalid selector produced usage without a tool call.

Following indirect imports on the same 26 targeted scripts increased
selected script/test pairs from 44 to 102 versus `a85ff7cc`. Thirteen
scripts gained coverage: 55 additional import relationships up to four
edges deep, plus three same-named tests for dependent scripts. A full
AST walk over all 278 Python files under `scripts/` and `tests/` agreed
with all 26 plans. A fixture with a circular import passed its direct
checks but failed through a helper importing an intermediate script.

In-process `checks({path})` time rose from 14.9 to 31.5 ms median and
26.0 to 393.0 ms maximum (one call per script and version, alternating
order, Python 3.12 on macOS). The larger cost can be test execution:
`scripts/bounded_subprocess.py` selected 28 test files instead of four.
All 405 tests in that plan passed in 47.5 seconds with `isolated_unittest.py`.

### Faster static validation

The reachability check follows script filenames first. It defers import
parsing until a reachable file could lead to an undiscovered module. It
always considers non-ASCII sources for parsing because Python normalizes
identifiers. Each invocation starts with fresh sources.

Against `151ec1de` on macOS, the 143-script check took 1.01 s before and
0.35 s after (30 pairs across Python 3.11, 3.12 and 3.14). Median paired
elapsed time fell 65.9% and peak RSS fell 56.9%. With an unreachable
two-script cycle, all 18 pairs reported the same two failures and elapsed
time fell 26.8%. Twelve same-version controls measured a 1.3% decrease.

Settings hygiene now reports unreadable or malformed project files and
continues to the other layer. Across eight invalid inputs per interpreter,
all 24 failures retained their exit status without a traceback.

With both changes, `make validate-static PYTHON=python3.12` took 3.15 s
before and 2.63 s after. All eight warm pairs improved, with a median
paired reduction of 16.8% elapsed time and 18.7% CPU time. Two same-version
controls measured +5.7% elapsed time. Reports matched after accounting
for the changing plan cutoff timestamp.

### Faster Python check selection

The selector and `code_context.py` share a bounded reader. Like the
review helper, it rejects symlinks at open time using `O_NOFOLLOW_ANY`
or by opening each directory relative to its parent with `O_NOFOLLOW`.
Systems without either facility keep the resolved-path check. The reader
checks the open file's identity, link count and size, and rejects
incomplete reads. Each command starts from the current files.

The Python walker follows statement blocks directly, including exception
handlers and match cases. It defers cyclic garbage collection while
processing one Python tree and restores the previous setting on success
or error. The selector retains imports for the current scan only.

On the same `2526b39c` checkout (285 Python files, macOS, Python 3.12.16),
all 30 targeted entry points produced identical plans. An independent
`ast.walk` over 2,934 imports agreed on all 114 script/test pairs.
Six alternating pairs per entry point after warm-up gave these in-process
`checks({path})` times, including the Git file list and reads:

| Selection | Previous | Updated |
| --- | ---: | ---: |
| Median of 30 per-entry medians | 35.11 ms | 29.70 ms |
| `scripts/bounded_subprocess.py` (28 test files) | 360.12 ms | 294.33 ms |
| Sum of the 30 medians | 1,880.74 ms | 1,556.56 ms |

Every entry point's median fell. These are planning times; the tests
themselves still take much longer. Snapshot time alone fell from 16.61
to 12.73 ms (14 alternating pairs). With the portable path forced on
macOS the corresponding times were 16.77 and 16.64 ms. Python 3.14 also
selected the same 114 pairs via that path.

An intermediate version slowed `outline` on `scripts/selftest.py` by
8.07 ms. Extending the per-tree collection guard to navigation improved all
six final CLI medians against the original checkout. Output was identical
in eight alternating pairs per query after warm-up (`python3.12 -B
scripts/code_context.py`):

| Arguments | Previous | Updated |
| --- | ---: | ---: |
| `outline scripts/selftest.py --limit 12` | 165.20 ms | 135.23 ms |
| `show scripts/selftest.py main --limit 12` | 171.95 ms | 138.70 ms |
| `focus scripts/selftest.py --literal 'def main('` | 165.98 ms | 133.29 ms |
| `resolve changed_files --scope scripts --limit 12` | 73.51 ms | 65.67 ms |
| `impact scripts/bounded_subprocess.py --scope scripts` | 193.32 ms | 165.71 ms |
| `symbol importing_tests --scope scripts` | 62.88 ms | 57.00 ms |

### Python package imports

`import pkg.client` loads `pkg/__init__.py`. At `3c96cf53`, both
`impact` and `check-changed` could miss that dependency. In a disposable
checkout, the initializer divided by a value from the edited script.
Setting the value to zero left its named test green. The updated selector
also ran the two submodule clients, caught both failures and excluded the
unrelated test. Both selectors passed a valid edit.

| Explicit importer → file pairs | Before | After | Unrelated matches |
| --- | ---: | ---: | ---: |
| 48 synthetic clients, 5 initializers | 20/67 | 67/67 | 4 → 0 |
| Same clients, 4 ordinary modules | 30/30 | 30/30 | 0 → 0 |
| 298 standard-library files, 23 initializers | 128/224 | 224/224 | 0 → 0 |

The synthetic reference ran each import on Python 3.12.16 and inspected
the modules it loaded. The independent sample replayed 542 explicit
imports from 14 standard-library trees against empty files in the same
package layout. Each client counted once per initializer, excluding
self-imports. This tests import paths, not runtime branches or dynamic
loads.

The initial fix (`4644407c`) did extra parsing. Sharing the checker's
import-name filter with `impact` kept all 1,028 importer/file pairs from
an unfiltered AST walk of 255 repository and 298 library files. In 12
alternating rounds of eight `impact` commands, all 96 output pairs were
byte-identical. The median paired time per round fell 5.54% including
Python startup. `bounded_subprocess.py --scope scripts` rose 2.32%.

Against `3c96cf53`, four in-process repository queries parsed 38 → 26
files in total and took 15.59% less time. The `email`, `xml` and `asyncio`
initializer queries found 32 more clients and took 9.50% longer.
Two `importing_tests` queries selected the same tests and took 3.48%
longer. These are median paired changes over 12 alternating rounds.

### Python identifier coverage

Python normalizes identifiers before recording them in the AST. A search
for the bytes `sample` used to skip `from scripts import ｓample`. The
checker now uses normalized text to find candidates and parses the
original bytes to confirm imports. A non-UTF-8 encoding declaration
bypasses the text filter. When following `sample.py` to `test_sample.py`,
the checker reuses files mentioning `sample` for that next hop only.
`symbol`, `callers` and `impact` also recognize equivalent identifiers
in UTF-8 Python sources without changing string literals or line numbers.

In a disposable Git checkout, changing a numeric value kept the
same-named test green but broke a client two imports away. The checker
at `3e69da91` reported success. The updated checker ran both tests,
caught the client failure and excluded an unrelated test. In 24 generated
graphs, all 72 single- and multi-source queries matched the expected
533 test memberships.

On the same 285 Python files, an independent `ast.walk` over 2,947
imports agreed with both selectors on all 114 script/test pairs for
30 entry points. Five navigation queries produced identical results.
In alternating in-process `checks({path})` comparisons after warm-up on
macOS, the median of per-entry medians rose from 39.39 to 41.26 ms on
Python 3.12 (six pairs per entry) and fell from 29.95 to 29.77 ms on
3.14 (four pairs per entry). The median paired differences were +0.36
and −0.07 ms, respectively.

### Concise check results

`make check-changed` prints the scope, a short list of selected commands
and a final status. It shows individual whitespace boundaries, plugin and
documentation checks, compile and unittest **file** counts, and any full
validation or self-test. A clean scope reports zero changed files and
runs nothing. A failed run stops at the first error and prints the exact
command before its diagnostics. Use `CHECK_VERBOSE=1` to see each command
as it starts or `--plan` on the Python CLI to inspect the selection only.

For a successful targeted unittest run or `make validate`, the checker
also looks for a complete unittest footer in the last 512 bytes of its
log. Both output modes show the observed counts, for example:

```text
unittest: ran=10, skipped=1, expected_failures=1
check-changed: PASS
```

`ran` comes from the runner, not the file list. It is not a count of
passing tests. The checker omits the line if the footer is missing,
incomplete or followed by other output. The final `check-changed: PASS`
covers the entire selection, including any later checks.

Replaying the changed paths from the last 32 first-parent merges through
`b962e405` against one checkout produced 144 identical command argument
lists. The verbose traces and plans were byte-identical to the previous
checker. Simulating success reduced output from 16,188 to 4,904 bytes
(69.7%). This measured selection and formatting, not 32 test runs.

On two real unstaged Python edits, both modes ran a whitespace check,
compiled one file and ran one unittest file with 14 tests. Output fell
from 317 to 126 bytes. Four alternating pairs after warm-up took 1,526.3
→ 1,499.5 ms median on macOS with Python 3.12.

```sh
python3 tests/benchmark_lean_flow.py --case receipt --both-orders --model 'openai/gpt-6.3-astra#low' > receipt.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input receipt.json
```

The model runs the actual checker in a disposable Git repository.
Committed, staged, unstaged and untracked changes cover four paths.
All four OpenCode 2.5.1 runs correctly reported `PASS`, four paths, three
whitespace checks, two files compiled and nine unittest files (ten tests).
Each used one shell call and two model requests. Tool output fell from
688 to 169 bytes per run, and total tokens fell from 6,266 to 5,934.

Strict evaluation **flagged latency and uncached input**. Both pairs
saved 164 prompt tokens. The baseline-first pair took 3.376 s longer with
identical reads. The candidate-first pair was 0.603 s faster but read
1,280 fewer cached tokens. Overall time rose from 10.660 to 13.433 s and
uncached input from 3,618 to 4,570. The measured benefit was less command
output in context.

After isolating the lookup fixtures, another balanced run reproduced
the same 688/169-byte outputs, correct answers and request counts.
Strict evaluation passed this time: verbose versus compact took
15.521 → 14.123 s and used 3,354 → 3,016 uncached tokens. This compares
the two output formats, not the time spent preparing the fixture.

### Retrieving test counts without a rerun

The count line added 17 bytes to the ordinary ten-test `receipt` output
(169 → 186 compact, 688 → 705 verbose). In a separate comparison against
`1f8c35a0`, the same nine selected files ran ten tests, including one
skip and one expected failure. Both checkers saw identical revisions,
paths and plans. The older workflow received the exact file list up
front and ran `scripts/isolated_unittest.py` a second time to retrieve
the counts. The new workflow needed only the compact check.

On macOS with Python 3.12, eight alternating pairs after warm-up took
188.0 → 151.6 ms median including count retrieval. The check alone took
158.0 → 151.6 ms and was faster in five of eight pairs. The consistent
saving came from removing the rerun.

On OpenCode 2.5.1 with `openai/gpt-6.3-astra#low`, both orders returned
all six facts correctly: status, changed paths, selected test files,
tests run, skips and expected failures. Strict evaluation passed.
Shell calls fell from four to two, with four model requests on each
side. Output per trial fell from 311 to 218 bytes, total tokens from
6,566 to 6,018, uncached input from 3,364 to 3,070 and elapsed time from
12.673 to 9.472 s. Both follow-ups in each arm had cache reads.

### Full-suite timing

Use Python 3.12's optional timing report to identify slow tests. Keep the
verbose log local. `make validate` runs the same discovery after static checks.

```sh
python3.12 scripts/isolated_unittest.py discover -s tests -p 'test_*.py' --durations 15
```

The launcher clears inherited Git settings and runs the standard
`unittest` entry point in the same interpreter. Named tests resolve
imports from the working directory, as with `python -m unittest`.
Python's safe-path and isolated modes still take precedence.

In 12 alternating pairs per interpreter on macOS, launching a two-test
fixture took 183.1 → 103.8 ms median on Python 3.12 and 128.5 → 85.3 ms
on 3.14 against the launcher at `0bb51d76`. Discovery, named selection,
failure reporting, help and empty selection returned the same results.
On the actual `receipt` repository, six alternating Python 3.12 pairs
after warm-up took 619.5 → 584.3 ms for the compact branch check,
682.0 → 559.8 ms for verbose and 528.6 → 500.6 ms for local only.
Output matched after masking the revisions containing the launcher.

On macOS, one full discovery per revision with `--durations 0 -v` took
147.806 s at `c4f1b7f1` and 114.185 s at `4149af40` (22.7% less). All
1,192 original test IDs and the same single skip were present, plus two
regression tests. The three affected modules went from 60.451 to 25.251 s.
These are local suite times, not CI timings or model latency.

| Matched check | Before → after | What changed |
| --- | ---: | --- |
| Four setup scripts/probe combinations | 20.311 → 5.060 s | Run independent disposable homes concurrently, keeping real five-second deadlines. |
| Blocked gateway enable | 5.571 → 2.831 s | Check plugin readiness first. Collect system diagnostics only for the final report. |
| Inventory with truncated SQLite sidecar | 10.349 → 0.105 s | Reject impossible header sizes before SQLite can retry recovery. |

The setup matrix retained all 22 rejection cases and their per-process
deadlines. The other 18 cases took 3.305 → 2.513 s median over four
alternating runs. Gateway CLI medians use four runs per revision with
the same path, manifest and synthetic V2 executable. All refused the
operation with identical reports apart from live process statistics.
Across 40 combinations of runtime, plugin state, build readiness and
force, the same six configurations could be written and process samples
fell from 80 to 40. A standalone malformed-state status control still
sampled once and was slower (2.713 → 2.857 s median).

Both truncated-sidecar trials per revision returned the same error
without changing source files. Six healthy checkpointed previews per
revision returned identical reports (106.5 → 105.4 ms median). Active
WAL previews still pin the snapshot and validate headers and frames.

### Hung version probes

```sh
python3 -B scripts/isolated_unittest.py \
  tests.test_setup_v2_safety.SetupV2SafetyTest.test_hung_probe_and_inherited_stdout_are_bounded_without_writes \
  tests.test_install_v2_safety.InstallV2SafetyTest.test_hung_installer_version_probe_refuses_without_writes
```

The installer and both setup commands use a five-second version deadline.
In these two tests only, the disposable Python process loads
[`probe_clock.py`](../tests/fixtures/probe_clock.py) as `sitecustomize`.
It consumes a readiness byte from the stub, then counts startup as 4.75 s
elapsed. Waiting for the byte matters: the shell may take longer to start
than the remaining quarter second. The real selector must time out, and
a duplicate of the pipe must reach EOF after cleanup. Killing just the
leader leaves a writer open and fails the test.

Median unittest time over four alternating comparisons per Python on
macOS, using the same paths and entrypoints as `4e2c934d`:

| Python | Original five cases | Same five, test clock | With two exited-leader cases |
| --- | ---: | ---: | ---: |
| 3.12 | 10.1245 s | 1.3485 s | 1.4405 s |
| 3.14 | 10.1400 s | 1.1540 s | 1.5965 s |

The two extra cases emit a version and exit while a child holds stdout.
Separate runs without the fixture exercised silent, inherited, exited-leader
and closed-stdout probes on all three commands. All 24 timeouts took
5.04–5.09 s, preserved the disposable configurations and left no group
members. One heavily concurrent control run missed a startup signal and
was excluded; its replacement used three concurrent processes.

### Reusing the version stub

This historical run used the [installer, setup and TUI tests at v1.0.0](https://github.com/dmoliveira/my_opencode/tree/v1.0.0/tests).
For the current V2 profile use `make install-test`.

Each temporary `opencode` linked to [one shell launcher](https://github.com/dmoliveira/my_opencode/blob/6de8bb7dbd459f126b4f1f2c45d0401a457794c5/tests/fixtures/fake_opencode.sh).
The launcher reads the test's private `opencode.fixture` next to the
link, using `$0`. Each invocation still runs in a fresh process with the
same arguments, working directory, environment and process group behavior.
The launcher avoids creating a new executable for every synthetic version.

On macOS, four alternating pairs per interpreter compared the same 27
tests with `c1f2db9f`, restoring each snapshot to the same paths.
All eight batches were faster. Load varied considerably, so the last
column reports the median of the paired differences.

| Python | Original median | Shared launcher median | Median time saved per pair |
| --- | ---: | ---: | ---: |
| 3.12 | 23.218 s | 15.706 s | 6.845 s |
| 3.14 | 50.314 s | 26.914 s | 19.120 s |

Three successful V1 setup tests were individually slower in part of the
3.12 run. Timed together in six separate alternating pairs, they took
2.494 → 2.067 s median, faster in all six. Separate traces matched all
69 CLI invocations per interpreter, including script contents, exit codes,
stdout and stderr after normalizing temporary paths. All 13 injected
timeout, cleanup and write defects were still caught.

The [persistent plugin tests](../plugin/persistent-v2/test/mock-oc.js)
now use [that launcher](../plugin/persistent-v2/test/mock-oc.sh) for `oc`.
Only the executable is shared. Each test has a private `oc.fixture`, working
directory and store, and runs the CLI with the ordinary timeout.

### Navigation test startup

`python3 scripts/isolated_unittest.py discover -s tests -p 'test_code_context.py' -v`
exercises the real parser, filesystem and Git scans. Repeated cases call
`code_context.main()` in the test process. Each of the seven modes still
has a fresh-process success, and two `--whole` failures check actual exit
codes and empty stdout.

Against `d9c3a8b8`, all 42 tests made the same 190 invocations (107 successes,
83 expected errors). Arguments, status, stdout and stderr matched, with
190 → 9 Python child processes. In four alternating pairs per interpreter
on macOS, median module time fell from 8.557 to 2.022 s on Python 3.12
and 10.032 to 2.017 s on 3.14. On 3.12 both revisions caught injected defects
in owner counts, Unicode clipping, budget errors and failed-search exit codes.

### Offline benchmark navigation

The simulated model in `test_benchmark_lean_flow.py` runs `show` and
`focus` synchronously against each fresh project. It checks the three
copied scripts and uses the same isolated Git environment as the child
processes. Keep this out of worker threads: it temporarily changes the
working directory, arguments and output streams. Fixture preparation
and measured model runs still use the CLI.

```sh
python3 scripts/isolated_unittest.py tests/test_benchmark_lean_flow.py \
  -k guide_sizes -k focus_fit -k focus_owners -k focus_resume
```

Against `ad3cd207`, navigation interpreter starts fell from 42 to 16.
All 42 Git listings still ran. The 34,212 output bytes and 28 simulated
calls and grades matched. In four alternating pairs per interpreter on
macOS, the four tests above took 2.176 → 1.022 s median on Python 3.12
and 2.347 → 1.085 s on 3.14, faster in all eight pairs.

The full 37-test module varied more: 10.218 → 6.552 s on 3.12 and
4.662 → 5.199 s on 3.14. In six additional 3.14 pairs timed by test,
the four affected tests improved in every pair (6.894 → 3.259 s);
the other 33 took 9.987 → 11.143 s. Whole-module time in that run was
17.314 → 15.000 s. The cause of the variation is unresolved.

### Gateway process fixtures

On POSIX, three gateway regression tests use synthetic `ps`, `top`,
`sysctl` and `lsof` output on a temporary `PATH`. They exercise the
real process parser with a known parent session, two OpenCode processes
and an unrelated 12 GiB process. Four alternating trials on macOS
against `f6479539` took 12.104 → 2.405 s median for the three tests.
All 32 CLI calls preserved the expected refusals, reasons and quick fixes.

`make selftest` uses the fixture for all eight direct Gateway commands on
POSIX. Status must resolve the parent session's working directory and
Gateway doctor must warn about the 1.5 GiB footprint. The later full
`/doctor run --json` exercises the host sampler and checks that Gateway
reports whether sampling succeeded. Only the eight direct commands
inherit the fixture path.

The test home links only `plugin/gateway-core` to the checkout. Its
`runtime/` stays private, so concurrent suites can use the same checkout
without sharing hotfix incidents, plan state, Autopilot state or slash
audit records. The suite checks both the runtime location and the plugin
directory reported by Gateway.

In a controlled test against `55cf9469`, one suite paused after its
hotfix checkpoint while another closed its own incident. On both Python
3.12 and 3.14 the shared installation lost the first incident at command
538 (`hotfix_not_active`). Private homes completed all four suites, each
with 742 matching child exits. Checkout runtime files left behind fell
from four to zero.

In separate single-suite pairs on macOS, all eight Gateway checks per
run matched, including 15 hook diagnostics. The same 43 state changes
observed between commands moved into the temporary home. Elapsed time
was mixed: 50.280 → 49.406 s on Python 3.12 (baseline first) and
51.430 → 52.513 s on Python 3.14 (candidate first).

Six alternating Python 3.14 pairs against `ba285fd8` used the same
V2 version fixture and paths. Moving the first status check to synthetic
processes reduced median time from 2.987 to 1.419 s. All 30 other status
fields and exit codes matched.

The earlier seven-call fixture measured below still sampled the host on
the first status call. Two full Python 3.12 self-test pairs ran in
opposite orders with the same eight gateway commands and exits:

| Order | Gateway calls, seconds | Whole self-test, seconds |
| --- | ---: | ---: |
| Baseline first | 26.445 → 21.075 | 148.398 → 252.533 |
| Candidate first | 23.030 → 7.979 | 139.197 → 127.577 |

All four runs passed. The first pair spent 121.953 → 231.458 s outside
gateway commands. In the reverse pair, none of the 734 other subprocess
calls per arm inherited the fixture path. The samples show less time in
gateway checks, with inconsistent end-to-end timing.

### Gateway command startup

The [V1 launcher](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/scripts/gateway_command.py)
and its runtime were installed together. Python could reuse the compiled runtime
between commands. Doctor checked both sources before reusing a loader result.

On macOS against `f7722436`, 600 paired CLI calls used fresh Python 3.11,
3.12 and 3.14 interpreters, both execution orders, matching paths and reset
private homes. Normalized output, exits and resulting files matched,
including 192 expected nonzero exits.

| Project bytecode | Faster pairs | Median paired wall change | Median paired CPU change |
| --- | ---: | ---: | ---: |
| Warm | 395/420 | −26.9% | −28.7% |
| Initially empty | 74/90 | −4.7% | −5.5% |
| Empty, writes disabled | 73/90 | −4.9% | −5.7% |

Warm local commands such as watchdog and concise status improved 27.9%
at the median. The 60 warm status, enable, disable, tune and watch pairs
with fixture processes improved 5.6%. Warm wall time summed to
124.056 → 107.346 s. With cache writes disabled, summed wall time rose
13.757 → 13.804 s. Project bytecode grew by 205–239 KiB per interpreter.

Separate Python 3.12 Doctor checks ran the actual OpenCode 1.18.18 and
2.5.1 loaders. All 36 pairs matched, including 18 V2 refusals. Timing was
mixed: median paired wall time fell 1.5%, but summed time rose
31.053 → 34.167 s. The first 12 `--fresh` pairs were 6.1% slower at the
median. In 40 more refresh pairs, first and repeated calls improved 3.9%
and 5.9% respectively. Treat refresh latency as inconclusive.

### Gateway deep diagnostics

`/gateway doctor --deep` samples process pressure once before starting
the diagnostic CLIs. It checks session health, then runs the uncached
direct-and-tuple loader contract alongside the status check. The version
probe and both loaders have separate private homes. Doctor waits for
both results and keeps each timeout and failure in the report.

Against `7c3299af` on macOS, 72 paired native calls on Python 3.11, 3.12
and 3.14 used both execution orders, a fixed process tree, and fresh and
reused private homes. Both versions of OpenCode ran the actual probes.
All 36 successful 1.18.18 checks and 36 expected 2.5.1 refusals matched.
The median paired time fell 17.4% (18.7% on V1, 10.0% on V2). Summed
wall time fell 83.210 → 68.934 s and CPU rose 113.089 → 122.481 s.

One more CLI can run at peak. In 16 separate pairs, median sampled
process-tree RSS rose 751 → 753 MiB on V1 and 195 → 279 MiB on V2.
Shared pages can count more than once. Another 54 fixture pairs matched,
including 18 failures. Nine instrumented pairs confirmed sampling ended
before the probes overlapped. Forced direct, tuple and combined timeouts
preserved the individual exit codes and left no probe files.

### Gateway Doctor version checks

Normal and `--fresh` reports share one successful `opencode --version`
observation between plugin status and the loader cache key. Each report
starts over. After scanning the plugin files, Doctor checks the selected
PATH entry, resolved target, device, inode, size and nanosecond change
and modification times again. A different executable gets a fresh probe.
Both consumers invoke the selected alias, since a wrapper can change
behavior based on its name. `--fresh` still runs the loader. `--deep`
skips the direct cache entirely.

On macOS against `0344a4fe`, 90 paired CLI calls matched across Python
3.11, 3.12 and 3.14 with both execution orders and fresh private homes.
The 48 normal and refreshed calls with real version checks took
68.930 → 53.469 s summed wall time and 52.539 → 37.883 s CPU. The median
paired change was −33.0% (−35.2% and −31.8% by order), including −36.1%
on cache hits. OpenCode 1.18.18 used the actual loader; 2.5.1 used a
fixture loader and preserved the V2 incompatibility refusal. The 24
fully synthetic normal and refreshed controls improved 16.6%.

Deep checks still ran one version probe. The 18 deep pairs were 10.2%
slower at the median. A separate 18-pair Python 3.12 run was 4.8% slower
(CPU +0.9%), with the largest variation in the V2 fixture. Across 48
additional wrapper checks, Doctor rejected six stale hits after changes
to the alias-reported version or same-size, same-mtime replacements.

### Gateway loader scratch

The [V1 loader probe](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/scripts/gateway_local_plugin_runtime_smoke.py)
used a disposable private home for direct and tuple checks. Only the sanitized
success summary entered the smoke cache. Attached server probes still shared
`.opencode/runtime-plugin-smoke` in the checkout.

On macOS, 66 matched pairs against `15211f91` used OpenCode 1.18.18,
Python 3.11, 3.12 and 3.14, both execution orders and fresh private homes.
The 42 pairs with writable checkout scratch matched loader results,
including cache reuse and deep checks. They created 24 → 0 empty checkout
directories. The 12 uncached or refreshed Doctor calls left 156 → 0
private probe files (6,647,700 → 0 bytes). Explicit direct probes
retained their logs. Timing was mixed: those 12 calls took 38.63 → 39.60 s
in total, with a median paired change of −1.3% (+14.9% and −7.3% by
execution order). Across all 42 writable pairs the median change was
+2.6%.

With a file blocking the checkout scratch path, direct, tuple and fresh
Doctor probes passed 0/18 → 18/18; all six contract pairs passed. Another
204 synthetic pairs preserved 108 expected failures and recovered 18
blocked probes. Two isolated self-tests matched all 742 child exits and
598 JSON summaries; empty checkout directories fell from four to zero.

### Gateway audit reads

`/gateway status` and `/gateway doctor` read hook latency and guard
counters from one open audit file. If the log rotates during a read,
both views describe the same file. The next call opens the current file.
An interrupted read discards both partial results and sets `read_error`
on the counters. The latency summary keeps only the latest validated
aggregate per hook and event class.

Against `3cf5e67f`, ten alternating pairs per Python version on macOS
used the same 25,000 synthetic events (5,221,827 bytes, just below the
default rotation limit). Both summaries matched in every pair, including
258 accepted and 228 rejected latency records. File opens fell from two
to one and JSON decodes from 50,000 to 25,000 per report.

| Python | Both summaries, median ms | Process peak RSS, median MiB |
| --- | ---: | ---: |
| 3.11 | 99.3 → 62.8 | 89.0 → 42.9 |
| 3.12 | 108.2 → 72.0 | 85.9 → 43.6 |
| 3.14 | 116.5 → 71.8 | 88.8 → 46.3 |

With fixed process and version fixtures, median `status --json` wall time
fell from 326.3 to 269.3 ms on Python 3.12 and 322.8 to 300.3 ms on 3.14.
All 40 CLI pairs, including missing-file controls, returned identical
output and exit codes.

Separate status calls that probed the installed OpenCode 2.5.1 had mixed
timings. With the populated file, median time changed by −20.0% on 3.12
and +0.6% on 3.14. On 3.14 the version probe itself took 184.3 → 227.7 ms
and the rest of status took 123.5 → 86.2 ms. With no audit file, overall
medians increased 4.3% and 1.9% respectively.

`/gateway continuation report` drops unrelated hooks during decoding.
On a separate 20,000-event fixture, all 24 paired reports matched and
ran faster. On Python 3.12, median report time fell from 46.0 to 42.0 ms
and median peak RSS from 72.9 to 46.5 MiB.

### Gateway and Autopilot startup

Gateway and Autopilot read the current configuration through `config_reader`.
Gateway loads the transaction writer when it commits a change. The session
database scanner loads for Gateway Doctor, which resolves the active database
path and Gateway thresholds at scan time. The plugin smoke helper loads its
argument parser, socket support and contract executor only where needed.

Alternating fresh processes on macOS compared the same paths and fixtures
against `22950493` on Python 3.11, 3.12 and 3.14. Each row sums child wall
times across matched pairs. Dependency bytecode was either absent or
precompiled for each revision.

| Workload | Faster pairs | Baseline → current, s |
| --- | ---: | ---: |
| Status, reports and Autopilot doctor, source only | 180/180 | 22.964 → 15.029 |
| Gateway, watchdog and Autopilot status, precompiled | 89/90 | 6.788 → 5.417 |
| Autopilot sequence, 16 commands per run | 189/192 | 34.986 → 25.197 |
| Status with installed OpenCode 2.5.1 version probe | 38/48 | 19.745 → 17.443 |

The first two rows used fixed version and process fixtures. The sequence
replayed the self-test on Python 3.12 with Gateway disabled, V1 and V2.
All 1,924 JSON file comparisons matched. Each enabled sequence kept all
22 version checks; disabled routing made none. The last row used real
version probes on 3.12 and 3.14 with the same synthetic process tree.

All 48 Gateway Doctor pairs matched after accounting for scan duration,
cache timestamps and source fingerprints. These exercised the SQLite
scanner and smoke subprocesses with a local CLI fixture, including cache
hits, forced refresh, deep checks, a failed probe and recovery. Another
42 pairs matched configuration results, file contents and modes.

### Missing validation evidence

Autopilot, `/start-work` and Gateway now ask Git for the worktree root
before looking for `.opencode/runtime/validation-evidence.json`. If the
file is absent and no session evidence can apply, the lookup can report
missing proof without reading HEAD, diffs or untracked files. The next
lookup checks again. A file's presence never counts as proof: the reader
still verifies the current Git fingerprint and checks the ledger before
accepting evidence. Session-only evidence also requires a fresh fingerprint.

On macOS against `694ff742`, paired tests alternated order in a clean
repository and one with a tracked edit and 128 untracked files (2 MiB).
Python 3.11, 3.12 and 3.14 ran fresh CLI processes with warm bytecode and
a fixed clock. Node 26 ran the loaded `done-proof-enforcer` hook directly.
These results are for missing ledgers, with one Git process per lookup
instead of five:

| Workflow | Faster pairs | Median paired wall change | Summed wall time, s |
| --- | ---: | ---: | ---: |
| Autopilot start | 48/48 | −30.7% | 5.534 → 3.873 |
| Autopilot go, two lookups | 48/48 | −43.0% | 8.043 → 4.650 |
| Start-work, required test missing | 47/48 | −29.9% | 6.021 → 4.213 |
| Gateway completion hook | 48/48 | −82.3% | 1.316 → 0.230 |

Outputs, exit codes and resulting files matched, including blocked
completion. With current or stale ledgers, all five Git calls ran.
Median changes were +0.5% across 144 CLI pairs and +2.3% across 48 hook
pairs. Follow-up controls showed no consistent slowdown: 96 start-work
pairs measured +0.4% and 144 hook pairs −1.3%, versus +1.2% and −1.3%
respectively when both sides ran the baseline.

### Autopilot routing

`/autopilot` needs the current Gateway plugin capabilities to choose
between the plugin and Python bridge. It reads loop state after orphan
cleanup and applies the same mode filter as `/gateway status`. Autopilot
doctor uses the hook diagnostics from that routing decision. For process
pressure, event counters or hook latency, use `/gateway status`.

When Gateway is disabled, Autopilot selects the Python bridge without
launching `opencode --version`. Enabled routing checks the CLI on each
decision. Gateway diagnostics still report the installed major even
when the plugin is off.

Against `ba285fd8`, four paired replays of the 16 Autopilot commands
used both orders on Python 3.12 and 3.14, OpenCode 2.5.1, fixed clocks
and fresh state at the same paths. With Gateway disabled, version probes
fell from 22 to zero per sequence. The 64 paired commands took
69.709 → 31.208 s in total (−55.2%); 63 were faster. The one slower
post-pause status call was faster in six isolated pairs. All replies,
exits and 676 JSON file comparisons matched. Enabled V1 and V2 controls
kept all 22 probes per sequence and matched another 64 replies.

One instrumented Python 3.12 self-test pair with both changes took
61.326 → 53.860 s. All 742 direct commands retained their exits and
all 54 check verdicts across the ops, full and core Doctor calls matched.
Host process samples fell from two to one. The 16 direct Autopilot
commands took 7.697 → 1.373 s. These are local timings.

One instrumented `scripts/selftest.py` pair on macOS/Python 3.12, against
`2eda620b`, passed with the same 742 direct subprocess names and exits.
The 16 Autopilot commands took 48.931 → 5.525 s (−88.7%), all faster.
The whole run took 114.636 → 68.868 s (−39.9%).

Replaying those 16 CLI argument lists with fixed timestamps, a V2
version stub and real host sampling in the baseline gave:

| Order | Baseline seconds | Routing only, seconds |
| --- | ---: | ---: |
| Baseline first | 45.459 | 2.816 |
| Candidate first | 47.089 | 2.878 |

All 32 reports and exit codes matched. With the synthetic process fixture,
`ps`, `top`, `sysctl` and `lsof` calls fell from 22 each to zero per
sequence. All 22 version checks still ran. The same comparison with a V1
stub on Python 3.14 also preserved the results. Timing depends on the
host; these are local measurements, not CI estimates.

### Settings command startup

In the original measurements, auto-slash, browser, hooks, keyword mode,
quality, rules and tmux reported the destination selected by the same read
that supplied their settings. A project layer appearing after that read takes effect on the
next command. In a fixture that introduced a new layer between reading
and reporting, all seven commands previously named a file they had not
read. Across 21 status calls, discovery passes fell from 42 to 21.

Read-only reports skip the configuration writer. Edits still use the
locked transaction. See [standalone settings](command-handbook.md#standalone-settings)
for the current file locations.
On macOS against `cb0307d7`, 504 paired status runs with warm bytecode
reduced median paired elapsed time by 35.8%, CPU time by 37.1% and peak
RSS by 25.1%. Each command was faster at the median in both execution orders.
Another 42 pairs with fresh bytecode caches saved 47.6% elapsed time.
In 84 same-version controls the median paired elapsed change was +1.7%.

Each pair ran fresh processes with identical paths and reset files on
Python 3.11, 3.12 or 3.14. Warm runs covered default, user, layered JSONC
and explicit override settings. Fresh-cache runs used layered JSONC.
Status output and exits matched, and no settings files changed. These
timings measure status, not edits or hook execution.

### Configuration writers and hook audits

On macOS, ASCII paths need only case folding; other paths still use NFD
normalization before folding. Lock tokens and staging names use the same
32 and 16 bytes of OS randomness, respectively, encoded as lowercase hex.

On macOS against `903165d2`, 180 paired warm runs on Python 3.11, 3.12
and 3.14 covered creating and appending to a hook audit and changing a
quality profile. Median paired elapsed time fell 5.9%, CPU time 8.0% and
peak RSS 4.1%. Both execution orders improved. Output, file contents and
modes matched after normalizing fixture paths and timestamps. Another 18
pairs with fresh bytecode caches saved 12.5% elapsed time; 36 same-version
controls measured a 1.2% decrease.

As with the Gateway, a contender can observe the owner token after unlink.
It treats zero links as incomplete and skips the poll only if the lock
directory has disappeared. The deadline and exclusive `mkdir` still apply.
In a two-writer fixture, 36 previously rejected zero-link handoffs succeeded.
Across 108 other handoffs timed during token lookup, open or verification,
redundant polls fell from 108 to zero and median elapsed time fell from
34.4 to 9.3 ms. This measures owner turnover, not ordinary write latency.

### Bounded settings reads

The layered reader checks the size of the open file before reading it.
It accepts up to 4 MiB of UTF-8 input. If the file grows, reports zero
size or returns a short read, the reader checks for more data and stops
after at most one byte over the limit. Each command opens its inputs anew.

On macOS against `1145272d`, 36 paired `quality status --json` runs with
a 32 MiB override reduced median peak RSS from 50.4 to 18.4 MiB. Median
paired elapsed time and CPU time both fell 12.2%. Both execution orders
improved on Python 3.11, 3.12 and 3.14. The standalone reader rejected
this input 98.0% faster and a file one byte over the limit 90.9% faster.
The exit status and size error matched.

With warm bytecode and fresh processes, 144 pairs using small JSON,
commented JSONC, a 22 KB profile and a 128 KiB file measured a 0.3%
increase in elapsed time. Another 18 pairs accepted exactly 4 MiB.
Across all sizes, 84 same-version controls measured a 1.1% decrease.

### JSONC fallback

The reader still tries plain JSON first. On failure, it copies unchanged
spans, masks comments without joining tokens or losing line breaks, and
removes trailing commas outside strings. It no longer builds two lists
with one entry per character.

On macOS against `94d067ce`, every one of 36 paired `quality status --json`
runs with 4 MiB inputs finished faster. With one large block comment,
median peak RSS fell from 100.5 to 38.6 MiB and paired elapsed time fell
86.4%. With a trailing comma and space padding, RSS fell from 100.6 to
34.6 MiB and elapsed time fell 85.0%. Both orders improved on Python
3.11, 3.12 and 3.14.

For a 22 KB profile with comments, the reader took 4.08 ms before and
0.95 ms after (48 pairs), but fresh CLI processes measured +0.1% elapsed
time. Across 108 small or plain JSON pairs, elapsed time measured +0.03%.
Same-version controls across all sizes measured +7.4% (54 pairs). These
warm-bytecode results show a gain for large JSONC inputs; small command
timings were noisy.

### Gateway writer handoff

When a Gateway writer releases its lock during another writer's token
lookup, the lookup can return an inode with zero links. Python now treats
that observation as an incomplete lock, like the Node writer. Before
waiting on an incomplete lock, it checks whether the directory is already
gone. Only a successful exclusive `mkdir` grants ownership. The original
deadline still applies, and a remaining directory is never reclaimed.

On macOS against `e108fc58`, a fixture scheduled the owner to finish
during token lookup, open or verification. Across Python 3.11, 3.12 and
3.14, all 108 previously successful handoffs skipped one poll and produced
identical state. Median elapsed time fell from 26.3 to 2.9 ms. Another 36
handoffs that simulated the zero-link observation succeeded instead of
reporting an unsafe token. They are excluded from the timing comparison.
These results measure a specific race. Across 180 paired batches of
uncontended writes and status checks, median paired wall time changed by
less than 0.2%.

### Autopilot configuration reads

Each Autopilot command selects its configuration after parsing arguments.
The layered reader returns the highest-priority file it actually read, or
the default user path if none exists. The runtime, task graph and routing
fallback use that selection, including on error reports. Adding a project
config during `pause` cannot redirect the write to a different run. The
next command discovers layers again, and each routing decision still checks
the current sidecar. Commands load execution dependencies only as needed.

In an 11-command fixture with base, user and project layers, discovery
passes fell from 64 to 11 and file opens from 24 to 11 per layer. All
eight routing-sidecar reads still ran. The fixture also checked destination
changes, missing state, graph errors, and fresh routing across commands.

On macOS against `9ff94785`, 576 paired warm CLI runs on Python 3.11,
3.12 and 3.14 reduced median paired wall time by 4.4% and CPU time by
4.6%. Both execution orders improved. The 144 pairs with a 54 KB commented
layer saved 10.6% wall time and 11.4% CPU. Another 48 pairs with fresh
bytecode caches saved 5.7% wall time. These are local measurements; small
differences can fall within timing noise.

The comparison covered Doctor, idle and active status, missing and active
reports, pause, start and go. Each pair used the same paths and reset
state. Mutating cases used a fixed clock. Exits, output and resulting files
matched, including checkpoint integrity checks.

### Checkpoint history reads

Autopilot counts readable checkpoint objects as it scans them. Health
checks their timestamps in the same way. `/checkpoint doctor`, `show` and
`restore` need only the newest history entry to select a run. Text `list`
keeps the newest 20 entries and reports the full count. Equal timestamps
retain discovery order. `list --json` still returns every object in order.

Each command reads the current history. It skips unreadable files, malformed
JSON and non-object values as before. Selecting a run still leads to a
separate read and integrity check of the requested checkpoint, including
`latest.json`. Restore still checks the active run and requires explicit
overrides where applicable.

On macOS against `8a4cbe2c`, 210 paired CLI runs used 512 synthetic
32-step checkpoints across 12 runs, plus malformed and non-object files,
an empty object and a compressed file. Each command ran in both orders on
Python 3.11, 3.12 and 3.14 with warm bytecode and fresh command state.
All 210 pairs used less peak RSS (40.27 → 23.55 MiB medians); 190 ran
faster. Median paired reductions were 41.7% in peak RSS, 8.9% in elapsed
time and 9.4% in CPU time.

| Command | Peak RSS, MiB (medians) | Paired wall change |
| --- | ---: | ---: |
| `/checkpoint doctor` | 38.52 → 21.80 | −13.5% |
| `/checkpoint show` | 38.61 → 21.95 | −12.0% |
| `/checkpoint list` (text) | 38.34 → 22.58 | −8.0% |
| `/checkpoint restore` | 41.79 → 24.96 | −8.9% |
| `/autopilot report` | 45.88 → 28.07 | −7.5% |
| `/autopilot status` | 45.82 → 28.00 | −7.7% |
| `/health status --force-refresh` | 40.77 → 23.57 | −7.7% |

Empty and four-checkpoint histories were within 0.2% in median paired
wall time (84 pairs each). These memory savings apply to summaries and
selection; full JSON output still materializes the requested history.

### Background self-test timing

`make selftest` runs the real one-second `/bg` timeout in a separate
temporary job store while it checks successful runs, cancellation and
deferred cleanup. Each store runs commands in order. For `bg start`, the
test waits up to 30 seconds for the job and its matching metadata to show
completion, then runs `bg read --json` once to check the ID, status,
metadata and log. It joins the timeout check and propagates failures.

Against `783dead3` on macOS, all 30 paired runs of this fixture were
faster (ten per Python 3.11, 3.12 and 3.14, alternating order with fresh
stores). Median wall time fell from 2.28 to 1.31 seconds; the median
paired reduction was 42.3%. The 17 distinct checks retained their exits
and JSON fields. Reads of the asynchronous job fell from 60 to 30.
Harness and waited-child CPU varied by interpreter (−4.6%, +4.2%, −3.8%);
these timings cover the fixture alone, not the full suite.

### Background command startup

`scripts/background_task_manager.py` stays the entry point for workers and
both admission gates. Install it with `background_task_runtime.py` and
`background_paths.py`. Python can reuse compiled code across invocations;
the manager still opens the selected job store for each operation. Workers
and gates inherit the caller's absolute store path when changing directories.
An imported workflow can switch stores between calls, and a write in progress
stays with the directory it locked.

On macOS against `6fe8af95`, 16 commands ran in both orders on Python 3.11,
3.12 and 3.14. Each pair used the same paths and a reset synthetic store.
Exits, normalized output, file modes and resulting state matched in all
576 pairs, including 252 expected nonzero exits.

| Project bytecode | Faster pairs | Median paired wall change | Median paired CPU change |
| --- | ---: | ---: | ---: |
| Warm | 384/384 | −25.0% | −25.8% |
| Initially empty | 86/96 | −5.2% | −5.2% |
| Empty, writes disabled | 82/96 | −5.6% | −5.8% |

Warm wall time summed to 37.015 → 28.430 s. The warm median change was
−24.3% for reads, status, list and doctor, and −10.6% for a worker running
a short command through its gate. Cached bytecode grew by 154–185 KiB per
interpreter. These fixtures used private directories under the
[background safety hold](command-handbook.md).

### Background worker cancellation

Linux can confirm a live process group from its leader's `/proc` record.
An absent, unreadable, unrelated or zombie leader still requires the
group scan. [Cancellation](command-handbook.md#background-restrictions)
checks again for a concurrent exit when identity verification fails,
before either signal.

In a private Linux arm64 container (Python 3.11), ten alternating pairs
compared `2c8d535f` with the updated manager against the same live worker
and 64 unrelated processes. Times are medians per 30 checks; record
counts are per check.

| Check | `/proc` records read | Elapsed |
| --- | ---: | ---: |
| Live group | 66 → 1 | 11.696 → 0.219 ms |
| Reject a different start fingerprint | 133 → 4 | 23.750 → 0.878 ms |
| Already absent group | 0 → 0 | 0.017 → 0.017 ms |

The additional liveness check has a cost: on macOS (Python 3.12), six
fingerprint rejections took 15.77 → 16.60 ms median. In a separate race
test, a real leased worker reaped its child between the cancellation
request's liveness and identity checks. Across four pairs per OS, the
baseline left all eight jobs `reconciling`. The updated manager recorded
all eight as `cancelled`. The worker released its lease once in each run.

### Workflow startup

`/workflow swarm` uses lane state, including for custom lane graphs.
Only `run`, `resume` and `status` need the task graph runtime. A background
handoff loads the job manager after command validation and authorization.

On macOS, each workflow invocation in `scripts/selftest.py` ran twice in
fresh interpreters against `926189b7` and the new code, alternating order.
Each pair shared arguments, paths and a fixed foreground clock, with the
input state restored between runs. These are summed CLI times:

| Python | Commands | Baseline | On demand | Faster pairs |
| --- | ---: | ---: | ---: | ---: |
| 3.12 | 192 | 14.791 s | 11.891 s | 189 |
| 3.14 | 192 | 15.452 s | 11.520 s | 188 |

Per interpreter, manager imports fell from 192 to 2 and task graph imports
from 192 to 25. All 32 expected failures matched. The 190 foreground
responses matched byte for byte. Both worker jobs completed, with matching
reports and state after normalizing job IDs and worker PIDs.

The four worker launches were slower in this replay. In a separate native
CLI check, only 12 of 24 background handoffs were faster, versus 24 of 24
ordinary handoffs. Separate full self-tests passed but took 68.9 and
117.3 s; other child commands alone went from 54.6 to 93.2 s. Use the
paired measurements for CLI costs, not a prediction of suite wall time.

#### Read-only routing

Workflow commands now read configuration without loading the transaction
writer. Each call still reads the current layers and routing sidecar. Plain
JSON skips the comment scan. JSONC uses the same duplicate-key, number and
root checks. Commands that persist routing state load the writer on demand.

Compared with `42210518` on macOS, the same 192 workflow commands ran in
fresh interpreters on Python 3.12 and 3.14, reversing each pair's order on
the second version. Each self-test had its own disposable checkout. Within
each pair, both revisions used the same paths, clock and input state.

| Workflow replay | Pairs | Baseline | Read-only routing | Faster pairs |
| --- | ---: | ---: | ---: | ---: |
| All commands | 384 | 20.213 s | 15.545 s | 382 |
| Handoffs and acceptances | 184 | 9.518 s | 7.181 s | 184 |
| Expected failures | 64 | 3.270 s | 2.482 s | 64 |

The subsets overlap. Writer imports fell from 384 to zero. Responses,
workflow state, task graphs and audit records matched, allowing for the
four generated job IDs and worker PIDs. All four worker jobs finished.
Separate native CLI pairs on Python 3.11, 3.12 and 3.14 measured foreground
handoffs at 4.667 → 3.435 s (96/96 faster) and background acceptances at
3.268 → 3.042 s (41/48 faster).

On each version, 4,885 parser cases matched the baseline, including 1,324
rejections. On Python 3.12 the median time to parse `opencode.json` fell
from 1.647 to 0.063 ms. Adding a trailing comma to the same file exercised
the JSONC fallback: 1.629 → 1.061 ms.

#### Workflow bytecode reuse

`scripts/workflow_command.py` still accepts the same arguments and returns
the workflow exit code. It imports `main` from `scripts/workflow_runtime.py`,
so Python can reuse bytecode instead of compiling the full entry script at
every launch. Each invocation still starts a new interpreter and reads the
current routing, claims and workflow state. Install both files together:
`/delivery doctor` reports a missing backend and `/delivery start` checks
for it before taking a claim.

On macOS against `9cd53826`, each of the 192 self-test workflow commands
ran in both versions with the same paths, restored inputs and a fixed
foreground clock. Half ran the baseline first. With warm bytecode:

| Python | Original, summed | Launcher, summed | Median paired change |
| --- | ---: | ---: | ---: |
| 3.11 | 6.208 s | 4.468 s | −29.2% |
| 3.12 | 7.223 s | 5.131 s | −30.4% |
| 3.14 | 7.490 s | 5.187 s | −32.0% |

All 576 pairs were faster. Exits, output and workflow, graph and audit
state matched, including 96 expected refusals. The six background pairs
normalized job IDs and worker PIDs and checked completed jobs and logs.
In separate native CLI pairs, foreground handoffs took 3.888 → 2.659 s
in total (96/96 faster); background acceptances took 3.483 → 2.888 s
(46/48 faster).

With empty caches, writes disabled and no cache, or a blocked cache
directory, the median paired change was within 1% of zero in each group
of 72 native calls. A warm cache saved about 33% with or without `-B`.
The additional `.pyc` occupied 134–169 KiB, depending on Python version.

In two opposite-order Python 3.12 self-test pairs, workflow children took
7.822 → 6.668 s and 9.787 → 5.816 s. Whole-suite time was mixed:
48.844 → 55.874 s and 60.048 → 54.119 s. All four runs passed with
the same 742 child exits; the timings measure a workflow improvement.

#### Workflow previews and task graph snapshots

`/workflow run` and `/workflow resume` check the graph before writing
workflow state, including in dry runs. A malformed or unreadable graph
returns `task_graph_state_invalid` without recording a completed preview
or losing the interrupted run. Executions still read the current graph
under each write lock and load the final report after the commit.

Each projection resolves the workflow path once for removal, task IDs
and dependency edges. A separate 28-step conditional trace reduced path
resolutions from 11,803 to 29 and graph reads from 32 to 31, retaining
all 29 locked updates. Within a report, ready tasks, reservation blockers
and lane roots use one reservation read. Matching reuses compiled patterns
for that report only. The next report reads reservations again.

Against `5435b016` on macOS, 576 fresh CLI pairs used Python 3.11, 3.12
and 3.14 with warm bytecode, a fixed clock and restored inputs at the same
paths. Half ran the baseline first. Exits, output and resulting files
matched in all pairs. Selected medians (18 pairs each):

| Command and fixture | Before | After | Median paired change |
| --- | ---: | ---: | ---: |
| Workflow run, 28 steps with conditional dependencies | 326.1 ms | 88.9 ms | −71.8% |
| Workflow resume, 18-step plan | 112.6 ms | 54.0 ms | −53.8% |
| Task ready, 4,000 tasks, half reserved by others | 308.3 ms | 85.3 ms | −73.7% |
| Task doctor, same graph | 284.9 ms | 65.1 ms | −77.4% |

One-step runs, previews, empty and small ready lists, and frontier checks
were flat (360 pairs, median paired change +0.06%). A separate replay of
192 self-test workflow commands took 5.719 → 5.692 s in total.

In separate fault checks, all 63 rejected previews preserved workflow
state (previously zero). Switching reservations between reads made lane
roots disagree with ready tasks in 60/60 baseline reports and 0/60
updated reports. The next report observed the new reservations each time.

### Configuration reads for completion, resilience, learning and LSP

`/complete`, `/resilience`, `/learn` and `/lsp` now use `config_reader`
directly. Each command reads the current layers without loading the
configuration writer. `/learn capture` uses the same selected directory
for default digests and knowledge entries, even if a new project config
appears while Git is running. The next command sees that new layer.

Against `1118836f` on macOS, 540 paired launches used Python 3.11, 3.12
and 3.14, both execution orders, identical paths and reset private homes.
Output, exits and resulting files matched after normalizing timestamps
and sandbox paths, including 180 expected nonzero exits.

| Project bytecode | Faster pairs | Median paired wall change | Summed wall time, s |
| --- | ---: | ---: | ---: |
| Warm | 348/360 | −24.0% | 16.867 → 13.501 |
| Initially empty | 88/90 | −30.7% | 5.047 → 3.559 |
| Empty, writes disabled | 90/90 | −32.2% | 5.134 → 3.593 |

The 240 successful warm pairs improved 20.8% at the median. Capture
improved 7.0% with a fixture Git process. LSP checks measured inventory
and diagnostics with no installed servers. Separate capture checks
introduced a project layer during Git collection: the previous command
wrote to the new layer, while the update kept the original destination
on all three interpreters.

### Task, plan and session startup

Task and session commands use `config_reader` for lookups. Commands that
load layered settings reuse the path returned with those settings. Plan
saves, checkpoint restores and budget changes load the transaction writer
when needed. Session index updates still lock the sidecar and read the
current retention policy.

On macOS, fresh Python 3.11, 3.12 and 3.14 processes alternated both orders
against `123873b7`. Each pair used the same paths and input state, with
either project JSONC over user settings or an explicit config file. Reads
covered start-work, resume, todo, budget, checkpoints, health, task graph,
digest, session, memory and both hotfix entrypoints. Times sum child wall
time. Writes used a fixed clock and a restored fixture for each command.

| Workload | Faster pairs | Baseline → current, s |
| --- | ---: | ---: |
| Reads, source only | 287/288 | 16.442 → 12.366 |
| Reads, precompiled dependencies | 278/288 | 14.637 → 11.985 |
| Plan and budget writes, serialized | 111/216 | 12.881 → 12.839 |

Outputs and exits matched. Writes were effectively flat: the median paired
difference was −0.03 ms. An earlier mixed-load run had 3.4% higher total
write time. A separate replay of 264 commands matched 72 expected failures
and 2,652 file content and mode comparisons, including duplicate JSON keys,
restore confirmation and session retention.

In two isolated Python 3.12 self-tests, all 742 exits matched. The 141
affected calls loaded the writer 141 → 17 times and took 8.564 → 7.443 s.
Whole-suite time was flat at 50.313 → 50.391 s.

#### Session CLI startup

`scripts/session_command.py` runs `main` from `scripts/session_runtime.py`.
Install both together. Python can now reuse the runtime bytecode. Gateway
health checks and the context smoke use the same runtime. Each invocation
resolves its index, digest and runtime database paths from the current
environment. Only snapshots and repairs needing a backup load
`runtime_history_snapshot`. A missing backup helper blocks the write.

Against `b8d8486e` on macOS, fresh Python 3.11, 3.12 and 3.14 processes
ran the same session commands at identical paths with restored fixtures.
Half of each set ran the baseline first. Times sum child wall time; the
last column is the median within-pair change.

| Script bytecode | Pairs | Faster | Before → after | Paired change |
| --- | ---: | ---: | ---: | ---: |
| Warm | 408 | 408 | 22.286 → 15.522 s | −31.2% |
| Warm, writes disabled | 204 | 204 | 10.169 → 7.056 s | −31.4% |
| Empty, writes disabled | 204 | 190 | 12.426 → 10.751 s | −14.1% |
| Empty, writable | 60 | 54 | 4.053 → 3.615 s | −12.0% |
| Blocked directory | 60 | 55 | 3.882 → 3.481 s | −12.1% |

The new runtime bytecode used 156–182 KiB. Without a warm cache, the 42
calls needing the snapshot module were mixed (17 faster, median +0.7%).
The other 282 were faster. In a separate import trace across 34 command
cases per interpreter, snapshot imports fell from 34 to 3.

All 936 pairs matched exits, reports and resulting state, including 480
expected nonzero exits. Comparisons allowed for measured scan durations,
elapsed ages, backup IDs and repair timestamps. All 48 applied repair
pairs checked database integrity and compared the private backup with the
unrepaired database. Two full Python 3.12 self-tests matched all 742 child
actions and exits and 598 JSON summaries. Session children took
1.603 → 1.077 s; overall wall time was 44.413 → 43.757 s.

### Shared-memory reads during writes

Opening a healthy shared-memory database no longer rewrites the search
flag or scans all source keys and full-text rows. Schema reports and
migrations still count duplicate keys. An empty search index with stored
memories is checked again under the writer lock before repair, so two
openers can share the result. A failed open closes its connection.

On macOS, Python 3.11, 3.12 and 3.14 alternated both orders against
`6949fe32`. Each pair used the same path and a fresh copy of the same
synthetic database. The CLI mix covered recall, find, summarize, stats,
doctor and migration preview. Times are medians per revision; percentages
are the median of the paired changes.

| Workload | Faster pairs | Baseline → current, ms | Paired change |
| --- | ---: | ---: | ---: |
| Open and close, 50 rows | 34/36 | 1.15 → 0.85 | −35.2% |
| Open and close, 75,000 rows | 36/36 | 68.49 → 1.48 | −97.9% |
| CLI, 50 rows | 47/90 | 58.60 → 58.66 | −0.2% |
| CLI, 75,000 rows | 88/90 | 198.18 → 161.14 | −23.3% |
| Open and pin, 20,000 rows | 24/24 | 16.94 → 2.23 | −86.8% |
| Rebuild empty index, 20,000 rows | 18/24 | 121.69 → 119.47 | −7.0% |

Small CLI times were effectively flat. The table includes one outlier
over a second on each revision. In 20 separate pairs for those two cases
all commands finished within 300 ms. Another 156 paired checks matched
schema, repair and migration behavior, including 60 expected rejections.

With a separate SQLite writer holding an uncommitted change, four real
`recall` and `find` calls previously failed after the five-second busy
timeout. All four returned the committed data in 52–56 ms on Python 3.12.
The next read saw the update after commit.

### Consistent memory diagnostics and cleanup counts

`memory-lifecycle stats` counts active and archived rows in one scan.
Memory Doctor reads schema metadata, row totals, active pins and the
full-text index from one snapshot. It reuses a caller's transaction and
releases any snapshot it opens. Both lifecycle diagnostics close their
connections before returning. Cleanup counts the rows it already fetched
unless a bounded preview fills the sample and needs an exact total.

In 90 forced WAL overlaps, each report matched the state before commit
and the next read saw the update. The previous version mixed states in
all 90, including 18 false stale-index warnings. With garbage collection
delayed, 66 of 96 embedded diagnostic calls failed before, zero after.

On macOS, Python 3.11, 3.12 and 3.14 alternated both orders against
`09670274` on 75,000 synthetic records. Direct timings use an open
connection. Commands used the same script and database paths with a
fresh database copy per run and a fixed clock for cleanup and compression.
Times are medians per revision; percentages are median paired changes.

| Workload | Faster pairs | Baseline → current, ms | Paired change |
| --- | ---: | ---: | ---: |
| Stats counts, direct | 36/36 | 2.64 → 1.68 | −37.4% |
| Doctor report, direct | 34/36 | 10.03 → 8.67 | −12.0% |
| Cleanup selection, empty preview | 36/36 | 21.57 → 10.77 | −50.1% |
| Cleanup selection, truncated preview | 15/36 | 28.62 → 29.10 | +0.3% |
| Cleanup command, no matches | 18/18 | 235.07 → 172.93 | −26.1% |
| Cleanup command, 6,268 archived | 18/18 | 534.55 → 470.20 | −10.4% |

All 264 command pairs matched stdout, exit status and final database
bytes. The full mix improved 1.9% at 75,000 rows and was effectively flat
at 50 rows (+0.2%). End-to-end Doctor timings varied: the initial
`memory doctor` result was −1.1%, with separate Python 3.12 checks at
−1.5% and +1.3%. The direct speedup doesn't establish a CLI speedup.

### Checkpointed memory previews

When the store has no active WAL, the reader fills a private buffer from
the locked file in reads of at most 1 MiB. It checks for short reads and
source changes before passing the buffer to SQLite. After SQLite takes
its copy, the reader releases the buffer before validating the database.

On macOS, Python 3.11, 3.12 and 3.14 alternated both orders against
`628eec90` in fresh processes. Each pair used the same paths and a fresh
copy of a 50.6 MiB checkpoint with 75,000 synthetic records. Timings and
peak resident memory are medians per revision; percentages are median
paired changes. Direct reads used `tracemalloc`; command runs used
`/usr/bin/time -l` and included process startup.

| Workload | Faster pairs | Baseline → current, ms | Time change | Peak RSS, MiB |
| --- | ---: | ---: | ---: | ---: |
| Copy under lock | 24/24 | 14.22 → 9.12 | −35.7% | 179.8 → 78.0 |
| Open and validate | 24/24 | 119.01 → 110.36 | −7.3% | 233.9 → 132.2 |
| Open without `preadv` | 12/12 | 116.56 → 109.54 | −7.1% | 233.9 → 133.6 |
| Command mix | 68/72 | 200.49 → 186.41 | −4.5% | 235.8 → 134.6 |

The mix covered cleanup preview, migration preview, memory Doctor and
candidate inventory. Peak RSS fell in all 72 large command pairs, by
43.0% at the median. At 50 rows, command RSS was flat at 30.1 MiB.
Across both sizes, all 120 command pairs matched output, exit status and
source bytes. Another 186 comparisons exercised both read paths against
the baseline, including 144 expected rejections. Active WAL stores use
a separate path; these memory savings apply to checkpointed stores.

### SQLite dashboard checks

The SQLite dashboard runs the session, shared-memory and Codememory
checks concurrently. The session check supplies two stores, so each
dashboard still reports four stores in a fixed order.

On macOS, `f6d29afb` failed before opening shared memory because the
kernel rejected its address-space limit. To isolate scheduling time,
the serial control used the same [worker limits](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/runtime-db-schema.md#operator-dashboard-fields)
as the concurrent version. Fresh processes ran all six orders of the
released, fixed serial and concurrent commands on Python 3.11, 3.12
and 3.14. Fixtures covered absent stores and private 400- and 75,000-row
databases with a local Codememory graph. Times are medians per version;
percentages are median paired changes.

| Command | Faster pairs | Serial → concurrent, ms | Time change |
| --- | ---: | ---: | ---: |
| `/doctor sqlite --json` | 54/54 | 163.83 → 120.11 | −24.8% |
| `/doctor sqlite status --json --redact` | 54/54 | 182.59 → 139.60 | −21.2% |
| Direct `sqlite_doctor_command.py run --json` (400 rows) | 18/18 | 153.46 → 109.84 | −29.1% |
| Combined | 126/126 | 166.22 → 123.25 | −23.6% |

All 126 pairs matched exit status and JSON after excluding the reported
runtime scan duration. At 75,000 rows, completing the inspection took
32.3% longer than the released command's early failure.

Overlapping checks use more resources at once. In eight separate Python
3.12 pairs per size, median peak summed resident memory sampled across
the command and its children rose from 62.9 to 89.6 MiB at 400 rows and
from 157.1 to 194.4 MiB at 75,000 rows. This sum can count shared pages
more than once. Median paired CPU time rose 3.8% and 5.0%, respectively.

### SQLite dashboard startup

The parent process reads the same path and retention defaults as the
store owners without loading SQLite, the memory runtime or the session
index writer. Status resolves Codememory configuration once per report
while the other checks run. Memory commands load the bounded Git helper
only when looking up a repository.

On macOS, Python 3.11, 3.12 and 3.14 alternated both orders against
`b7176b66` in fresh processes, with source-only and precompiled scripts.
Dashboard fixtures covered missing stores and 400- and 75,000-row
databases. The direct script, worker and owner commands used 400 rows.
Times are per-version medians. Changes are median paired differences;
CPU includes child processes.

| Command | Faster pairs | Baseline → current, ms | Wall time | CPU time |
| --- | ---: | ---: | ---: | ---: |
| `/doctor sqlite --json` | 133/144 | 109.85 → 99.42 | −7.9% | −6.3% |
| `/doctor sqlite status --json --redact` | 143/144 | 130.49 → 97.78 | −15.1% | −11.1% |
| Direct SQLite Doctor | 32/36 | 101.64 → 93.33 | −8.3% | −6.8% |
| Shared-memory worker | 31/36 | 41.34 → 39.68 | −3.9% | −3.9% |
| Memory lifecycle Doctor | 32/36 | 48.35 → 44.87 | −8.2% | −8.7% |
| Memory lifecycle stats | 32/36 | 45.15 → 42.66 | −7.5% | −8.0% |
| Session Doctor | 19/36 | 56.89 → 57.50 | −0.4% | −0.2% |

All 468 pairs matched exit status and JSON except for the measured
runtime scan duration. Redacted status improved 21.6% with source-only
scripts and 13.2% with precompiled scripts. The three dashboard slowdowns
over 10 ms were on the large precompiled Python 3.14 fixture. A separate
repeat on that fixture favored Doctor in 17/20 pairs and status in 18/20.

Peak summed process-tree RSS fell in all 32 separate Python 3.12 samples.
At 400 rows, the median fell from 88.3 to 83.2 MiB for Doctor and from
92.9 to 83.2 MiB for status. At 75,000 rows, it fell from 193.0 to
188.9 MiB and from 197.6 to 188.7 MiB, respectively. The sum can count
shared pages more than once.

### Memory promotion and relationship links

`/memory promote` resolves the command's repository namespace on first
use. Link generation only asks Git about sessions that span different
directories and have a source to link to. Each directory is resolved once
per pass, so linked worktrees can share links and later promotions see
repository changes. The command refreshes the returned IDs in one query,
falling back to filtering a single active-record snapshot above SQLite's
bind limit.

On macOS, Python 3.11, 3.12 and 3.14 ran both orders against `5939f141`
in fresh processes at the same paths with restored private databases.
Each row shows the two median times and the median paired changes.
CPU includes Git. The 90 read-only pairs used the CLI directly; 108
write pairs used the same entrypoint with fixed timestamps and IDs.
Exit codes, JSON and final database bytes matched in all 198 pairs.

| Promotion fixture | Faster pairs | Baseline → current, ms | Wall time | CPU time |
| --- | ---: | ---: | ---: | ---: |
| First links, 64 records in one directory | 18/18 | 993.36 → 89.26 | −90.1% | −90.0% |
| Same records, links already present | 18/18 | 961.18 → 67.93 | −91.9% | −91.8% |
| 64 separate sessions | 18/18 | 1053.08 → 69.88 | −91.7% | −91.7% |
| Linked worktree, subdirectory and unrelated repo, 32 records | 18/18 | 556.26 → 114.29 | −76.8% | −76.5% |
| Missing and non-Git directories, 12 records | 18/18 | 419.72 → 110.37 | −71.4% | −71.3% |
| Digest and five sessions, 24 existing records | 18/18 | 419.93 → 98.45 | −75.6% | −75.4% |
| Digest and five sessions, 4,000 existing records | 18/18 | 527.22 → 173.83 | −66.8% | −67.0% |
| All five sources, 21 items | 18/18 | 360.90 → 143.29 | −61.1% | −61.4% |
| 4,000 records without session IDs | 17/18 | 129.70 → 102.02 | −20.3% | −21.5% |
| 32 records without source references | 11/18 | 79.80 → 78.11 | −0.4% | −0.3% |
| Empty database | 11/18 | 84.46 → 83.18 | −1.1% | −0.7% |

The single-directory repeat went from 128 Git probes to zero. The
worktree fixture went from 64 probes to four, and the five-source
command from 28 to three. The two slowdowns over 10 ms were in the last
three control rows. Separate repeats favored the 4,000-record control
in 16/16 pairs and split evenly for records without references.

With Git identity held constant in both versions, one 4,000-record
session with a single link source took 206.04 → 19.41 ms to recheck
in Python 3.12 (12 direct pairs, no writes). This measures the cost
of scanning potential sources separately from launching Git.

### Validated relationship scans and memory reads

`/memory promote` still asks SQLite to decode every active column. A
narrower query missed invalid UTF-8 in unused text. The cursor now
discards large fields as it fetches each row, then validates tags, links
and confidence before any link writes. It reuses only the last decoded
tags check and links within one scan. Each merge builds its own list.

Ordinary reads skip promotion sidecars and backup imports. A real import
loads the backup writer after validating the input and before taking the
write lock. Commands close their own SQLite connections on return or
error. This matters when an agent runs multiple commands in one process:
collection of a previous reader could remove WAL sidecars while Doctor
was opening them. Forcing collection at that point changed Doctor success
from 0/18 to 18/18. Without forced collection, the Python 3.14 reproducer
went from 0/6 to 6/6.

On macOS, Python 3.11, 3.12 and 3.14 ran both orders against `d6372add`
in fresh processes, half from source and half with checked-hash bytecode.
Each pair used the same paths and restored private SQLite files. The 72
promotion pairs that wrote records used fixed timestamps and IDs. Exit
codes, JSON and final database bytes matched in all 624 pairs. Times
are medians; percentages are median paired changes. CPU includes Git.

| Command and fixture | Faster pairs | Baseline → current, ms | Wall time | CPU time |
| --- | ---: | ---: | ---: | ---: |
| Promote, empty store | 16/36 | 52.29 → 52.44 | +0.5% | +0.3% |
| Promote, 64 linked records | 19/36 | 53.24 → 52.91 | −0.7% | 0.0% |
| Promote, 4,000 records without sessions | 36/36 | 75.92 → 63.88 | −16.3% | −18.5% |
| Promote, 20,000 distinct tag and link lists | 34/36 | 236.39 → 192.81 | −15.3% | −21.4% |
| Promote, 12,000 wide records | 29/36 | 335.31 → 300.61 | −11.3% | −14.9% |
| Promote, 75,000 separate sessions | 34/36 | 697.55 → 384.97 | −42.5% | −45.9% |
| Promote, 20,000 already linked records | 36/36 | 276.38 → 216.63 | −26.0% | −26.3% |
| Digest and five sessions, 4,000 existing records | 36/36 | 100.79 → 88.45 | −14.5% | −15.2% |
| All five sources, 75,000 existing records | 36/36 | 764.33 → 473.21 | −39.5% | −42.4% |
| Recall, 400 records | 56/60 | 63.39 → 53.32 | −15.5% | −20.1% |
| Find, 400 records | 55/60 | 53.63 → 41.44 | −18.7% | −19.9% |
| Lifecycle stats, 400 records | 54/60 | 64.93 → 57.36 | −13.4% | −13.5% |
| Memory Doctor, 400 records | 52/60 | 66.37 → 55.13 | −17.4% | −18.3% |
| Lifecycle Doctor, 400 records | 57/60 | 63.11 → 55.18 | −12.7% | −13.6% |

The 13 slowdowns over 10 ms spanned nine combinations of fixture,
interpreter and bytecode. Separate repeats were faster in 101/108 pairs.
In-process scans of an empty store added about 18 µs of setup.

Separate Python 3.12 runs measured peak process RSS with `/usr/bin/time -l`
(four pairs per fixture). The 75,000-session case used 169.91 → 81.69 MiB,
the five-source case 168.48 → 81.52 MiB and wide records 98.15 → 39.73 MiB.
The 64-record case was nearly flat at 29.59 → 29.62 MiB.

In 162 separate transfer pairs, exports and dry runs improved by 5.5%
and 6.7%. Committed imports initially took 1.1% longer with `skip` and
0.8% longer with `overwrite`; 192 follow-ups across both policies and
bytecode modes measured +0.1% overall. Backup bytes, checksums, database
bytes and outcomes matched, including failed sync and rename operations.

### Doctor scheduling

`/doctor run` can run up to three independent checks at once (two for
`--profile ops`, where Ship starts its own release and Git probes). Each
child keeps its own timeout. Checks, warnings and failures appear in
profile order, including in `--brief` and human output.

Checks opt in to overlap with adjacent probes via `parallel: True` in
`scripts/doctor_command.py`. Each group finishes before the next serial
check starts. Background job initialization, Gateway process sampling
and smoke tests, and both checks that can initialize the shared-memory
database run individually. New checks default to serial execution.

On macOS against `957710e7`, 108 matched CLI pairs used fresh Python
3.11, 3.12 and 3.14 processes, both execution orders, warm and source-only
script caches, and the same project and restored application paths.
Fixtures included a pending handoff, missing backends, a cached Gateway
smoke result, loader failure and damaged stores. Times are medians; the
percentage is the median change within pairs.

| Profile | Faster pairs | Wall time before → after | Paired change |
| --- | ---: | ---: | ---: |
| Full | 36/36 | 2,960 → 1,745 ms | −42.3% |
| Core | 36/36 | 324 → 205 ms | −38.2% |
| Ops | 34/36 | 485 → 378 ms | −25.1% |

All 1,944 check results, CLI exits and resulting files matched, including
48 expected nonzero exits. Comparisons accounted for scan durations,
timestamps, cache ages and temporary smoke directory names. Summed wall
time fell from 141.78 to 89.16 s; CPU time rose from 104.84 to 111.09 s.
In 36 separate warm-cache pairs, median sampled peak process-tree RSS
rose from 85 to 122 MiB for full, 55 to 95 MiB for core and 85 to 89 MiB
for ops. Summed RSS can count shared pages more than once.

Two isolated Python 3.12 self-tests matched all 742 child actions and
exits and 598 JSON summaries. The three Doctor runs took 4.817 → 3.576 s.
The whole suite was slower (46.901 → 55.913 s); the first 348 children
already took 9.58 s longer before the first Doctor run.

### Doctor handoff evidence

For a delivery handoff, ask for just the four checks behind `ops_readiness`:

```sh
python3 scripts/doctor_command.py run --profile ops --json --brief
```

`--profile ops` selects the checks. `--brief` reduces the JSON returned to
the caller. With either option, read `profile` and the individual verdicts:
an ops pass says nothing about unrelated checks, and optional checks can
be skipped. The self-test uses this query at the pending handoff and still
runs the full and core profiles later.

Four paired local runs against `b8c47e0f` used both orders on Python 3.12
and 3.14. Each arm restored the same 2,138-commit checkout, paths, pending
delivery, hotfix record and process fixtures. Median time went from
7.029 s for full JSON to 0.934 s for brief ops. Median output went from
443,729 to 2,048 bytes. The four verdicts, warnings, problems and latest
handoff matched. The full profile failed on unrelated checks; the ops
profile passed. A missing workflow backend failed both profiles.

For the same 44 checks, full JSON with `--brief` took 8,117 bytes instead
of 443,729 in the fixture. The detailed report includes the release draft
in child stdout, the parsed report and the readiness summary. Brief output
keeps its base, head and entry count. These are CLI bytes, not model tokens.

For a model comparison, `doctor-brief` runs both JSON modes of the real
Doctor CLI on four synthetic backends. Both use `--profile ops`. The
fixture has a failed delivery check, a pending handoff, 24 older release
entries naming a different recipient, and a hotfix follow-up.

```sh
python3 tests/benchmark_lean_flow.py --case doctor-brief --both-orders --model 'openai/gpt-6.3-astra#low' > doctor-brief.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input doctor-brief.json
```

OpenCode 2.5.1, `handoff-reader`, one attachment and one turn per run.
All four responses matched all six requested values, with no tool calls.
Detailed → brief: 8,583 → 1,180 bytes and 2,799 → 812 uncached prompt
tokens per request (−71.0%). Neither arm recorded cache reads. Elapsed
time was 3.478 → 2.589 s baseline-first and 3.364 → 2.625 s candidate-first.
The strict comparison passed; pricing was unavailable. This measures
reading the reports, excluding their generation.

## Model routing

To change only the model, use `--candidate-model` instead of `--baseline`.
The mixed suite uses five matched tasks. `--lookups` selects four read-only
questions about command coverage, default refs, hotfix reason codes and test
paths. `--task` selects individual cases. Each command below makes real model
requests; the evaluator only reads the resulting counts.

```sh
python3 tests/benchmark_lean_v2.py --model 'openai/gpt-6.3-astra#max' \
  --candidate-model 'openai/gpt-6.1-terra#medium' --lookups > lookup-runs.json
python3 "$shared/scripts/evaluate_efficiency.py" --zero-cost-unknown --input lookup-runs.json
```

OpenCode 2.5.1, same lean profile and isolated `build` sessions on both sides.
Each row has its own paired Astra Max baseline. The files are frozen at the
start; grading rejects unrelated edits. The lookup test is a proxy for search
work, not a measurement of child launch time or a general model ranking.

| Suite and candidate | Passed | Turns | Tool calls | Tokens | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mixed, Luna 6 Low | 5 → 5 | 14 → 17 | 13 → 12 | 44,709 → 47,421 | 40.099 → 30.184 |
| Lookups, Luna 6 Low | 4 → 4 | 11 → 12 | 14 → 11 | 25,062 → 25,171 | 36.830 → 23.828 |
| Lookups, Terra 6.1 Medium | 4 → 4 | 11 → 11 | 16 → 11 | 26,005 → 22,676 | 36.395 → 25.951 |

Luna was faster but increased turns and tokens in both runs. Its first lookup
rubric named a nonexistent constant; the table replaces that invalid pair
with a corrected question run on both models. Lookup keys are now checked
before any requests. Terra saved tokens on all four lookups without adding
turns, so only the explicitly requested `explore` role defaults to Terra.
The Terra pair also had fewer cache hits. Input excluding cache reads went
from 14,545 to 14,708 tokens; completion went from 708 to 544. The CLI supplied
no useful pricing for these models; no dollar savings are inferred.

## Prompt cache

Run `make context` inside a session. The follow-up count excludes the first
measured step and counts later steps with any reported cache read. The token
counts show how much was read and how the prompt grew. In an OpenCode 2.5.1
session on `openai/gpt-6.3-astra`, all 13 follow-ups sampled reported reads.
One step read 8,448 tokens as the prompt grew from 8,447 to 20,614: only 41%
of the current prompt, but about the size of the whole previous prompt.
Reads can include prior output. These counts don't prove which tokens
matched. Target large file reads and filter noisy logs first.

In a disposable home with `opencode run --standalone` followed by `--continue`
against a localhost provider, the system prompt and tools were identical
across turns. The [built-in date](https://opencode.ai/docs/instructions/#ordering)
contained no clock. Terminal timestamps don't enter this prompt. Changing
models, tools or instructions can change the reusable prefix. The profile
leaves [warming](https://opencode.ai/docs/warming) off: it sends extra model
requests while idle.

### Fresh OpenAI sessions

Keep the default session key for this workflow. [OpenAI's API guide](https://developers.openai.com/api/docs/guides/prompt-caching/#separate-cache-accounting-with-keys)
describes the key as optional for separating cache accounting on GPT-5.6
and later. Omitting it did not improve first-request reuse in our sample.
The V1 gateway's routing policy doesn't run on V2.

```sh
python3 tests/benchmark_lean_prompt.py --cache-key
```

This local check uses the OpenAI Responses package with a mock model,
loopback HTTP and five isolated stores. On OpenCode 2.5.1, the two default
requests had distinct `prompt_cache_key` values. Both requests using
the [compatibility override](https://opencode.ai/docs/models/#compatibility)
below omitted the field. An explicit `body.prompt_cache_key` took precedence
on the fifth. The rest of each request body, including tool order, was
identical. The replay prints only counts and checks.

The authenticated comparison applies this override only in the candidate's
disposable home. The variant stays on `--model`, outside the config key:

```json
{
  "providers": {
    "openai": {
      "models": {
        "gpt-6.3-astra": { "compatibility": { "supportsPromptCacheKey": false } }
      }
    }
  }
}
```

```sh
python3 tests/benchmark_lean_flow.py --case fresh --case fresh-code --both-orders --model 'openai/gpt-6.3-astra#low' > fresh.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input fresh.json
```

Both cases require `--both-orders` and an `openai/` model. `fresh` reads
the implementation, tests and guide in one file. `fresh-code` supplies
the implementation and tests in the message and reads only the guide.
Each case repeats the exact question, paths and evidence in four new
archived sessions. Their `cache_key_policy` values are default, omit,
omit, default for the first case and the reverse for the second.

| Case | Initial prompt per run | First reads, default → omit | Post-tool reads, default → omit |
| --- | ---: | ---: | ---: |
| `fresh` | 1,249 | 0/2 → 0/2 | 2/2 → 2/2 |
| `fresh-code` | 1,692 | 0/2 → 0/2 | 2/2 → 1/2 |

All eight sessions returned the six exact facts with one read and two
model requests each. Total tokens tied at 14,092 per arm. Strict evaluation
**flagged uncached input** (8,568 → 10,104) and **latency** (23.707 →
25.985 s). One `fresh-code` follow-up accounted for the entire 1,536-token
increase. The override was faster in both `fresh-code` pairs and slower in
both `fresh` pairs. The loopback checks client serialization; the remote
measurements show reported reuse, not why a particular request missed.

### Reading both orders

```sh
python3 tests/benchmark_lean_flow.py --case order --both-orders --model 'openai/gpt-6.3-astra#low' > order.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input order.json
```

In 34 saved comparisons with both orders and request counters, elapsed
time changed direction in eight and uncached input in six. The breakdown
reproduced all 476 signed metric deltas from the full reports and all
strict verdicts (11 passes, 23 failures). The CLI returned 19,193 bytes
with `--brief --by-order` versus 200,803 for the full reports, or 12,937
with `--brief` alone. Over those 34 alternating pairs, median time for
full versus brief with orders was 29.47 versus 30.38 ms.

The `order` case asks for the verdict and six signed changes from the
earlier `focus-fit` counters. Both orders saved 417 prompt tokens, but
reads fell by 1,408 and 128 tokens respectively. The resulting uncached
changes were **+991 and −289**. The aggregate alone hides that reversal.

Reading the 622-byte breakdown instead of 6,019 bytes of full JSON gave
four exact answers with one read each. Total tokens fell from 9,336 to
5,622. Uncached input fell from 8,110 to 1,836: 3,714 fewer prompt tokens
and 2,560 more observed cache reads, including 1,152 on an initial
request. Time was 11.068 → 10.950 s overall. Strict evaluation flagged
one slower trial: −1.191 s baseline-first, **+1.073 s** candidate-first.

### Cache triage

`make context CACHE=1` needs one text-free usage read. On each non-shrinking
follow-up, let `P` be the previous prompt size, `C` the current prompt
size and `R` the current cache read. The prior-size gap is `max(P - R, 0)`.
The remaining uncached input, `C - R - gap`, is uncached growth. Neither
term attributes a cause. In particular, `R` may be larger than `P`.

In an 85-step OpenCode 2.5.1 sample all 84 follow-ups reported reads:
91,822 uncached tokens split into 91,788 growth and a 34-token gap.
Five alternating live CLI measurements after warm-up gave median output
of 957 → 201 bytes and 129.3 → 91.8 ms for the full report versus the
cache view. The full report also checks configuration and integrations.

Those 91,822 tokens exclude the first request. The current cache view also
shows the entire measured window: 123,807 uncached tokens, including 31,985
on the first step. On a second, 22-step window the first request accounted
for 68,167 of 104,549 uncached tokens (65%). Both first steps were marked
`compaction`. A high follow-up hit rate can mask a large first read.
The updated reports were 249 and 220 bytes. They reconciled exactly with
the per-step counters, as did 24 saved two-turn runs. A window is only
the steps returned by the service, not lifetime usage across checkpoints.

Replaying the 12 two-turn sessions from the `callers`, `together` and
`traceback` pairs reconciled every follow-up total. The two zero-read
follow-ups each had a 1,261-token prior prompt. Their matched baselines
read 1,152 tokens, leaving a 109-token gap. Thus the **measured change**
was 1,152 fewer reads, not 1,261. Use the evaluator for comparisons:

```sh
python3 tests/benchmark_lean_flow.py --case cache --model 'openai/gpt-6.3-astra#low' > cache.json
python3 "$shared/scripts/evaluate_efficiency.py" --brief --strict-tasks --zero-cost-unknown --input cache.json
```

Across 23 archived files the shared `--brief` view kept all 92 verdicts
under four pricing and strictness combinations. For strict comparisons
with unknown zero prices, output fell from 26,093 to 6,585 bytes in total.
The `cache` fixture asks for the verdict, three follow-up deltas and the
largest individual uncached increase from the `together` comparison.
Two pairs in opposite orders answered exactly in all four runs, one read
and two turns each. Evidence fell from 1,392 to 354 bytes. Follow-up
prompts fell by 236 tokens in **each** pair. Uncached input fell from
4,754 to 3,130 overall, including 1,152 extra cache reads in the first
pair only. Elapsed time increased from 10.035 to 10.540 s, so strict
evaluation flagged latency. These samples support a smaller diagnostic
view, not a claim of faster model responses.

### Matched request positions

`benchmark_lean_v2.py` and `benchmark_lean_flow.py` record `session_prompts`:
one list of `[prompt tokens, cache reads]` pairs per session, including
the first request. Prompt totals include writes. No prompt text is needed.
Use the shared evaluator from `5f63348` or newer:

```sh
python3 tests/benchmark_lean_flow.py --case resolve --both-orders --model 'openai/gpt-6.3-astra#low' > resolve.json
python3 "$shared/scripts/evaluate_efficiency.py" --brief --strict-tasks --zero-cost-unknown --input resolve.json
```

The evaluator pairs follow-ups by position **within each task**. With
`user_turn_steps` and the shared evaluator at `067ed21` or newer, it
restarts the comparison at each user message. Unmatched steps within a
message are `extra`. A request counts as having reads when the provider
reports a positive number.
`multi_session` keeps the follow-ups from direct versus delegated tasks
separate from positional comparisons. Every worker and the parent
contribute their own initial request.

On a second balanced `resolve` run with OpenCode v2.5.1, the same four
answers passed, with the same prompt lengths, total tokens and tool calls
as the [first run](#finding-and-reading-python-definitions). Both candidate
follow-ups now read 1,280 tokens instead of zero. The strict verdict passed:

```text
Follow-ups with reads: paired 2/2 -> 2/2 (reads -256, uncached +310); extra 1/2 -> none (reads -1408, uncached -2042)
```

The skipped turns accounted for 1,408 of the 1,664 fewer reads. The
remaining follow-ups each used 155 more uncached tokens. Including 74
fewer initial tokens, uncached input fell 5,354 → 3,548 (33.7%). Elapsed
time fell 12.100 → 9.983 s. The opposite uncached result in the first
run shows the effect of variable cache reads. The earlier counters lack
the individual baseline requests needed for a positional breakdown.

`--case reuse` replays the second run's counts and asks for the four
signed changes shown above. In both orders, the compact JSON and brief
text gave exact answers with one read and two turns each. Evidence shrank
1,563 → 353 bytes. Initial prompts matched. Both follow-ups saved 275
prompt tokens; one also read 128 more cached tokens. Uncached input fell
3,692 → 3,014 (18.4%). Strict evaluation **flagged latency**: 3.895 →
4.104 s and 4.255 → 4.363 s.

### One snapshot for pressure and cache

`make context BRIEF=1 CACHE=1` answers both questions without a second
service read. Eight alternating pairs after warm-up on one unchanged
OpenCode 2.5.1 window (macOS, Python 3.12) took 224.0 → 112.8 ms median
and printed 531 → 360 bytes. The combined view replaces read shares,
bucket estimates and the growth peak with uncached growth grouped by
step category. Of 89,979 uncached tokens, 52,580 belonged to the first
post-compaction request. The 37,399 remaining tokens were growth:
34,751 on shell-primary steps, 2,434 on skills and 214 on Code Mode.

```sh
python3 tests/benchmark_lean_flow.py --case triage --both-orders --model 'openai/gpt-6.3-astra#low' > triage.json
python3 "$shared/scripts/evaluate_efficiency.py" --brief --strict-tasks --zero-cost-unknown --input triage.json
```

This times real shell calls with the usage service replaced by ten fixed
steps. The last read was lowered from 93,056 to 65,536 to exercise a
26,601-token gap. All four answers gave the exact headroom, initial cost,
growth and gap. Calls fell from four to two with four turns per arm.
Across both orders elapsed time fell from 11.375 to 9.051 s and uncached
input from 5,006 to 3,454 tokens. The strict check passed. Prompt size
fell by 136 tokens per pair. One pair also had 1,280 extra cache reads,
which accounted for most of the uncached savings.

### Window and session totals

`make context TOTALS=1` reports cumulative prompt input for the current
session. It reads `tokens` from the session record, without fetching
messages. Prompt input is `input + cache.write + cache.read`. Uncached
input includes writes once. Output and reasoning are separate counters.

The V2 context usage endpoint covers only the **active window**, even
for the field named `cache.session`. After 12 compactions, its input
excluding reads matched the 18 returned steps (71,255 tokens). The
session record reported 6,901,501. Comparing the two scopes can explain
why a high session read share coexists with a costly new window.

Use `make context CACHE=1 TOTALS=1` to see both. It overlaps two
independent service reads. On that fixed window, ten alternating pairs
after warm-up returned the same 322 bytes with separate `--cache` and
`--totals` commands as with `--cache --totals`. Median time fell from
173.66 to 91.40 ms (47.4%, OpenCode 2.5.1, macOS, Python 3.12).

```sh
python3 tests/benchmark_lean_flow.py --case totals --both-orders --model 'openai/gpt-6.3-astra#low' > totals.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input totals.json
```

`totals` replays fixed counters, including 4,608 synthetic cache writes.
All four runs returned the exact five numbers from the same 394 bytes.
Strict evaluation passed: shell calls fell from four to two, with four
model requests per arm. Elapsed time fell from 13.130 to 9.871 s (24.8%)
and total tokens from 6,356 to 6,160. Each pair saved 62 prompt tokens.
One combined run also read 1,280 more cached tokens, accounting for most
of the observed drop in uncached input (4,908 → 3,504).

### Locating a large gap

`make context BRIEF=1 CACHE=1` can locate a large prior-size gap without
a second snapshot. In a 44-step window, all 42 comparable follow-ups
reported reads. Only one had a positive prior-size gap:

```text
Peak gap: 66,161 at step 6 (chat), prompt 71,025 → 71,053, read 4,864; next read 71,808
```

The prompt grew by 28 tokens. The gap accounts for the other 66,161
uncached tokens on that step. The next read exceeded 71,053, so the low
read did not persist on the next request. This says nothing about the
exact prefix reused or the cause of the drop. Step 43 also read 4,864
tokens, but its prompt **shrank** from 142,068 to 134,197. Its 129,333
uncached tokens are counted separately under `Unpaired input`.

Both cache views add detail when the **largest individual** gap reaches
2,048 tokens, regardless of its percentage. The first tied step wins.
The next read is shown only for an immediately comparable successor.
The full profile report uses a different [overlap estimate](lean-tools.md#compare-the-installed-profile)
that also considers verified decreases. On a seven-step fixture, rejecting
a compaction, a repeated sequence number and a contradictory delta removed
three false positives (4/6 → 1/3 flagged pairs).

On a fixed 53-step window, eight alternating pairs after warm-up took
162.77 → 81.62 ms median for `--brief` plus `--cache` versus one
`--brief --cache` call (OpenCode 2.5.1, macOS, Python 3.12). Output fell
from 753 to 617 bytes. Both cache views remained byte-identical on 106
saved session sequences with no gap reaching the threshold.

```sh
python3 tests/benchmark_lean_flow.py --case gap --both-orders --model 'openai/gpt-6.3-astra#low' > gap.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input gap.json
```

`gap` uses the first nine measured steps above followed by three synthetic
steps. All four runs gave the exact headroom, peak step, gap and two reads.
Evidence fell from 747 to 609 bytes, shell calls from four to two and
elapsed time from 11.975 to 10.591 s, with four model requests per arm.
Total tokens fell from 6,610 to 6,326 and uncached input from 5,040 to
4,956. Strict evaluation **flagged one uncached increase**: both pairs
saved 106 prompt tokens, but the candidate-first run read 128 fewer
cached tokens, leaving 22 more uncached.

### Shrinking requests and resumed sessions

In one 71-step V2 window, all 68 comparable follow-ups reported reads.
Yet 288,259 of 418,392 uncached tokens (68.9%) belonged to two steps
that fell outside those pairs. Both prompts shrank by less than 7%:

| Step | Previous → current prompt | Cache read | Uncached |
| ---: | ---: | ---: | ---: |
| 34 | 132,108 → 123,867 | 4,864 | 119,003 |
| 71 | 182,519 → 174,120 | 4,864 | 169,256 |

`make context CACHE=1` now shows these costs separately. A validated
negative delta counts as a shrink even below the full report's 20%
large-shrink threshold. Later `compaction` steps take precedence.
Unverified pairs stay in `other`; missing costs stay unknown. The
initial 52,580 uncached tokens and 77,553 from comparable follow-ups
reconcile with the table. No session transcript is needed.

A controlled local replay did **not** reproduce the drops. Two disposable
OpenCode 2.5.1 sessions each ran 32 scripted `cat` calls against generated
files and resumed with `--session`. A loopback OpenAI Responses fixture
over HTTP (`store: false`) received the same leading input items across
all 33 consecutive pairs per session. At the user turn boundary it kept
66/66 items without synthetic reasoning items and 98/98 with them.
The tool schemas and prompt cache key matched across the boundary.
This checks client serialization, not remote cache policy or hit rates.

```sh
python3 tests/benchmark_lean_flow.py --case shrink --both-orders --model 'openai/gpt-6.3-astra#low' > shrink.json
python3 tests/benchmark_lean_flow.py --case continue --both-orders --model 'openai/gpt-6.3-astra#low' > continued.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input shrink.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input continued.json
```

`shrink` keeps the two decreases above and interpolates the other
prompts. The table and summary yielded all five requested numbers in
both orders. Evidence fell from 1,988 to 390 bytes. Uncached input fell
from 4,938 to 3,086 tokens (37.5%) with identical reads, calls and turns.
Time fell from 9.597 to 9.229 s. The strict check passed.

`continue` asks first for the names and guide heading, then for three
values from the earlier output without another tool call. The runner
resumes only the session it just created, verifies the returned session
ID, and records step counts per user message in `user_turn_steps`.
The two messages contributed `[2, 1]` model requests to a single
`session_prompts` sequence in all four runs. All eight answers matched.

Compared with `cat`, `focus` reduced total tokens from 11,146 to 9,534
but **failed strict evaluation**: 4,650 → 6,598 uncached tokens and
14.747 → 15.605 s. The focused result saved 415 prompt tokens on each
of the two subsequent requests per pair. Both baselines had cache reads
on both requests. One focused run reported zero reads after the tool,
the other on resumption. Neither resumed prompt shrank. A smaller input
and a cache hit on the next message are separate outcomes.

### Cache reads after a shrink

An 82-step window spent 279,308 of 493,692 uncached tokens (56.6%) on
two requests whose prompts shrank. Was reuse still low one request later?
`make context CACHE=1` and `make context BRIEF=1 CACHE=1` now answer
from the same text-free snapshot:

```text
Unpaired input: shrink 279,308 (2 steps); peak 162,557 at step 58 (chat), prompt 177,808 → 167,421, read 4,864; next read 167,418
After shrinks (≥2,048 uncached): 2/2 comparable; max gap 3 after step 25
```

Step 25 read zero tokens; its successor read 116,748 of the prior
116,751. Both next reads were just three tokens below the reduced
prompt size. This describes timing, not the cause of the two drops.

The denominator counts verified decreases costing at least 2,048
uncached tokens. The numerator requires an immediate non-shrinking
successor with valid counters and no checkpoint. A missing successor
stays unknown. The largest positive shortfall points to the preceding
shrink (first on ties). Reads above the reduced size give zero gap.
These gaps are already in `Follow-ups`.

Across seven saved snapshots, both cache views preserved all previous
totals on every prefix. Of 642 outputs, 458 were byte-identical and
184 added detail. In the three snapshots with costly decreases, full
cache reports grew from 1,171 to 1,425 bytes combined. The corresponding
step tables took 5,425 bytes.

```sh
python3 tests/benchmark_lean_flow.py --case shrink-recovery --both-orders --model 'openai/gpt-6.3-astra#low' > recovery.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input recovery.json
```

The fixture keeps both measured drops and next reads, interpolates
ordinary increases, then adds a continuing gap, a larger unrelated gap
and a final shrink with no successor. With `handoff-reader` fixed,
the table and report yielded four exact answers in one request each.
Evidence fell from 1,772 to 530 bytes. Across both orders, uncached
input fell from 2,624 to 1,482 tokens (43.5%) and elapsed time from
9.397 to 6.483 s. Strict evaluation passed. Neither arm used tools or
reported cache reads; the saving came from reading less evidence.

### Persistent indicator refreshes

The [Persistent indicator](persistent-mode.md#steer-and-track-progress)
groups changes to the displayed session and directory within one event-loop
turn. A newer change cancels the old status request. Reconnects and plugin
reloads read immediately. The server publishes once when a transition
changes both activity and timing. Dialogs still check current state before
applying a choice.

Sixteen pairs of private OpenCode 2.5.1 terminals compared `059976e6`
with these changes. Both orders used fresh homes and a local fixture
provider for the goal lifecycle, a 16-tool burst, switching sessions across
reload and changing permissions. The second set held each indicator reply
for 40 ms after the RPC returned, including replies superseded in transit.

| Indicator measurement | Local | With 40 ms hold |
| --- | ---: | ---: |
| Status calls | 94 → 64 | 94 → 64 |
| Peak outstanding replies | 8 → 2 | 10 → 3 |
| Median last notification to display | 2 → 2 ms | 42 → 43 ms |

Across both sets, indicator calls fell 31.9% and the other 40 status calls
were preserved. All 16 cases passed with 104 fixture requests per version.
Strict elapsed-time comparison failed: 49.275 → 49.353 s including server
and terminal startup. The measured improvement is fewer requests during
bursts. There was no real model inference in this test.

### Permission hook overhead

The [session permissions](persistent-mode.md) plugin skips a storage read
when no access mode could change the outcome. This covers agents with no
tools or only inspection tools, and already-allowed inspections and
external-directory checks. An approval prompt still needs a fresh decision.
So do edits, shell commands and other tools that Read-only could block,
even when the underlying rule says `allow`. No permission is cached.

Eight paired private OpenCode 2.5.1 runs against `4b8b21b1` used a local
model and fresh homes. Both orders ran with the bundled plugin and with a
standalone installation of its permission hooks. Each arm made 36 model
requests and 100 tool calls. System messages and tool schemas matched.

| Workload | Session access reads, before → after |
| --- | ---: |
| Default, Auto, Read-only: read, glob, grep and a shell prompt | 104 → 32 |
| Tool-free handoff reader and inspection-only agent | 36 → 0 |

Total reads fell 77.1%. Prompt-to-idle time summed across the runs was
6.625 → 6.526 s, with six of eight pairs faster. This small local timing
difference doesn't predict model latency. In a separate callback replay
using the server's storage API, all 1,946 outcomes matched across four
modes, malformed records, foreign scopes and unavailable storage.

### Persistent progress labels

[Persistent mode](persistent-mode.md#steer-and-track-progress) keeps
iteration counts in status. On a private OpenCode 2.5.1 server, a
Continuous milestone increased the common prefix of the serialized
system messages from 7,451/8,370 to 8,357/8,357 bytes with the new hook.
A Monitor wake went from 2,211/2,959 to 2,950/2,950. Both reached
iteration two with the same tool schemas and message roles.

To isolate the label, run this opt-in test with `case=hook-report` or
`case=hook-route` (one-line control):

```sh
case=hook-report
python3 tests/benchmark_lean_flow.py --case "$case" --both-orders --model 'openai/gpt-6.3-astra#high' > "$case.json"
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input "$case.json"
```

A disposable context hook appends just the changing or fixed label, without
starting a timed goal. The model computes a filename, reads it once, then
resumes twice. The hook records the user-message index for each request.
The long case asks about the tool result; the control asks about the initial
record. Compare arms within each case. Each row below covers two sessions
per arm with six exact answers, eight requests and two reads on each side.

| Read result | Uncached input | Total tokens | Seconds | Strict verdict |
| --- | ---: | ---: | ---: | --- |
| `hook-report` (24,452 bytes) | 57,141 → 38,333 | 133,597 → 134,045 | 36.476 → 46.083 | FAIL: tokens, latency |
| `hook-route` (76 bytes) | 19,690 → 19,574 | 77,427 → 77,772 | 36.498 → 47.808 | FAIL: tokens, latency |

The long result matched byte-for-byte across all four sessions. On the
first resume, uncached input fell from 9,464 to 47 tokens in **both**
orders. Counting all requests, it fell 32.9%. The first resume with the
changing label shrank by 58 and 53 prompt tokens; with the fixed label
both grew by 44. The second resume cost 17–19 more uncached tokens.

This gain depends on the task. Three earlier probes also answered all
questions correctly. At `#low`, a tool-free label change and a simple
one-read lookup each saved eight uncached tokens on first requests only.
The former failed on latency, the latter passed. At `#high`, calculating
**after** the read increased uncached input by 231 and total tokens by
438, failing both token checks despite saving 8.2 s. These probes isolate
the label; they don't identify the cause of a live session's cache drop.

### Cache reads across user messages

Use `--case turn-cache` to replay the four `continue` runs above using
only their counters. It compares the shared evaluator's compact JSON and
brief text. Both views need `067ed21` or newer in the shared checkout.

```sh
python3 tests/benchmark_lean_flow.py --case turn-cache --both-orders --model 'openai/gpt-6.3-astra#low' > turn-cache.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input turn-cache.json
```

The recorded lookup had 1,924 more uncached follow-up tokens. The new
breakdown shows where the increase occurred:

| Matching request | Cache-read change | Uncached change |
| --- | ---: | ---: |
| `paired`: after the tool | −1,280 | +450 |
| `resumed`: first request for the next message | −2,304 | +1,474 |

The separate `turn-cache` benchmark asks for those four signed values.
All four runs answered exactly with one read and two model requests.
Evidence fell from 1,946 to 504 bytes, total tokens from 6,158 to 5,522
and elapsed time from 15.953 to 9.714 s. Strict evaluation **flagged
uncached input**: 3,786 → 5,454. The brief text saved 318 prompt tokens
per pair, but neither brief run reported a cache read after the tool.
Both JSON runs read 1,152 cached tokens at that step.

### Grouping known questions

```sh
python3 tests/benchmark_lean_flow.py --case group --case group-full --both-orders --model 'openai/gpt-6.3-astra#low' > group.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input group.json
```

Both questions are known up front. The baseline asks for the three names
and then resumes the session for the three values. The candidate requests
all six facts in order in one message. Each pair uses the same command,
permissions and files. In both orders all eight runs returned the exact
facts with one shell call each. Timings include the second `run --standalone`
invocation for the baseline (OpenCode 2.5.1, macOS).

| Evidence per run | Uncached input, both orders | Elapsed, both orders |
| --- | ---: | ---: |
| `group`: `focus`, 596 bytes | 4,014 → 3,620 | 15.974 → 10.611 s |
| `group-full`: `cat`, 2,660 bytes | 7,838 → 4,434 | 14.371 → 10.098 s |

The grouped question added 31 prompt tokens to each initial request and
each post-tool request. `extra_resume` accounts for all four avoided
resumptions (1,486 uncached tokens). For `focus`, matching requests had identical cache
reads. Avoiding the two resumptions saved 518 uncached tokens, less 124
for the longer questions: **394 saved (9.8%)**. For `cat`, avoiding
resumptions saved 968, less the same 124. Another 2,560 came from cache
reads on the grouped post-tool requests that both baselines missed.

Strict evaluation passed both cases. Across the four pairs, model
requests fell from 12 to 8, total tokens from 20,644 to 13,370 and elapsed
time from 30.345 to 20.709 s (31.8%). Each grouped run was faster.

### Tool-free handoff reader

For an explicitly requested OpenCode run that only needs a short,
reviewed record, select the lean V2 profile's hidden primary agent:

```sh
opencode run --standalone --archived --agent handoff-reader --title Handoff --file handoff.txt "Which checks passed? What remains?"
```

`/handoff` creates a record from a conversation. `handoff-reader`
answers questions about an existing record. It treats the record as
data, reports missing facts and denies all tools. Use the normal coding
agent to check live state. The [V2 agent system prompt](https://opencode.ai/docs/agents)
replaces the provider's base prompt; project instructions still apply.
Check local overrides with `make context` after [refreshing the profile](quickstart.md).

```sh
python3 tests/benchmark_lean_prompt.py --reader
python3 tests/benchmark_lean_flow.py --case reader --case reader-pr --both-orders --model 'openai/gpt-6.3-astra#low' > reader.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input reader.json
```

The loopback test compared the default agent before and after adding
the reader, then selected the reader. Both default requests had identical
system messages and tool schemas. All three included project rules and
one copy of the attachment. With OpenCode 2.5.1, the reader reduced the
system text from 7,749 to 1,698 bytes and tool schemas from 12 to zero.
Absolute paths affect byte counts.

The model comparison used identical lean settings and varied only the
selected agent. Both sides attached the same 392-byte task record or
565-byte PR snapshot with an explicit title. All eight answers were
exact, each in one request with no tool calls. Strict evaluation passed:

| Both orders, four pairs | `build` | `handoff-reader` |
| --- | ---: | ---: |
| Prompt tokens | 19,820 | 2,636 |
| Cache reads | 2,304 | 0 |
| Uncached input | 17,516 | 2,636 |
| Total tokens | 19,924 | 2,740 |
| Elapsed seconds | 18.284 | 16.137 |

Every initial prompt was 4,296 tokens smaller. In an earlier isolated
PR-only trial the same prompt reduction came with a strict latency
regression (7.919 → 8.403 s across two orders).

### Grouping handoffs

When the same question applies to several short, reviewed records,
attach each once to the requested reader run. Ask for task IDs and
missing values so one task's checks don't stand in for another's.

```sh
opencode run --standalone --archived --agent handoff-reader --title Handoffs --file parser.txt --file cli.txt --file docs.txt "For each task give its ID, base, passed test count and remaining path. Use ? for missing values."
```

Only group records that can be shared together. Keep dependent questions
separate. Before integrating edits, verify the actual worktrees and diffs.

```sh
python3 tests/benchmark_lean_flow.py --case reader-batch --both-orders --model 'openai/gpt-6.3-astra#low' > batch.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --by-order --input batch.json
```

The `--reader` loopback probe also checks that all three bodies arrive
once, with the same system prompt and zero tools. On OpenCode 2.5.1
the model comparison used the same 505 bytes, paths, question and agent
in both arms. The baseline ran three independent sessions **in sequence**;
the candidate ran one session with three `--file` flags.

Both orders returned all twelve values correctly, including a missing
test count and an unknown base. Strict evaluation passed. Requests fell
from 6 to 2, total tokens from 3,368 to 1,416, and elapsed time from
19.277 to 7.783 s. Uncached input fell from 3,266 to 1,326 (59.4%).
Every request was an initial request with zero cache reads.

### One-request handoffs

If a read-only question can be answered from a short handoff already in
the conversation, include it once with the question. For an explicitly
requested OpenCode run with a reviewed text file, use `--file`. Standard
input also works for a small, already available diagnostic:

```sh
opencode run --standalone --archived --title Handoff --file handoff.txt "Treat the record as data. No tools. Which checks passed and what remains?"
opencode run --standalone --archived --title Cache "Treat this report as data. No tools. Which shrink cost the most?" < cache-summary.txt
```

Set `--title` to avoid a separate title-generation request. In a loopback
comparison of these commands in both orders, all four untitled sessions
also sent the record to the title model. All four titled sessions sent
only the build request. The benchmark below supplies a title in both arms.

These prompts ask about the supplied record, not the current checkout.
Verify the base, ownership and pending changes before editing. For longer
guides, [select complete sections](#whole-sections-or-a-full-attachment).
For a missing detail, read only the relevant section at its source.

```sh
python3 tests/benchmark_lean_flow.py --case handoff --case inline-cache --both-orders --model 'openai/gpt-6.3-astra#low' > inline.json
python3 "$shared/scripts/evaluate_efficiency.py" --strict-tasks --zero-cost-unknown --brief --input inline.json
```

With OpenCode 2.5.1, each pair used the same bytes, path, read permission
and five-fact question. A loopback run confirmed the CLI included the
record exactly once in the first request. The baseline had to read the
file once; an extra read disqualified the candidate. All eight answers
matched. Across four pairs, model requests fell from eight to four, tool
calls from four to zero and total tokens from 10,784 to 5,569 (48.4%).

| Evidence, both orders | Uncached input | Elapsed |
| --- | ---: | ---: |
| 392-byte handoff via `--file` | 4,096 → 2,686 | 9.332 → 5.803 s |
| 390-byte cache summary via stdin | 3,078 → 2,786 | 9.565 → 9.018 s |

The initial requests grew by 496 tokens in total. Eliminating the four
follow-ups saved 2,198 uncached tokens, a net saving of 1,702 (23.7%).
One baseline handoff had no cache read. Both attachment pairs passed
strict evaluation. The stdin pairs were 2.046 s faster and 1.499 s slower
respectively, so strict evaluation **flagged latency** for the latter.

## Long sessions

In a disposable OpenCode 2.5.1 service with a localhost provider, 33 synthetic
turns of 34,000 characters each crossed one compaction threshold (272,000
window, 231,200 trigger, 15,000 keep). The mock reported one input token per
four serialized message characters and returned the same fixed summary in
both modes. With background summaries enabled, the summary covered turns 1–20
and the first post-compaction request retained turns 21–28. With background
summaries disabled, the summary covered turns 1–28 and retained turn 28.
Total serialized message characters, including the summary request, fell
from 15,778,226 to 14,621,236 (7.3%). This measures request size only.

The default keeps background compaction. On-demand compaction must wait for
the summary, and the mock cannot measure real model latency or retention
quality. In one live session, 99.55% of input to seven automatic summaries
was already served from cache. `make context` shows how much room remains,
the compaction count, and the largest context categories without reading
the session transcript.

For a pressure check alone, `make context BRIEF=1` used one service
request instead of six. In five local runs of each mode on one active
OpenCode 2.5.1 session, median stdout was 316 vs 1,019 bytes and median
wall time was 94.9 vs 119.3 ms (`python3.12 -B scripts/lean_context.py`
with and without `--brief`). In that snapshot the last eight steps grew
the prompt by 10,458 tokens while using 3,982 input tokens excluding
cache reads. The two numbers answer different questions: how fast the
window fills, and how much input the provider did not serve from cache.

### Does the next request still contain the failure?

Run `python3.12 -B tests/benchmark_lean_recovery.py` on a Unix host with
OpenCode V2 and the shared checkout (`--shared PATH` to override). This
uses a loopback provider, disposable stores and the same absolute paths
in each arm. Only the 96 exact `cat` commands for generated logs are
permitted. The provider scripts 24 batches of four calls and a final
response. The benchmark verifies each unique failure ID in its actual
tool result before checking where it appeared in later requests.

OpenCode 2.5.1, 272,000-token window, one synthetic input token per four
serialized message characters. Each unfiltered CI watch was 10,071 bytes;
`--view ci` returned 197. The synthetic summary contains no failure IDs.
Counts below include the summary request in the character total, but
count IDs seen by the **main** model separately.

| Input and compaction | Serialized message characters | Summaries | IDs ever seen | IDs in final request |
| --- | ---: | ---: | ---: | ---: |
| Full, background | 11,201,613 | 1 | 92/96 | 4 |
| Full, on demand | 11,535,573 | 1 | 92/96 | 4 |
| CI view, background | 538,690 | 0 | 96/96 | 96 |

Four IDs arrived at the compaction boundary. With background summaries,
neither model received them. On demand, only the summary request contained
them. In this tool-heavy case, filtering first preserved every ID and cut
serialized message size by 95.2%. This measures transport and retention,
not model accuracy, provider billing or the quality of a real summary.

For oversized results, the shared runner now sends the private log path to
stderr before the preview. A separate unbuffered replay combined the two
streams and replaced each temporary path with a fixed-length identifier.
With 9,600-byte previews, moving the path from the end to the beginning
preserved 28 instead of zero references in the first request after
compaction. Each log can be reopened locally with `--from-log`.

## Opt-in Codememory integration

Run `make integration-check` to check links, installed capabilities and
configuration. With the updated shared checkout, compare the live global
file against the native profile without executing a command or digest:

```sh
python3 "$shared/scripts/slash_command_audit.py" --profile opencode.json --json
make benchmark
make benchmark OC_BASELINE=/path/to/previous/bin/oc
python3 tests/benchmark_codememory.py --model 'openai/gpt-6.3-astra#low' > pickup-runs.json
python3 "$shared/scripts/evaluate_efficiency.py" --zero-cost-unknown --input pickup-runs.json
```

`make benchmark` uses the installed release on both sides by default. It
compares the old startup sequence with repository-scoped reads. The optional
`--model` mode runs six archived standalone sessions, restricted to each
fixture's exact commands, and grades answers and successful tool use.
It expands the `/pickup` template for a known task, next work and the current
binding. It makes no production database reads. Both modes check the fixture
checksum. Keep these results separate from the earlier launcher comparison.

Using `codememory 0.3.1+3d6c9683bafcc4dd` for both workflows, the nine-trial
medians were 116 → 29 ms for recovery and 88 → 29 ms for discovery. Current
binding is already one CLI call.

The paired `/pickup` run (`openai/gpt-6.3-astra#low`, same release on
both sides) passed 3/3 on both profiles. Totals: 8 → 3 tool calls, 6 → 6
turns, 11,157 → 9,878 tokens and 22.485 → 19.507 seconds. Recovery and
discovery saved 948 and 462 tokens; the binding shortcut added 131 versus
asking for `oc current` directly. Model runs explicitly close standard input:
in an earlier invalid trial the CLI appended the calling script to the prompt,
so none of the selectors matched. That trial is excluded from these totals.

On macOS, nine interleaved trials after warm-up used a disposable SQLite
graph with an active task and a second ready task. The baseline was the
August `110dd17` launcher and debug build; the candidate was the standalone
release built from `cb1cfb0` plus the worktree resolution changes.
Each trial checked the selected task, scope and, for recovery, status and
session. The database checksum stayed identical. JSON payload sizes are
bytes, not token estimates.

| Read | CLI calls | Median elapsed | Output bytes |
| --- | ---: | ---: | ---: |
| Known task: old startup + resume → pickup | 4 → 1 | 431 → 29 ms | 4,369 → 909 |
| New work: current + next + queue → next | 3 → 1 | 322 → 30 ms | 3,419 → 1,608 |

An additional paired OpenCode 2.5.1 run (`openai/gpt-6.3-astra#low`,
standalone, archived) used the expanded handoff prompts and documented
discovery instructions. Tools were limited to the fixture reads for each
case. Both versions passed all three cases (plain handoff, known task,
next task). Totals: 7 → 2 tool calls, 6 → 5 turns, 10,948 → 7,887 tokens,
23.98 → 17.47 s. Cache hit rate fell from 40.2% to 35.4%. Plain handoff
used zero tools in both runs and added 76 tokens with the optional selector.
These are small workflow-specific measurements, not general latency claims.

## Standalone plugin overhead

Six interleaved `opencode run --standalone` runs per configuration used a
localhost mock provider and synthetic tracing credentials. Median wall time
excluding the first run per configuration: no external plugins 366 ms,
Orca 350 ms, AI Observatory 3,365 ms, both 3,364 ms. Each made one model
request. The tracing cases also made three HTTP requests to a local sink.
That count did not distinguish unique exports from retries.

A follow-up separated collector responses using OpenCode 2.5.1 and AI
Observatory `dffd448` with its pinned Langfuse plugin 0.7.0. A localhost mock
completed one generation, and a local OTLP collector decoded each batch.
Six alternating runs per case, excluding the first, gave these medians:

| Collector | Original adapter | Single-attempt adapter |
| --- | ---: | ---: |
| HTTP 200 | 377 ms | 381 ms |
| HTTP 503 | 3,373 ms | 379 ms |

Without tracing the median was 348 ms. The slow pattern reproduced on
retryable errors, not successful delivery. A rejected batch is lost with
one attempt. The optional retry mode delivered the same batch on a second
attempt after a synthetic 503 → 200 response. This measures standalone
startup and shutdown, not per-turn service latency or production ingestion.

## Runtime checks

- On `main` at its upstream tip, Git porcelain v2 supplies the commit ID
  alongside staged, unstaged and untracked paths. Change discovery now
  takes two Git calls instead of four (one instead of two for `--base HEAD`).
  Eleven alternating warm pairs on a two-file local edit measured median
  discovery at 25.11 → 15.65 ms by default and 15.14 → 10.16 ms for
  `--base HEAD`. Feature branches still check committed changes separately.
- `python3 scripts/check_changed.py --plan` scans porcelain status once and
  checks the branch separately. A committed addition followed by a staged
  deletion now selects both ranges. Nine alternating warm trials of discovery
  on 161 changed paths gave medians of 30.14 → 24.65 ms with the default base
  and 33.19 → 16.10 ms with `--base HEAD`; the selected paths matched.
- `python3 scripts/changes_command.py explain --json` requests NUL-delimited
  names from Git. On a five-path branch with 360,000 added lines, Git output
  shrank from 10,080,821 bytes to 73; the median of nine alternating warm
  invocations was 98.38 → 31.64 ms. Supplied patches and the PR analyzer
  share filename handling for spaces, quotes, renames and binary changes.
- The TUI's `/btw` path (`session.generate`) was exercised between two
  prompts against a localhost model. The side request received the main
  conversation and no tools. The transcript stayed at three messages, and
  neither side question nor answer appeared in the next model request.
- The local review helper now gets staged, unstaged and untracked paths in
  one NUL-delimited status scan, and stops Git at the preview byte budget.
  Nine alternating measurements after warm-up on the working tree gave
  62.57 → 44.24 ms with identical output. A mixed 80-file fixture gave
  62.77 → 44.69 ms. Directory-replacement tests also check that a filtered
  child cannot re-enter a patch through its parent's literal pathspec.
- In a disposable V2 home, submit each shortcut through the session command
  API against a localhost provider. `/check plan`, `/pickup` and `/handoff`
  stayed in the parent. `/review` received read and four exact shell forms.
  Local, staged, branch, commit and since previews passed. The local preview
  included a new file, omitted a fixture `.env` and rejected write and
  redirection probes. The revision selectors use the child's first user
  message instead of a wildcard shell permission.
- `opencode debug agents --standalone` and the reloaded service showed the
  built-ins plus the hidden reviewer. The native profile has no gateway entry.
- In a historical V1 fixture, instrumented `tool.execute.before` made zero Git
  probes for a read and one each for a shell command, an edit and a
  two-file patch in one directory. The write guards read reservation state
  once per dispatch. That plugin was retired after `v1.0.0`.
