// Pure completion-gate contract shared with scripts/completion_gates.py.
// Git fingerprinting and the validation snapshot stay in the Python module.
// allow_bypass is retained on the normalized gate and does not skip blockers.

export const VALIDATION_CATEGORIES = [
  "lint",
  "test",
  "typecheck",
  "build",
  "security",
  "custom",
] as const

export const EVIDENCE_MODES = ["ledger_only", "text_fallback", "hybrid"] as const

export type ValidationCategory = (typeof VALIDATION_CATEGORIES)[number]
export type EvidenceMode = (typeof EVIDENCE_MODES)[number]

export interface CompletionGates {
  required_validation: string[]
  required_markers: string[]
  required_task_ids: string[]
  required_owner: string
  allow_bypass: boolean
  evidence_mode: EvidenceMode
}

export interface CompletionGateEvaluation {
  result: "PASS" | "FAIL"
  reason_code: "completion_gates_satisfied" | "completion_gates_blocked"
  gates: CompletionGates
  missing_validation: string[]
  missing_markers: string[]
  missing_task_ids: string[]
  owner_mismatch: boolean
  blockers: string[]
}

const VALIDATION_CATEGORY_SET = new Set<string>(VALIDATION_CATEGORIES)
const EVIDENCE_MODE_SET = new Set<string>(EVIDENCE_MODES)

export function markerCategory(marker: string): ValidationCategory | null {
  const value = marker.trim().toLowerCase()
  if (!value) {
    return null
  }
  if (value.includes("lint")) {
    return "lint"
  }
  if (value.includes("test")) {
    return "test"
  }
  if (
    value.includes("type") ||
    value.includes("tsc") ||
    value.includes("mypy") ||
    value.includes("pyright")
  ) {
    return "typecheck"
  }
  if (value.includes("build") || value.includes("compile")) {
    return "build"
  }
  if (
    value.includes("security") ||
    value.includes("audit") ||
    value.includes("semgrep") ||
    value.includes("codeql")
  ) {
    return "security"
  }
  return null
}

function splitTokens(raw: unknown): string[] {
  if (Array.isArray(raw)) {
    return raw.map((item) => String(item).trim()).filter(Boolean)
  }
  if (typeof raw === "string") {
    return raw
      .replaceAll(";", ",")
      .replaceAll("\n", ",")
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean)
  }
  return []
}

function dedupe(items: string[]): string[] {
  const seen = new Set<string>()
  const out: string[] = []
  for (const item of items) {
    const lowered = item.toLowerCase()
    if (seen.has(lowered)) {
      continue
    }
    seen.add(lowered)
    out.push(item)
  }
  return out
}

function deriveMarkers(requiredValidation: string[], requiredMarkers: string[]): string[] {
  const markers = requiredMarkers.map((item) => item.trim().toLowerCase()).filter(Boolean)
  for (const category of requiredValidation) {
    const token = category.trim().toLowerCase()
    if (token && token !== "custom") {
      markers.push(token)
    }
  }
  return dedupe(markers)
}

export function normalizeCompletionGates(
  raw: unknown,
  fallbackMarkers: string[] = [],
): CompletionGates {
  const source =
    raw && typeof raw === "object" && !Array.isArray(raw)
      ? (raw as Record<string, unknown>)
      : {}
  const requiredValidation = splitTokens(source.required_validation)
    .map((item) => item.toLowerCase())
    .filter((item) => VALIDATION_CATEGORY_SET.has(item))
  const requiredMarkers = splitTokens(source.required_markers).map((item) => item.toLowerCase())
  requiredMarkers.push(
    ...fallbackMarkers.map((item) => item.toLowerCase()).filter((item) => item.trim()),
  )
  const evidenceMode = String(source.evidence_mode ?? "hybrid")
    .trim()
    .toLowerCase()
  return {
    required_validation: dedupe(requiredValidation),
    required_markers: deriveMarkers(requiredValidation, requiredMarkers),
    required_task_ids: dedupe(splitTokens(source.required_task_ids)),
    required_owner: String(source.required_owner ?? "").trim(),
    allow_bypass: Boolean(source.allow_bypass),
    evidence_mode: EVIDENCE_MODE_SET.has(evidenceMode)
      ? (evidenceMode as EvidenceMode)
      : "hybrid",
  }
}

export function evaluateCompletionGates(input: {
  gates: unknown
  snapshot?: Record<string, unknown>
  completedTaskIds?: string[]
  currentOwner?: string
  completionText?: string
  fallbackMarkers?: string[]
}): CompletionGateEvaluation {
  const gates = normalizeCompletionGates(input.gates, input.fallbackMarkers ?? [])
  const snapshot = input.snapshot ?? {}
  const completionText = (input.completionText ?? "").toLowerCase()
  const missingValidation: string[] = []
  for (const category of gates.required_validation) {
    if (category === "custom" || snapshot[category] !== true) {
      missingValidation.push(category)
    }
  }
  const missingMarkers: string[] = []
  for (const marker of gates.required_markers) {
    const category = markerCategory(marker)
    if (
      category &&
      gates.required_validation.includes(category) &&
      !missingValidation.includes(category)
    ) {
      continue
    }
    if (
      (gates.evidence_mode === "text_fallback" || gates.evidence_mode === "hybrid") &&
      completionText.includes(marker)
    ) {
      continue
    }
    if (gates.evidence_mode === "ledger_only" && category && snapshot[category] === true) {
      continue
    }
    if (!missingMarkers.includes(marker)) {
      missingMarkers.push(marker)
    }
  }
  const completed = new Set(input.completedTaskIds ?? [])
  const missingTaskIds = gates.required_task_ids.filter((taskId) => !completed.has(taskId))
  const currentOwner = (input.currentOwner ?? "").trim()
  const ownerMismatch = Boolean(
    gates.required_owner && currentOwner && gates.required_owner !== currentOwner,
  )
  const blockers = [
    ...missingValidation.map((item) => `validation:${item}`),
    ...missingMarkers.map((item) => `marker:${item}`),
    ...missingTaskIds.map((item) => `task:${item}`),
    ...(ownerMismatch ? [`owner:${gates.required_owner}`] : []),
  ]
  return {
    result: blockers.length === 0 ? "PASS" : "FAIL",
    reason_code: blockers.length === 0 ? "completion_gates_satisfied" : "completion_gates_blocked",
    gates,
    missing_validation: missingValidation,
    missing_markers: missingMarkers,
    missing_task_ids: missingTaskIds,
    owner_mismatch: ownerMismatch,
    blockers,
  }
}
