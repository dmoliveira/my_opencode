from __future__ import annotations

import importlib
import json
import multiprocessing
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
import uuid
from contextlib import contextmanager, nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import config_layering as layering  # noqa: E402
from config_reader import (  # noqa: E402
    MAX_SAFE_INTEGER,
    _load_json_or_jsonc,
    load_layered_config,
    resolve_write_path,
)
from config_layering import (  # noqa: E402
    LOCK_OWNER_TOKEN,
    PRIVATE_DIRECTORY_MODE,
    PRIVATE_FILE_MODE,
    STAGE_PREFIX,
    ConfigFileParticipant,
    ConfigTransactionError,
    _acquire_lock,
    _inspect_lock,
    _lock_name,
    _lock_registry,
    _release_lock,
    append_exempt_text_line,
    edit_config_batch,
    edit_layered_config,
)
from check_config_writer_inventory import analyze_python, inventory  # noqa: E402
from plan_execution_runtime import save_plan_execution_state  # noqa: E402


def _write_config(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=PRIVATE_DIRECTORY_MODE)
    path.parent.chmod(PRIVATE_DIRECTORY_MODE)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    path.chmod(PRIVATE_FILE_MODE)


def _contention_writer(
    config_path: str,
    home: str,
    ready_path: str,
    go_path: str,
    domain: str,
    output: object,
) -> None:
    try:
        os.environ["HOME"] = home
        os.environ["OPENCODE_CONFIG_PATH"] = config_path
        Path(ready_path).write_text("ready\n", encoding="utf-8")
        deadline = time.monotonic() + 10
        while not Path(go_path).exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("barrier timed out")
            time.sleep(0.01)

        def mutate(config: dict[str, object]) -> None:
            domains = config.setdefault("domains", {})
            assert isinstance(domains, dict)
            domains[domain] = {"writer": domain}

        edit_layered_config(mutate)
        output.put((domain, "PASS"))
    except BaseException as error:  # pragma: no cover - surfaced by parent.
        output.put((domain, f"{type(error).__name__}:{error}"))


class LayeredConfigTransactionTest(unittest.TestCase):
    @contextmanager
    def isolated(self):
        with tempfile.TemporaryDirectory() as raw_tmp:
            root = Path(raw_tmp)
            home = root / "home"
            project = root / "project"
            home.mkdir(mode=PRIVATE_DIRECTORY_MODE)
            project.mkdir(mode=PRIVATE_DIRECTORY_MODE)
            old_home = os.environ.get("HOME")
            old_override = os.environ.get("OPENCODE_CONFIG_PATH")
            old_runtime = os.environ.get("MY_OPENCODE_PLAN_RUNTIME_PATH")
            old_cwd = Path.cwd()
            os.environ["HOME"] = str(home)
            os.chdir(project)
            try:
                yield root, home, project
            finally:
                os.chdir(old_cwd)
                if old_home is None:
                    os.environ.pop("HOME", None)
                else:
                    os.environ["HOME"] = old_home
                if old_override is None:
                    os.environ.pop("OPENCODE_CONFIG_PATH", None)
                else:
                    os.environ["OPENCODE_CONFIG_PATH"] = old_override
                if old_runtime is None:
                    os.environ.pop("MY_OPENCODE_PLAN_RUNTIME_PATH", None)
                else:
                    os.environ["MY_OPENCODE_PLAN_RUNTIME_PATH"] = old_runtime

    def test_destination_is_the_highest_priority_layer_actually_read(self) -> None:
        import config_reader

        with self.isolated() as (_, home, project):
            os.environ.pop("OPENCODE_CONFIG_PATH", None)
            user = home / ".config/opencode/my_opencode.json"
            self.assertEqual(({}, user), load_layered_config())
            local = project.resolve() / ".opencode/my_opencode.jsonc"
            _write_config(user, {"fixture": "user"})
            _write_config(local, {"fixture": "project"})
            read = config_reader._load_json_or_jsonc

            def remove_after_read(path: Path):
                result = read(path)
                if path == local:
                    path.unlink()
                return result

            with mock.patch.object(
                config_reader, "_load_json_or_jsonc", remove_after_read
            ):
                config, selected = load_layered_config()
            self.assertFalse(local.exists())
            self.assertEqual(("project", local), (config["fixture"], selected))
            config, selected = load_layered_config()
            self.assertEqual(("user", user), (config["fixture"], selected))

    def test_routing_reads_fresh_layers_without_a_writer_or_sidecar(self) -> None:
        with self.isolated() as (root, home, project):
            os.environ.pop("OPENCODE_CONFIG_PATH", None)
            user = home / ".config/opencode/my_opencode.jsonc"
            local = project / ".opencode/my_opencode.json"
            _write_config(user, {"model_routing": {"active_category": "quick"}})
            _write_config(local, {})
            local.write_text(
                '{/* project */"model_routing": {"active_category": "deep",},}',
                encoding="utf-8",
            )
            sidecar = root / "routing.json"
            with (
                mock.patch.dict(os.environ, OPENCODE_MODEL_ROUTING_PATH=str(sidecar)),
                mock.patch.dict(sys.modules, {"config_layering": None}),
            ):
                sys.modules.pop("model_routing_command", None)
                import model_routing_command as routing

                def category():
                    return routing.resolve_for_entrypoint("workflow")["active_category"]

                self.assertEqual("deep", category())
                self.assertTrue(local.samefile(load_layered_config()[1]))
                local.unlink()
                self.assertEqual("quick", category())
                self.assertTrue(user.samefile(load_layered_config()[1]))
                self.assertFalse(sidecar.exists())
                _write_config(sidecar, {"active_category": "visual"})
                self.assertEqual("visual", category())

    def test_command_readers_follow_current_layers_without_a_writer(self) -> None:
        with self.isolated() as (_, home, project), mock.patch.dict(
            sys.modules, {"config_layering": None}
        ):
            os.environ.pop("OPENCODE_CONFIG_PATH", None)
            user = home / ".config/opencode/my_opencode.json"
            local = project.resolve() / ".opencode/my_opencode.jsonc"
            for path, mode in ((user, "default"), (local, "aggressive")):
                _write_config(
                    path,
                    {
                        "resilience": {"truncation_mode": mode},
                    },
                )
            for name in (
                "context_resilience_command",
                "learn_command",
                "lsp_command",
            ):
                sys.modules.pop(name, None)
            import context_resilience_command as resilience
            import learn_command as learn
            import lsp_command as lsp

            def assert_current(path: Path, mode: str) -> None:
                _, policy, _, source = resilience.load_state()
                self.assertEqual(mode, policy["truncation_mode"])
                self.assertEqual(path, source)
                self.assertEqual(str(path), lsp._resolve_servers()[1]["path"])
                self.assertEqual(
                    path.parent / "my_opencode/runtime/knowledge_entries.json",
                    learn.runtime_entries_path(),
                )

            assert_current(local, "aggressive")
            local.unlink()
            assert_current(user, "default")

    def test_settings_reports_use_the_layer_read_without_loading_a_writer(self) -> None:
        reports = (
            ("hooks_command", "status"),
            ("keyword_mode_command", "status"),
            ("quality_command", "status"),
            ("quality_command", "doctor"),
            ("rules_command", "status"),
            ("tmux_command", "status"),
        )
        with (
            self.isolated() as (_, home, project),
            mock.patch.dict(sys.modules, {"config_layering": None}),
        ):
            os.environ.pop("OPENCODE_CONFIG_PATH", None)
            for name, _ in reports:
                sys.modules.pop(name, None)
            user = home / ".config/opencode/my_opencode.json"
            local = project.resolve() / ".opencode/my_opencode.jsonc"
            _write_config(user, {"quality": {"profile": "fast"}})
            selected = load_layered_config()
            _write_config(local, {"quality": {"profile": "strict"}})

            for name, action in reports:
                with self.subTest(command=name, action=action):
                    command = importlib.import_module(name)
                    args = [action] if name == "hooks_command" else [action, "--json"]
                    with (
                        mock.patch.object(
                            command, "load_layered_config", return_value=selected
                        ),
                        redirect_stdout(StringIO()) as first,
                    ):
                        self.assertEqual(0, command.main(args))
                    with redirect_stdout(StringIO()) as second:
                        self.assertEqual(0, command.main(args))
                    for output, path, profile in (
                        (first.getvalue(), user, "fast"),
                        (second.getvalue(), local, "strict"),
                    ):
                        if name == "hooks_command":
                            self.assertIn(f"config: {path}", output.splitlines())
                            continue
                        report = json.loads(output)
                        self.assertEqual(str(path), report["config"])
                        if name == "quality_command":
                            self.assertEqual(profile, report["quality"]["profile"])

    def test_learn_capture_keeps_its_destination_when_a_layer_appears(self) -> None:
        import learn_command as learn

        with self.isolated() as (_, home, project):
            os.environ.pop("OPENCODE_CONFIG_PATH", None)
            user = home / ".config/opencode/my_opencode.json"
            local = project.resolve() / ".opencode/my_opencode.json"
            _write_config(user, {})
            destination = learn.runtime_entries_path()

            def collect(*args, **kwargs) -> list:
                _write_config(local, {})
                return []

            with (
                mock.patch.object(learn, "collect_pr_signals", collect),
                mock.patch.object(learn, "emit"),
            ):
                self.assertEqual(0, learn.command_capture(["--json"]))
            self.assertTrue(destination.is_file())
            self.assertFalse(learn.runtime_entries_path().exists())

    def test_strict_jsonc_parser_preserves_tokens_and_rejects_unsafe_values(self) -> None:
        with self.isolated() as (root, _home, _project):
            valid = root / "valid.jsonc"
            valid.write_text(
                '{\n  // line\n  "url": "https://example.test/a//b",\n'
                '  "marker": "/* literal */",\n  "items": [1, 2,],\n}\n',
                encoding="utf-8",
            )
            valid.chmod(PRIVATE_FILE_MODE)
            parsed = _load_json_or_jsonc(valid)
            self.assertEqual([1, 2], parsed["items"])
            self.assertEqual("/* literal */", parsed["marker"])

            invalid = {
                "empty_object_comma": "{,}",
                "empty_array_comma": "[, ]",
                "missing_value_comma": '{"value":,}',
                "missing_after_comment": '{"value": /* no value */ , // end\n}',
                "missing_item": '{"value": [1, /* gap */ ,]}',
                "open_string": '{"value": "text /* not a comment */ ,}',
                "fusion": '{"value": 1/* comment */2}',
                "unterminated": '{"value": 1 /* comment}',
                "duplicate": '{"value": 1, "value": 2}',
                "commented_duplicate": '{/* fields */"a": 1, "\\u0061": 2,}',
                "nan": '{"value": NaN}',
                "unsafe": f'{{"value": {MAX_SAFE_INTEGER + 1}}}',
                "commented_unsafe": f'{{/* n */"value": {MAX_SAFE_INTEGER + 1},}}',
                "overflow": '{"value": [1e999]}',
                "commented_overflow": '{"value": [/* n */1e999,]}',
                "root": "[]",
            }
            for name, content in invalid.items():
                with self.subTest(name=name):
                    path = root / f"{name}.jsonc"
                    path.write_text(content, encoding="utf-8")
                    path.chmod(PRIVATE_FILE_MODE)
                    with self.assertRaises((ValueError, json.JSONDecodeError)):
                        _load_json_or_jsonc(path)

    def test_jsonc_escapes_and_comments_around_trailing_commas(self) -> None:
        with self.isolated() as (root, _home, _project):
            path = root / "settings.jsonc"
            items = ['"// literal,]', "/* literal,} */", "\\", '\\"' * 4096]
            text = '{"items": [' + ", ".join(map(json.dumps, items))
            text += ' /* " */ ,// ]\r\n], /* \n } */ }'
            path.write_bytes(text.encode())
            self.assertEqual({"items": items}, _load_json_or_jsonc(path))

    def test_jsonc_error_position_after_multiline_comment(self) -> None:
        with self.isolated() as (root, _home, _project):
            path = root / "settings.jsonc"
            text = '{// header\r\n"mode": /* é\r\n☃ */ ?}'
            path.write_bytes(text.encode())
            with self.assertRaises(json.JSONDecodeError) as error:
                _load_json_or_jsonc(path)
            self.assertEqual(text.index("?"), error.exception.pos)
            self.assertEqual((3, 6), (error.exception.lineno, error.exception.colno))

    def test_config_read_limit_counts_bytes_before_decoding(self) -> None:
        with self.isolated() as (root, _home, _project):
            path = root / "settings.json"
            payload = '{"name":"café"}'.encode()
            path.write_bytes(payload.ljust(layering.MAX_CONFIG_BYTES))
            self.assertEqual({"name": "café"}, _load_json_or_jsonc(path))
            with path.open("ab") as stream:
                stream.write(b"\xff")
            with (
                path.open("rb", buffering=0) as stream,
                mock.patch.object(Path, "open", return_value=stream),
                mock.patch.object(stream, "read", side_effect=AssertionError),
                self.assertRaisesRegex(ValueError, "Config exceeds"),
            ):
                _load_json_or_jsonc(path)

    def test_config_read_limit_still_applies_when_a_file_grows(self) -> None:
        with self.isolated() as (root, _home, _project):
            path = root / "settings.json"
            path.touch()
            initial = path.stat()
            path.write_bytes(b'{"enabled":true}')
            with mock.patch.object(os, "fstat", return_value=initial):
                self.assertEqual({"enabled": True}, _load_json_or_jsonc(path))
            with path.open("ab") as stream:
                stream.truncate(2 * layering.MAX_CONFIG_BYTES)
            with path.open("rb", buffering=0) as stream:
                with (
                    mock.patch.object(Path, "open", return_value=nullcontext(stream)),
                    mock.patch.object(os, "fstat", return_value=initial),
                    self.assertRaisesRegex(ValueError, "Config exceeds"),
                ):
                    _load_json_or_jsonc(path)
                self.assertEqual(layering.MAX_CONFIG_BYTES + 1, stream.tell())

    def test_short_config_read_does_not_accept_a_valid_prefix(self) -> None:
        with self.isolated() as (root, _home, _project):
            path = root / "settings.json"
            path.write_bytes(b"{}  {}")
            with path.open("rb", buffering=0) as stream:
                read = stream.read
                with (
                    mock.patch.object(Path, "open", return_value=stream),
                    mock.patch.object(stream, "read", lambda n=2: read(min(2, n))),
                    self.assertRaises(json.JSONDecodeError),
                ):
                    _load_json_or_jsonc(path)

    def test_noop_preserves_exact_file_metadata(self) -> None:
        with self.isolated() as (root, _home, _project):
            config = root / "config.json"
            _write_config(config, {"value": 1})
            os.environ["OPENCODE_CONFIG_PATH"] = str(config)
            before_bytes = config.read_bytes()
            before = config.stat()
            result = edit_layered_config(lambda _data: None)
            after = config.stat()
            self.assertFalse(result.changed)
            self.assertFalse(result.committed)
            self.assertTrue(result.lock_released)
            self.assertEqual(before_bytes, config.read_bytes())
            self.assertEqual((before.st_dev, before.st_ino), (after.st_dev, after.st_ino))
            self.assertEqual(before.st_mtime_ns, after.st_mtime_ns)
            self.assertEqual(stat.S_IMODE(before.st_mode), stat.S_IMODE(after.st_mode))

    def test_two_processes_preserve_disjoint_nested_updates(self) -> None:
        with self.isolated() as (root, home, _project):
            config = root / "config.json"
            _write_config(config, {"domains": {}, "unknown": {"keep": True}})
            context = multiprocessing.get_context("spawn")
            output = context.Queue()
            go = root / "go"
            processes = []
            for domain in ("alpha", "beta"):
                process_home = root / f"home-{domain}"
                process_home.mkdir(mode=PRIVATE_DIRECTORY_MODE)
                process = context.Process(
                    target=_contention_writer,
                    args=(
                        str(config),
                        str(process_home),
                        str(root / f"{domain}.ready"),
                        str(go),
                        domain,
                        output,
                    ),
                )
                process.start()
                processes.append(process)
            deadline = time.monotonic() + 15
            while not all((root / f"{domain}.ready").exists() for domain in ("alpha", "beta")):
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.01)
            go.write_text("go\n", encoding="utf-8")
            for process in processes:
                process.join(timeout=10)
                self.assertEqual(0, process.exitcode)
            self.assertEqual(
                {("alpha", "PASS"), ("beta", "PASS")},
                {output.get(timeout=1) for _ in processes},
            )
            payload = json.loads(config.read_text(encoding="utf-8"))
            self.assertEqual({"alpha", "beta"}, set(payload["domains"]))
            self.assertTrue(payload["unknown"]["keep"])

    def test_partial_lock_token_publication_waits_for_owner(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            lock_path = Path(raw_tmp) / "config.lock"
            write_entered = threading.Event()
            allow_write = threading.Event()
            contender_observed_initializing = threading.Event()
            owner_acquired = threading.Event()
            release_owner = threading.Event()
            contender_acquired = threading.Event()
            results: list[tuple[str, str]] = []
            original_write = os.write
            original_inspect = _inspect_lock

            def delayed_write(descriptor: int, payload: bytes | memoryview) -> int:
                if threading.current_thread().name == "config-lock-owner":
                    write_entered.set()
                    if not allow_write.wait(timeout=5):
                        raise TimeoutError("owner token publication barrier timed out")
                return original_write(descriptor, payload)

            def observing_inspect(path: Path) -> str:
                state = original_inspect(path)
                if (
                    threading.current_thread().name == "config-lock-contender"
                    and state == "initializing"
                ):
                    contender_observed_initializing.set()
                return state

            def owner_worker() -> None:
                try:
                    lock = _acquire_lock(lock_path, time.monotonic() + 5)
                    results.append(("owner", "acquired"))
                    owner_acquired.set()
                    if not release_owner.wait(timeout=5):
                        raise TimeoutError("owner release barrier timed out")
                    _release_lock(lock)
                    results.append(("owner", "released"))
                except BaseException as error:  # pragma: no cover - asserted below.
                    results.append(("owner", f"{type(error).__name__}:{error}"))

            def contender_worker() -> None:
                try:
                    lock = _acquire_lock(lock_path, time.monotonic() + 5)
                    results.append(("contender", "acquired"))
                    contender_acquired.set()
                    _release_lock(lock)
                    results.append(("contender", "released"))
                except BaseException as error:  # pragma: no cover - asserted below.
                    results.append(("contender", f"{type(error).__name__}:{error}"))

            with mock.patch("config_layering.os.write", side_effect=delayed_write), mock.patch(
                "config_layering._inspect_lock", side_effect=observing_inspect
            ):
                owner = threading.Thread(target=owner_worker, name="config-lock-owner")
                contender = threading.Thread(
                    target=contender_worker, name="config-lock-contender"
                )
                owner.start()
                self.assertTrue(write_entered.wait(timeout=2))
                contender.start()
                self.assertTrue(contender_observed_initializing.wait(timeout=2))
                self.assertFalse(contender_acquired.is_set())
                allow_write.set()
                self.assertTrue(owner_acquired.wait(timeout=2))
                release_owner.set()
                owner.join(timeout=5)
                contender.join(timeout=5)

            self.assertFalse(owner.is_alive())
            self.assertFalse(contender.is_alive())
            self.assertEqual(("owner", "acquired"), results[0])
            self.assertCountEqual(
                [
                    ("owner", "acquired"),
                    ("owner", "released"),
                    ("contender", "acquired"),
                    ("contender", "released"),
                ],
                results,
            )
            self.assertFalse(lock_path.exists())

    def test_contender_observes_owner_release_during_token_lookup(self) -> None:
        for observation in ("missing", "unlinked", "directory_remains", "expired"):
            with (
                self.subTest(observation=observation),
                tempfile.TemporaryDirectory() as tmp,
            ):
                lock = Path(tmp) / "config.lock"
                lock.mkdir(mode=PRIVATE_DIRECTORY_MODE)
                token = lock / LOCK_OWNER_TOKEN
                token.write_bytes(b"a" * 64 + b"\n")
                token.chmod(PRIVATE_FILE_MODE)
                real_stat = os.stat

                def release_during_lookup(name, *args, **kwargs):
                    if name != LOCK_OWNER_TOKEN or "dir_fd" not in kwargs:
                        return real_stat(name, *args, **kwargs)
                    with token.open("rb") as owner:
                        token.unlink()
                        if observation != "directory_remains":
                            lock.rmdir()
                        if observation == "missing":
                            return real_stat(name, *args, **kwargs)
                        return os.fstat(owner.fileno())

                with (
                    mock.patch.object(os, "stat", release_during_lookup),
                    mock.patch.object(time, "sleep") as wait,
                ):
                    if observation in ("directory_remains", "expired"):
                        with self.assertRaises(ConfigTransactionError) as raised:
                            _acquire_lock(lock, time.monotonic())
                        self.assertEqual(
                            "config_lock_timeout", raised.exception.reason_code
                        )
                        self.assertEqual(
                            observation == "directory_remains", lock.is_dir()
                        )
                    else:
                        held = _acquire_lock(lock, time.monotonic() + 5)
                        try:
                            self.assertEqual(held.token, token.read_bytes())
                        finally:
                            _release_lock(held)
                        self.assertFalse(lock.exists())
                    wait.assert_not_called()

    def test_lock_token_rejects_stable_unsafe_and_malformed_entries(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            root = Path(raw_tmp)
            cases = ("nonregular", "hardlink", "accessible", "oversized", "malformed")
            for case in cases:
                with self.subTest(case=case):
                    lock_path = root / case
                    lock_path.mkdir(mode=PRIVATE_DIRECTORY_MODE)
                    token_path = lock_path / LOCK_OWNER_TOKEN
                    extra_link = root / f"{case}.link"
                    if case == "nonregular":
                        token_path.mkdir(mode=PRIVATE_DIRECTORY_MODE)
                    else:
                        payload = b"a" * 64 + b"\n"
                        if case == "oversized":
                            payload += b"x"
                        elif case == "malformed":
                            payload = b"z" * 64 + b"\n"
                        token_path.write_bytes(payload)
                        token_path.chmod(
                            0o640 if case == "accessible" else PRIVATE_FILE_MODE
                        )
                        if case == "hardlink":
                            os.link(token_path, extra_link)

                    with self.assertRaises(ConfigTransactionError) as raised:
                        _inspect_lock(lock_path)
                    self.assertEqual("config_lock_unsafe", raised.exception.reason_code)

                    if extra_link.exists():
                        extra_link.unlink()
                    if token_path.is_dir():
                        token_path.rmdir()
                    else:
                        token_path.unlink()
                    lock_path.rmdir()

    def test_native_profile_is_neither_a_settings_source_nor_a_write_destination(self) -> None:
        with self.isolated() as (_, home, _):
            os.environ.pop("OPENCODE_CONFIG_PATH", None)
            directory = home / ".config/opencode"
            native = directory / "lean-v2.json"
            _write_config(native, {"providers": {"private": {}}})
            link = directory / "opencode.json"
            link.symlink_to(native.name)
            original = native.read_bytes()
            user = directory / "my_opencode.json"
            self.assertEqual(({}, user), load_layered_config())
            self.assertEqual(user, resolve_write_path())
            edit_layered_config(lambda data: data.update({"quality": {"profile": "strict"}}))
            self.assertEqual({"quality": {"profile": "strict"}}, json.loads(user.read_bytes()))
            self.assertEqual(original, native.read_bytes())
            self.assertTrue(link.is_symlink())

            user.unlink()
            user.symlink_to(link)
            with self.assertRaises(ConfigTransactionError) as failure:
                edit_layered_config(lambda data: data.clear())
            self.assertEqual("config_alias_collision", failure.exception.reason_code)
            self.assertEqual(original, native.read_bytes())

    def test_native_profile_in_a_symlink_chain_is_protected_before_mutation(self) -> None:
        with self.isolated() as (root, _home, _project):
            target = root / "custom-profile.json"
            _write_config(target, {"default_agent": "build"})
            profile = root / "opencode.jsonc"
            profile.symlink_to(target)
            alias = root / "settings.json"
            alias.symlink_to(profile)
            os.environ["OPENCODE_CONFIG_PATH"] = str(alias)
            mutate = mock.Mock()
            with self.assertRaises(ConfigTransactionError) as raised:
                edit_layered_config(mutate)
            self.assertEqual("config_alias_collision", raised.exception.reason_code)
            mutate.assert_not_called()
            self.assertEqual({"default_agent": "build"}, json.loads(target.read_bytes()))

    def test_parent_and_final_symlinks_are_preserved(self) -> None:
        with self.isolated() as (root, home, project):
            repo = root / "repo"
            repo.mkdir(mode=PRIVATE_DIRECTORY_MODE)
            target = repo / "settings.json"
            _write_config(target, {"value": 1, "unknown": "keep"})
            config_dir = home / ".config" / "opencode"
            config_dir.mkdir(parents=True, mode=PRIVATE_DIRECTORY_MODE)
            link_parent = config_dir / "my_opencode"
            link_parent.symlink_to(repo, target_is_directory=True)
            link = config_dir / "my_opencode.json"
            link.symlink_to(link_parent / "settings.json")
            os.environ.pop("OPENCODE_CONFIG_PATH", None)

            result = edit_layered_config(lambda data: data.update({"value": 2}))

            self.assertTrue(result.committed)
            self.assertTrue(link.is_symlink())
            self.assertTrue(link_parent.is_symlink())
            self.assertEqual(2, json.loads(target.read_text(encoding="utf-8"))["value"])
            self.assertEqual("keep", json.loads(target.read_text(encoding="utf-8"))["unknown"])
            self.assertFalse((project / ".opencode").exists())

    def test_pre_mutation_symlink_retarget_retries_but_mutates_once(self) -> None:
        with self.isolated() as (root, _home, _project):
            first = root / "first.json"
            second = root / "second.json"
            _write_config(first, {"value": 1})
            _write_config(second, {"value": 10})
            link = root / "config.json"
            link.symlink_to(first)
            os.environ["OPENCODE_CONFIG_PATH"] = str(link)
            injected = False
            calls = 0

            def inject(phase: str) -> None:
                nonlocal injected
                if phase == "after_target_locks" and not injected:
                    link.unlink()
                    link.symlink_to(second)
                    injected = True

            def mutate(data: dict[str, object]) -> None:
                nonlocal calls
                calls += 1
                data["value"] = int(data["value"]) + 1

            result = edit_layered_config(mutate, _failure_injector=inject)
            self.assertTrue(result.committed)
            self.assertEqual(1, calls)
            self.assertEqual(1, json.loads(first.read_text(encoding="utf-8"))["value"])
            self.assertEqual(11, json.loads(second.read_text(encoding="utf-8"))["value"])
            self.assertTrue(link.is_symlink())

    def test_post_mutation_symlink_change_fails_without_victim_write(self) -> None:
        with self.isolated() as (root, _home, _project):
            original = root / "original.json"
            victim = root / "victim.json"
            _write_config(original, {"value": 1})
            _write_config(victim, {"victim": True})
            link = root / "config.json"
            link.symlink_to(original)
            os.environ["OPENCODE_CONFIG_PATH"] = str(link)
            victim_before = victim.read_bytes()
            injected = False

            def inject(phase: str) -> None:
                nonlocal injected
                if phase == "after_stage_fsync" and not injected:
                    link.unlink()
                    link.symlink_to(victim)
                    injected = True

            with self.assertRaises(ConfigTransactionError) as raised:
                edit_layered_config(
                    lambda data: data.update({"value": 2}),
                    _failure_injector=inject,
                )
            self.assertEqual("config_snapshot_changed", raised.exception.reason_code)
            self.assertFalse(raised.exception.committed)
            self.assertEqual({"value": 1}, json.loads(original.read_text(encoding="utf-8")))
            self.assertEqual(victim_before, victim.read_bytes())
            self.assertFalse(any(item.name.startswith(STAGE_PREFIX) for item in root.iterdir()))

    def test_symlink_dotdot_components_follow_os_path_semantics(self) -> None:
        with self.isolated() as (root, _home, _project):
            safe = root / "safe"
            other = root / "other"
            inner = other / "inner"
            safe.mkdir(mode=PRIVATE_DIRECTORY_MODE)
            inner.mkdir(parents=True, mode=PRIVATE_DIRECTORY_MODE)
            target = other / "config.json"
            decoy = safe / "config.json"
            _write_config(target, {"value": 1})
            _write_config(decoy, {"value": 99})

            outer_link = safe / "outer-link"
            outer_link.symlink_to(inner, target_is_directory=True)
            os.environ["OPENCODE_CONFIG_PATH"] = os.fspath(
                outer_link / ".." / "config.json"
            )
            edit_layered_config(lambda data: data.update({"value": 2}))
            self.assertEqual(2, json.loads(target.read_text())["value"])
            self.assertEqual(99, json.loads(decoy.read_text())["value"])

            raw_link = safe / "raw-link"
            raw_link.symlink_to("../other/inner/..", target_is_directory=True)
            os.environ["OPENCODE_CONFIG_PATH"] = os.fspath(raw_link / "config.json")
            edit_layered_config(lambda data: data.update({"value": 3}))
            self.assertEqual(3, json.loads(target.read_text())["value"])
            self.assertEqual(99, json.loads(decoy.read_text())["value"])

    def test_post_lock_same_union_retarget_fails_before_mutators(self) -> None:
        with self.isolated() as (root, _home, _project):
            layered = root / "a.json"
            shared = root / "b.json"
            third = root / "c.json"
            _write_config(layered, {"layered": 1})
            _write_config(shared, {"shared": 1})
            _write_config(third, {"third": 1})
            first_alias = root / "first-b.json"
            second_alias = root / "second-b.json"
            first_alias.symlink_to(shared)
            second_alias.symlink_to(shared)
            os.environ["OPENCODE_CONFIG_PATH"] = str(layered)
            calls: list[str] = []
            injected = False

            def inject(phase: str) -> None:
                nonlocal injected
                if phase == "after_target_locks" and not injected:
                    first_alias.unlink()
                    first_alias.symlink_to(layered)
                    injected = True

            participants = (
                ConfigFileParticipant(first_alias, lambda data: calls.append("first")),
                ConfigFileParticipant(second_alias, lambda data: calls.append("second")),
                ConfigFileParticipant(third, lambda data: calls.append("third")),
            )
            with self.assertRaises(ConfigTransactionError) as raised:
                edit_layered_config(
                    lambda data: calls.append("layered"),
                    direct_participants=participants,
                    _failure_injector=inject,
                )
            self.assertEqual("config_alias_collision", raised.exception.reason_code)
            self.assertEqual([], calls)
            self.assertEqual({"layered": 1}, json.loads(layered.read_text()))

    def test_ambiguous_darwin_case_alias_fails_before_mutation(self) -> None:
        with self.isolated() as (root, _home, _project), mock.patch(
            "config_layering.sys.platform", "darwin"
        ):
            calls: list[str] = []
            with self.assertRaises(ConfigTransactionError) as raised:
                edit_config_batch(
                    (
                        ConfigFileParticipant(
                            root / "Case.json", lambda data: calls.append("upper")
                        ),
                        ConfigFileParticipant(
                            root / "case.json", lambda data: calls.append("lower")
                        ),
                    )
                )
            self.assertEqual("config_alias_collision", raised.exception.reason_code)
            self.assertEqual([], calls)

    def test_darwin_unicode_alias_fails_before_mutation(self) -> None:
        with (
            self.isolated() as (root, _home, _project),
            mock.patch("config_layering.sys.platform", "darwin"),
        ):
            mutate = mock.Mock()
            with self.assertRaises(ConfigTransactionError) as raised:
                edit_config_batch(
                    (
                        ConfigFileParticipant(root / "Caf\u00e9.json", mutate),
                        ConfigFileParticipant(root / "cafe\u0301.json", mutate),
                    )
                )
            self.assertEqual("config_alias_collision", raised.exception.reason_code)
            mutate.assert_not_called()

    def test_destination_and_stage_swaps_fail_before_replacement(self) -> None:
        with self.isolated() as (root, _home, _project):
            config = root / "config.json"
            _write_config(config, {"value": 1})
            os.environ["OPENCODE_CONFIG_PATH"] = str(config)
            injected = False

            def swap_destination(phase: str) -> None:
                nonlocal injected
                if phase == "before_replace" and not injected:
                    replacement = root / "replacement.json"
                    _write_config(replacement, {"attacker": True})
                    os.replace(replacement, config)
                    injected = True

            with self.assertRaises(ConfigTransactionError) as raised:
                edit_layered_config(
                    lambda data: data.update({"value": 2}),
                    _failure_injector=swap_destination,
                )
            self.assertEqual("config_snapshot_changed", raised.exception.reason_code)
            self.assertEqual({"attacker": True}, json.loads(config.read_text()))
            self.assertFalse(any(item.name.startswith(STAGE_PREFIX) for item in root.iterdir()))

            _write_config(config, {"value": 1})
            swapped_stage: Path | None = None

            def swap_stage(phase: str) -> None:
                nonlocal swapped_stage
                if phase == "before_replace" and swapped_stage is None:
                    swapped_stage = next(root.glob(f"{STAGE_PREFIX}*"))
                    swapped_stage.unlink()
                    _write_config(swapped_stage, {"attacker": True})

            with self.assertRaises(ConfigTransactionError) as raised:
                edit_layered_config(
                    lambda data: data.update({"value": 2}),
                    _failure_injector=swap_stage,
                )
            self.assertEqual("config_stage_changed", raised.exception.reason_code)
            self.assertEqual({"value": 1}, json.loads(config.read_text()))
            assert swapped_stage is not None
            self.assertTrue(swapped_stage.exists())

    def test_stage_descriptors_close_on_success_failure_and_partial_commit(self) -> None:
        with self.isolated() as (root, _home, _project):
            success = root / "success.json"
            failure = root / "failure.json"
            first = root / "first.json"
            second = root / "second.json"
            for path in (success, failure, first, second):
                _write_config(path, {"value": 1})

            real_open = layering.os.open
            real_close = layering.os.close
            stage_opens: list[int] = []
            stage_closes: list[int] = []
            active_stage_fds: set[int] = set()

            def tracked_open(path, *args, **kwargs):
                descriptor = real_open(path, *args, **kwargs)
                if isinstance(path, str) and path.startswith(STAGE_PREFIX):
                    stage_opens.append(descriptor)
                    active_stage_fds.add(descriptor)
                return descriptor

            def tracked_close(descriptor: int) -> None:
                if descriptor in active_stage_fds:
                    stage_closes.append(descriptor)
                    active_stage_fds.remove(descriptor)
                real_close(descriptor)

            with mock.patch.object(
                layering.os,
                "open",
                side_effect=tracked_open,
            ), mock.patch.object(
                layering.os,
                "close",
                side_effect=tracked_close,
            ):
                self.assertTrue(
                    edit_config_batch(
                        (
                            ConfigFileParticipant(
                                success,
                                lambda data: data.update({"value": 2}),
                            ),
                        )
                    ).committed
                )

                def fail_before_replace(phase: str) -> None:
                    if phase == "before_replace":
                        raise RuntimeError("injected pre-replace failure")

                with self.assertRaises(ConfigTransactionError):
                    edit_config_batch(
                        (
                            ConfigFileParticipant(
                                failure,
                                lambda data: data.update({"value": 2}),
                            ),
                        ),
                        _failure_injector=fail_before_replace,
                    )

                replaced = 0

                def fail_after_first_replace(phase: str) -> None:
                    nonlocal replaced
                    if phase == "after_replace":
                        replaced += 1
                        if replaced == 1:
                            raise RuntimeError("injected partial commit")

                with self.assertRaises(ConfigTransactionError) as partial:
                    edit_config_batch(
                        (
                            ConfigFileParticipant(
                                first,
                                lambda data: data.update({"value": 2}),
                            ),
                            ConfigFileParticipant(
                                second,
                                lambda data: data.update({"value": 2}),
                            ),
                        ),
                        _failure_injector=fail_after_first_replace,
                    )
                self.assertEqual("partial_commit", partial.exception.reason_code)

            self.assertEqual(4, len(stage_opens))
            self.assertEqual(stage_opens, stage_closes)
            self.assertEqual(set(), active_stage_fds)
            self.assertFalse(
                any(item.name.startswith(STAGE_PREFIX) for item in root.iterdir())
            )

    def test_malformed_state_fails_closed_and_bool_number_change_commits(self) -> None:
        with self.isolated() as (root, _home, _project):
            malformed = root / "malformed.json"
            malformed.write_bytes(b"{\xff")
            malformed.chmod(PRIVATE_FILE_MODE)
            before = malformed.read_bytes()
            with self.assertRaises(ConfigTransactionError) as raised:
                edit_config_batch(
                    (
                        ConfigFileParticipant(
                            malformed, lambda data: data.update({"repaired": True})
                        ),
                    )
                )
            self.assertEqual("config_invalid_utf8", raised.exception.reason_code)
            self.assertEqual(before, malformed.read_bytes())

            typed = root / "typed.json"
            _write_config(typed, {"value": 1})
            result = edit_config_batch(
                (ConfigFileParticipant(typed, lambda data: data.update({"value": True})),)
            )
            self.assertTrue(result.committed)
            self.assertIs(True, json.loads(typed.read_text())["value"])

    def test_first_replace_failure_has_replace_phase_and_ordered_results(self) -> None:
        with self.isolated() as (root, _home, _project):
            first = root / "a.json"
            second = root / "b.json"
            _write_config(first, {"value": 1})
            _write_config(second, {"value": 1})
            original_replace = os.replace

            def fail_stage_replace(source, target, *args, **kwargs):
                if os.fspath(source).startswith(STAGE_PREFIX):
                    raise OSError(5, "injected replacement failure")
                return original_replace(source, target, *args, **kwargs)

            with mock.patch("config_layering.os.replace", side_effect=fail_stage_replace):
                with self.assertRaises(ConfigTransactionError) as raised:
                    edit_config_batch(
                        (
                            ConfigFileParticipant(
                                second, lambda data: data.update({"value": 2})
                            ),
                            ConfigFileParticipant(
                                first, lambda data: data.update({"value": 2})
                            ),
                        )
                    )
            error = raised.exception
            self.assertEqual("config_replace_failed", error.reason_code)
            self.assertEqual("replace", error.phase)
            self.assertFalse(error.committed)
            self.assertEqual(
                [str(second.resolve()), str(first.resolve())],
                [str(item.canonical_path) for item in error.file_results],
            )
            self.assertEqual([False, False], [item.committed for item in error.file_results])

    def test_plan_and_session_reads_follow_current_layers_without_writer(self) -> None:
        with self.isolated() as (root, home, project):
            os.environ.pop("OPENCODE_CONFIG_PATH", None)
            os.environ.pop("MY_OPENCODE_PLAN_RUNTIME_PATH", None)
            user = home / ".config/opencode/my_opencode.json"
            local = project.resolve() / ".opencode/my_opencode.jsonc"
            _write_config(user, {"session_index": {"max_sessions": 17}})
            _write_config(local, {"session_index": {"max_sessions": 4}})
            for path, state in ((user, "idle"), (local, "paused")):
                _write_config(
                    path.parent / "my_opencode/runtime/plan_execution.json",
                    {"status": state},
                )

            with mock.patch.dict(sys.modules, {"config_layering": None}):
                for name in (
                    "plan_execution_runtime",
                    "session_metadata_index",
                    "budget_command",
                    "start_work_command",
                    "resume_command",
                    "session_digest",
                ):
                    sys.modules.pop(name, None)
                import budget_command
                import resume_command
                import session_digest
                import session_metadata_index
                import start_work_command

                def assert_current(path: Path, state: str, limit: int) -> None:
                    runtime, source = start_work_command.read_runtime_state()
                    self.assertEqual((path, state), (source, runtime["status"]))
                    self.assertEqual(path, budget_command._load()[1])
                    self.assertEqual((runtime, path), resume_command._load_runtime()[1:])
                    self.assertEqual(
                        state, session_digest.collect_plan_execution_snapshot()["status"]
                    )
                    self.assertEqual(
                        limit, session_metadata_index._load_policy()["max_sessions"]
                    )

                assert_current(local, "paused", 4)
                local.unlink()
                assert_current(user, "idle", 17)
                override = root / "override.json"
                _write_config(
                    override,
                    {
                        "plan_execution": {"status": "completed"},
                        "session_index": {"max_sessions": 2},
                    },
                )
                os.environ["OPENCODE_CONFIG_PATH"] = str(override)
                assert_current(override, "completed", 2)

    def test_plan_runtime_compare_and_swap_rejects_stale_snapshot(self) -> None:
        with self.isolated() as (root, _home, _project):
            config = root / "config.json"
            runtime = root / "runtime.json"
            _write_config(config, {})
            _write_config(runtime, {"version": 1})
            os.environ["OPENCODE_CONFIG_PATH"] = str(config)
            os.environ["MY_OPENCODE_PLAN_RUNTIME_PATH"] = str(runtime)
            save_plan_execution_state(
                {},
                config,
                {"version": 2},
                expected_runtime={"version": 1},
            )
            with self.assertRaises(ConfigTransactionError) as raised:
                save_plan_execution_state(
                    {},
                    config,
                    {"version": 3},
                    expected_runtime={"version": 1},
                )
            self.assertEqual("plan_runtime_stale", raised.exception.reason_code)
            self.assertEqual({"version": 2}, json.loads(runtime.read_text()))

    def test_lock_token_swap_safety_and_reverse_release_order(self) -> None:
        with self.isolated() as (root, _home, _project):
            registry = _lock_registry()
            missing_token_path = registry / f"test-{uuid.uuid4().hex}.lock"
            lock = _acquire_lock(missing_token_path, time.monotonic() + 1)
            (missing_token_path / LOCK_OWNER_TOKEN).unlink()
            with self.assertRaises(ConfigTransactionError) as raised:
                _release_lock(lock)
            self.assertEqual("config_lock_release_failed", raised.exception.reason_code)
            missing_token_path.rmdir()

            swapped_path = registry / f"test-{uuid.uuid4().hex}.lock"
            displaced = registry / f"test-{uuid.uuid4().hex}.displaced"
            lock = _acquire_lock(swapped_path, time.monotonic() + 1)
            swapped_path.rename(displaced)
            swapped_path.mkdir(mode=PRIVATE_DIRECTORY_MODE)
            replacement_token = swapped_path / LOCK_OWNER_TOKEN
            replacement_token.write_bytes(b"f" * 64 + b"\n")
            replacement_token.chmod(PRIVATE_FILE_MODE)
            with self.assertRaises(ConfigTransactionError):
                _release_lock(lock)
            self.assertTrue(replacement_token.exists())
            replacement_token.unlink()
            swapped_path.rmdir()
            (displaced / LOCK_OWNER_TOKEN).unlink()
            displaced.rmdir()

            config = root / "config.json"
            _write_config(config, {"value": 1})
            acquired: list[Path] = []
            released: list[Path] = []
            original_acquire = _acquire_lock
            original_release = _release_lock

            def record_acquire(path: Path, deadline: float):
                owned = original_acquire(path, deadline)
                acquired.append(path)
                return owned

            def record_release(owned, failure_injector=None):
                released.append(owned.path)
                return original_release(owned, failure_injector)

            with mock.patch(
                "config_layering._acquire_lock", side_effect=record_acquire
            ), mock.patch("config_layering._release_lock", side_effect=record_release):
                edit_config_batch(
                    (
                        ConfigFileParticipant(
                            config, lambda data: data.update({"value": 2})
                        ),
                    )
                )
            self.assertEqual(list(reversed(acquired)), released)

    def test_exempt_append_rejects_candidate_alias(self) -> None:
        with self.isolated() as (root, _home, _project):
            config = root / "config.json"
            _write_config(config, {"value": 1})
            os.environ["OPENCODE_CONFIG_PATH"] = str(config)
            with self.assertRaises(ConfigTransactionError) as raised:
                append_exempt_text_line(config, "not-json")
            self.assertEqual("config_alias_collision", raised.exception.reason_code)
            self.assertEqual({"value": 1}, json.loads(config.read_text()))

            audit = root / "audit.jsonl"
            self.assertTrue(append_exempt_text_line(audit, '{"event":1}'))
            self.assertEqual(['{"event":1}'], audit.read_text().splitlines())

    def test_exempt_append_reports_partial_and_release_commit_metadata(self) -> None:
        with self.isolated() as (root, _home, _project):
            config = root / "config.json"
            _write_config(config, {"value": 1})
            os.environ["OPENCODE_CONFIG_PATH"] = str(config)
            audit = root / "partial.jsonl"
            payload = b"abcdef\n"
            payload_calls = 0
            original_write = os.write

            def partial_write(descriptor: int, data) -> int:
                nonlocal payload_calls
                raw = bytes(data)
                if raw in {payload, payload[2:]}:
                    payload_calls += 1
                    if payload_calls == 1:
                        return original_write(descriptor, raw[:2])
                    raise OSError(5, "injected partial append")
                return original_write(descriptor, data)

            with mock.patch("config_layering.os.write", side_effect=partial_write):
                with self.assertRaises(ConfigTransactionError) as raised:
                    append_exempt_text_line(audit, "abcdef")
            error = raised.exception
            self.assertEqual("committed_durability_uncertain", error.reason_code)
            self.assertTrue(error.committed)
            self.assertEqual("uncertain", error.durability)
            self.assertEqual(b"ab", audit.read_bytes())

            release_audit = root / "release.jsonl"
            with self.assertRaises(ConfigTransactionError) as raised:
                append_exempt_text_line(
                    release_audit,
                    "committed",
                    _failure_injector=lambda phase: (
                        (_ for _ in ()).throw(RuntimeError("release sync"))
                        if phase == "after_lock_remove"
                        else None
                    ),
                )
            error = raised.exception
            self.assertEqual("committed_lock_release_failed", error.reason_code)
            self.assertTrue(error.committed)
            self.assertEqual("synced", error.durability)
            self.assertTrue(error.lock_released)
            self.assertEqual("committed\n", release_audit.read_text())

    def test_inventory_detects_changes_to_either_end_of_a_move(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "move.py"

            def sinks(call: str):
                fixture.write_text(call, encoding="utf-8")
                return analyze_python(fixture).sinks

            for method in ("replace", "rename"):
                with self.subTest(method=method):
                    original = sinks(f"staged.{method}(state)")
                    self.assertEqual(original, sinks(f"staged.{method}(target=state)"))
                    self.assertNotEqual(original, sinks(f"staged.{method}(config)"))
                    self.assertNotEqual(original, sinks(f"other.{method}(state)"))
                    self.assertEqual(
                        sinks(f"os.{method}(src=staged, dst=state)"),
                        sinks(f"os.{method}(staged, state)"),
                    )
            self.assertFalse(sinks("text.replace('old', 'new')\nstamp.replace(year=2026)"))

    def test_inventory_counts_shared_state_writes_by_destination(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "receipts.py"
            fixture.write_text(
                "atomic_write_json(receipt, pending)\n"
                "atomic_write_json(payload=done, path=receipt)\n",
                encoding="utf-8",
            )
            self.assertEqual([2], list(analyze_python(fixture).sinks.values()))
            fixture.write_text(
                fixture.read_text(encoding="utf-8").replace("path=receipt", "path=config"),
                encoding="utf-8",
            )
            self.assertEqual([1, 1], list(analyze_python(fixture).sinks.values()))

    def test_inventory_rejects_unmatched_direct_config_writer_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            fixture = Path(raw_tmp) / "untracked_config_writer.py"
            fixture.write_text(
                "from pathlib import Path\n"
                "import os\n"
                "Path(os.environ['OPENCODE_CONFIG_PATH']).write_text('{}')\n",
                encoding="utf-8",
            )
            report = inventory(extra_python_paths=(fixture,))
            self.assertEqual("FAIL", report["result"])
            self.assertTrue(
                any(
                    "unmatched global sink" in problem
                    and "untracked_config_writer.py" in problem
                    for problem in report["problems"]
                )
            )

    def test_hardlink_and_broken_symlink_fail_closed(self) -> None:
        with self.isolated() as (root, _home, _project):
            victim = root / "victim.json"
            _write_config(victim, {"victim": True})
            victim_before = victim.read_bytes()
            for attack in ("hardlink", "broken"):
                with self.subTest(attack=attack):
                    candidate = root / f"{attack}.json"
                    if attack == "hardlink":
                        os.link(victim, candidate)
                    else:
                        candidate.symlink_to(root / "missing.json")
                    os.environ["OPENCODE_CONFIG_PATH"] = str(candidate)
                    with self.assertRaises(ConfigTransactionError):
                        edit_layered_config(lambda data: data.update({"changed": True}))
                    self.assertEqual(victim_before, victim.read_bytes())

    def test_timeout_validation_and_existing_lock_deadline(self) -> None:
        with self.isolated() as (root, _home, _project):
            config = root / "config.json"
            _write_config(config, {"value": 1})
            os.environ["OPENCODE_CONFIG_PATH"] = str(config)
            for timeout in (float("nan"), float("inf"), float("-inf")):
                with self.subTest(timeout=timeout), self.assertRaises(
                    ConfigTransactionError
                ) as raised:
                    edit_layered_config(lambda _data: None, timeout_ms=timeout)
                self.assertEqual("config_invalid_timeout", raised.exception.reason_code)

            # A synthetic owner must not block other test runs or real writers.
            registry = root / "locks"
            registry.mkdir(mode=PRIVATE_DIRECTORY_MODE)
            lock = registry / _lock_name("namespace:layered-config")
            lock.mkdir(mode=PRIVATE_DIRECTORY_MODE)
            token = lock / LOCK_OWNER_TOKEN
            token.write_bytes(b"a" * 64 + b"\n")
            token.chmod(PRIVATE_FILE_MODE)
            with mock.patch.object(layering, "_lock_registry", return_value=registry):
                started = time.monotonic()
                with self.assertRaises(ConfigTransactionError) as raised:
                    edit_layered_config(lambda _data: None, timeout_ms=60)
                elapsed = time.monotonic() - started
            self.assertEqual("config_lock_timeout", raised.exception.reason_code)
            self.assertGreaterEqual(elapsed, 0.04)
            self.assertLess(elapsed, 0.5)
            self.assertEqual(b"a" * 64 + b"\n", token.read_bytes())

    def test_batch_alias_composition_and_partial_commit_metadata(self) -> None:
        with self.isolated() as (root, _home, _project):
            first = root / "a.json"
            second = root / "b.json"
            alias = root / "alias.json"
            _write_config(first, {"count": 0})
            _write_config(second, {"value": 0})
            alias.symlink_to(first)

            result = edit_config_batch(
                (
                    ConfigFileParticipant(first, lambda data: data.update({"count": 1})),
                    ConfigFileParticipant(alias, lambda data: data.update({"extra": True})),
                )
            )
            self.assertTrue(result.committed)
            self.assertEqual(
                {"count": 1, "extra": True},
                json.loads(first.read_text(encoding="utf-8")),
            )
            self.assertTrue(alias.is_symlink())

            first_before = first.read_bytes()

            def inject(phase: str) -> None:
                if phase == f"after_replace:{first.resolve()}":
                    raise RuntimeError("partial")

            with self.assertRaises(ConfigTransactionError) as raised:
                edit_config_batch(
                    (
                        ConfigFileParticipant(first, lambda data: data.update({"count": 2})),
                        ConfigFileParticipant(second, lambda data: data.update({"value": 2})),
                    ),
                    _failure_injector=inject,
                )
            error = raised.exception
            self.assertEqual("partial_commit", error.reason_code)
            self.assertTrue(error.committed)
            self.assertTrue(error.lock_released)
            self.assertEqual([True, False], [item.committed for item in error.file_results])
            self.assertNotEqual(first_before, first.read_bytes())
            self.assertEqual(0, json.loads(second.read_text(encoding="utf-8"))["value"])

    def test_commit_and_release_failure_metadata(self) -> None:
        with self.isolated() as (root, _home, _project):
            config = root / "config.json"
            _write_config(config, {"value": 1})
            os.environ["OPENCODE_CONFIG_PATH"] = str(config)

            with self.assertRaises(ConfigTransactionError) as raised:
                edit_layered_config(
                    lambda data: data.update({"value": 2}),
                    _failure_injector=lambda phase: (
                        (_ for _ in ()).throw(RuntimeError("sync"))
                        if phase == "before_directory_sync"
                        else None
                    ),
                )
            self.assertEqual(
                "committed_durability_uncertain", raised.exception.reason_code
            )
            self.assertTrue(raised.exception.committed)
            self.assertTrue(raised.exception.lock_released)
            self.assertEqual(2, json.loads(config.read_text(encoding="utf-8"))["value"])

            injected = False

            def fail_release(phase: str) -> None:
                nonlocal injected
                if phase == "after_lock_remove" and not injected:
                    injected = True
                    raise RuntimeError("release sync")

            with self.assertRaises(ConfigTransactionError) as raised:
                edit_layered_config(
                    lambda data: data.update({"value": 3}),
                    _failure_injector=fail_release,
                )
            self.assertEqual(
                "committed_lock_release_failed", raised.exception.reason_code
            )
            self.assertTrue(raised.exception.committed)
            self.assertTrue(raised.exception.lock_released)


if __name__ == "__main__":
    unittest.main()
