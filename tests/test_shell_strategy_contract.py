from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_PATH = REPO_ROOT / "instructions" / "shell_strategy.md"
CONFIG_PATH = REPO_ROOT / "opencode.json"

FORBIDDEN_PATTERNS = {
    "ssh host-key bypass": re.compile(r"StrictHostKeyChecking\s*=\s*no", re.IGNORECASE),
    "known-hosts bypass": re.compile(
        r"UserKnownHostsFile\s*=\s*/dev/null", re.IGNORECASE
    ),
    "TLS bypass flag": re.compile(r"(?:curl|wget)[^\n`]*(?:--insecure|\s-k(?:\s|$))"),
    "wget certificate bypass": re.compile(r"wget[^\n`]*--no-check-certificate"),
    "Git TLS bypass": re.compile(
        r"(?:http\.sslVerify\s*=\s*false|GIT_SSL_NO_VERIFY\s*=\s*(?:1|true))",
        re.IGNORECASE,
    ),
    "Node TLS bypass": re.compile(r"NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*0"),
    "password stdin": re.compile(
        r"(?:echo|printf)[^\n|]*(?:password|token)[^\n|]*\|", re.IGNORECASE
    ),
    "sudo password stdin": re.compile(r"sudo\s+-S(?:\s|$)"),
    "unbounded yes pipe": re.compile(r"^\s*`?yes\s*\|", re.MULTILINE),
    "unconditional force mandate": re.compile(
        r"always[^\n]*(?:yes|force)[^\n]*flags?", re.IGNORECASE
    ),
    "global auto-set claim": re.compile(r"Environment Variables \(Auto-Set\)"),
    "absolute hang claim": re.compile(
        r"will always hang|will hang indefinitely", re.IGNORECASE
    ),
    "precedence inversion": re.compile(r"rules in this file override", re.IGNORECASE),
}


def validate_strategy(text: str) -> list[str]:
    errors: list[str] = []
    encoded = text.encode("utf-8")

    if len(encoded) > 800:
        errors.append(f"UTF-8 budget exceeded: {len(encoded)}")
    for rule in ("GIT_TERMINAL_PROMPT=0", "TLS", "SSH host-key checks", "bounded timeouts", "secrets"):
        if rule not in text:
            errors.append(f"missing safety guidance: {rule}")
    for label, pattern in FORBIDDEN_PATTERNS.items():
        if pattern.search(text):
            errors.append(f"forbidden guidance present: {label}")
    return errors


class ShellStrategyContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.strategy = STRATEGY_PATH.read_text(encoding="utf-8")

    def test_config_uses_the_canonical_instruction_inventory(self) -> None:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(
            ["{env:HOME}/.config/opencode/lean-shell.md"],
            config["instructions"],
        )
        native = json.loads((REPO_ROOT / "profiles/lean-v2.json").read_text(encoding="utf-8"))
        self.assertEqual(config["instructions"], native["instructions"])

    def test_canonical_strategy_satisfies_static_contract(self) -> None:
        self.assertEqual([], validate_strategy(self.strategy))

    def test_inserting_each_forbidden_example_is_rejected(self) -> None:
        examples = {
            "ssh host-key bypass": "ssh -o StrictHostKeyChecking=no host",
            "known-hosts bypass": "ssh -o UserKnownHostsFile=/dev/null host",
            "TLS bypass flag": "curl --insecure https://example.invalid",
            "wget certificate bypass": "wget --no-check-certificate https://example.invalid",
            "Git TLS bypass": "git -c http.sslVerify=false fetch",
            "Node TLS bypass": "NODE_TLS_REJECT_UNAUTHORIZED=0 npm install",
            "password stdin": 'echo "password" | command',
            "sudo password stdin": "sudo -S command",
            "unbounded yes pipe": "yes | ./installer",
            "unconditional force mandate": "Always supply yes or force flags.",
            "global auto-set claim": "## Environment Variables (Auto-Set)",
            "absolute hang claim": "These commands will always hang.",
            "precedence inversion": "Rules in this file override other documentation.",
        }
        self.assertEqual(set(FORBIDDEN_PATTERNS), set(examples))
        for label, example in examples.items():
            with self.subTest(label=label):
                errors = validate_strategy(f"{self.strategy}{example}\n")
                self.assertIn(f"forbidden guidance present: {label}", errors)


if __name__ == "__main__":
    unittest.main()
