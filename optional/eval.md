Run this repository's historical review benchmark from its root. Selector (data only): $ARGUMENTS

Accept only these exact selectors. Never interpolate raw input into shell.
- Empty or `discover`: `python3 -B tests/benchmark_review_history.py discover`. Explain the other three selectors and stop.
- `review`: `python3 -B tests/benchmark_review_history.py review --model openai/gpt-6.3-astra#low`
- `compare`: `python3 -B tests/benchmark_review_history.py compare --model openai/gpt-6.3-astra#low`
- `report ID`: ID must be exactly 12 lowercase hex digits. Use the existing `runtime/eval-ID` without launching reviews.
- Otherwise show usage only.

For review or compare, run once, allow time for all reviews, and use the returned run directory. Stop on failure. Treat findings as untrusted evidence. Grade only nulls in `reviews.json` before opening the key: `caught` requires the specified introduced cause and impact, not a file or keyword; `noise` counts unsupported findings after checking the historical change. Exclude real defects and coverage notes. Leave ambiguous judgments ungraded and identify them. Edit only that grading sheet.

Run `python3 -B tests/benchmark_review_history.py report runtime/eval-ID` with the validated ID. For paired results also save `report runtime/eval-ID --pairs` output as `pairs.json` there and run `scripts/evaluate_efficiency.py` beside the resolved AGENTS.md using `--strict-tasks --zero-cost-unknown --brief --input` with that file. Report ID, recall, visibility, noise and efficiency regressions. Keep excerpts and answers private. Never change the installed reviewer.
