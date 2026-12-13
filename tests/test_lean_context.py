from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from lean_context import cache_diagnostics, report
from render_lean_v2 import render


class ContextTests(unittest.TestCase):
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

    def test_project_can_restore_adk_without_exposing_skill_contents(self):
        skills = [{"id": "google-agents-cli-eval", "description": "PRIVATE"}]
        rules = render()["permissions"]
        agents = [{"id": "build", "mode": "primary", "permissions": rules}]
        self.assertNotIn("ADK descriptions", str(report([], skills, [], [], {}, 500, agents)))
        rules.append({"action": "skill", "resource": "google-agents-cli-*", "effect": "allow"})
        result = str(report([], skills, [], [], {}, 500, agents))
        self.assertIn("ADK descriptions: 7/7", result)
        self.assertNotIn("PRIVATE", result)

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
        rules = render()["permissions"]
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
        self.assertIn("Cache read share: last unavailable, session 60.0%", lines)
        self.assertIn("Largest context estimates: shell 7,200, chat 400", lines)
        self.assertNotIn("PRIVATE", str(lines))
        usage["window"]["measured"] = 9100
        _, warnings = report([], [], [], [], usage, 800)
        self.assertIn("last measured step reached the compaction trigger", warnings)
