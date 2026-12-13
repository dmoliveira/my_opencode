#!/usr/bin/env python3
"""Print the native V2 profile using this repository's provider and MCP catalog."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render() -> dict:
    profile = json.loads((ROOT / "profiles/lean-v2.json").read_text(encoding="utf-8"))
    source = json.loads((ROOT / "opencode.json").read_text(encoding="utf-8"))
    profile["agents"]["title"] = {"model": source["small_model"]}
    servers = source["mcp"]
    for server in servers.values():
        server.pop("enabled", None)
        server["disabled"] = True
    profile["mcp"] = {"servers": servers}

    # Keep the catalog in one place. Do not expand environment references.
    providers = source["provider"]
    for provider_id, provider in providers.items():
        # V2 can't infer Claude's cache breakpoints through the OpenAI-compatible
        # proxy. Portkey's response cache alone only matches whole requests.
        if provider_id == "portkey-claude":
            provider.setdefault("compatibility", {}).setdefault("cacheFormat", "anthropic")
        if "npm" in provider:
            provider["package"] = "aisdk:" + provider.pop("npm")
        if "options" in provider:
            settings = provider.pop("options")
            if "headers" in settings:
                provider["headers"] = settings.pop("headers")
            provider["settings"] = settings
        for model in provider["models"].values():
            model.pop("reasoning", None)  # Unsupported legacy capability flag.
            if "variants" in model:
                model["variants"] = [
                    {"id": name, "settings": settings}
                    for name, settings in model["variants"].items()
                ]
    profile["providers"] = providers
    return profile


if __name__ == "__main__":
    print(json.dumps(render(), indent=2, ensure_ascii=False))
