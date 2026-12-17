#!/usr/bin/env python3

from __future__ import annotations

import ast
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
GLOBAL_SINK_MANIFEST = SCRIPTS_DIR / "config_writer_sink_manifest.json"
GLOBAL_SINK_CLASSIFICATIONS = {
    "transaction_engine",
    "checked_config_writer_exemption",
    "runtime_or_artifact_exemption",
    "isolated_fixture_exemption",
    "shell_non_config_exemption",
    "supply_chain_installer",
}
HELPER_SINK_APIS = {"append_exempt_text_line", "atomic_write_json", "atomic_write_json_unsynced"}

TRANSACTIONAL_WRITERS = {
    "budget_command.py",
    "codememory_tui_config.py",
    "hooks_command.py",
    "keyword_mode_command.py",
    "model_routing_command.py",
    "plan_execution_runtime.py",
    "quality_command.py",
    "rules_command.py",
    "tmux_command.py",
}
TRANSACTION_APIS = {"edit_layered_config", "edit_config_batch"}

# Function and normalized first argument form a stable callsite identity without
# relying on line numbers. Both additions and stale entries fail validation.
EXPECTED_TRANSACTION_CALLS = Counter(
    {
        ("budget_command.py", "command_profile", "edit_layered_config", "mutate"): 1,
        ("budget_command.py", "command_override", "edit_layered_config", "mutate"): 1,
        ("codememory_tui_config.py", "add_dashboard_plugin", "edit_config_batch", "(ConfigFileParticipant(_absolute_lexical_path(cli_config_path), mutate),)"): 1,
        ("hooks_command.py", "edit_hook_settings", "edit_layered_config", "mutate"): 1,
        ("keyword_mode_command.py", "edit_state", "edit_layered_config", "mutate"): 1,
        ("model_routing_command.py", "_write_json_atomic", "edit_layered_config", "lambda _config: None"): 1,
        ("model_routing_command.py", "edit_state", "edit_layered_config", "inspect_layered"): 1,
        ("plan_execution_runtime.py", "save_plan_execution_state", "edit_layered_config", "mutate_layered"): 1,
        ("quality_command.py", "command_profile", "edit_layered_config", "lambda config: config.update({'quality': PROFILES[profile]})"): 1,
        ("rules_command.py", "edit_state", "edit_layered_config", "mutate"): 1,
        ("tmux_command.py", "edit_state", "edit_layered_config", "mutate"): 1,
    }
)

EXPECTED_PARTICIPANTS = Counter(
    {
        ("codememory_tui_config.py", "add_dashboard_plugin", "_absolute_lexical_path(cli_config_path)"): 1,
        ("model_routing_command.py", "_write_json_atomic", "path"): 1,
        ("model_routing_command.py", "edit_state", "CONFIG_PATH"): 1,
        ("plan_execution_runtime.py", "save_plan_execution_state", "runtime_path"): 1,
    }
)

# A new primitive sink in a production config writer must be classified here.
EXEMPT_PRIMITIVE_SINKS = Counter(
    {
        ("hooks_command.py", "write_audit_log", "helper.append_exempt_text_line", "HOOK_LOG_PATH"): 1,
    }
)


@dataclass(frozen=True)
class Analysis:
    transactions: Counter[tuple[str, str, str, str]]
    participants: Counter[tuple[str, str, str]]
    sinks: Counter[tuple[str, str, str, str]]


def _name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _render(node: ast.AST | None) -> str:
    return ast.unparse(node) if node is not None else "<missing>"


def _argument(node: ast.Call, index: int, keyword: str) -> ast.expr | None:
    if len(node.args) > index:
        return node.args[index]
    return next((item.value for item in node.keywords if item.arg == keyword), None)


class WriterVisitor(ast.NodeVisitor):
    def __init__(self, filename: str) -> None:
        self.filename = filename
        self.functions: list[str] = []
        self.transactions: Counter[tuple[str, str, str, str]] = Counter()
        self.participants: Counter[tuple[str, str, str]] = Counter()
        self.sinks: Counter[tuple[str, str, str, str]] = Counter()

    @property
    def function(self) -> str:
        return "/".join(self.functions) or "<module>"

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.functions.append(node.name)
        self.generic_visit(node)
        self.functions.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def _record_sink(
        self, kind: str, destination: ast.AST | None, *, source: ast.expr | None = None
    ) -> None:
        identity = _render(destination)
        if source is not None:
            identity = f"{_render(source)} -> {identity}"
        self.sinks[(self.filename, self.function, kind, identity)] += 1

    def visit_Call(self, node: ast.Call) -> None:
        call_name = _name(node.func)
        first = node.args[0] if node.args else None
        if call_name in TRANSACTION_APIS:
            self.transactions[
                (self.filename, self.function, call_name, _render(first))
            ] += 1
        elif call_name == "ConfigFileParticipant":
            self.participants[(self.filename, self.function, _render(first))] += 1
        elif call_name in HELPER_SINK_APIS:
            self._record_sink(f"helper.{call_name}", _argument(node, 0, "path"))

        function = node.func
        if isinstance(function, ast.Attribute):
            owner = function.value
            if isinstance(owner, ast.Name) and owner.id == "os" and function.attr in {
                "open",
                "replace",
                "rename",
                "unlink",
                "symlink",
                "link",
                "mkdir",
                "rmdir",
                "chmod",
            }:
                if function.attr in {"replace", "rename", "symlink", "link"}:
                    destination = _argument(node, 1, "dst")
                else:
                    destination = _argument(node, 0, "path")
                self._record_sink(f"os.{function.attr}", destination)
            elif isinstance(owner, ast.Name) and owner.id == "shutil" and function.attr in {
                "copy",
                "copy2",
                "copyfile",
                "copytree",
                "move",
            }:
                self._record_sink(f"shutil.{function.attr}", _argument(node, 1, "dst"))
            elif isinstance(owner, ast.Name) and owner.id == "tempfile" and function.attr in {
                "mkstemp",
                "NamedTemporaryFile",
            }:
                directory = next(
                    (item.value for item in node.keywords if item.arg == "dir"),
                    None,
                )
                self._record_sink(f"tempfile.{function.attr}", directory)
            elif function.attr == "open" and not (
                isinstance(owner, ast.Name) and owner.id in {"os", "tempfile"}
            ):
                mode = first.value if isinstance(first, ast.Constant) else None
                if mode is None or any(flag in str(mode) for flag in "wax+"):
                    self._record_sink("path.open", owner)
            elif function.attr in {"rename", "replace"}:
                # Path moves affect both endpoints. Other APIs, including str.replace
                # and the LSP client's rename, have different call signatures.
                single_argument = len(node.args) + len(node.keywords) == 1
                target = _argument(node, 0, "target") if single_argument else None
                if target is not None:
                    self._record_sink(f"path.{function.attr}", target, source=owner)
                elif function.attr == "rename" or len(node.args) == 1:
                    self._record_sink(f"path.{function.attr}", owner)
            elif function.attr in {
                "write_text",
                "write_bytes",
                "mkdir",
                "unlink",
                "symlink_to",
                "touch",
                "chmod",
                "rmdir",
            }:
                self._record_sink(f"path.{function.attr}", owner)
        elif isinstance(function, ast.Name) and function.id == "open":
            mode = (
                node.args[1].value
                if len(node.args) > 1 and isinstance(node.args[1], ast.Constant)
                else None
            )
            if mode is None or any(flag in str(mode) for flag in "wax+"):
                self._record_sink("open", first)
        self.generic_visit(node)


def analyze_python(path: Path) -> Analysis:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    visitor = WriterVisitor(path.name)
    visitor.visit(tree)
    return Analysis(visitor.transactions, visitor.participants, visitor.sinks)


def shell_logical_lines(path: Path) -> list[str]:
    logical: list[str] = []
    buffer = ""
    for raw in path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        buffer += (" " if buffer else "") + stripped.rstrip("\\").rstrip()
        if stripped.endswith("\\"):
            continue
        if buffer:
            logical.append(buffer)
        buffer = ""
    if buffer:
        logical.append(buffer)
    return logical


def shell_sinks(path: Path) -> Counter[tuple[str, str]]:
    found: Counter[tuple[str, str]] = Counter()
    mutation = re.compile(r"^(?:command\s+)?(?:mkdir|ln|cp|mv|rm|install|touch|tee|cat)\b")
    provision = re.compile(r"config_layering\.py\"?\s+provision-(?:link|move|json|line)\b")
    redirect = re.compile(r"(^|[^0-9&-])(?:>>|>)\s*(?!&[0-9])")
    for line in shell_logical_lines(path):
        if line.startswith("#") or not line:
            continue
        if mutation.search(line) or provision.search(line) or redirect.search(line):
            found[(path.name, line)] += 1
    return found


def load_global_sink_manifest() -> tuple[Counter[tuple], list[str]]:
    problems: list[str] = []
    expected: Counter[tuple] = Counter()
    try:
        payload = json.loads(GLOBAL_SINK_MANIFEST.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return expected, [f"unable to load global sink manifest: {error}"]
    if not isinstance(payload, list):
        return expected, ["global sink manifest root must be an array"]
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            problems.append(f"global sink manifest row {index} must be an object")
            continue
        classification = item.get("classification")
        if classification not in GLOBAL_SINK_CLASSIFICATIONS:
            problems.append(
                f"global sink manifest row {index} has invalid classification: "
                f"{classification}"
            )
            continue
        count = item.get("count", 1)
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            problems.append(f"global sink manifest row {index} has invalid count")
            continue
        language = item.get("language")
        if language == "python":
            key = (
                "python",
                item.get("file"),
                item.get("function"),
                item.get("kind"),
                item.get("destination"),
            )
        elif language == "shell":
            key = ("shell", item.get("file"), item.get("command"))
        else:
            problems.append(
                f"global sink manifest row {index} has invalid language: {language}"
            )
            continue
        if any(not isinstance(value, str) or not value for value in key):
            problems.append(f"global sink manifest row {index} has empty identity fields")
            continue
        expected[key] += count
    return expected, problems


def _counter_diff(
    label: str,
    actual: Counter[tuple],
    expected: Counter[tuple],
) -> list[str]:
    problems: list[str] = []
    for item, count in sorted((actual - expected).items()):
        problems.append(f"unmatched {label} ({count}x): {item}")
    for item, count in sorted((expected - actual).items()):
        problems.append(f"stale {label} exemption ({count}x): {item}")
    return problems


def inventory(
    *, extra_python_paths: tuple[Path, ...] = (), only: set[str] | None = None,
) -> dict[str, object]:
    """Check the whole inventory, or both sides of each comparison for selected Python filenames."""
    transactions: Counter[tuple[str, str, str, str]] = Counter()
    participants: Counter[tuple[str, str, str]] = Counter()
    sinks: Counter[tuple[str, str, str, str]] = Counter()
    discovered: set[str] = set()
    problems: list[str] = []
    global_sinks: Counter[tuple] = Counter()

    excluded = {Path(__file__).name, "selftest.py"}
    python_paths = [*sorted(SCRIPTS_DIR.glob("*.py")), *extra_python_paths]
    python_paths = [path for path in python_paths if path.name not in excluded]
    writers = TRANSACTIONAL_WRITERS
    if only is not None:
        python_paths = [path for path in python_paths if path.name in only]
        if not only or {path.name for path in python_paths} != only:
            raise ValueError("expected existing Python scripts covered by the writer inventory")
        writers = writers & only

    for path in python_paths:
        analysis = analyze_python(path)
        global_sinks.update(
            {
                ("python", *identity): count
                for identity, count in analysis.sinks.items()
            }
        )
        if analysis.transactions or analysis.participants:
            if path.name != "config_layering.py":
                discovered.add(path.name)
            if path.name not in TRANSACTIONAL_WRITERS and path.name != "config_layering.py":
                problems.append(
                    f"unexpected transactional writer requires classification: {path.name}"
                )
        if path.name in TRANSACTIONAL_WRITERS:
            transactions.update(analysis.transactions)
            participants.update(analysis.participants)
            sinks.update(analysis.sinks)
            transaction_functions = {
                (filename, function)
                for filename, function, _api, _argument in analysis.transactions
            }
            for filename, function, _destination in analysis.participants:
                if (filename, function) not in transaction_functions:
                    problems.append(
                        "transaction participant is not attached in its function: "
                        f"{filename}:{function}"
                    )

    def expected(rows: Counter, file_index: int = 0) -> Counter:
        if only is None:
            return rows
        return Counter({key: count for key, count in rows.items() if key[file_index] in only})

    missing_modules = sorted(writers - discovered)
    if missing_modules:
        problems.append(
            "manifest writers missing transaction callsites: "
            + ", ".join(missing_modules)
        )
    problems.extend(
        _counter_diff("transaction callsite", transactions, expected(EXPECTED_TRANSACTION_CALLS))
    )
    problems.extend(
        _counter_diff("direct participant", participants, expected(EXPECTED_PARTICIPANTS))
    )
    problems.extend(
        _counter_diff("primitive sink", sinks, expected(EXEMPT_PRIMITIVE_SINKS))
    )

    shell_paths = sorted(SCRIPTS_DIR.glob("*.sh")) if only is None else []
    for path in shell_paths:
        global_sinks.update(
            {
                ("shell", *identity): count
                for identity, count in shell_sinks(path).items()
            }
        )
    global_expected, manifest_problems = load_global_sink_manifest()
    problems.extend(manifest_problems)
    problems.extend(_counter_diff("global sink", global_sinks, expected(global_expected, file_index=1)))

    return {
        "result": "PASS" if not problems else "FAIL",
        "manifest": sorted(writers),
        "discovered": sorted(discovered),
        "transaction_calls": sum(transactions.values()),
        "direct_participants": sum(participants.values()),
        "primitive_exemptions": sum(sinks.values()),
        "global_sinks": sum(global_sinks.values()),
        "problems": problems,
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Check writer callsites against the inventory.")
    parser.add_argument("--scripts", nargs="+", type=Path, help="check only these scripts/FILE.py paths")
    args = parser.parse_args()
    if args.scripts and any(path.parent != Path("scripts") for path in args.scripts):
        parser.error("expected top-level scripts/FILE.py paths")
    only = {path.name for path in args.scripts} if args.scripts else None
    try:
        report = inventory(only=only)
    except ValueError as error:
        parser.error(str(error))
    if only is not None:
        report["scripts"] = sorted(only)
    print(json.dumps(report, indent=2))
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
