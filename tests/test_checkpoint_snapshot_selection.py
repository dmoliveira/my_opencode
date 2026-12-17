from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from checkpoint_snapshot_manager import (
    iter_snapshots,
    list_snapshots,
    recent_snapshots,
    runtime_run_id,
    show_snapshot,
    write_snapshot,
)


class CheckpointSnapshotSelectionTest(unittest.TestCase):
    def test_failed_latest_replace_leaves_no_staged_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = {"started_at": "2026-11-03T00:00:00Z"}
            run = Path(tmp) / "checkpoints" / runtime_run_id(runtime)
            latest = run / "latest.json"
            latest.mkdir(parents=True)
            result = write_snapshot(Path(tmp) / "opencode.json", runtime, source="test")
            self.assertEqual("checkpoint_atomic_write_failed", result["reason_code"])
            self.assertEqual({run / "history", latest}, set(run.iterdir()))
            self.assertTrue(latest.is_dir())

    def test_recent_matches_full_history_across_ties_and_run_filters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "opencode.json"
            self.assertEqual((0, []), recent_snapshots(config, limit=1))
            for run_id in ("a", "b"):
                history = config.parent / "checkpoints" / run_id / "history"
                history.mkdir(parents=True)
                for i in range(27):
                    snapshot = {
                        "run_id": run_id,
                        "snapshot_id": str(i),
                        "created_at": f"2026-10-01T00:00:0{i % 3}Z",
                    }
                    (history / f"{i}.json").write_text(
                        json.dumps(snapshot), encoding="utf-8"
                    )

            for run_id, count in [(None, 54), ("a", 27), ("missing", 0)]:
                full = list_snapshots(config, run_id)
                self.assertEqual(count, len(full))
                for limit in (1, 20, 60):
                    with self.subTest(run=run_id, limit=limit):
                        self.assertEqual(
                            (count, full[:limit]),
                            recent_snapshots(config, limit=limit, run_id=run_id),
                        )

    def test_history_counts_only_readable_objects_and_observes_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "opencode.json"
            history = config.parent / "checkpoints" / "run" / "history"
            history.mkdir(parents=True)
            (history / "directory.json").mkdir()
            (history / "partial.json").write_bytes(b"{")
            (history / "array.json").write_bytes(b"[]")
            (history / "compressed.json.gz").write_bytes(b"{}")
            (history.parent / "latest.json").write_bytes(b"{}")
            (history / "empty.json").write_bytes(b"{}")
            self.assertEqual([{}], list(iter_snapshots(config)))
            self.assertEqual((1, [{}]), recent_snapshots(config, limit=1))
            (history / "partial.json").write_bytes(b'{"created_at":"new"}')
            self.assertEqual(
                (2, [{"created_at": "new"}]), recent_snapshots(config, limit=1)
            )

    def test_active_run_selection_is_independent_of_same_second_ties(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            config = Path(raw_tmp) / "opencode.json"
            previous = {
                "status": "failed",
                "started_at": "2026-11-03T00:00:00Z",
                "plan": {"metadata": {"id": "previous"}},
            }
            active = {
                "status": "completed",
                "started_at": "2026-11-03T00:00:00Z",
                "plan": {"metadata": {"id": "active"}},
            }
            with patch(
                "checkpoint_snapshot_manager.now_iso",
                return_value="2026-11-03T00:00:01Z",
            ):
                self.assertEqual(
                    "PASS", write_snapshot(config, previous, source="test")["result"]
                )
                self.assertEqual(
                    "PASS", write_snapshot(config, active, source="test")["result"]
                )
            self.assertEqual(2, len(list_snapshots(config)))
            run_id = runtime_run_id(active)
            selected = list_snapshots(config, run_id)
            self.assertEqual([run_id], [item["run_id"] for item in selected])
            self.assertEqual(
                "completed",
                show_snapshot(config, run_id, "latest")["snapshot"]["status"],
            )


if __name__ == "__main__":
    unittest.main()
