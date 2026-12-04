import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { markerCategory as ledgerMarkerCategory } from "../dist/hooks/validation-evidence-ledger/evidence.js";
import {
  evaluateCompletionGates,
  markerCategory,
  normalizeCompletionGates,
} from "../dist/hooks/shared/completion-gates.js";

const fixture = JSON.parse(
  readFileSync(new URL("../../../tests/fixtures/completion_gates_parity.json", import.meta.url), "utf8"),
);

test("completion gates match the shared Python fixture", () => {
  for (const entry of fixture.normalize) {
    assert.deepEqual(
      normalizeCompletionGates(entry.raw, entry.fallback_markers),
      entry.expect,
      entry.name,
    );
  }
  for (const entry of fixture.evaluate) {
    const actual = evaluateCompletionGates({
      gates: entry.gates,
      snapshot: entry.snapshot,
      completedTaskIds: entry.completed_task_ids,
      currentOwner: entry.current_owner,
      completionText: entry.completion_text,
    });
    assert.equal(actual.result, entry.expect_result, entry.name);
    assert.deepEqual(actual.blockers, entry.expect_blockers, entry.name);
    assert.equal(actual.gates.allow_bypass, Boolean(entry.gates.allow_bypass));
  }
});

test("marker categories stay aligned with the validation ledger", () => {
  for (const marker of ["lint", "unit tests", "mypy", "compile", "semgrep", "notes", ""]) {
    assert.equal(markerCategory(marker), ledgerMarkerCategory(marker), marker);
  }
});
