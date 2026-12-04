export declare const VALIDATION_CATEGORIES: readonly ["lint", "test", "typecheck", "build", "security", "custom"];
export declare const EVIDENCE_MODES: readonly ["ledger_only", "text_fallback", "hybrid"];
export type ValidationCategory = (typeof VALIDATION_CATEGORIES)[number];
export type EvidenceMode = (typeof EVIDENCE_MODES)[number];
export interface CompletionGates {
    required_validation: string[];
    required_markers: string[];
    required_task_ids: string[];
    required_owner: string;
    allow_bypass: boolean;
    evidence_mode: EvidenceMode;
}
export interface CompletionGateEvaluation {
    result: "PASS" | "FAIL";
    reason_code: "completion_gates_satisfied" | "completion_gates_blocked";
    gates: CompletionGates;
    missing_validation: string[];
    missing_markers: string[];
    missing_task_ids: string[];
    owner_mismatch: boolean;
    blockers: string[];
}
export declare function markerCategory(marker: string): ValidationCategory | null;
export declare function normalizeCompletionGates(raw: unknown, fallbackMarkers?: string[]): CompletionGates;
export declare function evaluateCompletionGates(input: {
    gates: unknown;
    snapshot?: Record<string, unknown>;
    completedTaskIds?: string[];
    currentOwner?: string;
    completionText?: string;
    fallbackMarkers?: string[];
}): CompletionGateEvaluation;
