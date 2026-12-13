from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from lean_context import report
from render_lean_v2 import render


class ContextTests(unittest.TestCase):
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
