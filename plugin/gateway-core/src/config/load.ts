import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import {
  GATEWAY_LLM_DECISION_HOOK_IDS,
  GATEWAY_LLM_DECISION_MODES,
  type GatewayLlmDecisionMode,
} from "../llm-decision-bindings.js";
import {
  DEFAULT_GATEWAY_CONFIG,
  DEFAULT_GATEWAY_HOOK_ORDER,
  HOOK_DISPATCH_LATENCY_MAX_SAMPLES,
  HOOK_DISPATCH_LATENCY_MAX_WINDOW_MS,
  HOOK_DISPATCH_LATENCY_MIN_SAMPLES,
  HOOK_DISPATCH_LATENCY_MIN_WINDOW_MS,
  type GatewayConfig,
} from "./schema.js";

import { isCriticalGatewayHookId } from "../hooks/shared/hook-failure.js";

const KNOWN_GATEWAY_HOOK_IDS = new Set(DEFAULT_GATEWAY_HOOK_ORDER);
// The manifest lists every supported extension, not a default workload.
// Retain the fail-closed guards and their dependencies even as new hooks land.
const BASE_HOOKS = new Set([
  "tool-output-truncator",
  "provider-model-budget-enforcer",
  "delegation-concurrency-guard",
  "validation-evidence-ledger",
  "parallel-writer-conflict-guard",
]);

function defaultHookOrder(source: Record<string, unknown>): string[] {
  return DEFAULT_GATEWAY_HOOK_ORDER.filter((id) => {
    if (isCriticalGatewayHookId(id) || BASE_HOOKS.has(id)) return true;
    // Only explicit sidecar/plugin settings opt in. The per-hook tuning
    // defaults below are also used by custom orders and aren't opt-ins.
    const section = id.replace(/-([a-z])/g, (_, c: string) => c.toUpperCase());
    return recordValue(source[section]).enabled === true;
  });
}
const LLM_DECISION_HOOK_IDS = new Set(GATEWAY_LLM_DECISION_HOOK_IDS);
const LLM_DECISION_MODES = new Set<string>(GATEWAY_LLM_DECISION_MODES);
const MAX_REDACTION_TOKEN_BYTES = 256;

function configuredRedactionToken(value: unknown, fallback: string): string {
  if (typeof value !== "string") {
    return fallback;
  }
  if (
    value.length > MAX_REDACTION_TOKEN_BYTES ||
    Buffer.byteLength(value, "utf8") > MAX_REDACTION_TOKEN_BYTES
  ) {
    return value;
  }
  return value.trim().length > 0 ? value : fallback;
}

// Coerces unknown value into a normalized string array.
function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value
    .filter((item): item is string => typeof item === "string")
    .map((item) => item.trim())
    .filter((item) => item.length > 0);
}

function semanticSummarizerHookOrder(
  order: string[],
  enabled: boolean,
): string[] {
  if (!enabled || order.length === 0) {
    return order;
  }
  const summarizerId = "semantic-output-summarizer";
  const truncatorId = "tool-output-truncator";
  const normalized = order.filter((hookId) => hookId !== summarizerId);
  const truncatorIndex = normalized.indexOf(truncatorId);
  normalized.splice(truncatorIndex >= 0 ? truncatorIndex : 0, 0, summarizerId);
  return normalized;
}

function stringRecord(value: unknown): Record<string, string> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return {};
  }
  return Object.fromEntries(
    Object.entries(value)
      .map(([key, entryValue]) => [
        String(key ?? "").trim(),
        String(entryValue ?? "").trim(),
      ])
      .filter(([key, entryValue]) => key.length > 0 && entryValue.length > 0),
  );
}

function recordValue(value: unknown): Record<string, unknown> {
  return value && typeof value === "object"
    ? (value as Record<string, unknown>)
    : {};
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function optionalConfigRecord(
  value: unknown,
  label: string,
): Record<string, unknown> {
  if (value === undefined) {
    return {};
  }
  if (!isRecord(value)) {
    throw new Error(`${label} must be an object`);
  }
  return value;
}

function exactHookIdentityList(value: unknown, label: string): string[] {
  if (value === undefined) {
    return [];
  }
  if (!Array.isArray(value)) {
    throw new Error(`${label} must be an array of exact gateway hook ids`);
  }
  const result: string[] = [];
  const seen = new Set<string>();
  for (const item of value) {
    if (typeof item !== "string" || !item || item !== item.trim()) {
      throw new Error(`${label} contains a non-exact gateway hook id`);
    }
    if (!KNOWN_GATEWAY_HOOK_IDS.has(item)) {
      throw new Error(`${label} contains unknown gateway hook id: ${item}`);
    }
    if (seen.has(item)) {
      throw new Error(`${label} contains duplicate gateway hook id: ${item}`);
    }
    seen.add(item);
    result.push(item);
  }
  return result;
}

function deepMergeRecords(
  base: Record<string, unknown>,
  override: Record<string, unknown>,
): Record<string, unknown> {
  const result: Record<string, unknown> = { ...base };
  for (const [key, value] of Object.entries(override)) {
    const current = result[key];
    if (isRecord(current) && isRecord(value)) {
      result[key] = deepMergeRecords(current, value);
    } else {
      result[key] = value;
    }
  }
  return result;
}

function resolveBundledGatewayConfigPath(): string {
  const modulePath = fileURLToPath(import.meta.url);
  const packageRoot = resolve(dirname(modulePath), "..", "..");
  return join(packageRoot, "config", "default-gateway-core.config.json");
}

export interface GatewayConfigLayerMeta {
  kind: "env" | "home" | "project" | "bundled";
  path: string;
  exists: boolean;
  loaded: boolean;
  error?: string;
}

export interface GatewayConfigSourceMeta {
  sidecarPath: string;
  sidecarExists: boolean;
  sidecarLoaded: boolean;
  sidecarError?: string;
  layers: GatewayConfigLayerMeta[];
}

function gatewayConfigLayerPaths(directory: string): Array<{
  kind: GatewayConfigLayerMeta["kind"];
  path: string;
}> {
  const envPath = String(
    process.env.MY_OPENCODE_GATEWAY_CONFIG_PATH ?? "",
  ).trim();
  if (envPath) {
    return [{ kind: "env", path: resolve(envPath) }];
  }

  const homeDir = String(process.env.HOME ?? "").trim() || homedir();
  const homePath = join(
    homeDir,
    ".config",
    "opencode",
    "my_opencode",
    "gateway-core.config.json",
  );
  const projectPath = join(directory, ".opencode", "gateway-core.config.json");
  const externalLayers = [
    { kind: "home" as const, path: homePath },
    { kind: "project" as const, path: projectPath },
  ];
  if (externalLayers.some((layer) => existsSync(layer.path))) {
    return externalLayers;
  }
  return [{ kind: "bundled", path: resolveBundledGatewayConfigPath() }];
}

export function loadGatewayConfigSourceWithMeta(
  directory: string,
  source: unknown,
  override?: unknown,
): { source: Record<string, unknown>; meta: GatewayConfigSourceMeta } {
  const layers: GatewayConfigLayerMeta[] = [];
  let sidecar: Record<string, unknown> = {};

  for (const layer of gatewayConfigLayerPaths(directory)) {
    const meta: GatewayConfigLayerMeta = {
      kind: layer.kind,
      path: layer.path,
      exists: existsSync(layer.path),
      loaded: false,
    };
    if (meta.exists) {
      try {
        const parsed = JSON.parse(readFileSync(layer.path, "utf-8")) as unknown;
        if (isRecord(parsed)) {
          sidecar = deepMergeRecords(sidecar, parsed);
          meta.loaded = true;
        } else {
          meta.error = "sidecar_not_object";
          sidecar = {};
        }
      } catch (error) {
        meta.error =
          error instanceof Error
            ? error.message
            : String(error ?? "unknown_error");
        sidecar = {};
      }
    }
    layers.push(meta);
  }

  const effectiveLayer =
    [...layers].reverse().find((layer) => layer.exists) ?? layers.at(-1);
  const layerErrors = layers
    .filter((layer) => layer.error)
    .map((layer) => `${layer.kind}:${layer.error}`);
  const meta: GatewayConfigSourceMeta = {
    sidecarPath: effectiveLayer?.path ?? resolveBundledGatewayConfigPath(),
    sidecarExists: effectiveLayer?.exists ?? false,
    sidecarLoaded: effectiveLayer?.loaded ?? false,
    sidecarError: layerErrors.length > 0 ? layerErrors.join("; ") : undefined,
    layers,
  };

  let merged = sidecar;
  for (const candidate of [source, override]) {
    if (isRecord(candidate)) {
      merged = deepMergeRecords(merged, candidate);
    }
  }
  return { source: merged, meta };
}

export function loadGatewayConfigSource(
  directory: string,
  source: unknown,
): Record<string, unknown> {
  return loadGatewayConfigSourceWithMeta(directory, source).source;
}

function parseAgentPolicyOverrides(
  value: unknown,
  fallback: Record<
    string,
    {
      overrideDelta?: number;
      intentThreshold?: number;
      minSamples?: number;
      highFailureRate?: number;
      protectCategories?: string[];
    }
  >,
): Record<
  string,
  {
    overrideDelta?: number;
    intentThreshold?: number;
    minSamples?: number;
    highFailureRate?: number;
    protectCategories?: string[];
  }
> {
  if (!value || typeof value !== "object") {
    return fallback;
  }
  const source = value as Record<string, unknown>;
  const output: Record<
    string,
    {
      overrideDelta?: number;
      intentThreshold?: number;
      minSamples?: number;
      highFailureRate?: number;
      protectCategories?: string[];
    }
  > = {};
  for (const [agent, rawPolicy] of Object.entries(source)) {
    if (typeof agent !== "string" || !agent.trim()) {
      continue;
    }
    const policy = recordValue(rawPolicy);
    const parsed: {
      overrideDelta?: number;
      intentThreshold?: number;
      minSamples?: number;
      highFailureRate?: number;
      protectCategories?: string[];
    } = {};
    if ("overrideDelta" in policy) {
      parsed.overrideDelta = nonNegativeInt(policy.overrideDelta, 0);
    }
    if ("intentThreshold" in policy) {
      parsed.intentThreshold = nonNegativeInt(policy.intentThreshold, 0);
    }
    if ("minSamples" in policy) {
      parsed.minSamples = positiveInt(policy.minSamples, 1);
    }
    if ("highFailureRate" in policy) {
      parsed.highFailureRate = boundedFloat(policy.highFailureRate, 0, 1, 0.5);
    }
    if ("protectCategories" in policy) {
      parsed.protectCategories = stringList(policy.protectCategories);
    }
    output[agent.trim().toLowerCase()] = parsed;
  }
  return Object.keys(output).length > 0 ? output : fallback;
}

// Coerces unknown value into a safe non-negative integer fallback.
function nonNegativeInt(value: unknown, fallback: number): number {
  const parsed = Number.parseInt(String(value ?? ""), 10);
  if (!Number.isFinite(parsed) || parsed < 0) {
    return fallback;
  }
  return parsed;
}

// Coerces unknown value into a safe positive integer fallback.
function positiveInt(value: unknown, fallback: number): number {
  const parsed = Number.parseInt(String(value ?? ""), 10);
  if (!Number.isFinite(parsed) || parsed <= 0) {
    return fallback;
  }
  return parsed;
}

function boundedInteger(
  value: unknown,
  min: number,
  max: number,
  fallback: number,
): number {
  const parsed = typeof value === "number" ? value : Number.NaN;
  return Number.isInteger(parsed) && parsed >= min && parsed <= max
    ? parsed
    : fallback;
}

function hasOwn(record: Record<string, unknown>, key: string): boolean {
  return Object.prototype.hasOwnProperty.call(record, key);
}

// Coerces unknown value into bounded float fallback.
function boundedFloat(
  value: unknown,
  min: number,
  max: number,
  fallback: number,
): number {
  const parsed = Number.parseFloat(String(value ?? ""));
  if (!Number.isFinite(parsed)) {
    return fallback;
  }
  if (parsed < min || parsed > max) {
    return fallback;
  }
  return parsed;
}

function markerMode(
  value: unknown,
  fallback: "nerd" | "plain" | "both",
): "nerd" | "plain" | "both" {
  if (value === "nerd" || value === "plain" || value === "both") {
    return value;
  }
  return fallback;
}

function guardVerbosity(
  value: unknown,
  fallback: "minimal" | "normal" | "debug",
): "minimal" | "normal" | "debug" {
  if (value === "minimal" || value === "normal" || value === "debug") {
    return value;
  }
  return fallback;
}

function severityOperator(
  value: unknown,
  fallback: "any" | "all",
): "any" | "all" {
  if (value === "any" || value === "all") {
    return value;
  }
  return fallback;
}

function nonEmptyLabel(value: unknown, fallback: string): string {
  if (typeof value !== "string") {
    return fallback;
  }
  const trimmed = value.trim();
  return trimmed.length > 0 ? trimmed : fallback;
}

function durationThreshold(value: unknown, fallback: string): string {
  if (typeof value !== "string") {
    return fallback;
  }
  const trimmed = value.trim().toLowerCase();
  return /^(?:\d+)\s*(?:s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days)$/.test(
    trimmed,
  )
    ? trimmed
    : fallback;
}

function llmDecisionMode(
  value: unknown,
  fallback: GatewayLlmDecisionMode,
  label = "llmDecisionRuntime.mode",
): GatewayLlmDecisionMode {
  if (value === undefined) {
    return fallback;
  }
  if (typeof value === "string" && LLM_DECISION_MODES.has(value)) {
    return value as GatewayLlmDecisionMode;
  }
  throw new Error(
    `${label} must be one of: ${GATEWAY_LLM_DECISION_MODES.join(", ")}`,
  );
}

function outcomeLearnerMode(
  value: unknown,
  fallback: "shadow" | "enforce",
): "shadow" | "enforce" {
  if (value === "shadow" || value === "enforce") {
    return value;
  }
  return fallback;
}

function llmDecisionHookModes(
  value: unknown,
): Record<string, GatewayLlmDecisionMode> {
  if (value === undefined) {
    return {};
  }
  if (!isRecord(value)) {
    throw new Error("llmDecisionRuntime.hookModes must be an object");
  }
  const result: Record<string, GatewayLlmDecisionMode> = {};
  for (const [key, raw] of Object.entries(value)) {
    if (!LLM_DECISION_HOOK_IDS.has(key)) {
      throw new Error(
        `llmDecisionRuntime.hookModes contains unknown LLM hook id: ${key}`,
      );
    }
    result[key] = llmDecisionMode(
      raw,
      "disabled",
      `llmDecisionRuntime.hookModes.${key}`,
    );
  }
  return result;
}

// Loads and normalizes gateway plugin config from unknown input.
export function loadGatewayConfig(raw: unknown): GatewayConfig {
  const source =
    raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  const hooksSource = optionalConfigRecord(source.hooks, "hooks");
  const hookDispatchLatencySource = optionalConfigRecord(
    source.hookDispatchLatency,
    "hookDispatchLatency",
  );
  const autopilotSource =
    source.autopilotLoop && typeof source.autopilotLoop === "object"
      ? (source.autopilotLoop as Record<string, unknown>)
      : {};
  const qualitySource =
    source.quality && typeof source.quality === "object"
      ? (source.quality as Record<string, unknown>)
      : {};
  const truncatorSource =
    source.toolOutputTruncator && typeof source.toolOutputTruncator === "object"
      ? (source.toolOutputTruncator as Record<string, unknown>)
      : {};
  const contextWindowSource =
    source.contextWindowMonitor &&
    typeof source.contextWindowMonitor === "object"
      ? (source.contextWindowMonitor as Record<string, unknown>)
      : {};
  const preemptiveCompactionSource =
    source.preemptiveCompaction &&
    typeof source.preemptiveCompaction === "object"
      ? (source.preemptiveCompaction as Record<string, unknown>)
      : {};
  const compactionContextInjectorSource =
    source.compactionContextInjector &&
    typeof source.compactionContextInjector === "object"
      ? (source.compactionContextInjector as Record<string, unknown>)
      : {};
  const contextInjectorSource =
    source.contextInjector && typeof source.contextInjector === "object"
      ? (source.contextInjector as Record<string, unknown>)
      : {};
  const globalProcessPressureSource =
    source.globalProcessPressure &&
    typeof source.globalProcessPressure === "object"
      ? (source.globalProcessPressure as Record<string, unknown>)
      : {};
  const longTurnWatchdogSource =
    source.longTurnWatchdog && typeof source.longTurnWatchdog === "object"
      ? (source.longTurnWatchdog as Record<string, unknown>)
      : {};
  const notifyEventsSource =
    source.notifyEvents && typeof source.notifyEvents === "object"
      ? (source.notifyEvents as Record<string, unknown>)
      : {};
  const pressureEscalationGuardSource =
    source.pressureEscalationGuard &&
    typeof source.pressureEscalationGuard === "object"
      ? (source.pressureEscalationGuard as Record<string, unknown>)
      : {};
  const sessionRecoverySource =
    source.sessionRecovery && typeof source.sessionRecovery === "object"
      ? (source.sessionRecovery as Record<string, unknown>)
      : {};
  const sessionRuntimeSystemContextSource =
    source.sessionRuntimeSystemContext &&
    typeof source.sessionRuntimeSystemContext === "object"
      ? (source.sessionRuntimeSystemContext as Record<string, unknown>)
      : {};
  const promptCacheSource =
    source.promptCache && typeof source.promptCache === "object"
      ? (source.promptCache as Record<string, unknown>)
      : {};
  const conciseModeSource =
    source.conciseMode && typeof source.conciseMode === "object"
      ? (source.conciseMode as Record<string, unknown>)
      : {};
  const executionStatusSource =
    source.executionStatus && typeof source.executionStatus === "object"
      ? (source.executionStatus as Record<string, unknown>)
      : {};
  const delegateTaskRetrySource =
    source.delegateTaskRetry && typeof source.delegateTaskRetry === "object"
      ? (source.delegateTaskRetry as Record<string, unknown>)
      : {};
  const providerModelBudgetEnforcerSource =
    source.providerModelBudgetEnforcer &&
    typeof source.providerModelBudgetEnforcer === "object"
      ? (source.providerModelBudgetEnforcer as Record<string, unknown>)
      : {};
  const delegationConcurrencyGuardSource =
    source.delegationConcurrencyGuard &&
    typeof source.delegationConcurrencyGuard === "object"
      ? (source.delegationConcurrencyGuard as Record<string, unknown>)
      : {};
  const delegationFallbackOrchestratorSource =
    source.delegationFallbackOrchestrator &&
    typeof source.delegationFallbackOrchestrator === "object"
      ? (source.delegationFallbackOrchestrator as Record<string, unknown>)
      : {};
  const subagentLifecycleSupervisorSource =
    source.subagentLifecycleSupervisor &&
    typeof source.subagentLifecycleSupervisor === "object"
      ? (source.subagentLifecycleSupervisor as Record<string, unknown>)
      : {};
  const subagentTelemetryTimelineSource =
    source.subagentTelemetryTimeline &&
    typeof source.subagentTelemetryTimeline === "object"
      ? (source.subagentTelemetryTimeline as Record<string, unknown>)
      : {};
  const adaptiveDelegationPolicySource =
    source.adaptiveDelegationPolicy &&
    typeof source.adaptiveDelegationPolicy === "object"
      ? (source.adaptiveDelegationPolicy as Record<string, unknown>)
      : {};
  const llmDecisionRuntimeSource = optionalConfigRecord(
    source.llmDecisionRuntime,
    "llmDecisionRuntime",
  );
  const validationEvidenceLedgerSource =
    source.validationEvidenceLedger &&
    typeof source.validationEvidenceLedger === "object"
      ? (source.validationEvidenceLedger as Record<string, unknown>)
      : {};
  const mistakeLedgerSource =
    source.mistakeLedger && typeof source.mistakeLedger === "object"
      ? (source.mistakeLedger as Record<string, unknown>)
      : {};
  const parallelOpportunitySource =
    source.parallelOpportunityDetector &&
    typeof source.parallelOpportunityDetector === "object"
      ? (source.parallelOpportunityDetector as Record<string, unknown>)
      : {};
  const readBudgetOptimizerSource =
    source.readBudgetOptimizer && typeof source.readBudgetOptimizer === "object"
      ? (source.readBudgetOptimizer as Record<string, unknown>)
      : {};
  const adaptiveValidationSchedulerSource =
    source.adaptiveValidationScheduler &&
    typeof source.adaptiveValidationScheduler === "object"
      ? (source.adaptiveValidationScheduler as Record<string, unknown>)
      : {};
  const stopGuardSource =
    source.stopContinuationGuard &&
    typeof source.stopContinuationGuard === "object"
      ? (source.stopContinuationGuard as Record<string, unknown>)
      : {};
  const keywordDetectorSource =
    source.keywordDetector && typeof source.keywordDetector === "object"
      ? (source.keywordDetector as Record<string, unknown>)
      : {};
  const thinkModeSource =
    source.thinkMode && typeof source.thinkMode === "object"
      ? (source.thinkMode as Record<string, unknown>)
      : {};
  const thinkingBlockValidatorSource =
    source.thinkingBlockValidator &&
    typeof source.thinkingBlockValidator === "object"
      ? (source.thinkingBlockValidator as Record<string, unknown>)
      : {};
  const autoSlashSource =
    source.autoSlashCommand && typeof source.autoSlashCommand === "object"
      ? (source.autoSlashCommand as Record<string, unknown>)
      : {};
  const rulesInjectorSource =
    source.rulesInjector && typeof source.rulesInjector === "object"
      ? (source.rulesInjector as Record<string, unknown>)
      : {};
  const directoryAgentsSource =
    source.directoryAgentsInjector &&
    typeof source.directoryAgentsInjector === "object"
      ? (source.directoryAgentsInjector as Record<string, unknown>)
      : {};
  const directoryReadmeSource =
    source.directoryReadmeInjector &&
    typeof source.directoryReadmeInjector === "object"
      ? (source.directoryReadmeInjector as Record<string, unknown>)
      : {};
  const noninteractiveShellSource =
    source.noninteractiveShellGuard &&
    typeof source.noninteractiveShellGuard === "object"
      ? (source.noninteractiveShellGuard as Record<string, unknown>)
      : {};
  const writeExistingGuardSource =
    source.writeExistingFileGuard &&
    typeof source.writeExistingFileGuard === "object"
      ? (source.writeExistingFileGuard as Record<string, unknown>)
      : {};
  const agentReservationSource =
    source.agentReservationGuard &&
    typeof source.agentReservationGuard === "object"
      ? (source.agentReservationGuard as Record<string, unknown>)
      : {};
  const subagentQuestionSource =
    source.subagentQuestionBlocker &&
    typeof source.subagentQuestionBlocker === "object"
      ? (source.subagentQuestionBlocker as Record<string, unknown>)
      : {};
  const tasksTodowriteSource =
    source.tasksTodowriteDisabler &&
    typeof source.tasksTodowriteDisabler === "object"
      ? (source.tasksTodowriteDisabler as Record<string, unknown>)
      : {};
  const assistantMessageTimestampSource =
    source.assistantMessageTimestamp &&
    typeof source.assistantMessageTimestamp === "object"
      ? (source.assistantMessageTimestamp as Record<string, unknown>)
      : {};
  const taskResumeInfoSource =
    source.taskResumeInfo && typeof source.taskResumeInfo === "object"
      ? (source.taskResumeInfo as Record<string, unknown>)
      : {};
  const codememoryMilestoneBridgeSource =
    source.codememoryMilestoneBridge &&
    typeof source.codememoryMilestoneBridge === "object"
      ? (source.codememoryMilestoneBridge as Record<string, unknown>)
      : {};
  const intentIngressOutboxSource =
    source.intentIngressOutbox && typeof source.intentIngressOutbox === "object"
      ? (source.intentIngressOutbox as Record<string, unknown>)
      : {};
  const todoContinuationEnforcerSource =
    source.todoContinuationEnforcer &&
    typeof source.todoContinuationEnforcer === "object"
      ? (source.todoContinuationEnforcer as Record<string, unknown>)
      : {};
  const compactionTodoPreserverSource =
    source.compactionTodoPreserver &&
    typeof source.compactionTodoPreserver === "object"
      ? (source.compactionTodoPreserver as Record<string, unknown>)
      : {};
  const emptyTaskResponseSource =
    source.emptyTaskResponseDetector &&
    typeof source.emptyTaskResponseDetector === "object"
      ? (source.emptyTaskResponseDetector as Record<string, unknown>)
      : {};
  const editErrorRecoverySource =
    source.editErrorRecovery && typeof source.editErrorRecovery === "object"
      ? (source.editErrorRecovery as Record<string, unknown>)
      : {};
  const jsonErrorRecoverySource =
    source.jsonErrorRecovery && typeof source.jsonErrorRecovery === "object"
      ? (source.jsonErrorRecovery as Record<string, unknown>)
      : {};
  const providerTokenLimitRecoverySource =
    source.providerTokenLimitRecovery &&
    typeof source.providerTokenLimitRecovery === "object"
      ? (source.providerTokenLimitRecovery as Record<string, unknown>)
      : {};
  const hashlineReadEnhancerSource =
    source.hashlineReadEnhancer &&
    typeof source.hashlineReadEnhancer === "object"
      ? (source.hashlineReadEnhancer as Record<string, unknown>)
      : {};
  const maxStepRecoverySource =
    source.maxStepRecovery && typeof source.maxStepRecovery === "object"
      ? (source.maxStepRecovery as Record<string, unknown>)
      : {};
  const modeTransitionReminderSource =
    source.modeTransitionReminder &&
    typeof source.modeTransitionReminder === "object"
      ? (source.modeTransitionReminder as Record<string, unknown>)
      : {};
  const todoreadCadenceReminderSource =
    source.todoreadCadenceReminder &&
    typeof source.todoreadCadenceReminder === "object"
      ? (source.todoreadCadenceReminder as Record<string, unknown>)
      : {};
  const providerRetryBackoffGuidanceSource =
    source.providerRetryBackoffGuidance &&
    typeof source.providerRetryBackoffGuidance === "object"
      ? (source.providerRetryBackoffGuidance as Record<string, unknown>)
      : {};
  const providerErrorClassifierSource =
    source.providerErrorClassifier &&
    typeof source.providerErrorClassifier === "object"
      ? (source.providerErrorClassifier as Record<string, unknown>)
      : {};
  const codexHeaderInjectorSource =
    source.codexHeaderInjector && typeof source.codexHeaderInjector === "object"
      ? (source.codexHeaderInjector as Record<string, unknown>)
      : {};
  const planHandoffReminderSource =
    source.planHandoffReminder && typeof source.planHandoffReminder === "object"
      ? (source.planHandoffReminder as Record<string, unknown>)
      : {};
  const commentCheckerSource =
    source.commentChecker && typeof source.commentChecker === "object"
      ? (source.commentChecker as Record<string, unknown>)
      : {};
  const agentUserReminderSource =
    source.agentUserReminder && typeof source.agentUserReminder === "object"
      ? (source.agentUserReminder as Record<string, unknown>)
      : {};
  const directWorkWarningSource =
    source.directWorkWarning && typeof source.directWorkWarning === "object"
      ? (source.directWorkWarning as Record<string, unknown>)
      : {};
  const unstableBabysitterSource =
    source.unstableAgentBabysitter &&
    typeof source.unstableAgentBabysitter === "object"
      ? (source.unstableAgentBabysitter as Record<string, unknown>)
      : {};
  const questionLabelSource =
    source.questionLabelTruncator &&
    typeof source.questionLabelTruncator === "object"
      ? (source.questionLabelTruncator as Record<string, unknown>)
      : {};
  const semanticOutputSummarizerSource =
    source.semanticOutputSummarizer &&
    typeof source.semanticOutputSummarizer === "object"
      ? (source.semanticOutputSummarizer as Record<string, unknown>)
      : {};
  const dangerousCommandSource =
    source.dangerousCommandGuard &&
    typeof source.dangerousCommandGuard === "object"
      ? (source.dangerousCommandGuard as Record<string, unknown>)
      : {};
  const secretLeakSource =
    source.secretLeakGuard && typeof source.secretLeakGuard === "object"
      ? (source.secretLeakGuard as Record<string, unknown>)
      : {};
  const primaryWorktreeSource =
    source.primaryWorktreeGuard &&
    typeof source.primaryWorktreeGuard === "object"
      ? (source.primaryWorktreeGuard as Record<string, unknown>)
      : {};
  const workflowConformanceSource =
    source.workflowConformanceGuard &&
    typeof source.workflowConformanceGuard === "object"
      ? (source.workflowConformanceGuard as Record<string, unknown>)
      : {};
  const scopeDriftSource =
    source.scopeDriftGuard && typeof source.scopeDriftGuard === "object"
      ? (source.scopeDriftGuard as Record<string, unknown>)
      : {};
  const doneProofSource =
    source.doneProofEnforcer && typeof source.doneProofEnforcer === "object"
      ? (source.doneProofEnforcer as Record<string, unknown>)
      : {};
  const dependencyRiskSource =
    source.dependencyRiskGuard && typeof source.dependencyRiskGuard === "object"
      ? (source.dependencyRiskGuard as Record<string, unknown>)
      : {};
  const docsDriftSource =
    source.docsDriftGuard && typeof source.docsDriftGuard === "object"
      ? (source.docsDriftGuard as Record<string, unknown>)
      : {};
  const hookTestParitySource =
    source.hookTestParityGuard && typeof source.hookTestParityGuard === "object"
      ? (source.hookTestParityGuard as Record<string, unknown>)
      : {};
  const retryBudgetSource =
    source.retryBudgetGuard && typeof source.retryBudgetGuard === "object"
      ? (source.retryBudgetGuard as Record<string, unknown>)
      : {};
  const staleLoopExpirySource =
    source.staleLoopExpiryGuard &&
    typeof source.staleLoopExpiryGuard === "object"
      ? (source.staleLoopExpiryGuard as Record<string, unknown>)
      : {};
  const branchFreshnessSource =
    source.branchFreshnessGuard &&
    typeof source.branchFreshnessGuard === "object"
      ? (source.branchFreshnessGuard as Record<string, unknown>)
      : {};
  const prReadinessSource =
    source.prReadinessGuard && typeof source.prReadinessGuard === "object"
      ? (source.prReadinessGuard as Record<string, unknown>)
      : {};
  const mergeReadinessSource =
    source.mergeReadinessGuard && typeof source.mergeReadinessGuard === "object"
      ? (source.mergeReadinessGuard as Record<string, unknown>)
      : {};
  const ghChecksMergeSource =
    source.ghChecksMergeGuard && typeof source.ghChecksMergeGuard === "object"
      ? (source.ghChecksMergeGuard as Record<string, unknown>)
      : {};
  const postMergeSyncSource =
    source.postMergeSyncGuard && typeof source.postMergeSyncGuard === "object"
      ? (source.postMergeSyncGuard as Record<string, unknown>)
      : {};
  const parallelWriterConflictSource =
    source.parallelWriterConflictGuard &&
    typeof source.parallelWriterConflictGuard === "object"
      ? (source.parallelWriterConflictGuard as Record<string, unknown>)
      : {};
  const secretCommitSource =
    source.secretCommitGuard && typeof source.secretCommitGuard === "object"
      ? (source.secretCommitGuard as Record<string, unknown>)
      : {};
  const prBodyEvidenceSource =
    source.prBodyEvidenceGuard && typeof source.prBodyEvidenceGuard === "object"
      ? (source.prBodyEvidenceGuard as Record<string, unknown>)
      : {};
  const tsSource =
    qualitySource.ts && typeof qualitySource.ts === "object"
      ? (qualitySource.ts as Record<string, unknown>)
      : {};
  const pySource =
    qualitySource.py && typeof qualitySource.py === "object"
      ? (qualitySource.py as Record<string, unknown>)
      : {};

  const completionMode =
    autopilotSource.completionMode === "objective" ? "objective" : "promise";
  const qualityProfile =
    qualitySource.profile === "off" || qualitySource.profile === "strict"
      ? qualitySource.profile
      : "fast";
  const truncatorTools =
    truncatorSource.tools === undefined
      ? DEFAULT_GATEWAY_CONFIG.toolOutputTruncator.tools
      : stringList(truncatorSource.tools);
  const semanticOutputSummarizerEnabled =
    typeof semanticOutputSummarizerSource.enabled === "boolean"
      ? semanticOutputSummarizerSource.enabled
      : DEFAULT_GATEWAY_CONFIG.semanticOutputSummarizer.enabled;
  const hookOrder = semanticSummarizerHookOrder(
    hooksSource.order === undefined
      ? defaultHookOrder(source)
      : exactHookIdentityList(hooksSource.order, "hooks.order"),
    semanticOutputSummarizerEnabled,
  );
  const disabledHooks = exactHookIdentityList(
    hooksSource.disabled,
    "hooks.disabled",
  );
  const secretMaxNodes = positiveInt(
    secretLeakSource.maxNodes,
    DEFAULT_GATEWAY_CONFIG.secretLeakGuard.maxNodes,
  );
  const secretMaxChars = positiveInt(
    secretLeakSource.maxChars,
    DEFAULT_GATEWAY_CONFIG.secretLeakGuard.maxChars,
  );
  const providerMaxNodesFallback = hasOwn(secretLeakSource, "maxNodes")
    ? secretMaxNodes
    : DEFAULT_GATEWAY_CONFIG.secretLeakGuard.providerMaxNodes;
  const providerMaxCharsFallback = hasOwn(secretLeakSource, "maxChars")
    ? secretMaxChars
    : DEFAULT_GATEWAY_CONFIG.secretLeakGuard.providerMaxChars;
  const providerMaxNodes = positiveInt(
    secretLeakSource.providerMaxNodes,
    providerMaxNodesFallback,
  );
  const providerMaxChars = positiveInt(
    secretLeakSource.providerMaxChars,
    providerMaxCharsFallback,
  );
  const providerMaxMessages = Math.min(
    positiveInt(
      secretLeakSource.providerMaxMessages,
      DEFAULT_GATEWAY_CONFIG.secretLeakGuard.providerMaxMessages,
    ),
    providerMaxNodes,
  );
  const providerMaxMessageChars = Math.min(
    positiveInt(
      secretLeakSource.providerMaxMessageChars,
      hasOwn(secretLeakSource, "maxChars")
        ? secretMaxChars
        : DEFAULT_GATEWAY_CONFIG.secretLeakGuard.providerMaxMessageChars,
    ),
    providerMaxChars,
  );

  return {
    hooks: {
      enabled:
        typeof hooksSource.enabled === "boolean"
          ? hooksSource.enabled
          : DEFAULT_GATEWAY_CONFIG.hooks.enabled,
      disabled: disabledHooks,
      order: hookOrder,
    },
    hookDispatchLatency: {
      enabled:
        typeof hookDispatchLatencySource.enabled === "boolean"
          ? hookDispatchLatencySource.enabled
          : DEFAULT_GATEWAY_CONFIG.hookDispatchLatency.enabled,
      windowMs: Math.min(
        HOOK_DISPATCH_LATENCY_MAX_WINDOW_MS,
        Math.max(
          HOOK_DISPATCH_LATENCY_MIN_WINDOW_MS,
          positiveInt(
            hookDispatchLatencySource.windowMs,
            DEFAULT_GATEWAY_CONFIG.hookDispatchLatency.windowMs,
          ),
        ),
      ),
      minimumSamples: Math.min(
        HOOK_DISPATCH_LATENCY_MAX_SAMPLES,
        Math.max(
          HOOK_DISPATCH_LATENCY_MIN_SAMPLES,
          positiveInt(
            hookDispatchLatencySource.minimumSamples,
            DEFAULT_GATEWAY_CONFIG.hookDispatchLatency.minimumSamples,
          ),
        ),
      ),
    },
    autopilotLoop: {
      enabled:
        typeof autopilotSource.enabled === "boolean"
          ? autopilotSource.enabled
          : DEFAULT_GATEWAY_CONFIG.autopilotLoop.enabled,
      maxIterations: nonNegativeInt(
        autopilotSource.maxIterations,
        DEFAULT_GATEWAY_CONFIG.autopilotLoop.maxIterations,
      ),
      orphanMaxAgeHours: nonNegativeInt(
        autopilotSource.orphanMaxAgeHours,
        DEFAULT_GATEWAY_CONFIG.autopilotLoop.orphanMaxAgeHours,
      ),
      bootstrapFromRuntimeOnIdle:
        typeof autopilotSource.bootstrapFromRuntimeOnIdle === "boolean"
          ? autopilotSource.bootstrapFromRuntimeOnIdle
          : DEFAULT_GATEWAY_CONFIG.autopilotLoop.bootstrapFromRuntimeOnIdle,
      maxIgnoredCompletionCycles: positiveInt(
        autopilotSource.maxIgnoredCompletionCycles,
        DEFAULT_GATEWAY_CONFIG.autopilotLoop.maxIgnoredCompletionCycles,
      ),
      completionMode,
      completionPromise:
        typeof autopilotSource.completionPromise === "string" &&
        autopilotSource.completionPromise.trim().length > 0
          ? autopilotSource.completionPromise.trim()
          : DEFAULT_GATEWAY_CONFIG.autopilotLoop.completionPromise,
    },
    toolOutputTruncator: {
      enabled:
        typeof truncatorSource.enabled === "boolean"
          ? truncatorSource.enabled
          : DEFAULT_GATEWAY_CONFIG.toolOutputTruncator.enabled,
      maxChars: nonNegativeInt(
        truncatorSource.maxChars,
        DEFAULT_GATEWAY_CONFIG.toolOutputTruncator.maxChars,
      ),
      maxLines: nonNegativeInt(
        truncatorSource.maxLines,
        DEFAULT_GATEWAY_CONFIG.toolOutputTruncator.maxLines,
      ),
      tools: truncatorTools,
    },
    contextWindowMonitor: {
      enabled:
        typeof contextWindowSource.enabled === "boolean"
          ? contextWindowSource.enabled
          : DEFAULT_GATEWAY_CONFIG.contextWindowMonitor.enabled,
      warningThreshold: boundedFloat(
        contextWindowSource.warningThreshold,
        0.5,
        0.95,
        DEFAULT_GATEWAY_CONFIG.contextWindowMonitor.warningThreshold,
      ),
      reminderCooldownToolCalls: positiveInt(
        contextWindowSource.reminderCooldownToolCalls,
        DEFAULT_GATEWAY_CONFIG.contextWindowMonitor.reminderCooldownToolCalls,
      ),
      minTokenDeltaForReminder: nonNegativeInt(
        contextWindowSource.minTokenDeltaForReminder,
        DEFAULT_GATEWAY_CONFIG.contextWindowMonitor.minTokenDeltaForReminder,
      ),
      defaultContextLimitTokens: positiveInt(
        contextWindowSource.defaultContextLimitTokens,
        DEFAULT_GATEWAY_CONFIG.contextWindowMonitor.defaultContextLimitTokens,
      ),
      guardMarkerMode: markerMode(
        contextWindowSource.guardMarkerMode,
        DEFAULT_GATEWAY_CONFIG.contextWindowMonitor.guardMarkerMode,
      ),
      guardVerbosity: guardVerbosity(
        contextWindowSource.guardVerbosity,
        DEFAULT_GATEWAY_CONFIG.contextWindowMonitor.guardVerbosity,
      ),
      maxSessionStateEntries: positiveInt(
        contextWindowSource.maxSessionStateEntries,
        DEFAULT_GATEWAY_CONFIG.contextWindowMonitor.maxSessionStateEntries,
      ),
    },
    preemptiveCompaction: {
      enabled:
        typeof preemptiveCompactionSource.enabled === "boolean"
          ? preemptiveCompactionSource.enabled
          : DEFAULT_GATEWAY_CONFIG.preemptiveCompaction.enabled,
      warningThreshold: boundedFloat(
        preemptiveCompactionSource.warningThreshold,
        0.6,
        0.95,
        DEFAULT_GATEWAY_CONFIG.preemptiveCompaction.warningThreshold,
      ),
      compactionCooldownToolCalls: positiveInt(
        preemptiveCompactionSource.compactionCooldownToolCalls,
        DEFAULT_GATEWAY_CONFIG.preemptiveCompaction.compactionCooldownToolCalls,
      ),
      minTokenDeltaForCompaction: nonNegativeInt(
        preemptiveCompactionSource.minTokenDeltaForCompaction,
        DEFAULT_GATEWAY_CONFIG.preemptiveCompaction.minTokenDeltaForCompaction,
      ),
      defaultContextLimitTokens: positiveInt(
        preemptiveCompactionSource.defaultContextLimitTokens,
        DEFAULT_GATEWAY_CONFIG.preemptiveCompaction.defaultContextLimitTokens,
      ),
      guardMarkerMode: markerMode(
        preemptiveCompactionSource.guardMarkerMode,
        DEFAULT_GATEWAY_CONFIG.preemptiveCompaction.guardMarkerMode,
      ),
      guardVerbosity: guardVerbosity(
        preemptiveCompactionSource.guardVerbosity,
        DEFAULT_GATEWAY_CONFIG.preemptiveCompaction.guardVerbosity,
      ),
      maxSessionStateEntries: positiveInt(
        preemptiveCompactionSource.maxSessionStateEntries,
        DEFAULT_GATEWAY_CONFIG.preemptiveCompaction.maxSessionStateEntries,
      ),
    },
    compactionContextInjector: {
      enabled:
        typeof compactionContextInjectorSource.enabled === "boolean"
          ? compactionContextInjectorSource.enabled
          : DEFAULT_GATEWAY_CONFIG.compactionContextInjector.enabled,
    },
    contextInjector: {
      dedupeEnabled:
        typeof contextInjectorSource.dedupeEnabled === "boolean"
          ? contextInjectorSource.dedupeEnabled
          : DEFAULT_GATEWAY_CONFIG.contextInjector.dedupeEnabled,
      minDeltaChars: nonNegativeInt(
        contextInjectorSource.minDeltaChars,
        DEFAULT_GATEWAY_CONFIG.contextInjector.minDeltaChars,
      ),
      dedupeNormalizeWhitespace:
        typeof contextInjectorSource.dedupeNormalizeWhitespace === "boolean"
          ? contextInjectorSource.dedupeNormalizeWhitespace
          : DEFAULT_GATEWAY_CONFIG.contextInjector.dedupeNormalizeWhitespace,
    },
    globalProcessPressure: {
      enabled:
        typeof globalProcessPressureSource.enabled === "boolean"
          ? globalProcessPressureSource.enabled
          : DEFAULT_GATEWAY_CONFIG.globalProcessPressure.enabled,
      checkCooldownToolCalls: positiveInt(
        globalProcessPressureSource.checkCooldownToolCalls,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.checkCooldownToolCalls,
      ),
      reminderCooldownToolCalls: positiveInt(
        globalProcessPressureSource.reminderCooldownToolCalls,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.reminderCooldownToolCalls,
      ),
      criticalReminderCooldownToolCalls: positiveInt(
        globalProcessPressureSource.criticalReminderCooldownToolCalls,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure
          .criticalReminderCooldownToolCalls,
      ),
      criticalEscalationWindowToolCalls: positiveInt(
        globalProcessPressureSource.criticalEscalationWindowToolCalls,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure
          .criticalEscalationWindowToolCalls,
      ),
      criticalPauseAfterEvents: positiveInt(
        globalProcessPressureSource.criticalPauseAfterEvents,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.criticalPauseAfterEvents,
      ),
      criticalEscalationAfterEvents: positiveInt(
        globalProcessPressureSource.criticalEscalationAfterEvents,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure
          .criticalEscalationAfterEvents,
      ),
      warningContinueSessions: positiveInt(
        globalProcessPressureSource.warningContinueSessions,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.warningContinueSessions,
      ),
      warningOpencodeProcesses: positiveInt(
        globalProcessPressureSource.warningOpencodeProcesses,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.warningOpencodeProcesses,
      ),
      warningMaxRssMb: positiveInt(
        globalProcessPressureSource.warningMaxRssMb,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.warningMaxRssMb,
      ),
      criticalMaxRssMb: positiveInt(
        globalProcessPressureSource.criticalMaxRssMb,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.criticalMaxRssMb,
      ),
      autoPauseOnCritical:
        typeof globalProcessPressureSource.autoPauseOnCritical === "boolean"
          ? globalProcessPressureSource.autoPauseOnCritical
          : DEFAULT_GATEWAY_CONFIG.globalProcessPressure.autoPauseOnCritical,
      notifyOnCritical:
        typeof globalProcessPressureSource.notifyOnCritical === "boolean"
          ? globalProcessPressureSource.notifyOnCritical
          : DEFAULT_GATEWAY_CONFIG.globalProcessPressure.notifyOnCritical,
      guardMarkerMode: markerMode(
        globalProcessPressureSource.guardMarkerMode,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.guardMarkerMode,
      ),
      guardVerbosity: guardVerbosity(
        globalProcessPressureSource.guardVerbosity,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.guardVerbosity,
      ),
      maxSessionStateEntries: positiveInt(
        globalProcessPressureSource.maxSessionStateEntries,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.maxSessionStateEntries,
      ),
      selfSeverityOperator: severityOperator(
        globalProcessPressureSource.selfSeverityOperator,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.selfSeverityOperator,
      ),
      selfHighCpuPct: nonNegativeInt(
        globalProcessPressureSource.selfHighCpuPct,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.selfHighCpuPct,
      ),
      selfHighRssMb: nonNegativeInt(
        globalProcessPressureSource.selfHighRssMb,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.selfHighRssMb,
      ),
      selfHighElapsed: durationThreshold(
        globalProcessPressureSource.selfHighElapsed,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.selfHighElapsed,
      ),
      selfHighLabel: nonEmptyLabel(
        globalProcessPressureSource.selfHighLabel,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.selfHighLabel,
      ),
      selfLowLabel: nonEmptyLabel(
        globalProcessPressureSource.selfLowLabel,
        DEFAULT_GATEWAY_CONFIG.globalProcessPressure.selfLowLabel,
      ),
      selfAppendMarker:
        typeof globalProcessPressureSource.selfAppendMarker === "boolean"
          ? globalProcessPressureSource.selfAppendMarker
          : DEFAULT_GATEWAY_CONFIG.globalProcessPressure.selfAppendMarker,
    },
    longTurnWatchdog: {
      enabled:
        typeof longTurnWatchdogSource.enabled === "boolean"
          ? longTurnWatchdogSource.enabled
          : DEFAULT_GATEWAY_CONFIG.longTurnWatchdog.enabled,
      warningThresholdMs: positiveInt(
        longTurnWatchdogSource.warningThresholdMs,
        DEFAULT_GATEWAY_CONFIG.longTurnWatchdog.warningThresholdMs,
      ),
      toolCallWarningThreshold: positiveInt(
        longTurnWatchdogSource.toolCallWarningThreshold,
        DEFAULT_GATEWAY_CONFIG.longTurnWatchdog.toolCallWarningThreshold,
      ),
      reminderCooldownMs: nonNegativeInt(
        longTurnWatchdogSource.reminderCooldownMs,
        DEFAULT_GATEWAY_CONFIG.longTurnWatchdog.reminderCooldownMs,
      ),
      maxSessionStateEntries: positiveInt(
        longTurnWatchdogSource.maxSessionStateEntries,
        DEFAULT_GATEWAY_CONFIG.longTurnWatchdog.maxSessionStateEntries,
      ),
      prefix:
        typeof longTurnWatchdogSource.prefix === "string" &&
        longTurnWatchdogSource.prefix.trim().length > 0
          ? longTurnWatchdogSource.prefix.trim()
          : DEFAULT_GATEWAY_CONFIG.longTurnWatchdog.prefix,
    },
    notifyEvents: {
      enabled:
        typeof notifyEventsSource.enabled === "boolean"
          ? notifyEventsSource.enabled
          : DEFAULT_GATEWAY_CONFIG.notifyEvents.enabled,
      cooldownMs: nonNegativeInt(
        notifyEventsSource.cooldownMs,
        DEFAULT_GATEWAY_CONFIG.notifyEvents.cooldownMs,
      ),
      style:
        notifyEventsSource.style === "detailed"
          ? "detailed"
          : DEFAULT_GATEWAY_CONFIG.notifyEvents.style,
    },
    pressureEscalationGuard: {
      enabled:
        typeof pressureEscalationGuardSource.enabled === "boolean"
          ? pressureEscalationGuardSource.enabled
          : DEFAULT_GATEWAY_CONFIG.pressureEscalationGuard.enabled,
      maxContinueBeforeBlock: positiveInt(
        pressureEscalationGuardSource.maxContinueBeforeBlock,
        DEFAULT_GATEWAY_CONFIG.pressureEscalationGuard.maxContinueBeforeBlock,
      ),
      blockedSubagentTypes:
        stringList(pressureEscalationGuardSource.blockedSubagentTypes).length >
        0
          ? stringList(pressureEscalationGuardSource.blockedSubagentTypes)
          : DEFAULT_GATEWAY_CONFIG.pressureEscalationGuard.blockedSubagentTypes,
      allowPromptPatterns:
        stringList(pressureEscalationGuardSource.allowPromptPatterns).length > 0
          ? stringList(pressureEscalationGuardSource.allowPromptPatterns)
          : DEFAULT_GATEWAY_CONFIG.pressureEscalationGuard.allowPromptPatterns,
    },
    sessionRecovery: {
      enabled:
        typeof sessionRecoverySource.enabled === "boolean"
          ? sessionRecoverySource.enabled
          : DEFAULT_GATEWAY_CONFIG.sessionRecovery.enabled,
      autoResume:
        typeof sessionRecoverySource.autoResume === "boolean"
          ? sessionRecoverySource.autoResume
          : DEFAULT_GATEWAY_CONFIG.sessionRecovery.autoResume,
    },
    sessionRuntimeSystemContext: {
      enabled:
        typeof sessionRuntimeSystemContextSource.enabled === "boolean"
          ? sessionRuntimeSystemContextSource.enabled
          : DEFAULT_GATEWAY_CONFIG.sessionRuntimeSystemContext.enabled,
      injectSessionIdContext:
        typeof sessionRuntimeSystemContextSource.injectSessionIdContext ===
        "boolean"
          ? sessionRuntimeSystemContextSource.injectSessionIdContext
          : DEFAULT_GATEWAY_CONFIG.sessionRuntimeSystemContext
              .injectSessionIdContext,
      injectSessionIdWhenConciseModeOnly:
        typeof sessionRuntimeSystemContextSource.injectSessionIdWhenConciseModeOnly ===
        "boolean"
          ? sessionRuntimeSystemContextSource.injectSessionIdWhenConciseModeOnly
          : DEFAULT_GATEWAY_CONFIG.sessionRuntimeSystemContext
              .injectSessionIdWhenConciseModeOnly,
    },
    promptCache: {
      stableKeyEnabled:
        typeof promptCacheSource.stableKeyEnabled === "boolean"
          ? promptCacheSource.stableKeyEnabled
          : DEFAULT_GATEWAY_CONFIG.promptCache.stableKeyEnabled,
      shardCount: boundedInteger(
        promptCacheSource.shardCount,
        1,
        64,
        DEFAULT_GATEWAY_CONFIG.promptCache.shardCount,
      ),
    },
    conciseMode: {
      enabled:
        typeof conciseModeSource.enabled === "boolean"
          ? conciseModeSource.enabled
          : DEFAULT_GATEWAY_CONFIG.conciseMode.enabled,
      defaultMode:
        conciseModeSource.defaultMode === "off" ||
        conciseModeSource.defaultMode === "lite" ||
        conciseModeSource.defaultMode === "full" ||
        conciseModeSource.defaultMode === "ultra"
          ? conciseModeSource.defaultMode
          : DEFAULT_GATEWAY_CONFIG.conciseMode.defaultMode,
    },
    executionStatus: {
      enabled:
        typeof executionStatusSource.enabled === "boolean"
          ? executionStatusSource.enabled
          : DEFAULT_GATEWAY_CONFIG.executionStatus.enabled,
      maxSessions: boundedInteger(
        executionStatusSource.maxSessions,
        1,
        64,
        DEFAULT_GATEWAY_CONFIG.executionStatus.maxSessions,
      ),
      maxLabelChars: boundedInteger(
        executionStatusSource.maxLabelChars,
        24,
        160,
        DEFAULT_GATEWAY_CONFIG.executionStatus.maxLabelChars,
      ),
    },
    delegateTaskRetry: {
      enabled:
        typeof delegateTaskRetrySource.enabled === "boolean"
          ? delegateTaskRetrySource.enabled
          : DEFAULT_GATEWAY_CONFIG.delegateTaskRetry.enabled,
    },
    providerModelBudgetEnforcer: {
      enabled:
        typeof providerModelBudgetEnforcerSource.enabled === "boolean"
          ? providerModelBudgetEnforcerSource.enabled
          : DEFAULT_GATEWAY_CONFIG.providerModelBudgetEnforcer.enabled,
      windowMs: positiveInt(
        providerModelBudgetEnforcerSource.windowMs,
        DEFAULT_GATEWAY_CONFIG.providerModelBudgetEnforcer.windowMs,
      ),
      maxDelegationsPerWindow: positiveInt(
        providerModelBudgetEnforcerSource.maxDelegationsPerWindow,
        DEFAULT_GATEWAY_CONFIG.providerModelBudgetEnforcer
          .maxDelegationsPerWindow,
      ),
      maxEstimatedTokensPerWindow: positiveInt(
        providerModelBudgetEnforcerSource.maxEstimatedTokensPerWindow,
        DEFAULT_GATEWAY_CONFIG.providerModelBudgetEnforcer
          .maxEstimatedTokensPerWindow,
      ),
      maxPerModelDelegationsPerWindow: positiveInt(
        providerModelBudgetEnforcerSource.maxPerModelDelegationsPerWindow,
        DEFAULT_GATEWAY_CONFIG.providerModelBudgetEnforcer
          .maxPerModelDelegationsPerWindow,
      ),
    },
    delegationConcurrencyGuard: {
      enabled:
        typeof delegationConcurrencyGuardSource.enabled === "boolean"
          ? delegationConcurrencyGuardSource.enabled
          : DEFAULT_GATEWAY_CONFIG.delegationConcurrencyGuard.enabled,
      maxTotalConcurrent: positiveInt(
        delegationConcurrencyGuardSource.maxTotalConcurrent,
        DEFAULT_GATEWAY_CONFIG.delegationConcurrencyGuard.maxTotalConcurrent,
      ),
      maxExpensiveConcurrent: positiveInt(
        delegationConcurrencyGuardSource.maxExpensiveConcurrent,
        DEFAULT_GATEWAY_CONFIG.delegationConcurrencyGuard
          .maxExpensiveConcurrent,
      ),
      maxDeepConcurrent: positiveInt(
        delegationConcurrencyGuardSource.maxDeepConcurrent,
        DEFAULT_GATEWAY_CONFIG.delegationConcurrencyGuard.maxDeepConcurrent,
      ),
      maxCriticalConcurrent: positiveInt(
        delegationConcurrencyGuardSource.maxCriticalConcurrent,
        DEFAULT_GATEWAY_CONFIG.delegationConcurrencyGuard.maxCriticalConcurrent,
      ),
    },
    delegationFallbackOrchestrator: {
      enabled:
        typeof delegationFallbackOrchestratorSource.enabled === "boolean"
          ? delegationFallbackOrchestratorSource.enabled
          : DEFAULT_GATEWAY_CONFIG.delegationFallbackOrchestrator.enabled,
    },
    subagentLifecycleSupervisor: {
      enabled:
        typeof subagentLifecycleSupervisorSource.enabled === "boolean"
          ? subagentLifecycleSupervisorSource.enabled
          : DEFAULT_GATEWAY_CONFIG.subagentLifecycleSupervisor.enabled,
      maxRetriesPerSession: positiveInt(
        subagentLifecycleSupervisorSource.maxRetriesPerSession,
        DEFAULT_GATEWAY_CONFIG.subagentLifecycleSupervisor.maxRetriesPerSession,
      ),
      staleRunningMs: positiveInt(
        subagentLifecycleSupervisorSource.staleRunningMs,
        DEFAULT_GATEWAY_CONFIG.subagentLifecycleSupervisor.staleRunningMs,
      ),
      blockOnExhausted:
        typeof subagentLifecycleSupervisorSource.blockOnExhausted === "boolean"
          ? subagentLifecycleSupervisorSource.blockOnExhausted
          : DEFAULT_GATEWAY_CONFIG.subagentLifecycleSupervisor.blockOnExhausted,
    },
    subagentTelemetryTimeline: {
      enabled:
        typeof subagentTelemetryTimelineSource.enabled === "boolean"
          ? subagentTelemetryTimelineSource.enabled
          : DEFAULT_GATEWAY_CONFIG.subagentTelemetryTimeline.enabled,
      maxTimelineEntries: positiveInt(
        subagentTelemetryTimelineSource.maxTimelineEntries,
        DEFAULT_GATEWAY_CONFIG.subagentTelemetryTimeline.maxTimelineEntries,
      ),
    },
    adaptiveDelegationPolicy: {
      enabled:
        typeof adaptiveDelegationPolicySource.enabled === "boolean"
          ? adaptiveDelegationPolicySource.enabled
          : DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.enabled,
      outcomeLearnerMode: outcomeLearnerMode(
        adaptiveDelegationPolicySource.outcomeLearnerMode,
        DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.outcomeLearnerMode,
      ),
      windowMs: positiveInt(
        adaptiveDelegationPolicySource.windowMs,
        DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.windowMs,
      ),
      minSamples: positiveInt(
        adaptiveDelegationPolicySource.minSamples,
        DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.minSamples,
      ),
      highFailureRate: boundedFloat(
        adaptiveDelegationPolicySource.highFailureRate,
        0,
        1,
        DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.highFailureRate,
      ),
      cooldownMs: positiveInt(
        adaptiveDelegationPolicySource.cooldownMs,
        DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.cooldownMs,
      ),
      blockExpensiveDuringCooldown:
        typeof adaptiveDelegationPolicySource.blockExpensiveDuringCooldown ===
        "boolean"
          ? adaptiveDelegationPolicySource.blockExpensiveDuringCooldown
          : DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy
              .blockExpensiveDuringCooldown,
      persistState:
        typeof adaptiveDelegationPolicySource.persistState === "boolean"
          ? adaptiveDelegationPolicySource.persistState
          : DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.persistState,
      stateFile:
        typeof adaptiveDelegationPolicySource.stateFile === "string" &&
        adaptiveDelegationPolicySource.stateFile.trim().length > 0
          ? adaptiveDelegationPolicySource.stateFile.trim()
          : DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.stateFile,
      stateMaxEntries: positiveInt(
        adaptiveDelegationPolicySource.stateMaxEntries,
        DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.stateMaxEntries,
      ),
      defaultOverrideDelta: nonNegativeInt(
        adaptiveDelegationPolicySource.defaultOverrideDelta,
        DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.defaultOverrideDelta,
      ),
      defaultIntentThreshold: nonNegativeInt(
        adaptiveDelegationPolicySource.defaultIntentThreshold,
        DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.defaultIntentThreshold,
      ),
      discoverabilityCooldownMs: positiveInt(
        adaptiveDelegationPolicySource.discoverabilityCooldownMs,
        DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy
          .discoverabilityCooldownMs,
      ),
      agentPolicyOverrides: parseAgentPolicyOverrides(
        adaptiveDelegationPolicySource.agentPolicyOverrides,
        DEFAULT_GATEWAY_CONFIG.adaptiveDelegationPolicy.agentPolicyOverrides,
      ),
    },
    llmDecisionRuntime: {
      enabled:
        typeof llmDecisionRuntimeSource.enabled === "boolean"
          ? llmDecisionRuntimeSource.enabled
          : DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.enabled,
      mode: llmDecisionMode(
        llmDecisionRuntimeSource.mode,
        DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.mode,
      ),
      hookModes: llmDecisionHookModes(llmDecisionRuntimeSource.hookModes),
      command:
        typeof llmDecisionRuntimeSource.command === "string" &&
        llmDecisionRuntimeSource.command.trim().length > 0
          ? llmDecisionRuntimeSource.command.trim()
          : DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.command,
      model:
        typeof llmDecisionRuntimeSource.model === "string" &&
        llmDecisionRuntimeSource.model.trim().length > 0
          ? llmDecisionRuntimeSource.model.trim()
          : DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.model,
      env: stringRecord(llmDecisionRuntimeSource.env),
      allowStandaloneOpencode:
        typeof llmDecisionRuntimeSource.allowStandaloneOpencode === "boolean"
          ? llmDecisionRuntimeSource.allowStandaloneOpencode
          : DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.allowStandaloneOpencode,
      timeoutMs: positiveInt(
        llmDecisionRuntimeSource.timeoutMs,
        DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.timeoutMs,
      ),
      failureCooldownMs: positiveInt(
        llmDecisionRuntimeSource.failureCooldownMs,
        DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.failureCooldownMs,
      ),
      maxConcurrentDecisions: positiveInt(
        llmDecisionRuntimeSource.maxConcurrentDecisions,
        DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.maxConcurrentDecisions,
      ),
      maxPromptChars: positiveInt(
        llmDecisionRuntimeSource.maxPromptChars,
        DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.maxPromptChars,
      ),
      maxContextChars: positiveInt(
        llmDecisionRuntimeSource.maxContextChars,
        DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.maxContextChars,
      ),
      enableCache:
        typeof llmDecisionRuntimeSource.enableCache === "boolean"
          ? llmDecisionRuntimeSource.enableCache
          : DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.enableCache,
      cacheTtlMs: positiveInt(
        llmDecisionRuntimeSource.cacheTtlMs,
        DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.cacheTtlMs,
      ),
      maxCacheEntries: positiveInt(
        llmDecisionRuntimeSource.maxCacheEntries,
        DEFAULT_GATEWAY_CONFIG.llmDecisionRuntime.maxCacheEntries,
      ),
    },
    validationEvidenceLedger: {
      enabled:
        typeof validationEvidenceLedgerSource.enabled === "boolean"
          ? validationEvidenceLedgerSource.enabled
          : DEFAULT_GATEWAY_CONFIG.validationEvidenceLedger.enabled,
    },
    mistakeLedger: {
      enabled:
        typeof mistakeLedgerSource.enabled === "boolean"
          ? mistakeLedgerSource.enabled
          : DEFAULT_GATEWAY_CONFIG.mistakeLedger.enabled,
      path:
        typeof mistakeLedgerSource.path === "string" &&
        mistakeLedgerSource.path.trim().length > 0
          ? mistakeLedgerSource.path.trim()
          : DEFAULT_GATEWAY_CONFIG.mistakeLedger.path,
    },
    parallelOpportunityDetector: {
      enabled:
        typeof parallelOpportunitySource.enabled === "boolean"
          ? parallelOpportunitySource.enabled
          : DEFAULT_GATEWAY_CONFIG.parallelOpportunityDetector.enabled,
    },
    readBudgetOptimizer: {
      enabled:
        typeof readBudgetOptimizerSource.enabled === "boolean"
          ? readBudgetOptimizerSource.enabled
          : DEFAULT_GATEWAY_CONFIG.readBudgetOptimizer.enabled,
      smallReadLimit: nonNegativeInt(
        readBudgetOptimizerSource.smallReadLimit,
        DEFAULT_GATEWAY_CONFIG.readBudgetOptimizer.smallReadLimit,
      ),
      maxConsecutiveSmallReads: nonNegativeInt(
        readBudgetOptimizerSource.maxConsecutiveSmallReads,
        DEFAULT_GATEWAY_CONFIG.readBudgetOptimizer.maxConsecutiveSmallReads,
      ),
    },
    adaptiveValidationScheduler: {
      enabled:
        typeof adaptiveValidationSchedulerSource.enabled === "boolean"
          ? adaptiveValidationSchedulerSource.enabled
          : DEFAULT_GATEWAY_CONFIG.adaptiveValidationScheduler.enabled,
      reminderEditThreshold: nonNegativeInt(
        adaptiveValidationSchedulerSource.reminderEditThreshold,
        DEFAULT_GATEWAY_CONFIG.adaptiveValidationScheduler
          .reminderEditThreshold,
      ),
    },
    stopContinuationGuard: {
      enabled:
        typeof stopGuardSource.enabled === "boolean"
          ? stopGuardSource.enabled
          : DEFAULT_GATEWAY_CONFIG.stopContinuationGuard.enabled,
    },
    keywordDetector: {
      enabled:
        typeof keywordDetectorSource.enabled === "boolean"
          ? keywordDetectorSource.enabled
          : DEFAULT_GATEWAY_CONFIG.keywordDetector.enabled,
    },
    thinkMode: {
      enabled:
        typeof thinkModeSource.enabled === "boolean"
          ? thinkModeSource.enabled
          : DEFAULT_GATEWAY_CONFIG.thinkMode.enabled,
    },
    thinkingBlockValidator: {
      enabled:
        typeof thinkingBlockValidatorSource.enabled === "boolean"
          ? thinkingBlockValidatorSource.enabled
          : DEFAULT_GATEWAY_CONFIG.thinkingBlockValidator.enabled,
    },
    autoSlashCommand: {
      enabled:
        typeof autoSlashSource.enabled === "boolean"
          ? autoSlashSource.enabled
          : DEFAULT_GATEWAY_CONFIG.autoSlashCommand.enabled,
    },
    rulesInjector: {
      enabled:
        typeof rulesInjectorSource.enabled === "boolean"
          ? rulesInjectorSource.enabled
          : DEFAULT_GATEWAY_CONFIG.rulesInjector.enabled,
    },
    directoryAgentsInjector: {
      enabled:
        typeof directoryAgentsSource.enabled === "boolean"
          ? directoryAgentsSource.enabled
          : DEFAULT_GATEWAY_CONFIG.directoryAgentsInjector.enabled,
      maxChars: positiveInt(
        directoryAgentsSource.maxChars,
        DEFAULT_GATEWAY_CONFIG.directoryAgentsInjector.maxChars,
      ),
    },
    directoryReadmeInjector: {
      enabled:
        typeof directoryReadmeSource.enabled === "boolean"
          ? directoryReadmeSource.enabled
          : DEFAULT_GATEWAY_CONFIG.directoryReadmeInjector.enabled,
      maxChars: positiveInt(
        directoryReadmeSource.maxChars,
        DEFAULT_GATEWAY_CONFIG.directoryReadmeInjector.maxChars,
      ),
    },
    noninteractiveShellGuard: {
      enabled:
        typeof noninteractiveShellSource.enabled === "boolean"
          ? noninteractiveShellSource.enabled
          : DEFAULT_GATEWAY_CONFIG.noninteractiveShellGuard.enabled,
      injectEnvPrefix:
        typeof noninteractiveShellSource.injectEnvPrefix === "boolean"
          ? noninteractiveShellSource.injectEnvPrefix
          : DEFAULT_GATEWAY_CONFIG.noninteractiveShellGuard.injectEnvPrefix,
      envPrefixes:
        noninteractiveShellSource.envPrefixes === undefined
          ? DEFAULT_GATEWAY_CONFIG.noninteractiveShellGuard.envPrefixes
          : stringList(noninteractiveShellSource.envPrefixes),
      prefixCommands:
        noninteractiveShellSource.prefixCommands === undefined
          ? DEFAULT_GATEWAY_CONFIG.noninteractiveShellGuard.prefixCommands
          : stringList(noninteractiveShellSource.prefixCommands),
      blockedPatterns:
        noninteractiveShellSource.blockedPatterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.noninteractiveShellGuard.blockedPatterns
          : stringList(noninteractiveShellSource.blockedPatterns),
    },
    writeExistingFileGuard: {
      enabled:
        typeof writeExistingGuardSource.enabled === "boolean"
          ? writeExistingGuardSource.enabled
          : DEFAULT_GATEWAY_CONFIG.writeExistingFileGuard.enabled,
    },
    agentReservationGuard: {
      enabled:
        typeof agentReservationSource.enabled === "boolean"
          ? agentReservationSource.enabled
          : DEFAULT_GATEWAY_CONFIG.agentReservationGuard.enabled,
      enforce:
        typeof agentReservationSource.enforce === "boolean"
          ? agentReservationSource.enforce
          : DEFAULT_GATEWAY_CONFIG.agentReservationGuard.enforce,
      reservationEnvKeys:
        agentReservationSource.reservationEnvKeys === undefined
          ? DEFAULT_GATEWAY_CONFIG.agentReservationGuard.reservationEnvKeys
          : stringList(agentReservationSource.reservationEnvKeys),
      stateFile:
        typeof agentReservationSource.stateFile === "string" &&
        agentReservationSource.stateFile.trim()
          ? agentReservationSource.stateFile.trim()
          : DEFAULT_GATEWAY_CONFIG.agentReservationGuard.stateFile,
    },
    subagentQuestionBlocker: {
      enabled:
        typeof subagentQuestionSource.enabled === "boolean"
          ? subagentQuestionSource.enabled
          : DEFAULT_GATEWAY_CONFIG.subagentQuestionBlocker.enabled,
      sessionPatterns:
        subagentQuestionSource.sessionPatterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.subagentQuestionBlocker.sessionPatterns
          : stringList(subagentQuestionSource.sessionPatterns),
    },
    tasksTodowriteDisabler: {
      enabled:
        typeof tasksTodowriteSource.enabled === "boolean"
          ? tasksTodowriteSource.enabled
          : DEFAULT_GATEWAY_CONFIG.tasksTodowriteDisabler.enabled,
    },
    assistantMessageTimestamp: {
      enabled:
        typeof assistantMessageTimestampSource.enabled === "boolean"
          ? assistantMessageTimestampSource.enabled
          : DEFAULT_GATEWAY_CONFIG.assistantMessageTimestamp.enabled,
    },
    taskResumeInfo: {
      enabled:
        typeof taskResumeInfoSource.enabled === "boolean"
          ? taskResumeInfoSource.enabled
          : DEFAULT_GATEWAY_CONFIG.taskResumeInfo.enabled,
    },
    codememoryMilestoneBridge: {
      enabled:
        typeof codememoryMilestoneBridgeSource.enabled === "boolean"
          ? codememoryMilestoneBridgeSource.enabled
          : DEFAULT_GATEWAY_CONFIG.codememoryMilestoneBridge.enabled,
      command:
        typeof codememoryMilestoneBridgeSource.command === "string" &&
        codememoryMilestoneBridgeSource.command.trim()
          ? codememoryMilestoneBridgeSource.command.trim()
          : DEFAULT_GATEWAY_CONFIG.codememoryMilestoneBridge.command,
      timeoutMs: positiveInt(
        codememoryMilestoneBridgeSource.timeoutMs,
        DEFAULT_GATEWAY_CONFIG.codememoryMilestoneBridge.timeoutMs,
      ),
      maxQueueEntries: positiveInt(
        codememoryMilestoneBridgeSource.maxQueueEntries,
        DEFAULT_GATEWAY_CONFIG.codememoryMilestoneBridge.maxQueueEntries,
      ),
    },
    intentIngressOutbox: {
      enabled:
        typeof intentIngressOutboxSource.enabled === "boolean"
          ? intentIngressOutboxSource.enabled
          : DEFAULT_GATEWAY_CONFIG.intentIngressOutbox.enabled,
      captureContent:
        typeof intentIngressOutboxSource.captureContent === "boolean"
          ? intentIngressOutboxSource.captureContent
          : DEFAULT_GATEWAY_CONFIG.intentIngressOutbox.captureContent,
      stateDir:
        typeof intentIngressOutboxSource.stateDir === "string" &&
        intentIngressOutboxSource.stateDir.trim()
          ? intentIngressOutboxSource.stateDir.trim()
          : DEFAULT_GATEWAY_CONFIG.intentIngressOutbox.stateDir,
      maxInputChars: boundedInteger(
        intentIngressOutboxSource.maxInputChars,
        1,
        1_048_576,
        DEFAULT_GATEWAY_CONFIG.intentIngressOutbox.maxInputChars,
      ),
      maxContentChars: boundedInteger(
        intentIngressOutboxSource.maxContentChars,
        1,
        65_536,
        DEFAULT_GATEWAY_CONFIG.intentIngressOutbox.maxContentChars,
      ),
      maxEnvelopeBytes: boundedInteger(
        intentIngressOutboxSource.maxEnvelopeBytes,
        512,
        262_144,
        DEFAULT_GATEWAY_CONFIG.intentIngressOutbox.maxEnvelopeBytes,
      ),
      softMaxPendingEntries: boundedInteger(
        intentIngressOutboxSource.softMaxPendingEntries,
        1,
        10_000,
        DEFAULT_GATEWAY_CONFIG.intentIngressOutbox.softMaxPendingEntries,
      ),
    },
    todoContinuationEnforcer: {
      enabled:
        typeof todoContinuationEnforcerSource.enabled === "boolean"
          ? todoContinuationEnforcerSource.enabled
          : DEFAULT_GATEWAY_CONFIG.todoContinuationEnforcer.enabled,
      cooldownMs: positiveInt(
        todoContinuationEnforcerSource.cooldownMs,
        DEFAULT_GATEWAY_CONFIG.todoContinuationEnforcer.cooldownMs,
      ),
      maxConsecutiveFailures: positiveInt(
        todoContinuationEnforcerSource.maxConsecutiveFailures,
        DEFAULT_GATEWAY_CONFIG.todoContinuationEnforcer.maxConsecutiveFailures,
      ),
    },
    compactionTodoPreserver: {
      enabled:
        typeof compactionTodoPreserverSource.enabled === "boolean"
          ? compactionTodoPreserverSource.enabled
          : DEFAULT_GATEWAY_CONFIG.compactionTodoPreserver.enabled,
      maxChars: positiveInt(
        compactionTodoPreserverSource.maxChars,
        DEFAULT_GATEWAY_CONFIG.compactionTodoPreserver.maxChars,
      ),
    },
    emptyTaskResponseDetector: {
      enabled:
        typeof emptyTaskResponseSource.enabled === "boolean"
          ? emptyTaskResponseSource.enabled
          : DEFAULT_GATEWAY_CONFIG.emptyTaskResponseDetector.enabled,
    },
    editErrorRecovery: {
      enabled:
        typeof editErrorRecoverySource.enabled === "boolean"
          ? editErrorRecoverySource.enabled
          : DEFAULT_GATEWAY_CONFIG.editErrorRecovery.enabled,
    },
    jsonErrorRecovery: {
      enabled:
        typeof jsonErrorRecoverySource.enabled === "boolean"
          ? jsonErrorRecoverySource.enabled
          : DEFAULT_GATEWAY_CONFIG.jsonErrorRecovery.enabled,
    },
    providerTokenLimitRecovery: {
      enabled:
        typeof providerTokenLimitRecoverySource.enabled === "boolean"
          ? providerTokenLimitRecoverySource.enabled
          : DEFAULT_GATEWAY_CONFIG.providerTokenLimitRecovery.enabled,
      cooldownMs: positiveInt(
        providerTokenLimitRecoverySource.cooldownMs,
        DEFAULT_GATEWAY_CONFIG.providerTokenLimitRecovery.cooldownMs,
      ),
    },
    hashlineReadEnhancer: {
      enabled:
        typeof hashlineReadEnhancerSource.enabled === "boolean"
          ? hashlineReadEnhancerSource.enabled
          : DEFAULT_GATEWAY_CONFIG.hashlineReadEnhancer.enabled,
    },
    maxStepRecovery: {
      enabled:
        typeof maxStepRecoverySource.enabled === "boolean"
          ? maxStepRecoverySource.enabled
          : DEFAULT_GATEWAY_CONFIG.maxStepRecovery.enabled,
    },
    modeTransitionReminder: {
      enabled:
        typeof modeTransitionReminderSource.enabled === "boolean"
          ? modeTransitionReminderSource.enabled
          : DEFAULT_GATEWAY_CONFIG.modeTransitionReminder.enabled,
    },
    todoreadCadenceReminder: {
      enabled:
        typeof todoreadCadenceReminderSource.enabled === "boolean"
          ? todoreadCadenceReminderSource.enabled
          : DEFAULT_GATEWAY_CONFIG.todoreadCadenceReminder.enabled,
      cooldownEvents: positiveInt(
        todoreadCadenceReminderSource.cooldownEvents,
        DEFAULT_GATEWAY_CONFIG.todoreadCadenceReminder.cooldownEvents,
      ),
    },
    providerRetryBackoffGuidance: {
      enabled:
        typeof providerRetryBackoffGuidanceSource.enabled === "boolean"
          ? providerRetryBackoffGuidanceSource.enabled
          : DEFAULT_GATEWAY_CONFIG.providerRetryBackoffGuidance.enabled,
      cooldownMs: positiveInt(
        providerRetryBackoffGuidanceSource.cooldownMs,
        DEFAULT_GATEWAY_CONFIG.providerRetryBackoffGuidance.cooldownMs,
      ),
    },
    providerErrorClassifier: {
      enabled:
        typeof providerErrorClassifierSource.enabled === "boolean"
          ? providerErrorClassifierSource.enabled
          : DEFAULT_GATEWAY_CONFIG.providerErrorClassifier.enabled,
      cooldownMs: positiveInt(
        providerErrorClassifierSource.cooldownMs,
        DEFAULT_GATEWAY_CONFIG.providerErrorClassifier.cooldownMs,
      ),
    },
    codexHeaderInjector: {
      enabled:
        typeof codexHeaderInjectorSource.enabled === "boolean"
          ? codexHeaderInjectorSource.enabled
          : DEFAULT_GATEWAY_CONFIG.codexHeaderInjector.enabled,
    },
    planHandoffReminder: {
      enabled:
        typeof planHandoffReminderSource.enabled === "boolean"
          ? planHandoffReminderSource.enabled
          : DEFAULT_GATEWAY_CONFIG.planHandoffReminder.enabled,
    },
    commentChecker: {
      enabled:
        typeof commentCheckerSource.enabled === "boolean"
          ? commentCheckerSource.enabled
          : DEFAULT_GATEWAY_CONFIG.commentChecker.enabled,
    },
    agentUserReminder: {
      enabled:
        typeof agentUserReminderSource.enabled === "boolean"
          ? agentUserReminderSource.enabled
          : DEFAULT_GATEWAY_CONFIG.agentUserReminder.enabled,
    },
    directWorkWarning: {
      enabled:
        typeof directWorkWarningSource.enabled === "boolean"
          ? directWorkWarningSource.enabled
          : DEFAULT_GATEWAY_CONFIG.directWorkWarning.enabled,
      blockRepeatedEdits:
        typeof directWorkWarningSource.blockRepeatedEdits === "boolean"
          ? directWorkWarningSource.blockRepeatedEdits
          : DEFAULT_GATEWAY_CONFIG.directWorkWarning.blockRepeatedEdits,
      allowPaths: Array.isArray(directWorkWarningSource.allowPaths)
        ? directWorkWarningSource.allowPaths
            .map((value) =>
              typeof value === "string"
                ? value.trim()
                : String(value ?? "").trim(),
            )
            .filter(Boolean)
        : DEFAULT_GATEWAY_CONFIG.directWorkWarning.allowPaths,
    },
    unstableAgentBabysitter: {
      enabled:
        typeof unstableBabysitterSource.enabled === "boolean"
          ? unstableBabysitterSource.enabled
          : DEFAULT_GATEWAY_CONFIG.unstableAgentBabysitter.enabled,
      riskyPatterns:
        unstableBabysitterSource.riskyPatterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.unstableAgentBabysitter.riskyPatterns
          : stringList(unstableBabysitterSource.riskyPatterns),
    },
    questionLabelTruncator: {
      enabled:
        typeof questionLabelSource.enabled === "boolean"
          ? questionLabelSource.enabled
          : DEFAULT_GATEWAY_CONFIG.questionLabelTruncator.enabled,
      maxLength: nonNegativeInt(
        questionLabelSource.maxLength,
        DEFAULT_GATEWAY_CONFIG.questionLabelTruncator.maxLength,
      ),
    },
    semanticOutputSummarizer: {
      enabled: semanticOutputSummarizerEnabled,
      minChars: nonNegativeInt(
        semanticOutputSummarizerSource.minChars,
        DEFAULT_GATEWAY_CONFIG.semanticOutputSummarizer.minChars,
      ),
      minLines: nonNegativeInt(
        semanticOutputSummarizerSource.minLines,
        DEFAULT_GATEWAY_CONFIG.semanticOutputSummarizer.minLines,
      ),
      maxSummaryLines: nonNegativeInt(
        semanticOutputSummarizerSource.maxSummaryLines,
        DEFAULT_GATEWAY_CONFIG.semanticOutputSummarizer.maxSummaryLines,
      ),
    },
    dangerousCommandGuard: {
      enabled:
        typeof dangerousCommandSource.enabled === "boolean"
          ? dangerousCommandSource.enabled
          : DEFAULT_GATEWAY_CONFIG.dangerousCommandGuard.enabled,
      blockedPatterns:
        dangerousCommandSource.blockedPatterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.dangerousCommandGuard.blockedPatterns
          : stringList(dangerousCommandSource.blockedPatterns),
    },
    secretLeakGuard: {
      enabled:
        typeof secretLeakSource.enabled === "boolean"
          ? secretLeakSource.enabled
          : DEFAULT_GATEWAY_CONFIG.secretLeakGuard.enabled,
      providerBoundaryEnabled:
        typeof secretLeakSource.providerBoundaryEnabled === "boolean"
          ? secretLeakSource.providerBoundaryEnabled
          : DEFAULT_GATEWAY_CONFIG.secretLeakGuard.providerBoundaryEnabled,
      redactionToken: configuredRedactionToken(
        secretLeakSource.redactionToken,
        DEFAULT_GATEWAY_CONFIG.secretLeakGuard.redactionToken,
      ),
      patterns:
        secretLeakSource.patterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.secretLeakGuard.patterns
          : stringList(secretLeakSource.patterns),
      maxDepth: positiveInt(
        secretLeakSource.maxDepth,
        DEFAULT_GATEWAY_CONFIG.secretLeakGuard.maxDepth,
      ),
      maxNodes: secretMaxNodes,
      maxChars: secretMaxChars,
      providerMaxMessages,
      providerMaxNodes,
      providerMaxChars,
      providerMaxMessageChars,
    },
    primaryWorktreeGuard: {
      enabled:
        typeof primaryWorktreeSource.enabled === "boolean"
          ? primaryWorktreeSource.enabled
          : DEFAULT_GATEWAY_CONFIG.primaryWorktreeGuard.enabled,
      allowedBranches:
        primaryWorktreeSource.allowedBranches === undefined
          ? DEFAULT_GATEWAY_CONFIG.primaryWorktreeGuard.allowedBranches
          : stringList(primaryWorktreeSource.allowedBranches),
      blockEdits:
        typeof primaryWorktreeSource.blockEdits === "boolean"
          ? primaryWorktreeSource.blockEdits
          : DEFAULT_GATEWAY_CONFIG.primaryWorktreeGuard.blockEdits,
      blockBranchSwitches:
        typeof primaryWorktreeSource.blockBranchSwitches === "boolean"
          ? primaryWorktreeSource.blockBranchSwitches
          : DEFAULT_GATEWAY_CONFIG.primaryWorktreeGuard.blockBranchSwitches,
    },
    workflowConformanceGuard: {
      enabled:
        typeof workflowConformanceSource.enabled === "boolean"
          ? workflowConformanceSource.enabled
          : DEFAULT_GATEWAY_CONFIG.workflowConformanceGuard.enabled,
      protectedBranches:
        workflowConformanceSource.protectedBranches === undefined
          ? DEFAULT_GATEWAY_CONFIG.workflowConformanceGuard.protectedBranches
          : stringList(workflowConformanceSource.protectedBranches),
      blockEditsOnProtectedBranches:
        typeof workflowConformanceSource.blockEditsOnProtectedBranches ===
        "boolean"
          ? workflowConformanceSource.blockEditsOnProtectedBranches
          : DEFAULT_GATEWAY_CONFIG.workflowConformanceGuard
              .blockEditsOnProtectedBranches,
    },
    scopeDriftGuard: {
      enabled:
        typeof scopeDriftSource.enabled === "boolean"
          ? scopeDriftSource.enabled
          : DEFAULT_GATEWAY_CONFIG.scopeDriftGuard.enabled,
      allowedPaths:
        scopeDriftSource.allowedPaths === undefined
          ? DEFAULT_GATEWAY_CONFIG.scopeDriftGuard.allowedPaths
          : stringList(scopeDriftSource.allowedPaths),
      blockOnDrift:
        typeof scopeDriftSource.blockOnDrift === "boolean"
          ? scopeDriftSource.blockOnDrift
          : DEFAULT_GATEWAY_CONFIG.scopeDriftGuard.blockOnDrift,
    },
    doneProofEnforcer: {
      enabled:
        typeof doneProofSource.enabled === "boolean"
          ? doneProofSource.enabled
          : DEFAULT_GATEWAY_CONFIG.doneProofEnforcer.enabled,
      requiredMarkers:
        doneProofSource.requiredMarkers === undefined
          ? DEFAULT_GATEWAY_CONFIG.doneProofEnforcer.requiredMarkers
          : stringList(doneProofSource.requiredMarkers),
      requireLedgerEvidence:
        typeof doneProofSource.requireLedgerEvidence === "boolean"
          ? doneProofSource.requireLedgerEvidence
          : DEFAULT_GATEWAY_CONFIG.doneProofEnforcer.requireLedgerEvidence,
      allowTextFallback:
        typeof doneProofSource.allowTextFallback === "boolean"
          ? doneProofSource.allowTextFallback
          : DEFAULT_GATEWAY_CONFIG.doneProofEnforcer.allowTextFallback,
    },
    dependencyRiskGuard: {
      enabled:
        typeof dependencyRiskSource.enabled === "boolean"
          ? dependencyRiskSource.enabled
          : DEFAULT_GATEWAY_CONFIG.dependencyRiskGuard.enabled,
      lockfilePatterns:
        dependencyRiskSource.lockfilePatterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.dependencyRiskGuard.lockfilePatterns
          : stringList(dependencyRiskSource.lockfilePatterns),
      commandPatterns:
        dependencyRiskSource.commandPatterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.dependencyRiskGuard.commandPatterns
          : stringList(dependencyRiskSource.commandPatterns),
    },
    docsDriftGuard: {
      enabled:
        typeof docsDriftSource.enabled === "boolean"
          ? docsDriftSource.enabled
          : DEFAULT_GATEWAY_CONFIG.docsDriftGuard.enabled,
      sourcePatterns:
        docsDriftSource.sourcePatterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.docsDriftGuard.sourcePatterns
          : stringList(docsDriftSource.sourcePatterns),
      docsPatterns:
        docsDriftSource.docsPatterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.docsDriftGuard.docsPatterns
          : stringList(docsDriftSource.docsPatterns),
      blockOnDrift:
        typeof docsDriftSource.blockOnDrift === "boolean"
          ? docsDriftSource.blockOnDrift
          : DEFAULT_GATEWAY_CONFIG.docsDriftGuard.blockOnDrift,
    },
    hookTestParityGuard: {
      enabled:
        typeof hookTestParitySource.enabled === "boolean"
          ? hookTestParitySource.enabled
          : DEFAULT_GATEWAY_CONFIG.hookTestParityGuard.enabled,
      sourcePatterns:
        hookTestParitySource.sourcePatterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.hookTestParityGuard.sourcePatterns
          : stringList(hookTestParitySource.sourcePatterns),
      testPatterns:
        hookTestParitySource.testPatterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.hookTestParityGuard.testPatterns
          : stringList(hookTestParitySource.testPatterns),
      blockOnMismatch:
        typeof hookTestParitySource.blockOnMismatch === "boolean"
          ? hookTestParitySource.blockOnMismatch
          : DEFAULT_GATEWAY_CONFIG.hookTestParityGuard.blockOnMismatch,
    },
    retryBudgetGuard: {
      enabled:
        typeof retryBudgetSource.enabled === "boolean"
          ? retryBudgetSource.enabled
          : DEFAULT_GATEWAY_CONFIG.retryBudgetGuard.enabled,
      maxRetries: nonNegativeInt(
        retryBudgetSource.maxRetries,
        DEFAULT_GATEWAY_CONFIG.retryBudgetGuard.maxRetries,
      ),
    },
    staleLoopExpiryGuard: {
      enabled:
        typeof staleLoopExpirySource.enabled === "boolean"
          ? staleLoopExpirySource.enabled
          : DEFAULT_GATEWAY_CONFIG.staleLoopExpiryGuard.enabled,
      maxAgeMinutes: nonNegativeInt(
        staleLoopExpirySource.maxAgeMinutes,
        DEFAULT_GATEWAY_CONFIG.staleLoopExpiryGuard.maxAgeMinutes,
      ),
    },
    branchFreshnessGuard: {
      enabled:
        typeof branchFreshnessSource.enabled === "boolean"
          ? branchFreshnessSource.enabled
          : DEFAULT_GATEWAY_CONFIG.branchFreshnessGuard.enabled,
      baseRef:
        typeof branchFreshnessSource.baseRef === "string" &&
        branchFreshnessSource.baseRef.trim().length > 0
          ? branchFreshnessSource.baseRef.trim()
          : DEFAULT_GATEWAY_CONFIG.branchFreshnessGuard.baseRef,
      maxBehind: nonNegativeInt(
        branchFreshnessSource.maxBehind,
        DEFAULT_GATEWAY_CONFIG.branchFreshnessGuard.maxBehind,
      ),
      enforceOnPrCreate:
        typeof branchFreshnessSource.enforceOnPrCreate === "boolean"
          ? branchFreshnessSource.enforceOnPrCreate
          : DEFAULT_GATEWAY_CONFIG.branchFreshnessGuard.enforceOnPrCreate,
      enforceOnPrMerge:
        typeof branchFreshnessSource.enforceOnPrMerge === "boolean"
          ? branchFreshnessSource.enforceOnPrMerge
          : DEFAULT_GATEWAY_CONFIG.branchFreshnessGuard.enforceOnPrMerge,
    },
    prReadinessGuard: {
      enabled:
        typeof prReadinessSource.enabled === "boolean"
          ? prReadinessSource.enabled
          : DEFAULT_GATEWAY_CONFIG.prReadinessGuard.enabled,
      requireCleanWorktree:
        typeof prReadinessSource.requireCleanWorktree === "boolean"
          ? prReadinessSource.requireCleanWorktree
          : DEFAULT_GATEWAY_CONFIG.prReadinessGuard.requireCleanWorktree,
      requireValidationEvidence:
        typeof prReadinessSource.requireValidationEvidence === "boolean"
          ? prReadinessSource.requireValidationEvidence
          : DEFAULT_GATEWAY_CONFIG.prReadinessGuard.requireValidationEvidence,
    },
    prBodyEvidenceGuard: {
      enabled:
        typeof prBodyEvidenceSource.enabled === "boolean"
          ? prBodyEvidenceSource.enabled
          : DEFAULT_GATEWAY_CONFIG.prBodyEvidenceGuard.enabled,
      requireSummarySection:
        typeof prBodyEvidenceSource.requireSummarySection === "boolean"
          ? prBodyEvidenceSource.requireSummarySection
          : DEFAULT_GATEWAY_CONFIG.prBodyEvidenceGuard.requireSummarySection,
      requireValidationSection:
        typeof prBodyEvidenceSource.requireValidationSection === "boolean"
          ? prBodyEvidenceSource.requireValidationSection
          : DEFAULT_GATEWAY_CONFIG.prBodyEvidenceGuard.requireValidationSection,
      requireValidationEvidence:
        typeof prBodyEvidenceSource.requireValidationEvidence === "boolean"
          ? prBodyEvidenceSource.requireValidationEvidence
          : DEFAULT_GATEWAY_CONFIG.prBodyEvidenceGuard
              .requireValidationEvidence,
      allowUninspectableBody:
        typeof prBodyEvidenceSource.allowUninspectableBody === "boolean"
          ? prBodyEvidenceSource.allowUninspectableBody
          : DEFAULT_GATEWAY_CONFIG.prBodyEvidenceGuard.allowUninspectableBody,
    },
    mergeReadinessGuard: {
      enabled:
        typeof mergeReadinessSource.enabled === "boolean"
          ? mergeReadinessSource.enabled
          : DEFAULT_GATEWAY_CONFIG.mergeReadinessGuard.enabled,
      requireDeleteBranch:
        typeof mergeReadinessSource.requireDeleteBranch === "boolean"
          ? mergeReadinessSource.requireDeleteBranch
          : DEFAULT_GATEWAY_CONFIG.mergeReadinessGuard.requireDeleteBranch,
      requireStrategy:
        typeof mergeReadinessSource.requireStrategy === "boolean"
          ? mergeReadinessSource.requireStrategy
          : DEFAULT_GATEWAY_CONFIG.mergeReadinessGuard.requireStrategy,
      disallowAdminBypass:
        typeof mergeReadinessSource.disallowAdminBypass === "boolean"
          ? mergeReadinessSource.disallowAdminBypass
          : DEFAULT_GATEWAY_CONFIG.mergeReadinessGuard.disallowAdminBypass,
    },
    ghChecksMergeGuard: {
      enabled:
        typeof ghChecksMergeSource.enabled === "boolean"
          ? ghChecksMergeSource.enabled
          : DEFAULT_GATEWAY_CONFIG.ghChecksMergeGuard.enabled,
      blockDraft:
        typeof ghChecksMergeSource.blockDraft === "boolean"
          ? ghChecksMergeSource.blockDraft
          : DEFAULT_GATEWAY_CONFIG.ghChecksMergeGuard.blockDraft,
      requireApprovedReview:
        typeof ghChecksMergeSource.requireApprovedReview === "boolean"
          ? ghChecksMergeSource.requireApprovedReview
          : DEFAULT_GATEWAY_CONFIG.ghChecksMergeGuard.requireApprovedReview,
      requirePassingChecks:
        typeof ghChecksMergeSource.requirePassingChecks === "boolean"
          ? ghChecksMergeSource.requirePassingChecks
          : DEFAULT_GATEWAY_CONFIG.ghChecksMergeGuard.requirePassingChecks,
      blockedMergeStates:
        ghChecksMergeSource.blockedMergeStates === undefined
          ? DEFAULT_GATEWAY_CONFIG.ghChecksMergeGuard.blockedMergeStates
          : stringList(ghChecksMergeSource.blockedMergeStates),
      failOpenOnError:
        typeof ghChecksMergeSource.failOpenOnError === "boolean"
          ? ghChecksMergeSource.failOpenOnError
          : DEFAULT_GATEWAY_CONFIG.ghChecksMergeGuard.failOpenOnError,
    },
    postMergeSyncGuard: {
      enabled:
        typeof postMergeSyncSource.enabled === "boolean"
          ? postMergeSyncSource.enabled
          : DEFAULT_GATEWAY_CONFIG.postMergeSyncGuard.enabled,
      requireDeleteBranch:
        typeof postMergeSyncSource.requireDeleteBranch === "boolean"
          ? postMergeSyncSource.requireDeleteBranch
          : DEFAULT_GATEWAY_CONFIG.postMergeSyncGuard.requireDeleteBranch,
      enforceMainSyncInline:
        typeof postMergeSyncSource.enforceMainSyncInline === "boolean"
          ? postMergeSyncSource.enforceMainSyncInline
          : DEFAULT_GATEWAY_CONFIG.postMergeSyncGuard.enforceMainSyncInline,
      reminderCommands:
        postMergeSyncSource.reminderCommands === undefined
          ? DEFAULT_GATEWAY_CONFIG.postMergeSyncGuard.reminderCommands
          : stringList(postMergeSyncSource.reminderCommands),
    },
    parallelWriterConflictGuard: {
      enabled:
        typeof parallelWriterConflictSource.enabled === "boolean"
          ? parallelWriterConflictSource.enabled
          : DEFAULT_GATEWAY_CONFIG.parallelWriterConflictGuard.enabled,
      maxConcurrentWriters: positiveInt(
        parallelWriterConflictSource.maxConcurrentWriters,
        DEFAULT_GATEWAY_CONFIG.parallelWriterConflictGuard.maxConcurrentWriters,
      ),
      writerCountEnvKeys:
        parallelWriterConflictSource.writerCountEnvKeys === undefined
          ? DEFAULT_GATEWAY_CONFIG.parallelWriterConflictGuard
              .writerCountEnvKeys
          : stringList(parallelWriterConflictSource.writerCountEnvKeys),
      reservationPathsEnvKeys:
        parallelWriterConflictSource.reservationPathsEnvKeys === undefined
          ? DEFAULT_GATEWAY_CONFIG.parallelWriterConflictGuard
              .reservationPathsEnvKeys
          : stringList(parallelWriterConflictSource.reservationPathsEnvKeys),
      activeReservationPathsEnvKeys:
        parallelWriterConflictSource.activeReservationPathsEnvKeys === undefined
          ? DEFAULT_GATEWAY_CONFIG.parallelWriterConflictGuard
              .activeReservationPathsEnvKeys
          : stringList(
              parallelWriterConflictSource.activeReservationPathsEnvKeys,
            ),
      enforceReservationCoverage:
        typeof parallelWriterConflictSource.enforceReservationCoverage ===
        "boolean"
          ? parallelWriterConflictSource.enforceReservationCoverage
          : DEFAULT_GATEWAY_CONFIG.parallelWriterConflictGuard
              .enforceReservationCoverage,
      stateFile:
        typeof parallelWriterConflictSource.stateFile === "string" &&
        parallelWriterConflictSource.stateFile.trim()
          ? parallelWriterConflictSource.stateFile.trim()
          : DEFAULT_GATEWAY_CONFIG.parallelWriterConflictGuard.stateFile,
    },
    secretCommitGuard: {
      enabled:
        typeof secretCommitSource.enabled === "boolean"
          ? secretCommitSource.enabled
          : DEFAULT_GATEWAY_CONFIG.secretCommitGuard.enabled,
      patterns:
        secretCommitSource.patterns === undefined
          ? DEFAULT_GATEWAY_CONFIG.secretCommitGuard.patterns
          : stringList(secretCommitSource.patterns),
    },
    quality: {
      profile: qualityProfile,
      ts: {
        lint: typeof tsSource.lint === "boolean" ? tsSource.lint : true,
        typecheck:
          typeof tsSource.typecheck === "boolean" ? tsSource.typecheck : true,
        tests: typeof tsSource.tests === "boolean" ? tsSource.tests : false,
      },
      py: {
        selftest:
          typeof pySource.selftest === "boolean" ? pySource.selftest : true,
      },
    },
  };
}
