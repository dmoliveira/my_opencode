---
name: Benchmark Study
description: Design or report ML parity, algorithm speedups, dataset readiness, model evaluations or routing experiments.
---

## Design the comparison first

Write down the decision, baseline, workload, quality metric with direction
and what would disqualify a faster result. Identify the unit of comparison:
query, group, prediction, fit or complete task. For routing studies measure
final answer quality separately from routing-label accuracy.

1. **Data.** Reuse the dataset catalog and scripts. Record source/version,
   access, hash, dimensions, missingness and split. Check duplicates and
   leakage across groups or time. Fit preprocessing on training data only.
   Distinguish listed, downloaded, verified, usable and evaluated. Keep
   local paths in a private handoff outside public results.
2. **Correctness.** Compare a deterministic case and a boundary case against
   an independent baseline. Check the requested operation, including output
   shape, label order, errors and tolerated numerical differences. Distinguish
   direct evidence from pipeline coverage, archived checks and unknowns.
   An import or theorem alone does not demonstrate parity.
3. **Fair timing.** Match splits, seeds, threads, batch size, precision and
   tuning budget. Use release builds and the requested native path. Measure
   bindings, loading and preprocessing separately if they affect the conclusion.
   Verify quality before claiming a speedup.
4. **Scale.** Smoke-test cheaply, then choose a representative workload and
   stress case. Record hardware, versions, warm-up and repeats. Pair trials
   under comparable load. Count independent workloads separately from timing
   repetitions. Show variability, uncertainty and failures.
5. **Report.** Include fit time, inference latency or throughput, peak RAM
   with measurement scope, and quality as applicable. Separate projected
   costs and assumptions from observed usage. Show per-task results and
   meaningful slices before aggregates. Label pilots, stale runs and gaps.

Build tables, plots and notebooks from the same raw results. Lead with the
decision and strongest limitation. Include a reproduction command and table:

`task | rows/split | baseline → candidate | quality ↑/↓ | fit | inference | peak RSS | n & spread | evidence`

Save the smallest counterexample for a discrepancy. Explain it before
expanding the suite.
