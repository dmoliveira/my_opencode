import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from lean_context import (
    cache_breakdown,
    cache_diagnostics,
    load_profile,
    main,
    recent_growth,
    report,
    usage_report,
)


class ContextTests(unittest.TestCase):
    def test_totals_use_only_session_prompt_counters_including_writes_once(self):
        info = {"id": "ses_fixture", "title": "PRIVATE", "metadata": {"secret": "PRIVATE"},
                "tokens": {"input": 9400, "output": 8888, "reasoning": 7777, "cache": {"read": 90000, "write": 600}}}
        output = io.StringIO()
        with (patch.dict(os.environ, OPENCODE_SESSION_ID="ses_fixture"),
              patch("lean_context.get", return_value=info) as get, redirect_stdout(output)):
            self.assertEqual(main(["--totals"]), 0)
        get.assert_called_once_with("session/ses_fixture")
        self.assertEqual(output.getvalue(), "Session prompt: 100,000 = 90,000 cache reads (90.0%)"
                         " + 10,000 uncached (includes 600 writes)\n")

    def test_post_compaction_views_do_not_substitute_window_counters_for_session_totals(self):
        info = {"id": "ses_fixture", "tokens": {"input": 6000, "cache": {"read": 24000, "write": 0}}}
        usage = {"sessionID": "ses_fixture", "compactionCount": 3,
                 "window": {"measured": 5000, "compactionTrigger": 6000, "limit": 8000},
                 "cache": {"session": {"input": 3900, "cacheRead": 1000, "cacheWrite": 100}},
                 "steps": [{"prompt": 5000, "cacheRead": 1000, "primary": "compaction"}]}
        responses = {"session/ses_fixture": info,
                     "experimental/session/ses_fixture/context/usage?topItems=1&includeText=false": usage}
        for flags, expected in ((["--brief"], "window 20.0%"),
                                (["--brief", "--cache"], "Window uncached: 4,000; first 4,000 (compaction)")):
            output = io.StringIO()
            with (patch.dict(os.environ, OPENCODE_SESSION_ID="ses_fixture"),
                  patch("lean_context.get", side_effect=responses.__getitem__) as get, redirect_stdout(output)):
                self.assertEqual(main([*flags, "--totals"]), 0)
            self.assertCountEqual(get.call_args_list, [call(path) for path in responses])
            self.assertIn(expected, output.getvalue())
            self.assertIn("3 so far", output.getvalue())
            self.assertIn("Session prompt: 30,000 = 24,000 cache reads (80.0%) + 6,000 uncached", output.getvalue())

    def test_session_totals_reject_invalid_or_unrelated_counts_and_keep_the_available_view(self):
        zero = {"id": "ses_fixture", "tokens": {"input": 0, "cache": {"read": 0, "write": 0}}}
        window = {"steps": [{"prompt": 5400, "cacheRead": 4400}]}

        def run(info, usage):
            output = io.StringIO()
            with (patch.dict(os.environ, OPENCODE_SESSION_ID="ses_fixture"),
                  patch("lean_context.get", side_effect=lambda p: info if p.startswith("session/") else usage),
                  redirect_stdout(output)):
                code = main(["--cache", "--totals"])
            return code, output.getvalue()

        invalid = [None, [], {**zero, "id": "ses_PRIVATE"}, {"id": "ses_fixture", "tokens": {}}]
        for cache in (None, {"read": 7}, {"read": False, "write": 0},
                      {"read": 5, "write": -1}, {"read": "PRIVATE", "write": 0}):
            invalid.append({"id": "ses_fixture", "tokens": {"input": 42, "cache": cache}})
        for info in invalid:
            code, text = run(info, window)
            self.assertEqual(code, 1)
            self.assertIn("Window uncached: 1,000", text)
            self.assertIn("Session totals unavailable", text)
            self.assertNotIn("Session prompt:", text)
            self.assertNotIn("PRIVATE", text)
        code, text = run(zero, {**window, "sessionID": "ses_PRIVATE"})
        self.assertEqual(code, 1)
        self.assertIn("Context unavailable", text)
        self.assertNotIn("Window uncached", text)
        self.assertIn("Session prompt: 0 (cache read share unavailable)", text)

    def test_combined_view_uses_one_snapshot_and_separates_checkpoint_growth_and_gaps(self):
        usage = {
            "window": {"measured": 9600, "limit": 12000, "compactionTrigger": 9900},
            "steps": [
                {"primary": "compaction", "prompt": 8000, "cacheRead": 2000},
                {"primary": "shell", "prompt": 8300, "cacheRead": 1000},
                {"primary": "files", "prompt": 9000, "cacheRead": 8400},
                {"primary": "shell", "prompt": 9500, "cacheRead": 9000},
                {"primary": "PRIVATE", "label": "SECRET", "prompt": 9600, "cacheRead": 9500},
            ],
        }
        output = io.StringIO()
        with (patch.dict(os.environ, OPENCODE_SESSION_ID="ses_fixture"),
              patch("lean_context.get", return_value=usage) as get, redirect_stdout(output)):
            self.assertEqual(main(["--brief", "--cache"]), 0)
        get.assert_called_once_with("experimental/session/ses_fixture/context/usage?topItems=1&includeText=false")
        text = output.getvalue()
        self.assertIn("300 tokens to trigger", text)
        self.assertIn("would reach the trigger", text)
        self.assertIn("Window uncached: 14,500; first 6,000 (compaction)", text)
        self.assertIn("8,500 = 1,500 growth + 7,000 prior-size gap", text)
        self.assertIn("Peak gap: 7,000 at step 2 (shell), prompt 8,000 → 8,300, read 1,000; next read 8,400", text)
        self.assertIn("Growth by primary: shell 800, files 600, other 100", text)
        self.assertNotIn("PRIVATE", text)
        self.assertNotIn("SECRET", text)

    def test_gap_detail_uses_the_largest_paired_shortfall_and_counts_zero_as_a_read_value(self):
        steps = [
            {"prompt": 71025, "cacheRead": 70784},
            {"prompt": 71053, "cacheRead": 4864, "primary": "chat", "label": "PRIVATE"},
            {"prompt": 73374, "cacheRead": 71808},
            {"prompt": 142068, "cacheRead": 73472},
            {"prompt": 134197, "cacheRead": 4864, "primary": "chat"},
        ]
        for brief in (True, False):
            text = "\n".join(cache_breakdown(steps, brief=brief))
            self.assertIn("66,161 at step 2 (chat), prompt 71,025 → 71,053, read 4,864; next read 71,808", text)
            self.assertIn("shrink 129,333 (1 step)", text)
            self.assertNotIn("PRIVATE", text)
        steps = [{"prompt": 2048, "cacheRead": 0}, {"prompt": 2048, "cacheRead": 0, "primary": "PRIVATE"},
                 {"prompt": 2049, "cacheRead": 0}]
        text = "\n".join(cache_breakdown(steps, brief=True))
        self.assertIn("Peak gap: 2,048 at step 2, prompt 2,048 → 2,048, read 0; next read 0", text)
        self.assertNotIn("PRIVATE", text)
        for step in steps[1:]:
            step["cacheRead"] = 1
        text = "\n".join(cache_breakdown(steps, brief=True))
        self.assertIn("4,094 prior-size gap", text)
        self.assertNotIn("Peak gap", text)

    def test_gap_detail_never_looks_past_a_missing_or_noncomparable_next_step(self):
        steps = [{"prompt": 27000, "cacheRead": 26000, "seq": 4},
                 {"prompt": 27400, "cacheRead": 5000, "seq": 6}]
        next_step = {"prompt": 27500, "cacheRead": 26500, "seq": 8}
        for tail in ([], [None, next_step], [{**next_step, "primary": "compaction"}],
                     [{**next_step, "seq": 6}], [{**next_step, "delta": 101}],
                     [{**next_step, "prompt": 27100}], [{**next_step, "cacheRead": False}],
                     [{**next_step, "cacheRead": 28000}]):
            with self.subTest(tail=tail):
                text = "\n".join(cache_breakdown(steps + tail, brief=True))
                self.assertIn("Peak gap: 22,000 at step 2, prompt 27,000 → 27,400, read 5,000", text)
                self.assertNotIn("next read", text)

    def test_combined_view_bounds_categories_and_keeps_unpaired_costs_separate(self):
        steps = [{"prompt": 100, "cacheRead": 0}, {"prompt": 50, "cacheRead": 10}]
        for primary, size in (("chat", 80), ("shell", 60), ("files", 40), ("skills", 20), ([], 10)):
            previous = steps[-1]["prompt"]
            steps.append({"prompt": previous + size, "cacheRead": previous, "primary": primary})
        steps.append({"prompt": 500, "cacheRead": False})
        text = "\n".join(cache_breakdown(steps, brief=True))
        self.assertIn("Known uncached (missing steps: 1): 350; first 100; unpaired 40", text)
        self.assertIn("210 growth + 0 prior-size gap; 2 pairs excluded", text)
        self.assertIn("Growth by primary: chat 80, shell 60, files 40, other 30", text)
        self.assertNotIn("Growth by primary", str(cache_breakdown(steps[:2], brief=True)))

    def test_cache_view_counts_short_zero_read_followups_in_one_request(self):
        usage = {"steps": [
            {"prompt": 1261, "cacheRead": 0, "seq": 11},
            {"prompt": 1376, "cacheRead": 0, "cacheWrite": 256, "delta": 115,
             "seq": 37, "primary": "shell", "label": "PRIVATE"},
        ]}
        output = io.StringIO()
        with (patch.dict(os.environ, OPENCODE_SESSION_ID="ses_fixture"),
              patch("lean_context.get", return_value=usage) as get,
              patch("lean_context.load_profile", side_effect=AssertionError("unexpected config read")),
              redirect_stdout(output)):
            self.assertEqual(main(["--cache"]), 0)
        get.assert_called_once_with("experimental/session/ses_fixture/context/usage?topItems=1&includeText=false")
        text = output.getvalue()
        self.assertIn("Window uncached: 2,637; first 1,261", text)
        self.assertIn("0/1 follow-ups with reads", text)
        self.assertIn("1,376 = 115 growth + 1,261 prior-size gap", text)
        self.assertIn("gap 1,261 at step 2 (shell)", text)
        self.assertNotIn("PRIVATE", text)

    def test_cache_view_excludes_contradictory_splits_without_losing_valid_writes(self):
        first = {"prompt": 5000, "input": 1000, "cacheRead": 0, "cacheWrite": 4000}
        next_step = {"prompt": 5300, "input": 200, "cacheRead": 4800, "cacheWrite": 300}
        self.assertIn("Window uncached: 5,500; first 5,000", cache_breakdown([first, next_step]))
        for split in ({"cacheWrite": 501}, {"cacheWrite": -1}, {"cacheWrite": False},
                      {"input": 501}, {"input": 199, "cacheWrite": 300}, {"input": 201, "cacheWrite": 300}):
            with self.subTest(split=split):
                steps = [first, {"prompt": 5300, "cacheRead": 4800, **split}]
                lines = cache_breakdown(steps, brief=True)
                self.assertIn("Known uncached (missing steps: 1): 5,000; first 5,000", lines[0])
                self.assertIn("no comparable follow-ups", lines[-1])
                line, peak = recent_growth(steps, 5300)
                self.assertEqual(peak, 300)
                self.assertNotIn("uncached", line)

    def test_cache_view_credits_reads_above_previous_size_and_excludes_resets(self):
        steps = [
            {"prompt": 8000, "seq": 1},
            {"prompt": 14000, "cacheRead": 8500, "primary": "files", "seq": 2},
            {"prompt": 15000, "cacheRead": 12000, "primary": "PRIVATE", "seq": 7},
            {"prompt": 1200, "cacheRead": 0},
            {"prompt": 1600, "cacheRead": 0, "primary": "compaction"},
            {"prompt": 1700, "cacheRead": 1800},
            {"prompt": 1800, "cacheRead": False},
            {"prompt": 1900, "cacheRead": 500, "delta": 1, "seq": 10},
            {"prompt": 2000, "cacheRead": 500, "seq": 9},
            None,
            {"prompt": 2100, "cacheRead": 0},
            {"prompt": 2200, "cacheRead": 2200},
        ]
        text = " ".join(cache_breakdown(steps))
        self.assertIn("3/3 follow-ups with reads; 22,700 tokens read; 8 pairs excluded", text)
        self.assertIn("8,500 = 6,500 growth + 2,000 prior-size gap", text)
        self.assertIn("growth 5,500 at step 2 (files); gap 2,000 at step 3", text)
        self.assertNotIn("PRIVATE", text)
        self.assertIn("first unavailable", text)
        self.assertIn("no comparable follow-ups", " ".join(cache_breakdown(steps[:1])))
        self.assertEqual(recent_growth(steps[2:5], 1600), ("", 0))
        self.assertEqual(recent_growth(steps[7:9], 2000), ("", 0))

    def test_cache_window_counts_the_first_step_and_resets_without_charging_them_to_growth(self):
        steps = [
            {"primary": "compaction", "prompt": 70471, "cacheRead": 2304},
            {"prompt": 75679, "cacheRead": 70912},
            {"prompt": 5000, "cacheRead": 1000, "primary": "compaction"},
            {"prompt": 5300, "cacheRead": 4920},
        ]
        self.assertIn("Window uncached: 68,167; first 68,167 (compaction)", cache_breakdown(steps[:1])[0])
        text = "\n".join(cache_breakdown(steps))
        self.assertIn("Window uncached: 77,314; first 68,167 (compaction); unpaired 4,000", text)
        self.assertIn("5,147 = 5,067 growth + 80 prior-size gap", text)
        self.assertIn("1 pair excluded", text)
        del steps[0]["cacheRead"]
        partial = cache_breakdown(steps)[0]
        self.assertIn("Known uncached", partial)
        self.assertIn("9,147; first unavailable", partial)
        self.assertNotIn("Window uncached", partial)

    def test_cache_view_identifies_expensive_small_shrinks_even_when_every_step_reads_cache(self):
        steps = [
            {"seq": 10, "prompt": 132108, "cacheRead": 131840},
            {"seq": 18, "prompt": 123867, "cacheRead": 4864, "primary": "chat", "delta": -8241},
            {"seq": 25, "prompt": 182519, "cacheRead": 124928},
            {"seq": 33, "prompt": 174120, "cacheRead": 4864, "primary": "reasoning", "delta": -8399},
        ]
        for brief in (True, False):
            text = "\n".join(cache_breakdown(steps, brief=brief))
            self.assertIn("Window uncached: 346,118; first 268; unpaired 288,259", text)
            self.assertIn("shrink 288,259 (2 steps); peak 169,256 at step 4 (reasoning)", text)
            self.assertIn("prompt 182,519 → 174,120, read 4,864", text)
            self.assertIn("57,591 growth + 0 prior-size gap", text)
        self.assertEqual(recent_growth(steps, 174120), ("", 0))

    def test_shrink_followups_distinguish_peak_cost_from_the_worst_subsequent_gap(self):
        steps = [
            {"prompt": 118612, "cacheRead": 116856},
            {"prompt": 116751, "cacheRead": 0, "primary": "reasoning"},
            {"prompt": 123899, "cacheRead": 116748},
            {"prompt": 177808, "cacheRead": 123899},
            {"prompt": 167421, "cacheRead": 4864, "primary": "chat", "label": "PRIVATE"},
            {"prompt": 172318, "cacheRead": 167418},
        ]
        for brief in (True, False):
            text = "\n".join(cache_breakdown(steps, brief=brief))
            self.assertIn("shrink 279,308 (2 steps); peak 162,557 at step 5 (chat)", text)
            self.assertIn("prompt 177,808 → 167,421, read 4,864; next read 167,418", text)
            self.assertIn("After shrinks (≥2,048 uncached): 2/2 comparable; max gap 3 after step 2", text)
            self.assertIn("65,954 growth + 6 prior-size gap", text)
            self.assertNotIn("PRIVATE", text)

    def test_shrink_followups_require_adjacent_valid_counters_and_count_zero(self):
        head = [{"prompt": 6000, "cacheRead": 5000, "seq": 6},
                {"prompt": 5000, "cacheRead": 2952, "seq": 8, "delta": -1000}]
        next_step = {"prompt": 5500, "cacheRead": 5200, "seq": 10}
        for tail in ([], [None, next_step], [{**next_step, "primary": "compaction"}],
                     [{**next_step, "seq": 8}], [{**next_step, "delta": 501}],
                     [{**next_step, "prompt": 4800, "cacheRead": 4600}],
                     [{**next_step, "cacheRead": False}], [{**next_step, "cacheRead": 5501}]):
            with self.subTest(tail=tail):
                lines = cache_breakdown(head + tail)
                self.assertIn("After shrinks (≥2,048 uncached): 0/1 comparable", lines)
                self.assertNotIn("next read", "\n".join(lines))
        self.assertIn("After shrinks (≥2,048 uncached): 1/1 comparable; max gap 0", cache_breakdown(head + [next_step]))
        zero = cache_breakdown(head + [{**next_step, "cacheRead": 0}])
        self.assertIn("After shrinks (≥2,048 uncached): 1/1 comparable; max gap 5,000 after step 2", zero)
        self.assertIn("read 2,952; next read 0", "\n".join(zero))
        for change in ({"cacheRead": 2953}, {"primary": "compaction"}, {"delta": -999}, {"seq": 5}):
            text = "\n".join(cache_breakdown([head[0], {**head[1], **change}, next_step]))
            self.assertNotIn("After shrinks", text)
            self.assertNotIn("next read", text)

    def test_unpaired_input_distinguishes_checkpoint_from_inconsistent_and_missing_steps(self):
        steps = [
            {"prompt": 8000, "cacheRead": 6000},
            {"prompt": 5000, "cacheRead": 1000, "primary": "compaction", "seq": 4},
            {"prompt": 4800, "cacheRead": 100, "primary": "PRIVATE", "seq": 3, "label": "SECRET"},
            {"prompt": 4400, "cacheRead": 4200, "delta": -399},
            None,
            {"prompt": 3600, "cacheRead": 3500},
        ]
        text = "\n".join(cache_breakdown(steps))
        self.assertIn("Known uncached (missing steps: 1): 11,000", text)
        self.assertIn("other 5,000 (3 steps), compaction 4,000 (1 step)", text)
        self.assertIn("peak 4,700 at step 3, prompt 4,800, read 100", text)
        self.assertNotIn("shrink", text)
        self.assertNotIn("PRIVATE", text)
        self.assertNotIn("SECRET", text)
        self.assertNotIn("→", text)

    def test_brief_uses_one_text_free_request_and_warns_on_recent_peak(self):
        usage = {
            "window": {"measured": 8900, "limit": 12000, "compactionTrigger": 9500},
            "steps": [
                {"prompt": 5000, "cacheRead": 0},
                {"prompt": 8800, "cacheRead": 4500, "primary": "files", "label": "PRIVATE"},
                {"prompt": 8900, "cacheRead": 8750, "primary": "PRIVATE"},
            ],
            "prompt": {"system": [{"label": "PRIVATE"}]},
        }
        output = io.StringIO()
        with (patch.dict(os.environ, OPENCODE_SESSION_ID="ses_fixture", CONTEXT_BUDGET="invalid"),
              patch("lean_context.get", return_value=usage) as get,
              patch("lean_context.load_profile", side_effect=AssertionError("unexpected config read")),
              redirect_stdout(output)):
            self.assertEqual(main(["--brief"]), 0)
        get.assert_called_once_with("experimental/session/ses_fixture/context/usage?topItems=1&includeText=false")
        text = output.getvalue()
        self.assertIn("600 tokens to trigger", text)
        self.assertIn("+3,900 prompt tokens; peak +3,800 (files); 4,450 uncached input", text)
        self.assertIn("would reach the trigger", text)
        self.assertNotIn("PRIVATE", text)

    def test_growth_excludes_resets_stale_snapshots_and_unknown_cache_counts(self):
        steps = [{"prompt": 20000}, {"prompt": 5000}, {"prompt": 5200, "primary": "PRIVATE"}]
        line, peak = recent_growth(steps, 5200)
        self.assertEqual(peak, 200)
        self.assertIn("Recent 1 step:", line)
        self.assertNotIn("PRIVATE", line)
        self.assertNotIn("uncached", line)
        self.assertEqual(recent_growth(steps, 5000), ("", 0))
        self.assertEqual(recent_growth([*steps, {"prompt": 5800, "delta": 300}], 5800), ("", 0))
        steps = [{"prompt": n} for n in range(1, 13)]
        self.assertIn("Recent 8 steps: +8 prompt tokens", recent_growth(steps, 12)[0])
        lines, warnings = usage_report({"steps": steps, "estimatedTotal": 1500}, brief=True)
        self.assertNotIn("Recent", str(lines))
        self.assertEqual(warnings, [])

    def test_brief_requires_current_session_and_does_not_guess_from_a_failed_service(self):
        with (patch.dict(os.environ, OPENCODE_SESSION_ID=""), patch("lean_context.get") as get,
              redirect_stdout(io.StringIO())):
            self.assertEqual(main(["--brief"]), 1)
            get.assert_not_called()
            os.environ["OPENCODE_SESSION_ID"] = "ses_fixture"
            get.return_value = None
            self.assertEqual(main(["--brief"]), 1)
            get.assert_called_once()

    def test_cache_growth_cold_start_shrink_and_missing_counts(self):
        usage = {"cache": {"session": {"input": 19000, "cacheRead": 8000, "cacheWrite": 25}},
                 "steps": [{"prompt": p, "cacheRead": r, "label": "PRIVATE"}
                           for p, r in [(8000, 0), (17000, 8000), (6000, 0), (None, 0), (8000, 0)]]}
        text = " ".join(cache_diagnostics(usage))
        self.assertIn("19,025", text)
        self.assertIn("1/2 recent", text)
        self.assertIn("1 after shrink", text)
        self.assertNotIn("PRIVATE", text)
        usage["cache"]["session"]["cacheRead"] = 0
        self.assertIn("cannot be diagnosed", " ".join(cache_diagnostics(usage)))
        del usage["cache"]["session"]["cacheRead"]
        self.assertEqual(cache_diagnostics(usage), [])

    def test_full_report_rejects_false_gaps_at_checkpoints_and_broken_boundaries(self):
        usage = {"cache": {"session": {"input": 46956, "cacheRead": 31544, "cacheWrite": 0}},
                 "steps": [
                     {"prompt": 8000, "cacheRead": 7900, "seq": 9},
                     {"prompt": 9200, "cacheRead": 0, "seq": 56, "primary": "compaction"},
                     {"prompt": 10300, "cacheRead": 100, "seq": 56},
                     {"prompt": 12400, "cacheRead": 0, "seq": 97, "delta": 2000},
                     {"prompt": 12500, "cacheRead": 10000, "seq": 117, "delta": 100},
                     {"prompt": 12900, "cacheRead": 12544, "seq": 132},
                     {"prompt": 13200, "cacheRead": 1000, "seq": 167},
                 ]}
        lines = cache_diagnostics(usage)
        self.assertIn("1/3 recent long step pairs", lines[-1])
        self.assertIn("largest ~11,900 tokens", lines[-1])
        usage["steps"][3]["delta"] = 2100
        self.assertIn("2/4 recent long step pairs", cache_diagnostics(usage)[-1])

    def test_project_can_restore_adk_without_exposing_skill_contents(self):
        skills = [{"id": "google-agents-cli-eval", "description": "PRIVATE"}]
        rules = load_profile()["permissions"]
        agents = [{"id": "build", "mode": "primary", "permissions": rules}]
        self.assertNotIn("ADK descriptions", str(report([], skills, [], [], {}, 500, agents)))
        rules.append({"action": "skill", "resource": "google-agents-cli-*", "effect": "allow"})
        result = str(report([], skills, [], [], {}, 500, agents))
        self.assertIn("ADK descriptions: 7/7", result)
        self.assertIn("1 visible; later override", result)
        self.assertNotIn("PRIVATE", result)
        agents[0]["permissions"] = []
        self.assertIn("profile deny absent", str(report([], skills, [], [], {}, 500, agents)))
        unavailable = str(report([], skills, [], [], {}, 500, []))
        self.assertIn("Skill visibility: unavailable", unavailable)
        self.assertNotIn("ADK descriptions", unavailable)

    def test_profile_drift_is_field_specific_and_ignores_personal_commands(self):
        base = load_profile()
        personal = {"commands": {"PRIVATE": {"template": "secret text"}},
                    "agents": {"reviewer": {"steps": base["agents"]["reviewer"]["steps"]}}}
        layers = [{"info": base}, {"info": personal}]
        _, warnings = report(layers, [], [], [], {}, 800)
        self.assertFalse(any(w.startswith(("/", "reviewer:", "handoff-reader:")) for w in warnings))
        del base["commands"]["handoff"]
        personal["commands"]["check"] = {**base["commands"]["check"], "template": "secret text", "PRIVATE": 1}
        personal["agents"]["reviewer"] = {"steps": 3, "permissions": [
            {"action": "shell", "resource": "PRIVATE", "effect": "deny"},
        ]}
        personal["agents"]["handoff-reader"] = {"permissions": [
            {"action": "read", "resource": "PRIVATE", "effect": "allow"},
        ]}
        lines, warnings = report(layers, [], [], [], {}, 800)
        self.assertIn("/check: template, extra fields", warnings)
        self.assertIn("/handoff: missing", warnings)
        self.assertIn("reviewer: steps, permissions", warnings)
        self.assertIn("handoff-reader: permissions", warnings)
        self.assertNotIn("PRIVATE", str((lines, warnings)))
        self.assertNotIn("secret text", str((lines, warnings)))

    def test_budget_counts_loaded_guidance_once_and_excludes_tool_overhead(self):
        instruction = {"source": "core/instructions", "label": "AGENTS.md", "tokens": 140}
        system = [instruction, {"source": "core/skill-guidance", "tokens": 600},
                  {"source": "core/codemode", "tokens": 5000}]
        usage = {"window": {"measured": 8000, "limit": 12000},
                 "prompt": {"system": system, "tools": [{"tokens": 2345, "label": "DO_NOT_PRINT"},
                                                        {"tokens": 300, "text": "DO_NOT_PRINT"}]}}
        layer = {"info": {"commands": {"local": {"template": "DO_NOT_PRINT"}},
                          "instructions": [str(Path("AGENTS.md").absolute())]}}
        lines, warnings = report([layer, layer], [], [], [], usage, 800)
        self.assertIn("740 / 800", " ".join(lines))
        self.assertIn("system 5,740 (includes guidance), 2 tool schemas 2,645 tokens", " ".join(lines))
        self.assertNotIn("DO_NOT_PRINT", str((lines, warnings)))
        self.assertNotIn("context guidance exceeds budget", warnings)
        self.assertNotIn("duplicate instructions in model context", warnings)
        system.append(instruction)
        _, warnings = report([layer], [], [], [], usage, 800)
        self.assertIn("duplicate instructions in model context", warnings)
        self.assertIn("context guidance exceeds budget", warnings)

    def test_missing_session_is_not_reported_as_zero_usage(self):
        lines, warnings = report([], [], [], [{"status": {"status": "connected"}}], {}, 500)
        self.assertIn("unavailable", " ".join(lines))
        self.assertIn("Subagent defaults: unavailable", lines)
        self.assertIn("MCP enabled outside lean defaults", warnings)
        usage = {"window": {"measured": 0, "limit": 12000, "compactionTrigger": 9000},
                 "estimatedTotal": 5200}
        lines, _ = report([], [], [], [], usage, 500)
        self.assertIn("Context: ~5,200 tokens (estimate; no measured step)", lines)
        self.assertNotIn("tokens to trigger", str(lines))

    def test_followup_reads_separate_prompt_growth_from_a_cold_start(self):
        steps = [
            {"prompt": 4000, "cacheRead": 0},
            {"prompt": 4800, "cacheRead": 0},
            {"prompt": 12000, "cacheRead": 4864, "label": "PRIVATE"},
        ]
        lines, _ = report([], [], [], [], {"steps": steps}, 800)
        self.assertIn("Follow-ups with cache reads: 1/2; last read 4,864 tokens, prompt 4,800 → 12,000", lines)
        self.assertNotIn("PRIVATE", str(lines))
        for partial in (steps[:1], [steps[0], {"prompt": 5000}], [steps[0], {"prompt": 0, "cacheRead": 0}]):
            lines, _ = report([], [], [], [], {"steps": partial}, 800)
            self.assertNotIn("Follow-ups", str(lines))

    def test_effective_child_defaults_show_pins_and_inheritance(self):
        usage = {"window": {"model": {"providerID": "p", "id": "main", "variant": "max"}}}
        agents = [
            {"id": "build", "mode": "primary", "system": "PRIVATE"},
            {"id": "reviewer", "mode": "subagent", "hidden": True},
            {"id": "explore", "mode": "subagent",
             "model": {"providerID": "p", "id": "small", "variant": "low"}},
        ]
        lines, _ = report([], [], [], [], usage, 500, agents)
        self.assertIn("Model: p/main#max", lines)
        self.assertIn("Subagent defaults: explore=p/small#low, reviewer=parent", lines)
        self.assertNotIn("PRIVATE", str(lines))

    def test_long_skill_warnings_follow_default_agent_and_project_opt_in(self):
        skills = [{"id": name, "description": "x" * 801}
                  for name in ("orca-cli", "orca-computer-use", "orchestration", "other")]
        rules = load_profile()["permissions"]
        agents = [{"id": "build", "mode": "primary", "permissions": rules},
                  {"id": "custom", "mode": "primary", "permissions": [
                      *rules, {"action": "skill", "resource": "orca-*", "effect": "ask"}]}]
        lines, warnings = report([], skills, [], [], {}, 800, agents)
        self.assertIn("Skills: 4 registered", " ".join(lines))
        self.assertIn("skill description >800 chars: other", warnings)
        _, warnings = report([{"info": {"default_agent": "custom"}}], skills, [], [], {}, 800, agents)
        self.assertIn("skill description >800 chars: orca-cli, orca-computer-use, other", warnings)

    def test_pressure_uses_trigger_and_never_prints_bucket_items(self):
        usage = {
            "window": {"measured": 8500, "limit": 12000, "compactionTrigger": 9000},
            "cache": {"last": {"input": 0, "cacheRead": 0, "cacheWrite": 0},
                      "session": {"input": 30, "cacheRead": 60, "cacheWrite": 10}},
            "buckets": [{"id": "chat", "tokens": 400, "items": [{"label": "PRIVATE"}]},
                        {"id": "PRIVATE", "tokens": 10000}, {"id": "shell", "tokens": 7200}],
        }
        lines, _ = report([], [], [], [], usage, 800)
        self.assertIn("Compaction: 500 tokens to trigger (9,000)", lines)
        self.assertIn("Cache read share: last unavailable, window 60.0%", lines)
        self.assertIn("Window input excluding cache reads: 40 (includes 10 cache writes)", lines)
        self.assertIn("Largest context estimates: shell 7,200, chat 400", lines)
        self.assertNotIn("PRIVATE", str(lines))
        usage["window"]["measured"] = 9100
        _, warnings = report([], [], [], [], usage, 800)
        self.assertIn("last measured step reached the compaction trigger", warnings)
