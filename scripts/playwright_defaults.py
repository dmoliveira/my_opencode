#!/usr/bin/env python3
"""Pinned Playwright CLI metadata and isolated npm environment."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

PLAYWRIGHT_CLI_PACKAGE_NAME = "@playwright/cli"
PLAYWRIGHT_CLI_VERSION = "0.1.17"
PLAYWRIGHT_CLI_PACKAGE_SPEC = (
    f"{PLAYWRIGHT_CLI_PACKAGE_NAME}@{PLAYWRIGHT_CLI_VERSION}"
)
PLAYWRIGHT_CLI_LICENSE = "Apache-2.0"
PLAYWRIGHT_CLI_INTEGRITY = (
    "sha512-VBw6y3p8eqOqmjKg07IkWSPGKJkpIhMRNDFI6DOYsDD6fAfcI1XYEWMLWyhSZQ0B/"
    "Oc2KN49eq4XqE64PUPHBg=="
)
PLAYWRIGHT_CLI_SHASUM = "abfd43bec9e9fca2628ba98f7061a81cde7ec6bb"
PLAYWRIGHT_CLI_SOURCE_REVISION = "v0.1.17"
PLAYWRIGHT_CLI_SOURCE_URL = (
    "https://github.com/microsoft/playwright-cli/releases/tag/v0.1.17"
)
PLAYWRIGHT_CLI_NODE_RANGE = ">=18"
PLAYWRIGHT_CLI_MIN_NODE_MAJOR = 18
PLAYWRIGHT_CLI_REGISTRY = "https://registry.npmjs.org/"
PLAYWRIGHT_CLI_COMMAND = ("npx", "--yes", PLAYWRIGHT_CLI_PACKAGE_SPEC)
PLAYWRIGHT_CLI_VERSION_COMMAND = (*PLAYWRIGHT_CLI_COMMAND, "--version")
PLAYWRIGHT_CLI_VERSION_OUTPUT = PLAYWRIGHT_CLI_VERSION
PLAYWRIGHT_CLI_METADATA_FIELDS = (
    "version",
    "license",
    "engines.node",
    "dist.integrity",
    "dist.shasum",
    "scripts",
)
PLAYWRIGHT_CLI_LIFECYCLE_SCRIPTS = (
    "preinstall",
    "install",
    "postinstall",
    "prepublish",
    "prepare",
)


def _nested_value(payload: Mapping[str, Any], key: str) -> Any:
    if key in payload:
        return payload.get(key)
    current: Any = payload
    for part in key.split("."):
        if not isinstance(current, Mapping):
            return None
        current = current.get(part)
    return current


def inspect_playwright_cli_metadata(payload: object) -> dict[str, Any]:
    """Return a safe exact-package provenance comparison."""
    metadata = payload if isinstance(payload, Mapping) else {}
    scripts = metadata.get("scripts")
    script_map = scripts if isinstance(scripts, Mapping) else {}
    lifecycle_scripts = sorted(
        name for name in PLAYWRIGHT_CLI_LIFECYCLE_SCRIPTS if script_map.get(name)
    )
    observed = {
        "version": metadata.get("version"),
        "license": metadata.get("license"),
        "node_range": _nested_value(metadata, "engines.node"),
        "integrity": _nested_value(metadata, "dist.integrity"),
        "shasum": _nested_value(metadata, "dist.shasum"),
        "lifecycle_scripts": lifecycle_scripts,
    }
    expected = {
        "version": PLAYWRIGHT_CLI_VERSION,
        "license": PLAYWRIGHT_CLI_LICENSE,
        "node_range": PLAYWRIGHT_CLI_NODE_RANGE,
        "integrity": PLAYWRIGHT_CLI_INTEGRITY,
        "shasum": PLAYWRIGHT_CLI_SHASUM,
        "lifecycle_scripts": [],
    }
    mismatches = [
        key for key, expected_value in expected.items() if observed[key] != expected_value
    ]
    return {
        "package_spec": PLAYWRIGHT_CLI_PACKAGE_SPEC,
        "source_revision": PLAYWRIGHT_CLI_SOURCE_REVISION,
        "source_url": PLAYWRIGHT_CLI_SOURCE_URL,
        "expected": expected,
        "observed": observed,
        "mismatches": mismatches,
        "verified": not mismatches,
    }


def playwright_cli_npm_environment(
    sandbox: Path,
    source_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build the minimal npm/npx environment for verified CLI execution."""
    source = source_env if source_env is not None else os.environ
    env = {
        key: value
        for key in ("LANG", "LC_ALL", "PATH")
        if (value := source.get(key))
    }
    env.update(
        {
            "HOME": str(sandbox / "home"),
            "TMPDIR": str(sandbox / "tmp"),
            "XDG_CACHE_HOME": str(sandbox / "xdg-cache"),
            "XDG_CONFIG_HOME": str(sandbox / "xdg-config"),
            "CI": "true",
            "NO_COLOR": "1",
            "npm_config_cache": str(sandbox / "npm-cache"),
            "npm_config_userconfig": str(sandbox / "user.npmrc"),
            "npm_config_globalconfig": str(sandbox / "global.npmrc"),
            "npm_config_prefix": str(sandbox / "npm-prefix"),
            "npm_config_registry": PLAYWRIGHT_CLI_REGISTRY,
            "npm_config_ignore_scripts": "true",
            "npm_config_yes": "true",
            "npm_config_audit": "false",
            "npm_config_fund": "false",
            "npm_config_update_notifier": "false",
            "npm_config_package_lock": "false",
            "PWTEST_SOCKETS_DIR": str(sandbox / "s"),
        }
    )
    return env
