"""On-demand OpenCode V2 context and configuration diagnostics. No prompt or tool bodies."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatchcase
from itertools import pairwise
from pathlib import Path
from urllib.parse import quote, urlencode

from check_integrations import check_shared

ROOT = Path(__file__).resolve().parents[1]
BUCKETS = {
    "codemode", "files", "shell", "agents", "media", "compaction", "notices", "skills",
    "agents_global", "agents_local", "mcp", "cm_catalog", "baseline", "reasoning", "chat",
}
LARGE_GAP = 2048


def load_profile() -> dict:
    return json.loads((ROOT / "opencode.json").read_text(encoding="utf-8"))


def get(path: str):
    try:
        result = subprocess.run(
            ["opencode", "api", "get", "/api/" + path], cwd=ROOT, timeout=10,
            capture_output=True, check=True, stdin=subprocess.DEVNULL,
        )
        data = json.loads(result.stdout)
        return data.get("data", data) if isinstance(data, dict) else data
    except (OSError, subprocess.SubprocessError, ValueError):
        # Errors may contain credentials or command bodies.
        return None


def label(value: str) -> str:
    return value if re.fullmatch(r"[\w@./+#:-]{1,90}", value) else "(custom)"


def model_label(model: dict) -> str:
    variant = "#" + model["variant"] if model.get("variant") else ""
    return label(model["providerID"] + "/" + model["id"] + variant)


def cache_share(counts: dict) -> str:
    fields = [counts.get(key) for key in ("input", "cacheRead", "cacheWrite")]
    if not all(type(n) is int and n >= 0 for n in fields) or not sum(fields):
        return "unavailable"
    return f"{fields[1] / sum(fields):.1%}"


def session_totals(info: dict | None, session: str) -> str | None:
    """Use only the requested session's cumulative prompt counters, never its title or metadata."""
    if not isinstance(info, dict) or info.get("id") != session:
        return None
    tokens = info.get("tokens")
    if not isinstance(tokens, dict) or not isinstance(tokens.get("cache"), dict):
        return None
    uncached, read, write = tokens.get("input"), tokens["cache"].get("read"), tokens["cache"].get("write")
    if not all(type(n) is int and n >= 0 for n in (uncached, read, write)):
        return None
    uncached += write
    prompt = uncached + read
    if not prompt:
        return "Session prompt: 0 (cache read share unavailable)"
    return (f"Session prompt: {prompt:,} = {read:,} cache reads ({read / prompt:.1%})"
            f" + {uncached:,} uncached (includes {write:,} writes)")


def step_read(step: dict) -> int | None:
    """A reported zero is meaningful; an absent or contradictory counter is not."""
    if not isinstance(step, dict):
        return None
    prompt, read = step.get("prompt"), step.get("cacheRead")
    if type(prompt) is not int or prompt <= 0 or type(read) is not int or not 0 <= read <= prompt:
        return None
    # The non-read part includes cache writes. Older snapshots may omit the split.
    uncached = prompt - read
    for key in ("input", "cacheWrite"):
        if key in step and (type(step[key]) is not int or not 0 <= step[key] <= uncached):
            return None
    if "input" in step and "cacheWrite" in step and step["input"] + step["cacheWrite"] != uncached:
        return None
    return read


def cache_followups(steps: list[dict]) -> str | None:
    # The first request may be cold. On later requests a large tool result
    # can lower the read share even if the entire prior prompt was reused.
    if not isinstance(steps, list) or len(steps) < 2:
        return None
    if any(step_read(step) is None for step in steps):
        return None
    hits = sum(step["cacheRead"] > 0 for step in steps[1:])
    previous, last = steps[-2:]
    return (f"Follow-ups with cache reads: {hits}/{len(steps) - 1}; "
            f"last read {last['cacheRead']:,} tokens, prompt {previous['prompt']:,} → {last['prompt']:,}")


def cache_diagnostics(usage: dict) -> list[str]:
    """Separate prompt growth from possible loss of a previously warm prefix."""
    counts = (usage.get("cache") or {}).get("session") or {}
    if cache_share(counts) == "unavailable":
        return []
    non_reads = counts["input"] + counts["cacheWrite"]
    lines = [f"Window input excluding cache reads: {non_reads:,} (includes {counts['cacheWrite']:,} cache writes)"]
    if not counts["cacheRead"]:
        return lines + ["No cache reads reported; reuse cannot be diagnosed."]
    pairs = drops = shrank = largest = 0
    for before, after in pairwise(usage.get("steps") or []):
        read = step_read(after)
        if read is None or step_read(before) is None or prompt_change(before, after) is None:
            continue
        # Keep verified shrinks in this overlap estimate. Checkpoints and
        # discontinuities cannot establish a comparison with the prior step.
        overlap = min(before["prompt"], after["prompt"])
        if overlap < 4096:
            continue
        pairs += 1
        gap = overlap - read
        if gap >= LARGE_GAP and read * 4 < overlap * 3:
            drops += 1
            shrank += after["prompt"] < before["prompt"] * 0.8
            largest = max(largest, gap)
    if pairs:
        lines.append(f"Possible reuse gaps: {drops}/{pairs} recent long step pairs"
                     + (f" (largest ~{largest:,} tokens; {shrank} after shrink)" if drops else ""))
    return lines


def prompt_change(before: dict, after: dict) -> int | None:
    """Validate adjacent counters before interpreting either direction of change."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return None
    previous, current = before.get("prompt"), after.get("prompt")
    if (type(previous) is not int or type(current) is not int or min(previous, current) <= 0
            or after.get("primary") == "compaction"):
        return None
    # Sequence numbers count events, not model calls. Jumps are normal.
    if ("seq" in before and "seq" in after and
            (type(before["seq"]) is not int or type(after["seq"]) is not int or after["seq"] <= before["seq"])):
        return None
    delta = after.get("delta", current - previous)
    return delta if type(delta) is int and delta == current - previous else None


def gap_context(steps: list[dict], index: int, *, include_next: bool = True) -> str:
    """Describe the measured pair and at most its immediate, comparable successor."""
    before, step = steps[index - 1], steps[index]
    text = f", prompt {before['prompt']:,} → {step['prompt']:,}, read {step['cacheRead']:,}"
    if include_next and index + 1 < len(steps):
        following = steps[index + 1]
        delta = prompt_change(step, following)
        read = step_read(following)
        if delta is not None and delta >= 0 and read is not None:
            text += f"; next read {read:,}"
    return text


def cache_breakdown(steps: list[dict], *, brief: bool = False) -> list[str]:
    """Account for non-read input without assuming the previous prefix was cacheable."""
    if not isinstance(steps, list):
        raise TypeError
    first = None
    unknown = 0
    unpaired: Counter[str] = Counter()
    occurrences: Counter[str] = Counter()
    peak_unpaired = (0, "")
    costly_shrinks = comparable = 0
    last_costly_shrink = None
    worst_after_shrink = (0, 0)
    pairs = hits = reads = growth = gap = 0
    peak_growth = peak_gap = (0, "")
    gap_index = 0
    by_primary: Counter[str] = Counter()
    for index, after in enumerate(steps):
        read = step_read(after)
        if read is None:
            unknown += 1
            continue
        prompt = after["prompt"]
        uncached = prompt - read
        if not index:
            # The first measured step can be a large post-compaction request.
            # Its cost is known even though there is no prior prompt to compare.
            first = uncached
            continue
        primary = after.get("primary")
        if not isinstance(primary, str) or primary not in BUCKETS:
            primary = None
        where = f"step {index + 1}" + (f" ({primary})" if primary else "")
        delta = prompt_change(steps[index - 1], after)
        if delta is None or delta < 0:
            # A primary label describes the step, not why a prefix changed.
            kind = "compaction" if primary == "compaction" else "other"
            if delta is not None:
                kind = "shrink"
                if uncached >= LARGE_GAP:
                    costly_shrinks += 1
                    last_costly_shrink = index
            unpaired[kind] += uncached
            occurrences[kind] += 1
            if uncached > peak_unpaired[0]:
                detail = (gap_context(steps, index, include_next=uncached >= LARGE_GAP)
                          if delta is not None else f", prompt {prompt:,}, read {read:,}")
                peak_unpaired = uncached, where + detail
            continue
        pairs += 1
        hits += read > 0
        reads += read
        # Reads can exceed the prior prompt (e.g. cached assistant output).
        # Count each non-read token exactly once, including cache writes.
        added = min(delta, uncached)
        shortfall = uncached - added
        growth += added
        gap += shortfall
        # Only the immediate, validated pair counts. Its gap is already in the total.
        if index - 1 == last_costly_shrink:
            comparable += 1
            if shortfall > worst_after_shrink[0]:
                worst_after_shrink = shortfall, index  # Previous step, one-based.
        if shortfall > peak_gap[0]:
            peak_gap = shortfall, where
            gap_index = index
        if brief:
            # A step can mix tools. Group only its uncached growth, never a
            # prior-size gap or the first request after a checkpoint.
            if primary and added:
                by_primary[primary] += added
            continue
        if added > peak_growth[0]:
            peak_growth = added, where
    excluded = max(len(steps) - 1, 0) - pairs
    omitted = f"{excluded} pair{'s' if excluded != 1 else ''} excluded"
    lines = []
    if steps:
        start = "unavailable" if first is None else f"{first:,}"
        if isinstance(steps[0], dict) and steps[0].get("primary") == "compaction":
            start += " (compaction)"
        total = (first or 0) + growth + gap + unpaired.total()
        label = f"Known uncached (missing steps: {unknown})" if unknown else "Window uncached"
        extra = f"; unpaired {unpaired.total():,}" if excluded else ""
        lines.append(f"{label}: {total:,}; first {start}{extra}")
    if unpaired:
        groups = [f"{kind} {amount:,} ({occurrences[kind]} step{'s' if occurrences[kind] != 1 else ''})"
                  for kind, amount in unpaired.most_common()]
        amount, where = peak_unpaired
        peak = f"; peak {amount:,} at {where}" if amount else ""
        lines.append("Unpaired input: " + ", ".join(groups) + peak)
    if costly_shrinks:
        summary = f"After shrinks (≥{LARGE_GAP:,} uncached): {comparable}/{costly_shrinks} comparable"
        if comparable:
            amount, step = worst_after_shrink
            summary += f"; max gap {amount:,}" + (f" after step {step}" if amount else "")
        lines.append(summary)
    if not pairs:
        return [*lines, f"Cache: no comparable follow-ups; {omitted}."]
    split = f"Follow-ups: {growth + gap:,} = {growth:,} growth + {gap:,} prior-size gap"
    if peak_gap[0] >= LARGE_GAP:
        peak_gap = peak_gap[0], peak_gap[1] + gap_context(steps, gap_index)
    if brief:
        lines.append(split + (f"; {omitted}" if excluded else ""))
        if peak_gap[0] >= LARGE_GAP:
            lines.append(f"Peak gap: {peak_gap[0]:,} at {peak_gap[1]}")
        if growth:
            top = by_primary.most_common(3)
            groups = [f"{name} {amount:,}" for name, amount in top]
            if rest := growth - sum(amount for _, amount in top):
                groups.append(f"other {rest:,}")
            lines.append("Growth by primary: " + ", ".join(groups))
        return lines
    lines.append(f"Cache: {hits}/{pairs} follow-ups with reads; {reads:,} tokens read; {omitted}")
    lines.append(split)
    peaks = [f"{name} {amount:,} at {where}" for name, (amount, where)
             in (("growth", peak_growth), ("gap", peak_gap)) if amount]
    if peaks:
        lines.append("Peaks: " + "; ".join(peaks))
    return lines


def recent_growth(steps: list[dict], measured: int) -> tuple[str, int]:
    """Measure up to eight adjacent prompt increases ending at the current window."""
    recent = steps[-9:]
    growth = peak = non_reads = pairs = 0
    category = ""
    complete_cache = True
    for after, before in pairwise(reversed(recent)):
        delta = prompt_change(before, after)
        if delta is None or delta < 0 or after["prompt"] != measured:
            break
        measured = before["prompt"]
        pairs += 1
        growth += delta
        if delta > peak:
            peak = delta
            primary = after.get("primary")
            category = f" ({primary})" if isinstance(primary, str) and primary in BUCKETS else ""
        read = step_read(after)
        if read is not None:
            non_reads += after["prompt"] - read
        else:
            complete_cache = False
    if not pairs:
        return "", 0
    cost = f"; {non_reads:,} uncached input" if complete_cache else ""
    return (f"Recent {pairs} step{'s' if pairs != 1 else ''}: +{growth:,} prompt tokens; "
            f"peak +{peak:,}{category}{cost}"), peak


def pressure_report(usage: dict) -> tuple[list[str], list[str]]:
    lines, warnings = [], []
    window = usage.get("window") or {}
    # A fresh or just-compacted window can have an estimate before its first measurement.
    measured, limit = window.get("measured"), window.get("limit")
    if type(measured) is int and measured > 0 and type(limit) is int and limit > 0:
        lines.append(f"Context: {measured:,} / {limit:,} tokens (last measured step)")
        growth, peak = recent_growth(usage.get("steps") or [], measured)
        trigger = window.get("compactionTrigger")
        if type(trigger) is int and trigger > 0:
            room = trigger - measured
            count = usage.get("compactionCount")
            history = f"; {count:,} so far" if type(count) is int and count > 0 else ""
            lines.append(f"Compaction: {max(0, room):,} tokens to trigger ({trigger:,}){history}")
            if room <= 0:
                warnings.append("last measured step reached the compaction trigger")
            elif peak >= room:
                warnings.append("another step like the recent peak would reach the trigger; narrow reads or /handoff")
        if growth:
            lines.append(growth)
    elif type(usage.get("estimatedTotal")) is int and usage["estimatedTotal"] > 0:
        lines.append(f"Context: ~{usage['estimatedTotal']:,} tokens (estimate; no measured step)")
    else:
        lines.append("Context: unavailable (no measured session)")
    return lines, warnings


def usage_report(usage: dict, *, brief: bool = False) -> tuple[list[str], list[str]]:
    lines, warnings = pressure_report(usage)
    cache = usage.get("cache") or {}
    if cache:
        # context/usage covers the active epoch, even for the key named
        # "session". It starts over at compaction.
        lines.append(f"Cache read share: last {cache_share(cache.get('last') or {})}, "
                     f"window {cache_share(cache.get('session') or {})}")
        if not brief:
            lines.extend(cache_diagnostics(usage))
    if not brief and (followups := cache_followups(usage.get("steps", []))):
        lines.append(followups)
    buckets = sorted(
        ((b["tokens"], b["id"]) for b in usage.get("buckets", [])
         if b.get("id") in BUCKETS and type(b.get("tokens")) is int and b["tokens"] > 0),
        reverse=True,
    )
    if buckets:
        lines.append("Largest context estimates: " + ", ".join(
            f"{key} {tokens:,}" for tokens, key in buckets[:3]))
    return lines, warnings


def skill_denied(skill_id: str, permissions: list[dict]) -> bool:
    # V2 uses only * and ? wildcards and the last matching rule. "ask"
    # still advertises the skill, so its description counts towards guidance.
    for rule in reversed(permissions):
        if (fnmatchcase("skill", rule["action"].replace("[", "[[]"))
                and fnmatchcase(skill_id, rule["resource"].replace("[", "[[]"))):
            return rule["effect"] == "deny"
    return False


def profile_difference(actual: dict | None, expected: dict) -> str:
    """Only name fields from the checkout, never user-defined keys or values."""
    if actual is None:
        return "missing"
    if not isinstance(actual, dict):
        return "different type"
    fields = [key for key, value in expected.items() if key not in actual or actual[key] != value]
    if actual.keys() - expected.keys():
        fields.append("extra fields")
    return ", ".join(fields)


def report(config, skills, plugins, mcp, usage, budget: int, runtime_agents=None) -> tuple[list[str], list[str]]:
    lines, warnings = [], []
    expected = load_profile()
    default_agent = expected["default_agent"]
    commands, agents, instructions = {}, set(), set()
    managed = {}
    workflow_agents = ("reviewer", "handoff-reader")
    for layer in config:
        info = layer.get("info", {})
        default_agent = info.get("default_agent", default_agent)
        commands.update(info.get("commands", {}))
        overrides = info.get("agents", {})
        agents.update(overrides)
        for name in workflow_agents:
            if name not in overrides:
                continue
            # V2 layers can override just one field and append permission rules.
            previous = managed.get(name, {})
            current = overrides[name]
            if "permissions" in current:
                current = {**current, "permissions": [*previous.get("permissions", []), *current["permissions"]]}
            managed[name] = {**previous, **current}
        for ref in info.get("instructions", []):
            if not Path(ref).is_absolute() or any(c in ref for c in "*?["):
                continue
            path = Path(ref)
            if not path.is_file():
                warnings.append("missing instruction file")
            else:
                instructions.add(path.resolve())
    for name, command in expected["commands"].items():
        if changed := profile_difference(commands.get(name), command):
            warnings.append(f"/{name}: {changed}")
    for name in workflow_agents:
        if changed := profile_difference(managed.get(name), expected["agents"][name]):
            warnings.append(f"{name}: {changed}")
    helper = Path.home() / ".local/bin/opencode-review"
    expected_helper = ROOT / "scripts/lean_review.py"
    if helper.is_symlink():
        warnings.append("review helper: symlink")
    elif not helper.is_file():
        warnings.append("review helper: missing")
    else:
        if not os.access(helper, os.X_OK):
            warnings.append("review helper: not executable")
        if helper.stat().st_size != expected_helper.stat().st_size or helper.read_bytes() != expected_helper.read_bytes():
            warnings.append("review helper: contents differ")
    try:
        check_shared(ROOT)
    except (OSError, RuntimeError, ValueError):
        warnings.append("broken shared references")

    prompt = usage.get("prompt", {})
    system = prompt.get("system", [])
    tools = prompt.get("tools", [])
    window = usage.get("window") or {}
    model = window.get("model") or {}
    if model:
        lines.append("Model: " + model_label(model))
    permissions = None
    if isinstance(runtime_agents, list):
        permissions = next((a.get("permissions") for a in runtime_agents if a["id"] == default_agent), None)
        routes = sorted(
            label(agent["id"]) + "=" + (model_label(agent["model"]) if agent.get("model") else "parent")
            for agent in runtime_agents if agent["mode"] in {"subagent", "all"}
        )
        if "explore=" + expected["agents"]["explore"]["model"] not in routes:
            warnings.append("explore model differs from profile")
        lines.append("Subagent defaults: " + (", ".join(routes[:8]) or "none")
                     + (f", +{len(routes) - 8} more" if len(routes) > 8 else ""))
    else:
        lines.append("Subagent defaults: unavailable")
    usage_lines, usage_warnings = usage_report(usage)
    lines.extend(usage_lines)
    warnings.extend(usage_warnings)
    if system and tools:
        # These estimates overlap the guidance and buckets. They are not an
        # extra charge to add to the API's measured prompt or guidance budget.
        lines.append(f"Prompt estimates: system {sum(p['tokens'] for p in system):,} (includes guidance), "
                     f"{len(tools)} tool schemas {sum(p['tokens'] for p in tools):,} tokens")
    # Multiple layers can reference a single instruction; count actual prompt entries.
    loaded = [i for i in system if i["source"] == "core/instructions"]
    if loaded:
        sources = [Path(item["label"]).resolve() for item in loaded]
        if len(set(sources)) < len(sources):
            warnings.append("duplicate instructions in model context")
        lines.append(f"Instructions: {len(loaded)} loaded")
    else:
        if (ROOT / "AGENTS.md").is_file():
            instructions.add((ROOT / "AGENTS.md").resolve())
        lines.append(f"Instructions: {len(instructions)} known files (loaded count unavailable)")
    guidance = [i for i in system if i["source"] in {"core/instructions", "core/skill-guidance"}]
    if guidance:
        tokens = sum(i["tokens"] for i in guidance)
        lines.append(f"Instruction + skill catalog estimate: {tokens:,} / {budget:,} tokens")
        if tokens > budget:
            warnings.append("context guidance exceeds budget")
    # The skill API lists registered skills, including ones hidden from the agent.
    if skills and permissions is None:
        lines.append("Skill visibility: unavailable (no default agent permissions)")
    visible = [s for s in skills if permissions is not None and s.get("description")
               and s.get("autoinvoke") is not False and not skill_denied(s["id"], permissions)]
    long = [label(s["id"]) for s in visible if len(s["description"]) > 800]
    adk = [s for s in visible if s["id"].startswith("google-agents-cli-")]
    if adk:
        rule = {"action": "skill", "resource": "google-agents-cli-*", "effect": "deny"}
        reason = "later override" if rule in permissions else "profile deny absent"
        lines.append(f"ADK descriptions: {sum(len(s['description']) for s in adk):,}/"
                     f"{sum(len(s['description']) for s in visible):,} permitted skill characters "
                     f"({len(adk)} visible; {reason})")
    if long:
        warnings.append("skill description >800 chars: " + ", ".join(long[:5]))
    lines.append(f"Skills: {len(skills)} registered; commands: {len(commands)} custom; "
                 f"agent overrides: {len(agents)}")
    external = [label(p["id"]) for p in plugins if p["source"]["type"] != "builtin"
                and p["state"]["status"] == "active"]
    enabled = sum(server["status"]["status"] != "disabled" for server in mcp)
    if enabled:
        warnings.append("MCP enabled outside lean defaults")
    lines.append(f"External plugins: {', '.join(external) or 'none'}; MCP enabled: {enabled}/{len(mcp)}")
    return lines, warnings


def session_view(session: str, usage_path: str, *, brief: bool, cache: bool, totals: bool) -> int:
    info_path = f"session/{session}"
    if totals and (brief or cache):
        # These are independent snapshots. Report them separately; subtracting
        # one from the other would assume an atomic cut across two endpoints.
        with ThreadPoolExecutor(max_workers=2) as pool:
            snapshot, info = pool.map(get, (usage_path, info_path))
    else:
        snapshot = get(usage_path) if brief or cache else None
        info = get(info_path) if totals else None

    status = 0
    lines, warnings = [], []
    if brief or cache:
        try:
            if not isinstance(snapshot, dict) or not snapshot or snapshot.get("sessionID", session) != session:
                raise ValueError
            if cache:
                if brief:
                    lines, warnings = pressure_report(snapshot)
                lines.extend(cache_breakdown(snapshot["steps"], brief=brief))
            else:
                lines, warnings = usage_report(snapshot, brief=True)
        except (TypeError, KeyError, AttributeError, ValueError):
            lines = ["Context unavailable: check the current session and OpenCode V2 service."]
            warnings = []
            status = 1
    if totals:
        result = session_totals(info, session)
        if result is None:
            status = 1
        lines.append(result or "Session totals unavailable: check the current session and OpenCode V2 service.")
    print(*lines, sep="\n")
    if warnings:
        print("Warnings: " + "; ".join(warnings))
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief", action="store_true", help="current session pressure; one service read")
    parser.add_argument("--cache", action="store_true",
                        help="split growth from gaps and locate large gaps; add --brief for pressure and growth by primary")
    parser.add_argument("--totals", action="store_true",
                        help="session prompt totals across compactions; one additional read with --brief or --cache")
    args = parser.parse_args(argv)
    session = os.getenv("OPENCODE_SESSION_ID", "")
    usage_path = (f"experimental/session/{quote(session, safe='')}/context/usage?topItems=1&includeText=false"
                  if re.fullmatch(r"ses_[A-Za-z0-9_-]+", session) else None)
    if args.brief or args.cache or args.totals:
        if not usage_path:
            print("Context unavailable: session views require an active OPENCODE_SESSION_ID.")
            return 1
        return session_view(session, usage_path, brief=args.brief, cache=args.cache, totals=args.totals)
    query = "?" + urlencode({"location[directory]": str(ROOT)})
    paths = [name + query for name in ("config", "skill", "plugin", "mcp", "agent")]
    if usage_path:
        paths.append(usage_path)
    with ThreadPoolExecutor(max_workers=len(paths)) as pool:
        config, skills, plugins, mcp, agents, *usage = pool.map(get, paths)
    if not config or not all(isinstance(data, list) for data in (config, skills, plugins, mcp)):
        print("Context unavailable: check the local OpenCode V2 service and project location.")
        return 1
    try:
        budget = int(os.environ.get("CONTEXT_BUDGET", "3200"))
        if budget <= 0:
            raise ValueError
        lines, warnings = report(config, skills, plugins, mcp, usage[0] if usage and usage[0] else {}, budget, agents)
    except (OSError, RuntimeError, TypeError, KeyError, AttributeError, ValueError):
        print("Context unavailable: verify V2 API, profile and CONTEXT_BUDGET.")
        return 1
    print(*lines, sep="\n")
    print("Warnings: " + ("; ".join(warnings) or "none"))
    return int("context guidance exceeds budget" in warnings)


if __name__ == "__main__":
    raise SystemExit(main())
