#!/usr/bin/env python3

import importlib
import json
import os
import subprocess
import sys
from itertools import groupby
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CHECK_TIMEOUT_SECONDS = 30
GATEWAY_DOCTOR_TIMEOUT_SECONDS = 240
DOCTOR_PROFILES = {
    "core": ["mcp", "plugin", "notify", "digest", "telemetry", "bg"],
    "ops": ["delivery", "ship", "release-train", "hotfix"],
    "full": [],
}


def script_path(name: str) -> Path:
    return REPO_ROOT / "scripts" / name


CHECKS = [
    {
        "name": "mcp",
        "parallel": True,
        "kind": "doctor-json",
        "command": [
            sys.executable,
            str(script_path("mcp_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "plugin",
        "parallel": True,
        "kind": "doctor-json",
        "command": [
            sys.executable,
            str(script_path("plugin_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "notify",
        "parallel": True,
        "kind": "doctor-json",
        "command": [
            sys.executable,
            str(script_path("notify_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "digest",
        "parallel": True,
        "kind": "doctor-json",
        "command": [
            sys.executable,
            str(script_path("session_digest.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "telemetry",
        "parallel": True,
        "kind": "doctor-json",
        "command": [
            sys.executable,
            str(script_path("telemetry_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "bg",
        "kind": "doctor-json",
        "command": [
            sys.executable,
            str(script_path("background_task_manager.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "gateway",
        "kind": "doctor-json",
        "timeout_seconds": GATEWAY_DOCTOR_TIMEOUT_SECONDS,
        "command": [
            sys.executable,
            str(script_path("gateway_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "quality",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("quality_command.py")),
        "command": [
            sys.executable,
            str(script_path("quality_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "devtools",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("devtools_command.py")),
        "command": [
            sys.executable,
            str(script_path("devtools_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "nvim",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("nvim_integration_command.py")),
        "command": [
            sys.executable,
            str(script_path("nvim_integration_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "refactor-lite",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("refactor_lite_command.py")),
        "command": [
            sys.executable,
            str(script_path("refactor_lite_command.py")),
            "profile",
            "--scope",
            "scripts/*.py",
            "--dry-run",
            "--json",
        ],
    },
    {
        "name": "hooks",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("hooks_command.py")),
        "command": [
            sys.executable,
            str(script_path("hooks_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "model-routing",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("model_routing_command.py")),
        "command": [
            sys.executable,
            str(script_path("model_routing_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "auto-slash-keyword",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("keyword_mode_command.py")),
        "command": [
            sys.executable,
            str(script_path("auto_slash_command.py")),
            "keyword",
            "doctor",
            "--json",
        ],
    },
    {
        "name": "auto-slash",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("auto_slash_command.py")),
        "command": [
            sys.executable,
            str(script_path("auto_slash_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "rules",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("rules_command.py")),
        "command": [
            sys.executable,
            str(script_path("rules_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "resilience",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("context_resilience_command.py")),
        "command": [
            sys.executable,
            str(script_path("context_resilience_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "browser",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("browser_command.py")),
        "command": [
            sys.executable,
            str(script_path("browser_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "session",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("session_command.py")),
        "command": [
            sys.executable,
            str(script_path("session_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "autopilot",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("autopilot_command.py")),
        "command": [
            sys.executable,
            str(script_path("autopilot_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "autoflow",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("autoflow_command.py")),
        "command": [
            sys.executable,
            str(script_path("autoflow_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "claims",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("claims_command.py")),
        "command": [
            sys.executable,
            str(script_path("claims_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "audit",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("audit_command.py")),
        "command": [
            sys.executable,
            str(script_path("audit_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "governance",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("governance_command.py")),
        "command": [
            sys.executable,
            str(script_path("governance_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "workflow",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("workflow_command.py")),
        "command": [
            sys.executable,
            str(script_path("workflow_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "start-work",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("start_work_command.py")),
        "command": [
            sys.executable,
            str(script_path("start_work_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "daemon",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("daemon_command.py")),
        "command": [
            sys.executable,
            str(script_path("daemon_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "delivery",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("delivery_command.py")),
        "command": [
            sys.executable,
            str(script_path("delivery_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "agent-pool",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("agent_pool_command.py")),
        "command": [
            sys.executable,
            str(script_path("agent_pool_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "memory-lifecycle",
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("memory_lifecycle_command.py")),
        "command": [
            sys.executable,
            str(script_path("memory_lifecycle_command.py")),
            "stats",
            "--json",
        ],
    },
    {
        "name": "memory",
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("memory_command.py")),
        "command": [
            sys.executable,
            str(script_path("memory_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "hook-learning",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("hook_learning_command.py")),
        "command": [
            sys.executable,
            str(script_path("hook_learning_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "pr-review",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("pr_review_command.py")),
        "command": [
            sys.executable,
            str(script_path("pr_review_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "ship",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("ship_command.py")),
        "command": [
            sys.executable,
            str(script_path("ship_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "release-train",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("release_train_command.py")),
        "command": [
            sys.executable,
            str(script_path("release_train_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "hotfix",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("hotfix_command.py")),
        "command": [
            sys.executable,
            str(script_path("hotfix_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "health",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("health_command.py")),
        "command": [
            sys.executable,
            str(script_path("health_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "learn",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("learn_command.py")),
        "command": [
            sys.executable,
            str(script_path("learn_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "budget",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("budget_command.py")),
        "command": [
            sys.executable,
            str(script_path("budget_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "todo",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("todo_command.py")),
        "command": [
            sys.executable,
            str(script_path("todo_command.py")),
            "status",
            "--json",
        ],
    },
    {
        "name": "resume",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("resume_command.py")),
        "command": [
            sys.executable,
            str(script_path("resume_command.py")),
            "status",
            "--json",
        ],
    },
    {
        "name": "safe-edit",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("safe_edit_command.py")),
        "command": [
            sys.executable,
            str(script_path("safe_edit_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "lsp",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("lsp_command.py")),
        "command": [
            sys.executable,
            str(script_path("lsp_command.py")),
            "doctor",
            "--json",
        ],
    },
    {
        "name": "checkpoint",
        "parallel": True,
        "kind": "doctor-json",
        "optional": True,
        "required_path": str(script_path("checkpoint_command.py")),
        "command": [
            sys.executable,
            str(script_path("checkpoint_command.py")),
            "doctor",
            "--json",
        ],
    },
]


def usage() -> int:
    print_help()
    return 2


def print_help() -> int:
    print(
        "usage: /doctor status | /doctor help | /doctor run [--json [--brief]] [--profile <core|ops|full>] "
        "[--gateway-contract-smoke] | "
        "/doctor sqlite [status [--redact]] [--json] | "
        "/doctor reason-codes [--diff <path>] [--write <path>] [--json]"
    )
    print("ops: delivery, ship, release-train and hotfix only; --json --brief omits raw reports and release entries")
    return 0


def _module_reason_codes(module_name: str) -> dict[str, str]:
    module = importlib.import_module(module_name)
    codes: dict[str, str] = {}
    for name in dir(module):
        if not name.isupper():
            continue
        value = getattr(module, name)
        if isinstance(value, str):
            codes[name] = value
    return codes


def command_reason_codes(argv: list[str]) -> int:
    json_output = "--json" in argv
    baseline_path: Path | None = None
    write_path: Path | None = None
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--json":
            index += 1
            continue
        if token == "--diff":
            if index + 1 >= len(argv):
                return usage()
            baseline_path = Path(argv[index + 1]).expanduser()
            index += 2
            continue
        if token == "--write":
            if index + 1 >= len(argv):
                return usage()
            write_path = Path(argv[index + 1]).expanduser()
            index += 2
            continue
        return usage()

    modules = ["flow_reason_codes", "gateway_reason_codes"]
    registry: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    for module_name in modules:
        try:
            registry[module_name] = _module_reason_codes(module_name)
        except Exception as exc:
            problems.append(f"{module_name}: {exc}")
            registry[module_name] = {}

    payload = {
        "result": "PASS" if not problems else "FAIL",
        "module_count": len(modules),
        "total_codes": sum(len(values) for values in registry.values()),
        "registry": registry,
        "problems": problems,
    }

    if baseline_path is not None:
        if not baseline_path.exists():
            payload["result"] = "FAIL"
            payload["problems"].append(f"baseline_not_found: {baseline_path}")
        else:
            try:
                baseline_raw = json.loads(
                    baseline_path.read_text(encoding="utf-8", errors="replace")
                )
            except Exception as exc:
                payload["result"] = "FAIL"
                payload["problems"].append(f"baseline_parse_failed: {exc}")
            else:
                baseline_registry = baseline_raw.get("registry", baseline_raw)
                baseline_registry = (
                    baseline_registry if isinstance(baseline_registry, dict) else {}
                )
                added: list[str] = []
                removed: list[str] = []
                changed: list[str] = []

                module_names = sorted(
                    set(registry.keys()) | set(str(k) for k in baseline_registry.keys())
                )
                for module_name in module_names:
                    current_values = registry.get(module_name, {})
                    current_values = (
                        current_values if isinstance(current_values, dict) else {}
                    )
                    baseline_values_any = baseline_registry.get(module_name, {})
                    baseline_values = (
                        baseline_values_any
                        if isinstance(baseline_values_any, dict)
                        else {}
                    )
                    current_keys = {str(k) for k in current_values.keys()}
                    baseline_keys = {str(k) for k in baseline_values.keys()}
                    for key in sorted(current_keys - baseline_keys):
                        added.append(f"{module_name}.{key}")
                    for key in sorted(baseline_keys - current_keys):
                        removed.append(f"{module_name}.{key}")
                    for key in sorted(current_keys & baseline_keys):
                        if str(current_values.get(key)) != str(
                            baseline_values.get(key)
                        ):
                            changed.append(f"{module_name}.{key}")

                payload["diff"] = {
                    "baseline_path": str(baseline_path.resolve()),
                    "added": added,
                    "removed": removed,
                    "changed": changed,
                }

    if write_path is not None:
        write_path.parent.mkdir(parents=True, exist_ok=True)
        write_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        payload["written_path"] = str(write_path.resolve())
    if json_output:
        print(json.dumps(payload, indent=2))
    else:
        print(f"result: {payload['result']}")
        print(f"total_codes: {payload['total_codes']}")
        for module_name, values in registry.items():
            print(f"- {module_name}: {len(values)}")
        if write_path is not None:
            print(f"- written_path: {payload.get('written_path')}")
        diff = payload.get("diff")
        if isinstance(diff, dict):
            print("diff:")
            print(f"- added: {len(diff.get('added', []))}")
            print(f"- removed: {len(diff.get('removed', []))}")
            print(f"- changed: {len(diff.get('changed', []))}")
    return 0 if payload["result"] == "PASS" else 1


def run_check(entry: dict) -> dict:
    if entry.get("optional"):
        required = Path(str(entry.get("required_path") or ""))
        if not required.exists():
            return {
                "name": entry["name"],
                "kind": entry["kind"],
                "exit_code": 0,
                "ok": True,
                "stdout": "",
                "stderr": "",
                "skipped": True,
                "skip_reason": f"optional check unavailable: {required}",
                "normalized_result": "SKIP",
            }

    timeout_seconds = int(entry.get("timeout_seconds") or DEFAULT_CHECK_TIMEOUT_SECONDS)
    try:
        result = subprocess.run(
            entry["command"],
            capture_output=True,
            text=True,
            check=False,
            env=os.environ.copy(),
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = str(exc.stdout or "").strip()
        stderr = str(exc.stderr or "").strip()
        return {
            "name": entry["name"],
            "kind": entry["kind"],
            "exit_code": -1,
            "ok": False,
            "stdout": stdout,
            "stderr": stderr,
            "timeout_seconds": timeout_seconds,
            "timeout": True,
            "normalized_result": "FAIL",
        }

    stdout = result.stdout.strip()
    stderr = result.stderr.strip()

    item = {
        "name": entry["name"],
        "kind": entry["kind"],
        "exit_code": result.returncode,
        "ok": result.returncode == 0,
        "stdout": stdout,
        "stderr": stderr,
        "normalized_result": "PASS" if result.returncode == 0 else "FAIL",
    }

    if entry["kind"] == "doctor-json":
        try:
            parsed = json.loads(stdout)
            item["report"] = parsed
            item["raw_report_result"] = parsed.get("result")
            item["report_result"] = parsed.get("result")
            if entry.get("name") == "model-routing" and "result" not in parsed:
                item["report_result"] = "PASS"
            if str(item.get("report_result") or "").upper() != "PASS":
                item["ok"] = False
            if (
                entry.get("name") == "resume"
                and str(parsed.get("reason_code") or "") == "resume_disabled"
            ):
                item["ok"] = True
                item["skipped"] = True
                item["skip_reason"] = "resume runtime disabled"
            if entry.get("name") == "devtools" and parsed.get("missing"):
                item["ok"] = True
                item["skipped"] = True
                item["skip_reason"] = "optional devtools missing"
            if (
                entry.get("name") == "lsp"
                and str(parsed.get("result") or "").upper() == "WARN"
            ):
                item["ok"] = True
                item["skipped"] = True
                item["skip_reason"] = "optional language servers missing"
            if (
                entry.get("name") == "gateway"
                and isinstance(parsed.get("status"), dict)
                and str(parsed.get("status", {}).get("runtime_reason_code") or "")
                == "gateway_plugin_not_ready"
            ):
                item["ok"] = True
                item["skipped"] = True
                item["skip_reason"] = "gateway plugin not installed"
            if entry.get("name") == "nvim" and (
                str(parsed.get("opencode_nvim") or "") == "missing"
                or str(parsed.get("integration_file") or "") == "missing"
            ):
                item["ok"] = True
                item["skipped"] = True
                item["skip_reason"] = "nvim integration not installed"
        except Exception as exc:
            item["ok"] = False
            item["parse_error"] = str(exc)

    if item.get("skipped"):
        item["normalized_result"] = "SKIP"
    elif item.get("ok"):
        item["normalized_result"] = "PASS"
    else:
        item["normalized_result"] = "FAIL"
    return item


def run_checks(entries: list[dict], *, workers: int) -> list[dict]:
    """Overlap adjacent independent probes, returning results in profile order."""
    from concurrent.futures import ThreadPoolExecutor

    # Opt in only. Background jobs and Gateway can create state, and the
    # memory checks can initialize or migrate the same database. Drain each
    # group before starting any of these or a newly added check.
    items: list[dict] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for parallel, group in groupby(entries, key=lambda e: e.get("parallel", False)):
            if parallel:
                items.extend(pool.map(run_check, group))
            else:
                items.extend(map(run_check, group))
    return items


def brief_check(item: dict) -> dict:
    """Keep the verdict and its cause without duplicating the child report."""
    fields = (
        "name",
        "ok",
        "exit_code",
        "normalized_result",
        "skipped",
        "skip_reason",
        "timeout",
        "timeout_seconds",
        "parse_error",
    )
    check = {key: item[key] for key in fields if key in item}
    raw = item.get("raw_report_result")
    if isinstance(raw, str) and raw != item.get("normalized_result"):
        check["raw_report_result"] = raw
    report = item.get("report")
    if isinstance(report, dict) and isinstance(report.get("reason_code"), str):
        check["reason_code"] = report["reason_code"]
    return check


def summarize(items: list[dict], *, brief: bool = False) -> dict:
    failed = [item for item in items if not item.get("ok")]
    warnings = []
    problems = []
    for item in items:
        if item.get("skipped"):
            warnings.append(f"{item['name']}: {item.get('skip_reason')}")
        report_any = item.get("report")
        report: dict[str, object] = report_any if isinstance(report_any, dict) else {}
        if report:
            report_warnings = report.get("warnings")
            for warning in report_warnings if isinstance(report_warnings, list) else []:
                warnings.append(f"{item['name']}: {warning}")
            report_problems = report.get("problems")
            for problem in report_problems if isinstance(report_problems, list) else []:
                target = warnings if item.get("skipped") else problems
                target.append(f"{item['name']}: {problem}")

    ops_names = DOCTOR_PROFILES["ops"]
    ops_checks = [item for item in items if item.get("name") in ops_names]
    ops_summary: dict[str, object] = {
        "available": len(ops_checks),
        "failing": [item["name"] for item in ops_checks if not item.get("ok")],
        "warnings": [],
        "latest": {},
    }
    for item in ops_checks:
        report_any = item.get("report")
        report: dict[str, object] = report_any if isinstance(report_any, dict) else {}
        report_warnings = report.get("warnings")
        for warning in report_warnings if isinstance(report_warnings, list) else []:
            if isinstance(warning, str):
                cast_warnings = ops_summary["warnings"]
                if isinstance(cast_warnings, list):
                    cast_warnings.append(f"{item['name']}: {warning}")
        latest = ops_summary["latest"]
        if not isinstance(latest, dict):
            latest = {}
            ops_summary["latest"] = latest
        if item.get("name") == "delivery" and isinstance(
            report.get("latest_run"), dict
        ):
            latest["delivery"] = report.get("latest_run")
        if item.get("name") == "ship":
            context = report.get("release_context")
            if brief and isinstance(context, dict):
                context = {
                    key: context[key]
                    for key in ("base_tag", "head", "entry_count")
                    if key in context
                }
            ship_snapshot = {
                "latest_delivery": report.get("latest_delivery"),
                "release_train_ready": report.get("release_train_ready"),
                "release_context": context,
            }
            latest["ship"] = ship_snapshot
        if item.get("name") == "hotfix" and isinstance(
            report.get("latest_followup"), dict
        ):
            latest["hotfix"] = report.get("latest_followup")
        if item.get("name") == "release-train":
            latest["release_train"] = {
                "plan_hygiene_pass": report.get("plan_hygiene_pass"),
                "wave_closure_recommended": report.get("wave_closure_recommended"),
            }

    return {
        "result": "PASS" if not failed else "FAIL",
        "checks": [brief_check(item) for item in items] if brief else items,
        "failed_count": len(failed),
        "warning_count": len(warnings),
        "warnings": warnings,
        "problem_count": len(problems),
        "problems": problems,
        "ops_readiness": ops_summary,
    }


def profile_entries(
    profile: str, *, gateway_contract_smoke: bool = False
) -> list[dict]:
    selected = str(profile or "full").strip().lower()
    if selected == "full":
        entries = CHECKS
    else:
        names = DOCTOR_PROFILES.get(selected)
        if not isinstance(names, list):
            raise ValueError(f"unknown doctor profile: {profile}")
        selected_names = {str(name) for name in names}
        entries = [
            entry for entry in CHECKS if str(entry.get("name")) in selected_names
        ]

    if not gateway_contract_smoke:
        return entries
    return [
        {
            **entry,
            "command": [*entry["command"], "--deep"],
        }
        if entry.get("name") == "gateway"
        else entry
        for entry in entries
    ]


def print_human(summary: dict) -> int:
    print("doctor")
    print("------")
    for item in summary["checks"]:
        state = str(item.get("normalized_result") or ("PASS" if item["ok"] else "FAIL"))
        detail = ""
        if item.get("raw_report_result") and item.get("raw_report_result") != state:
            detail = f" raw_report={item['raw_report_result']}"
        print(f"- {item['name']}: {state} (exit={item['exit_code']}){detail}")

    if summary["warnings"]:
        print("\nwarnings:")
        for warning in summary["warnings"]:
            print(f"- {warning}")

    if summary.get("problems"):
        print("\nproblems:")
        for problem in summary["problems"]:
            print(f"- {problem}")

    print(f"\nresult: {summary['result']}")
    return 0 if summary["result"] == "PASS" else 1


def command_run(argv: list[str]) -> int:
    json_output = "--json" in argv
    brief = False
    profile = "full"
    gateway_contract_smoke = False
    filtered: list[str] = []
    idx = 0
    while idx < len(argv):
        token = argv[idx]
        if token == "--json":
            idx += 1
            continue
        if token == "--brief":
            brief = True
            idx += 1
            continue
        if token == "--gateway-contract-smoke":
            gateway_contract_smoke = True
            idx += 1
            continue
        if token == "--profile":
            if idx + 1 >= len(argv):
                return usage()
            profile = argv[idx + 1].strip().lower()
            idx += 2
            continue
        filtered.append(token)
        idx += 1
    if filtered or (brief and not json_output):
        return usage()

    try:
        entries = profile_entries(
            profile, gateway_contract_smoke=gateway_contract_smoke
        )
    except ValueError:
        return usage()

    # The short ops profile also launches nested release and Git probes.
    items = run_checks(entries, workers=2 if profile == "ops" else 3)
    summary = summarize(items, brief=brief)
    summary["profile"] = profile

    if json_output:
        if brief:
            summary["brief"] = True
            print(json.dumps(summary, separators=(",", ":")))
        else:
            print(json.dumps(summary, indent=2))
        return 0 if summary["result"] == "PASS" else 1

    return print_human(summary)


def command_sqlite(argv: list[str]) -> int:
    if argv and argv[0] == "status":
        from sqlite_status_command import main as sqlite_status_main

        return sqlite_status_main(argv[1:])
    from sqlite_doctor_command import main as sqlite_doctor_main

    return sqlite_doctor_main(argv)


def main(argv: list[str]) -> int:
    if not argv or argv[0] == "status":
        return command_run([])
    if argv[0] == "help":
        return print_help()
    if argv[0] == "run":
        return command_run(argv[1:])
    if argv[0] == "sqlite":
        return command_sqlite(argv[1:])
    if argv[0] == "reason-codes":
        return command_reason_codes(argv[1:])
    return usage()


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as exc:
        print(f"error: {exc}")
        raise SystemExit(1)
