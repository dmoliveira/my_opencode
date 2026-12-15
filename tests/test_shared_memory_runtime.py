from __future__ import annotations

import importlib
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


class SharedMemoryRelationshipTest(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = importlib.import_module("shared_memory_runtime")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.conn = self.runtime.connect(Path(temp.name) / "shared.db")
        self.addCleanup(self.conn.close)

    def add(
        self,
        ref: str | None,
        cwd: str,
        session: str = "shared",
        *,
        links: list[str] | None = None,
    ) -> str:
        return self.runtime.add_memory(
            self.conn,
            title="note",
            content="content",
            summary=None,
            kind="note",
            scope="repo",
            namespace="test",
            tags=[],
            links=links,
            source_type="digest",
            source_ref=ref,
            confidence=60,
            session_id=session,
            cwd=cwd,
        ).memory_id

    def test_one_directory_needs_no_git_and_keeps_link_order(self) -> None:
        target = self.add(None, "/same", links=["manual"])
        self.add(None, "/same")
        old = self.add("old", "/same")
        self.add("new", "/same")
        self.conn.execute(
            "UPDATE memories SET updated_at = '2001-01-01T00:00:00Z' WHERE id = ?",
            (old,),
        )
        self.conn.commit()
        with patch.object(self.runtime, "_repo_identity") as git:
            self.assertEqual(4, self.runtime.derive_relationship_links(self.conn))
            self.assertEqual(0, self.runtime.derive_relationship_links(self.conn))
            git.assert_not_called()
        records = {r.memory_id: r for r in self.runtime.active_memory_records(self.conn)}
        self.assertEqual(
            ["manual", "memory-ref:new", "memory-ref:old"], records[target].links
        )

    def test_malformed_active_row_prevents_all_link_writes(self) -> None:
        self.add("first", "/same")
        self.add("second", "/same")
        last = self.add(None, "/other", "unrelated")
        for assignment, error in (
            ("tags_json = '{bad'", json.JSONDecodeError),
            ("links_json = '{bad'", json.JSONDecodeError),
            ("links_json = 'null'", TypeError),
            ("confidence = 'bad'", ValueError),
            ("content = CAST(x'ff' AS TEXT)", sqlite3.OperationalError),
        ):
            with self.subTest(assignment=assignment):
                self.conn.execute(
                    f"UPDATE memories SET {assignment}, updated_at = '2000-01-01' WHERE id = ?",
                    (last,),
                )
                before = self.conn.total_changes
                with self.assertRaises(error):
                    self.runtime.derive_relationship_links(self.conn)
                self.assertEqual(before, self.conn.total_changes)
                self.assertTrue(self.conn.in_transaction)
                self.conn.rollback()

    def test_link_scan_checks_unused_text_before_decoding_json(self) -> None:
        first = self.add("first", "/same")
        last = self.add("second", "/same")
        self.conn.execute("UPDATE memories SET tags_json = '{bad' WHERE id = ?", (first,))
        self.conn.execute(
            "UPDATE memories SET title = CAST(x'ff' AS TEXT), "
            "updated_at = '2000-01-01' WHERE id = ?",
            (last,),
        )
        with self.assertRaises(sqlite3.OperationalError):
            self.runtime.derive_relationship_links(self.conn)
        self.conn.execute("UPDATE memories SET archived = 1 WHERE id = ?", (last,))
        with self.assertRaises(json.JSONDecodeError):
            self.runtime.derive_relationship_links(self.conn)

    def test_shared_input_links_stay_independent_and_fresh(self) -> None:
        first = self.add("first", "/same", links=["manual"])
        second = self.add("second", "/same", links=["manual"])
        third = self.add(None, "/same", "other", links=["manual"])
        self.assertEqual(2, self.runtime.derive_relationship_links(self.conn))
        records = {r.memory_id: r for r in self.runtime.active_memory_records(self.conn)}
        self.assertEqual(["manual", "memory-ref:second"], records[first].links)
        self.assertEqual(["manual", "memory-ref:first"], records[second].links)
        self.assertEqual(["manual"], records[third].links)
        self.conn.execute("UPDATE memories SET links_json = ?", ('[" x ", "x"]',))
        self.conn.commit()
        self.assertEqual(3, self.runtime.derive_relationship_links(self.conn))
        records = {r.memory_id: r for r in self.runtime.active_memory_records(self.conn)}
        self.assertEqual(["x", "memory-ref:second"], records[first].links)
        self.assertEqual(["x", "memory-ref:first"], records[second].links)
        self.assertEqual(["x"], records[third].links)

    def test_link_scan_uses_column_names_and_preserves_reader_state(self) -> None:
        self.add("first", "/same")
        self.add("second", "/same")
        columns = reversed(list(self.runtime.SCHEMA_COLUMNS["memories"]))
        self.conn.execute(
            f"CREATE TEMP TABLE memories AS SELECT {', '.join(columns)} FROM main.memories"
        )
        self.assertEqual(2, self.runtime.derive_relationship_links(self.conn))
        self.conn.execute("BEGIN")
        self.assertEqual(0, self.runtime.derive_relationship_links(self.conn))
        self.assertTrue(self.conn.in_transaction)
        rows = self.conn.execute("SELECT source_ref, links_json FROM memories")
        self.assertEqual(
            {"first": ["memory-ref:second"], "second": ["memory-ref:first"]},
            {row["source_ref"]: json.loads(row["links_json"]) for row in rows},
        )

    def test_repository_identity_is_shared_only_within_one_promotion(self) -> None:
        paths = {Path("/one"): "repo", Path("/linked"): "repo", Path("/other"): "other"}
        target = self.add(None, "/one", links=["manual", "memory-ref:old"])
        self.add("old", "/one")
        self.add("new", "/linked")
        self.add("outside", "/other")
        self.add("unique", "/singleton", "alone")
        self.add(None, "/unreferenced", "empty")
        self.add(None, "/unreferenced", "empty")
        self.add("separate", "/one", "second")
        self.add(None, "/linked", "second")
        archived = self.add("archived", "/inactive")
        self.conn.execute("UPDATE memories SET archived = 1 WHERE id = ?", (archived,))
        self.conn.commit()

        with patch.object(self.runtime, "_repo_identity", side_effect=paths.__getitem__) as git:
            self.assertEqual(4, self.runtime.derive_relationship_links(self.conn))
            self.assertCountEqual(paths, [call.args[0] for call in git.call_args_list])
            records = {r.memory_id: r for r in self.runtime.active_memory_records(self.conn)}
            self.assertEqual(
                ["manual", "memory-ref:old", "memory-ref:new"], records[target].links
            )
            self.assertEqual(0, self.runtime.derive_relationship_links(self.conn))
            paths[Path("/linked")] = "other"
            git.reset_mock()
            later = self.add(None, "/linked")
            self.runtime.derive_relationship_links(self.conn)
            self.assertCountEqual(paths, [call.args[0] for call in git.call_args_list])
            records = {r.memory_id: r for r in self.runtime.active_memory_records(self.conn)}
            self.assertCountEqual(["memory-ref:new", "memory-ref:outside"], records[later].links)

    def test_refresh_respects_selection_and_sqlite_variable_limit(self) -> None:
        selected = {self.add(str(i), "/one") for i in range(4)}
        self.add("unrelated", "/one")
        archived = self.add("inactive", "/one")
        self.conn.execute("UPDATE memories SET archived = 1 WHERE id = ?", (archived,))
        self.conn.commit()
        expected = [
            row for row in self.runtime.active_memory_records(self.conn)
            if row.memory_id in selected
        ]
        for limit in (5, 2):
            with self.subTest(limit=limit):
                self.conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, limit)
                self.assertCountEqual(
                    expected,
                    self.runtime.active_memory_records(
                        self.conn, memory_ids=selected | {archived}
                    ),
                )
        self.assertEqual([], self.runtime.active_memory_records(self.conn, memory_ids=set()))


class SharedMemoryTimestampTest(unittest.TestCase):
    def _module(self):
        return importlib.reload(importlib.import_module("shared_memory_runtime"))

    def test_naive_timestamp_is_utc_aware_and_scoreable(self) -> None:
        module = self._module()
        naive = datetime.now(UTC).replace(tzinfo=None, microsecond=0).isoformat()
        parsed = module._parse_iso(naive)
        self.assertIsNotNone(parsed)
        self.assertEqual(UTC, parsed.tzinfo)

        record = module.MemoryRecord(
            memory_id="memory-naive-time",
            kind="note",
            scope="repo",
            namespace="repo",
            title="timestamp compatibility",
            content="legacy timestamp",
            summary="legacy",
            tags=[],
            links=[],
            source_type=None,
            source_ref=None,
            session_id=None,
            cwd="/repo",
            pinned=False,
            archived=False,
            confidence=60,
            created_at=naive,
            updated_at=naive,
        )
        score, reasons = module._score_record(record, lexical_score=None)
        self.assertGreater(score, 0)
        self.assertTrue(any(reason.startswith("recency=") for reason in reasons))

    def test_queries_order_mixed_offsets_chronologically_before_limit(self) -> None:
        module = self._module()
        with tempfile.TemporaryDirectory() as tmp:
            connection = module.connect(Path(tmp) / "shared-memory.db")
            try:
                rows = [
                    (
                        "earlier-offset",
                        "2026-07-27T01:00:00+02:00",
                    ),
                    (
                        "later-utc",
                        "2026-07-26T23:30:00+00:00",
                    ),
                ]
                for memory_id, timestamp in rows:
                    connection.execute(
                        """
                        INSERT INTO memories(
                            id, kind, scope, namespace, title, content, summary,
                            tags_json, tags_text, links_json, source_type, source_ref,
                            session_id, cwd, pinned, archived, confidence, created_at, updated_at
                        ) VALUES (?, 'note', 'repo', 'repo', 'shared query', 'shared query',
                                  'shared query', '[]', '', '[]', NULL, NULL, NULL, '/repo',
                                  0, 0, 60, ?, ?)
                        """,
                        (memory_id, timestamp, timestamp),
                    )
                connection.commit()

                self.assertEqual(
                    "later-utc",
                    module.active_memory_records(connection)[0].memory_id,
                )
                self.assertEqual(
                    "later-utc",
                    module.recall_memories(connection, limit=1)[0].memory_id,
                )
                self.assertEqual(
                    "later-utc",
                    module._find_memories_like(
                        connection,
                        query="shared query",
                        limit=1,
                        scope=None,
                        namespace=None,
                    )[0].memory_id,
                )
                if module.fts_enabled(connection):
                    module._rebuild_fts(connection)
                    connection.commit()
                    self.assertEqual(
                        "later-utc",
                        module.find_memories(
                            connection,
                            query="shared query",
                            limit=1,
                        )[0].memory_id,
                    )
            finally:
                connection.close()

    def test_aware_timestamp_preserves_its_offset(self) -> None:
        module = self._module()
        value = "2026-07-27T10:00:00+10:00"
        parsed = module._parse_iso(value)
        self.assertIsNotNone(parsed)
        self.assertEqual(datetime.fromisoformat(value).utcoffset(), parsed.utcoffset())


if __name__ == "__main__":
    unittest.main()
