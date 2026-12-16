from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from playwright_defaults import PLAYWRIGHT_MCP_COMMAND
from render_lean_v2 import render


class ManagedRuntimePolicyTest(unittest.TestCase):
    def test_native_profile_preserves_catalog_without_enabling_integrations(self) -> None:
        profile = render()
        self.assertEqual(profile, self._config())
        self.assertFalse(profile.keys() & {"plugin", "command", "agent", "permission", "provider", "small_model", "autoupdate"})
        for name, provider in profile["providers"].items():
            self.assertFalse(provider.keys() & {"npm", "options"})
            if name.startswith("portkey-"):
                self.assertEqual(provider["settings"]["apiKey"], "{env:PORTKEY_API_KEY}")
                self.assertEqual(provider["headers"]["x-portkey-api-key"], "{env:PORTKEY_API_KEY}")
        self.assertTrue(all(s["disabled"] for s in profile["mcp"]["servers"].values()))
        self.assertFalse(profile.get("plugins"))
        self.assertEqual(set(profile["commands"]), {"review", "handoff", "check", "pickup"})
        self.assertTrue(all("!`" not in c["template"] for c in profile["commands"].values()))
        self.assertEqual([k for k, v in profile["commands"].items() if v["subagent"]], ["review"])
        reader = profile["agents"]["handoff-reader"]
        self.assertEqual(reader["mode"], "primary")
        self.assertTrue(reader["hidden"])
        self.assertNotEqual(profile["default_agent"], "handoff-reader")
        self.assertEqual(reader["permissions"], [{"action": "*", "resource": "*", "effect": "deny"}])
        self.assertTrue(profile["agents"]["reviewer"]["hidden"])
        for rule in profile["agents"]["reviewer"]["permissions"]:
            if rule["effect"] == "allow":
                self.assertIn(rule["action"], {"read", "shell"})
                if rule["action"] == "shell":
                    self.assertIn(rule["resource"], {
                        "~/.local/bin/opencode-review" + suffix
                        for suffix in ("", " staged", " branch", " selected")
                    })

    def _config(self) -> dict:
        return json.loads((REPO_ROOT / "opencode.json").read_text(encoding="utf-8"))

    def test_native_cache_breakpoints_only_cover_claude_routes(self) -> None:
        providers = render()["providers"]
        for name, provider in providers.items():
            for model_id, model in provider["models"].items():
                with self.subTest(provider=name, model=model_id):
                    compatibility = {**provider.get("compatibility", {}), **model.get("compatibility", {})}
                    expected = "anthropic" if "anthropic.claude-" in model_id else None
                    self.assertEqual(expected, compatibility.get("cacheFormat"))

    def test_autoupdate_requires_operator_notification(self) -> None:
        self.assertEqual("notify", self._config()["update"])

    def test_managed_mcps_have_expected_defaults_and_playwright_is_exact_pinned(self) -> None:
        mcp = self._config()["mcp"]["servers"]
        hosted = {"context7", "gh_grep", "exa_search", "github", "miro"}
        self.assertEqual(hosted | {"playwright", "google-drive"}, set(mcp))
        for name in hosted:
            with self.subTest(name=name):
                self.assertEqual("remote", mcp[name]["type"])
                self.assertIs(mcp[name]["disabled"], True)

        miro = mcp["miro"]
        self.assertEqual("remote", miro["type"])
        self.assertEqual("https://mcp.miro.com/", miro["url"])
        self.assertIs(miro["disabled"], True)

        google_drive = mcp["google-drive"]
        self.assertEqual("remote", google_drive["type"])
        self.assertEqual("https://drivemcp.googleapis.com/mcp/v1", google_drive["url"])
        self.assertIs(google_drive["disabled"], True)

        playwright = mcp["playwright"]
        self.assertEqual("local", playwright["type"])
        self.assertIs(playwright["disabled"], True)
        self.assertEqual(list(PLAYWRIGHT_MCP_COMMAND), playwright["command"])

    def test_no_automatic_specialist_or_command_pack_discovery(self) -> None:
        config = self._config()
        for key in ("skills", "plugins"):
            self.assertFalse(config.get(key), key)
        for folder in ("agents", "commands", "plugins", "skills"):
            self.assertFalse(any((REPO_ROOT / ".opencode" / folder).rglob("*.*")), folder)


if __name__ == "__main__":
    unittest.main()
