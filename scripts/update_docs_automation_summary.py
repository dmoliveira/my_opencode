#!/usr/bin/env python3

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from docs_automation_sync_check import collect_docs_automation_status, release_summary


def format_reason_groups(reason_groups: dict[str, dict[str, object]]) -> str:
    if not reason_groups:
        return "none"
    parts: list[str] = []
    for group in reason_groups.values():
        label = str(group.get("area_label", group.get("area", "other"))).strip().lower()
        count = int(group.get("count", 0))
        severity = str(group.get("highest_severity", "unknown"))
        parts.append(f"{label}({count}, {severity})")
    return ", ".join(parts)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Regenerate docs automation summary artifact")
    parser.add_argument("--repo-root", type=Path, help="Override repository root for testing")
    parser.add_argument(
        "--generated-at",
        help="Use a fixed UTC timestamp for deterministic fixture generation",
    )
    return parser.parse_args(argv)


def _resolve_repo_root(override: Path | None) -> Path:
    repo_root = (override or Path(__file__).resolve().parent.parent).resolve()
    required_paths = (
        repo_root / "docs" / "plan" / "docs-automation-summary.md",
        repo_root / "docs" / "pages" / "index.html",
        repo_root / ".github" / "workflows" / "docs-automation.yml",
    )
    if not repo_root.is_dir() or any(
        not path.resolve().is_relative_to(repo_root) or not path.is_file()
        for path in required_paths
    ):
        raise SystemExit(
            "--repo-root must contain the repository docs automation layout"
        )
    return repo_root


def render_summary(generated_at: str, status: dict[str, Any]) -> str:
    targets = status["publication_targets"]
    quick_fixes = [str(item) for item in status.get("quick_fixes", [])]
    lines = [
        "# Docs Automation Summary",
        "",
        "Local checks for the field guide, Pages workflow and optional Wiki sync.",
        "See [deployment runs](https://github.com/dmoliveira/my_opencode/actions/workflows/docs-automation.yml) for live status.",
        "",
        "## Remediation Summary",
        "",
        f"- result: {status['result']}",
        f"- summary_status: {status['summary_status']}",
        f"- highest_severity: {status['highest_severity']}",
        f"- issue_count: {len(status['reason_codes'])}",
        f"- reason_groups: {format_reason_groups(status['reason_groups'])}",
        f"- recommended_next_step: {status['recommended_next_step']}",
    ]
    if quick_fixes:
        lines.append("")
        lines.append("## Suggested Fixes")
        for item in quick_fixes:
            lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## Workflow configuration",
            "",
            f"- generated_at_utc: {generated_at}",
            f"- publication_target_coverage: {sum(targets.values())}/{len(targets)}",
            *(f"- target_{key}: {'ok' if present else 'missing'}" for key, present in targets.items()),
            "- workflow_source: .github/workflows/docs-automation.yml",
            "",
            release_summary(status["indexed_releases"]),
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    repo_root = _resolve_repo_root(args.repo_root)
    summary_path = repo_root / "docs" / "plan" / "docs-automation-summary.md"
    generated_at = args.generated_at or datetime.now(tz=UTC).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    try:
        datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError as error:
        raise SystemExit("--generated-at must use YYYY-MM-DDTHH:MM:SSZ") from error

    status = collect_docs_automation_status(repo_root, check_summary=False)
    targets = status["publication_targets"]
    summary_path.write_text(render_summary(generated_at, status), encoding="utf-8")
    print(f"updated: {summary_path}")
    print(f"generated_at_utc: {generated_at}")
    print(f"indexed_release_count: {len(status['indexed_releases'])}")
    print(f"latest_indexed_release: {status['latest_indexed_release']}")
    print(f"publication_target_coverage: {sum(targets.values())}/{len(targets)}")
    print(f"summary_status: {status['summary_status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
