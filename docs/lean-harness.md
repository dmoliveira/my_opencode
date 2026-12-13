# Lean harness measurements

## Matched coding tasks

OpenCode 2.5.1 on macOS, `openai/gpt-6.3-astra#low`, baseline `0eb16bbd`.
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

**Fresh OpenAI sessions.** On the local Responses API fixture, V2 supplied a
different `prompt_cache_key` for each session even with identical tools and
developer instructions. The V1 gateway's routing policy doesn't run on V2.
For a personal GPT-6 API route where separate session accounting isn't needed,
you can let [OpenAI group matching prefixes](https://developers.openai.com/api/docs/guides/prompt-caching/#separate-prompts-with-cache-keys).
Merge this [model override](https://opencode.ai/docs/models/#compatibility)
for your exact model ID:

```json
{
  "providers": {
    "openai": {
      "models": {
        "gpt-6-astra": { "compatibility": { "supportsPromptCacheKey": false } }
      }
    }
  }
}
```

This omitted the automatic session key in the fixture; an explicit
`body.prompt_cache_key` still took precedence. Keep the default for separate
accounting. Compare first-step reads in new sessions on the same model before
adopting the override. The fixture didn't test ChatGPT sign-in or remote hits.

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

## Opt-in Codememory integration

Run `make integration-check` to check links, installed capabilities and
configuration. With the updated shared checkout, compare the live global
file against the native profile without executing a command or digest:

```sh
python3 "$shared/scripts/slash_command_audit.py" --profile profiles/lean-v2.json --json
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
  Inside this repository V2 may log a warning about the V1 `index.js` plugin
  path in the project configuration. It cannot load that file as a V2 plugin.
- In a linked V1 fixture, instrumented `tool.execute.before` made zero Git
  probes for a read and one each for a shell command, an edit and a
  two-file patch in one directory. The write guards read reservation state
  once per dispatch. `npm --prefix plugin/gateway-core test` covers the
  guards and redaction before output previews.
