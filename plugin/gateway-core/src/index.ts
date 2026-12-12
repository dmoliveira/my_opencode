import {
  loadGatewayConfig,
  loadGatewayConfigSourceWithMeta,
} from "./config/load.js";
import { DEFAULT_GATEWAY_CONFIG } from "./config/schema.js";
import {
  cacheableSystemPrefixObservation,
  resolvePromptCacheScopeIdentity,
  stablePromptCacheKey,
} from "./cache/prompt-cache.js";
import {
  enqueueGatewayLocalAggregateAudit,
  gatewayEventAuditEnabled,
  hasGatewayAuditSink,
  writeGatewayEventAudit,
} from "./audit/event-audit.js";
import { createAutopilotLoopHook } from "./hooks/autopilot-loop/index.js";
import { createAutoSlashCommandHook } from "./hooks/auto-slash-command/index.js";
import { createAdaptiveDelegationPolicyHook } from "./hooks/adaptive-delegation-policy/index.js";
import { createAgentContextShaperHook } from "./hooks/agent-context-shaper/index.js";
import { createAgentDiscoverabilityInjectorHook } from "./hooks/agent-discoverability-injector/index.js";
import { createAgentDeniedToolEnforcerHook } from "./hooks/agent-denied-tool-enforcer/index.js";
import { createTaskerCommandGatewayHook } from "./hooks/tasker-command-gateway/index.js";
import type { TaskerSandbox } from "./hooks/tasker-command-gateway/command-policy.js";
import { createAgentModelResolverHook } from "./hooks/agent-model-resolver/index.js";
import { createAgentUserReminderHook } from "./hooks/agent-user-reminder/index.js";
import { createAssistantMessageTimestampHook } from "./hooks/assistant-message-timestamp/index.js";
import { createBranchFreshnessGuardHook } from "./hooks/branch-freshness-guard/index.js";
import { createCommentCheckerHook } from "./hooks/comment-checker/index.js";
import { createCompactionContextInjectorHook } from "./hooks/compaction-context-injector/index.js";
import { createContinuationHook } from "./hooks/continuation/index.js";
import { createContextWindowMonitorHook } from "./hooks/context-window-monitor/index.js";
import { createDelegateTaskRetryHook } from "./hooks/delegate-task-retry/index.js";
import { createDelegationConcurrencyGuardHook } from "./hooks/delegation-concurrency-guard/index.js";
import { createDelegationFallbackOrchestratorHook } from "./hooks/delegation-fallback-orchestrator/index.js";
import { createDelegationOutcomeLearnerHook } from "./hooks/delegation-outcome-learner/index.js";
import { createDependencyRiskGuardHook } from "./hooks/dependency-risk-guard/index.js";
import { createDocsDriftGuardHook } from "./hooks/docs-drift-guard/index.js";
import { createDoneProofEnforcerHook } from "./hooks/done-proof-enforcer/index.js";
import { createDangerousCommandGuardHook } from "./hooks/dangerous-command-guard/index.js";
import { createEmptyTaskResponseDetectorHook } from "./hooks/empty-task-response-detector/index.js";
import { createExecutionStatusHook } from "./hooks/execution-status/index.js";
import { createEditErrorRecoveryHook } from "./hooks/edit-error-recovery/index.js";
import { createJsonErrorRecoveryHook } from "./hooks/json-error-recovery/index.js";
import { createProviderTokenLimitRecoveryHook } from "./hooks/provider-token-limit-recovery/index.js";
import { createHashlineReadEnhancerHook } from "./hooks/hashline-read-enhancer/index.js";
import { createMaxStepRecoveryHook } from "./hooks/max-step-recovery/index.js";
import { createModeTransitionReminderHook } from "./hooks/mode-transition-reminder/index.js";
import { createNotifyEventsHook } from "./hooks/notify-events/index.js";
import { createTodoreadCadenceReminderHook } from "./hooks/todoread-cadence-reminder/index.js";
import { createProviderRetryBackoffGuidanceHook } from "./hooks/provider-retry-backoff-guidance/index.js";
import { createProviderErrorClassifierHook } from "./hooks/provider-error-classifier/index.js";
import { createCodexHeaderInjectorHook } from "./hooks/codex-header-injector/index.js";
import { createPlanHandoffReminderHook } from "./hooks/plan-handoff-reminder/index.js";
import { createGhChecksMergeGuardHook } from "./hooks/gh-checks-merge-guard/index.js";
import { createGlobalProcessPressureHook } from "./hooks/global-process-pressure/index.js";
import { createLongTurnWatchdogHook } from "./hooks/long-turn-watchdog/index.js";
import { createPressureEscalationGuardHook } from "./hooks/pressure-escalation-guard/index.js";
import { createProviderModelBudgetEnforcerHook } from "./hooks/provider-model-budget-enforcer/index.js";
import { createHookTestParityGuardHook } from "./hooks/hook-test-parity-guard/index.js";
import { createHookSemanticBridgeHook } from "./hooks/hook-semantic-bridge/index.js";
import { createDirectoryAgentsInjectorHook } from "./hooks/directory-agents-injector/index.js";
import { createDirectoryReadmeInjectorHook } from "./hooks/directory-readme-injector/index.js";
import { createDirectWorkWarningHook } from "./hooks/direct-work-warning/index.js";
import { createKeywordDetectorHook } from "./hooks/keyword-detector/index.js";
import { createMergeReadinessGuardHook } from "./hooks/merge-readiness-guard/index.js";
import { createNoninteractiveShellGuardHook } from "./hooks/noninteractive-shell-guard/index.js";
import { createParallelOpportunityDetectorHook } from "./hooks/parallel-opportunity-detector/index.js";
import { createParallelWriterConflictGuardHook } from "./hooks/parallel-writer-conflict-guard/index.js";
import { createPostMergeSyncGuardHook } from "./hooks/post-merge-sync-guard/index.js";
import { createPrimaryWorktreeGuardHook } from "./hooks/primary-worktree-guard/index.js";
import { createPrBodyEvidenceGuardHook } from "./hooks/pr-body-evidence-guard/index.js";
import { createPreemptiveCompactionHook } from "./hooks/preemptive-compaction/index.js";
import { createPrReadinessGuardHook } from "./hooks/pr-readiness-guard/index.js";
import { createQuestionLabelTruncatorHook } from "./hooks/question-label-truncator/index.js";
import { createReadBudgetOptimizerHook } from "./hooks/read-budget-optimizer/index.js";
import { createRulesInjectorHook } from "./hooks/rules-injector/index.js";
import { createRetryBudgetGuardHook } from "./hooks/retry-budget-guard/index.js";
import { createScopeDriftGuardHook } from "./hooks/scope-drift-guard/index.js";
import { createSecretCommitGuardHook } from "./hooks/secret-commit-guard/index.js";
import { createSecretLeakGuardHook } from "./hooks/secret-leak-guard/index.js";
import { createProviderBoundarySecretFinalizer } from "./hooks/provider-boundary-secret-redactor/index.js";
import { createSemanticOutputSummarizerHook } from "./hooks/semantic-output-summarizer/index.js";
import { createSafetyHook } from "./hooks/safety/index.js";
import { createSessionRecoveryHook } from "./hooks/session-recovery/index.js";
import { createSessionRuntimeSystemContextHook } from "./hooks/session-runtime-system-context/index.js";
import { createStalePathHealerHook } from "./hooks/stale-path-healer/index.js";
import { createStopContinuationGuardHook } from "./hooks/stop-continuation-guard/index.js";
import { createSubagentQuestionBlockerHook } from "./hooks/subagent-question-blocker/index.js";
import { createSubagentTelemetryTimelineHook } from "./hooks/subagent-telemetry-timeline/index.js";
import { createTasksTodowriteDisablerHook } from "./hooks/tasks-todowrite-disabler/index.js";
import { createTaskResumeInfoHook } from "./hooks/task-resume-info/index.js";
import { createCodememoryMilestoneBridgeHook } from "./hooks/codememory-milestone-bridge/index.js";
import { createIntentIngressOutboxHook } from "./hooks/intent-ingress-outbox/index.js";
import { createTodoContinuationEnforcerHook } from "./hooks/todo-continuation-enforcer/index.js";
import { createCompactionTodoPreserverHook } from "./hooks/compaction-todo-preserver/index.js";
import { createSubagentLifecycleSupervisorHook } from "./hooks/subagent-lifecycle-supervisor/index.js";
import { createThinkModeHook } from "./hooks/think-mode/index.js";
import { createThinkingBlockValidatorHook } from "./hooks/thinking-block-validator/index.js";
import { createToolOutputTruncatorHook } from "./hooks/tool-output-truncator/index.js";
import { createUnstableAgentBabysitterHook } from "./hooks/unstable-agent-babysitter/index.js";
import { createValidationEvidenceLedgerHook } from "./hooks/validation-evidence-ledger/index.js";
import { createMistakeLedgerHook } from "./hooks/mistake-ledger/index.js";
import { createAdaptiveValidationSchedulerHook } from "./hooks/adaptive-validation-scheduler/index.js";
import { createAgentReservationGuardHook } from "./hooks/agent-reservation-guard/index.js";
import {
  createLlmDecisionRuntime,
  resolveLlmDecisionRuntimeConfigForHook,
  type LlmDecisionRuntime,
} from "./hooks/shared/llm-decision-runtime.js";
import { safeCreateHook } from "./hooks/shared/safe-create-hook.js";
import { dispatchGatewayHookEvent } from "./hooks/shared/hook-dispatch.js";
import { dispatchToolAfterHooks } from "./hooks/shared/tool-after-dispatch.js";
import { createHookDispatchLatencyCollector } from "./hooks/shared/hook-dispatch-latency.js";
import {
  clearDelegationChildSessionLink,
  delegationTerminalChildSessionId,
  getDelegationChildSessionLink,
} from "./hooks/shared/delegation-child-session.js";
import { dispatchDelegationTerminalHooks } from "./hooks/shared/delegation-terminal-dispatch.js";
import { isCriticalGatewayHookId } from "./hooks/shared/hook-failure.js";
import { loadAgentMetadata } from "./hooks/shared/agent-metadata.js";
import { createWorkflowConformanceGuardHook } from "./hooks/workflow-conformance-guard/index.js";
import { createWriteExistingFileGuardHook } from "./hooks/write-existing-file-guard/index.js";
import { createStaleLoopExpiryGuardHook } from "./hooks/stale-loop-expiry-guard/index.js";
import { contextCollector } from "./hooks/context-injector/collector.js";
import { createContextInjectorHook } from "./hooks/context-injector/index.js";
import {
  hooksForEvent,
  resolveHookConstructionPlan,
  resolveHookOrder,
  type GatewayHook,
} from "./hooks/registry.js";
import { GATEWAY_LLM_DECISION_RUNTIME_BINDINGS } from "./llm-decision-bindings.js";
import { resolveContextLimit } from "./hooks/shared/context-limit.js";
import { normalizeModelRef } from "./hooks/shared/routing-profiles.js";

const AUTO_SLASH_COMMAND_OPEN_TAG = "<auto-slash-command>";
const AUTO_SLASH_COMMAND_CLOSE_TAG = "</auto-slash-command>";

// Declares minimal plugin event payload shape for gateway dispatch.
interface GatewayEventPayload {
  event: {
    type: string;
    properties?: Record<string, unknown>;
  };
}

const CHAT_OUTPUT_HEADROOM_TOKENS = 1024;

const COMPACT_TOOL_DEFINITIONS = new Map<string, string>([
  ["bash", "Execute a shell command in the workspace."],
  ["read", "Read a local file or directory by absolute path."],
  ["glob", "Find files by glob pattern in the workspace."],
  ["grep", "Search file contents with a regular expression."],
  ["task", "Launch a specialized subagent for delegated work."],
  ["webfetch", "Fetch content from a URL for analysis."],
  ["todowrite", "Create or update a structured task list."],
  ["skill", "Load a named skill into the current session."],
  ["apply_patch", "Apply a structured patch to local files."],
]);

function expectedAgentModel(
  directory: string,
  agentName: string,
): { category: string; model: string } | null {
  const normalizedAgent = agentName.trim().toLowerCase();
  if (!normalizedAgent) {
    return null;
  }
  const metadata = loadAgentMetadata(directory).get(normalizedAgent);
  const mode = String(metadata?.mode ?? "").trim().toLowerCase();
  if (mode !== "primary") {
    return null;
  }
  const explicitModel = String(metadata?.model ?? "").trim();
  if (!explicitModel) {
    return null;
  }
  const category = String(metadata?.default_category ?? "").trim().toLowerCase();
  return {
    category,
    model: explicitModel,
  };
}

function clampChatMaxOutputTokens(input: {
  providerID?: string;
  modelID?: string;
  maxOutputTokens: number | undefined;
}): number | undefined {
  if (!Number.isFinite(input.maxOutputTokens) || input.maxOutputTokens === undefined) {
    return input.maxOutputTokens;
  }
  const providerID = typeof input.providerID === "string" ? input.providerID : "";
  const modelID = typeof input.modelID === "string" ? input.modelID : "";
  if (!providerID || !modelID) {
    return input.maxOutputTokens;
  }
  const contextLimit = resolveContextLimit({
    providerID,
    modelID,
    defaultContextLimitTokens: 128_000,
  });
  const safeBudget = Math.max(256, contextLimit - CHAT_OUTPUT_HEADROOM_TOKENS);
  return Math.min(input.maxOutputTokens, safeBudget);
}

function compactToolDefinitionDescription(toolID: string, description: string): string {
  const compact = COMPACT_TOOL_DEFINITIONS.get(toolID.trim());
  if (!compact) {
    return description;
  }
  return compact;
}

function unwrapAutoSlashCommandText(text: string): string {
  if (!text.includes(AUTO_SLASH_COMMAND_OPEN_TAG)) {
    return text;
  }

  return text.replace(
    /<auto-slash-command>\s*([\s\S]*?)\s*<\/auto-slash-command>/g,
    (_match, command: string) => command.trim(),
  );
}

function unwrapAutoSlashCommandParts(parts: Array<{ type: string; text?: string }> | undefined): void {
  if (!Array.isArray(parts)) {
    return;
  }

  for (const part of parts) {
    if (part.type !== "text" || typeof part.text !== "string") {
      continue;
    }
    part.text = unwrapAutoSlashCommandText(part.text);
  }
}

function unwrapAutoSlashCommandMessages(messages: ChatMessagesTransformOutput["messages"] | undefined): void {
  if (!Array.isArray(messages)) {
    return;
  }

  for (const message of messages) {
    unwrapAutoSlashCommandParts(message.parts as Array<{ type: string; text?: string }> | undefined);
  }
}

// Declares minimal context shape passed by plugin host.
interface GatewayContext {
  config?: unknown;
  directory?: string;
  createLlmDecisionRuntime?: (options: {
    directory: string;
    config: LlmDecisionRuntime["config"];
  }) => LlmDecisionRuntime;
  client?: {
    session?: {
      get?(args: {
        path: { id: string };
        query?: { directory?: string };
      }): Promise<{ data?: { id?: string; parentID?: string } }>;
      messages(args: {
        path: { id: string };
        query?: { directory?: string };
      }): Promise<{
        data?: Array<{
          info?: { role?: string; agent?: string };
          parts?: Array<{ type: string; text?: string }>;
        }>;
      }>;
      promptAsync(args: {
        path: { id: string };
        body: { parts: Array<{ type: string; text: string }> };
        query?: { directory?: string };
      }): Promise<void>;
      summarize(args: {
        path: { id: string };
        body: { providerID: string; modelID: string; auto: boolean };
        query?: { directory?: string };
      }): Promise<void>;
    };
    tui?: {
      showToast(args?: {
        directory?: string;
        workspace?: string;
        title?: string;
        message?: string;
        variant?: "info" | "success" | "warning" | "error";
        duration?: number;
      }): Promise<unknown>;
    };
  };
}

// Declares minimal slash command pre-execution input shape.
interface ToolBeforeInput {
  tool: string;
  sessionID?: string;
  callID?: string;
  agent?: string;
}

// Declares minimal slash command mutable output shape.
interface ToolBeforeOutput {
  args?: { command?: string };
}

// Declares minimal slash command post-execution input shape.
interface ToolAfterInput {
  tool: string;
  sessionID?: string;
  callID?: string;
  args?: { command?: string };
}

// Declares minimal command execute before input shape.
interface CommandBeforeInput {
  command: string;
  arguments?: string;
  sessionID?: string;
}

// Declares minimal command execute before mutable output shape.
interface CommandBeforeOutput {
  parts?: Array<{ type: string; text?: string }>;
}

// Declares minimal command execute after input shape.
interface CommandAfterInput {
  command: string;
  arguments?: string;
  sessionID?: string;
}

// Declares minimal command execute after mutable output shape.
interface CommandAfterOutput {
  output?: unknown;
}

const DISPATCH_NOISY_EVENTS = new Set([
  "message.part.delta",
  "message.part.updated",
  "message.updated",
  "session.updated",
  "session.status",
  "session.diff",
  "experimental.chat.messages.transform",
]);

const DISPATCH_NOISY_REASON_CODES = new Set([
  "event_dispatch",
  "chat_messages_transform_dispatch",
]);
const LLM_DECISION_CHILD_ENV = "MY_OPENCODE_LLM_DECISION_CHILD";

function isLlmDecisionChildProcess(): boolean {
  return process.env[LLM_DECISION_CHILD_ENV] === "1";
}

function dispatchSampleRate(): number {
  const parsed = Number.parseInt(
    String(process.env.MY_OPENCODE_GATEWAY_DISPATCH_SAMPLE_RATE ?? ""),
    10,
  );
  if (!Number.isFinite(parsed) || parsed < 1) {
    return 20;
  }
  return parsed;
}

// Declares minimal slash command post-execution mutable output shape.
interface ToolAfterOutput {
  output?: unknown;
  metadata?: unknown;
}

// Declares minimal chat message event input shape.
interface ChatMessageInput {
  sessionID?: string;
  messageID?: string;
  prompt?: string;
  text?: string;
  message?: string;
  parts?: Array<{ type?: string; text?: string }>;
}

// Declares mutable chat message payload shape for prompt rewriting hooks.
interface ChatMessageOutput {
  message?: {
    id?: string;
    sessionID?: string;
    role?: string;
  };
  parts?: Array<{ type: string; text?: string }>;
}

// Declares experimental chat messages transform mutable output shape.
interface ChatMessagesTransformOutput {
  messages: Array<{
    info?: { role?: string; id?: string; sessionID?: string };
    parts?: Array<{ type?: string; text?: string }>;
  }>;
}

interface ChatSystemTransformOutput {
  system: string[];
}

interface TextCompleteInput {
  sessionID?: string;
  messageID?: string;
  partID?: string;
}

interface TextCompleteOutput {
  text: string;
}

interface ResolvedGatewayRuntime {
  directory: string;
  loadedConfig: ReturnType<typeof loadGatewayConfigSourceWithMeta>;
  cfg: ReturnType<typeof loadGatewayConfig>;
}

function resolveGatewayRuntime(
  ctx: GatewayContext,
  options?: Record<string, unknown>,
): ResolvedGatewayRuntime {
  const directory =
    typeof ctx.directory === "string" && ctx.directory.trim()
      ? ctx.directory
      : process.cwd();
  const loadedConfig = loadGatewayConfigSourceWithMeta(
    directory,
    ctx.config,
    options,
  );
  return {
    directory,
    loadedConfig,
    cfg: loadGatewayConfig(loadedConfig.source),
  };
}

function promptSandboxValue(prompt: string, name: "scope" | "worktree" | "branch"): string | undefined {
  const pattern = new RegExp(
    `(?:--${name}\\s+|\\b${name}(?:_key)?\\s*(?:is|=|:)?\\s*)(?:"([^"]+)"|'([^']+)'|([^\\s,.;]+))`,
    "i",
  );
  const match = pattern.exec(prompt);
  return (match?.[1] ?? match?.[2] ?? match?.[3])?.trim() || undefined;
}

function taskerSandboxFromPrompt(prompt: string): TaskerSandbox | undefined {
  const scope = promptSandboxValue(prompt, "scope");
  const worktree = promptSandboxValue(prompt, "worktree");
  const branch = promptSandboxValue(prompt, "branch");
  return scope && worktree && branch ? { scope, worktree, branch } : undefined;
}

// Creates ordered hook list using one resolved gateway config snapshot.
function configuredHooks(
  ctx: GatewayContext,
  runtime: ResolvedGatewayRuntime,
  resolveTaskerAgent: (sessionID: string) => string | undefined | Promise<string | undefined> = () => undefined,
  resolveTaskerSandbox: (sessionID: string) => TaskerSandbox | undefined | Promise<TaskerSandbox | undefined> = () => undefined,
  resolveTaskerParent?: (sessionID: string) => Promise<string | null | undefined>,
  wasTasker?: (sessionID: string) => Promise<boolean | undefined>,
  initialResearchPrompt?: (sessionID: string) => Promise<string | undefined>,
): GatewayHook[] {
  const { directory, loadedConfig, cfg } = runtime;
  const taskerCommandGateway = createTaskerCommandGatewayHook({
    directory,
    resolveAgent: resolveTaskerAgent,
    resolveSandbox: resolveTaskerSandbox,
    resolveParent: resolveTaskerParent,
    wasTasker,
    initialResearchPrompt,
    // OpenCode always supplies a client. Lightweight unit contexts without one
    // cannot execute a real tool call and are treated as non-runtime mocks.
    failClosedOnUnknownIdentity: Boolean(ctx.client),
  });
  if (isLlmDecisionChildProcess()) {
    writeGatewayEventAudit(directory, {
      hook: "gateway-core",
      stage: "state",
      reason_code: "child_mode_minimal_hooks_enabled",
      child_mode: "llm_decision",
    });
    return [taskerCommandGateway];
  }
  const hookPlan = resolveHookConstructionPlan(cfg.hooks.order, cfg.hooks.disabled);
  const disabledHookIds = new Set(cfg.hooks.disabled);
  const blockedHookIds = new Set(hookPlan.blocked.map(({ hookId }) => hookId));
  const shouldCreateHook = (hookId: string): boolean =>
    cfg.hooks.enabled &&
    !disabledHookIds.has(hookId) &&
    !blockedHookIds.has(hookId) &&
    (hookPlan.selected === null || hookPlan.selected.has(hookId));
  const sessionRecovery = shouldCreateHook("session-recovery") && cfg.sessionRecovery.enabled;
  const todoContinuation = shouldCreateHook("todo-continuation-enforcer") &&
    cfg.todoContinuationEnforcer.enabled;
  writeGatewayEventAudit(directory, {
    hook: "gateway-core",
    stage: "state",
    reason_code: "gateway_runtime_bootstrap",
    sidecar_path: loadedConfig.meta.sidecarPath,
    sidecar_exists: loadedConfig.meta.sidecarExists,
    sidecar_loaded: loadedConfig.meta.sidecarLoaded,
    sidecar_error: loadedConfig.meta.sidecarError,
    sidecar_layers: loadedConfig.meta.layers
      .map((layer) =>
        `${layer.kind}:${layer.exists ? (layer.loaded ? "loaded" : "invalid") : "missing"}`,
      )
      .join(","),
    session_recovery_enabled: sessionRecovery,
    session_recovery_auto_resume: sessionRecovery && cfg.sessionRecovery.autoResume,
    task_resume_info_enabled: shouldCreateHook("task-resume-info") && cfg.taskResumeInfo.enabled,
    todo_continuation_enforcer_enabled: todoContinuation,
    llm_decision_enabled: cfg.llmDecisionRuntime.enabled,
    llm_decision_mode: cfg.llmDecisionRuntime.mode,
    hooks_enabled: cfg.hooks.enabled,
    llm_decision_hook_modes: {
      taskResumeInfo:
        cfg.llmDecisionRuntime.hookModes[
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.taskResumeInfo
        ] ?? cfg.llmDecisionRuntime.mode,
      todoContinuationEnforcer:
        cfg.llmDecisionRuntime.hookModes[
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.todoContinuationEnforcer
        ] ?? cfg.llmDecisionRuntime.mode,
    },
  });
  if (!cfg.hooks.enabled) {
    return [taskerCommandGateway];
  }
  const llmDecisionRuntimeForHook = (hookId: string): LlmDecisionRuntime =>
    (ctx.createLlmDecisionRuntime ?? createLlmDecisionRuntime)({
      directory,
      config: resolveLlmDecisionRuntimeConfigForHook(
        cfg.llmDecisionRuntime,
        hookId,
      ),
    });
  for (const blocked of hookPlan.blocked) {
    writeGatewayEventAudit(directory, {
      hook: blocked.hookId,
      stage: "skip",
      reason_code: "hook_dependency_disabled",
      dependency_hook: blocked.dependencyId,
    });
  }
  if (
    todoContinuation &&
    (!cfg.llmDecisionRuntime.enabled || cfg.llmDecisionRuntime.mode === "disabled")
  ) {
    writeGatewayEventAudit(directory, {
      hook: "gateway-core",
      stage: "skip",
      reason_code: "continuation_llm_runtime_inactive",
      sidecar_path: loadedConfig.meta.sidecarPath,
      sidecar_exists: loadedConfig.meta.sidecarExists,
      sidecar_loaded: loadedConfig.meta.sidecarLoaded,
      sidecar_error: loadedConfig.meta.sidecarError,
    });
  }
  const safeHook = <T>(hookId: string, factory: () => T): T | null => {
    if (!shouldCreateHook(hookId)) {
      return null;
    }
    return safeCreateHook({
      directory,
      hookId,
      factory,
      critical: isCriticalGatewayHookId(hookId),
    });
  };
  const stopGuard = safeHook("stop-continuation-guard", () =>
    createStopContinuationGuardHook({
      directory,
      enabled: cfg.stopContinuationGuard.enabled,
    }),
  );
  const keywordDetector = safeHook("keyword-detector", () =>
    createKeywordDetectorHook({
      directory,
      enabled: cfg.keywordDetector.enabled,
    }),
  );
  const shouldCreateSemanticOutputSummarizer =
    cfg.semanticOutputSummarizer.enabled &&
    shouldCreateHook("semantic-output-summarizer");
  const hooks: Array<GatewayHook | null> = [
    safeHook("autopilot-loop", () =>
      createAutopilotLoopHook({
        directory,
        defaults: {
          enabled: cfg.autopilotLoop.enabled,
          maxIterations: cfg.autopilotLoop.maxIterations,
          completionMode: cfg.autopilotLoop.completionMode,
          completionPromise: cfg.autopilotLoop.completionPromise,
        },
        collector: contextCollector,
      }),
    ),
    safeHook("continuation", () =>
      createContinuationHook({
        directory,
        client: ctx.client,
        stopGuard: stopGuard ?? undefined,
        keywordDetector: keywordDetector ?? undefined,
        bootstrapFromRuntime: cfg.autopilotLoop.bootstrapFromRuntimeOnIdle,
        maxIgnoredCompletionCycles:
          cfg.autopilotLoop.maxIgnoredCompletionCycles,
      }),
    ),
    safeHook("safety", () =>
      createSafetyHook({
        directory,
        orphanMaxAgeHours: cfg.autopilotLoop.orphanMaxAgeHours,
      }),
    ),
    safeHook("tool-output-truncator", () =>
      createToolOutputTruncatorHook({
        directory,
        enabled: cfg.toolOutputTruncator.enabled,
        maxChars: cfg.toolOutputTruncator.maxChars,
        maxLines: cfg.toolOutputTruncator.maxLines,
        tools: cfg.toolOutputTruncator.tools,
      }),
    ),
    shouldCreateSemanticOutputSummarizer
      ? safeHook("semantic-output-summarizer", () =>
          createSemanticOutputSummarizerHook({
            directory,
            enabled: true,
            minChars: cfg.semanticOutputSummarizer.minChars,
            minLines: cfg.semanticOutputSummarizer.minLines,
            maxSummaryLines: cfg.semanticOutputSummarizer.maxSummaryLines,
          }),
        )
      : null,
    safeHook("context-window-monitor", () =>
      createContextWindowMonitorHook({
        directory,
        client: ctx.client,
        enabled: cfg.contextWindowMonitor.enabled,
        warningThreshold: cfg.contextWindowMonitor.warningThreshold,
        reminderCooldownToolCalls:
          cfg.contextWindowMonitor.reminderCooldownToolCalls,
        minTokenDeltaForReminder:
          cfg.contextWindowMonitor.minTokenDeltaForReminder,
        defaultContextLimitTokens:
          cfg.contextWindowMonitor.defaultContextLimitTokens,
        guardMarkerMode: cfg.contextWindowMonitor.guardMarkerMode,
        guardVerbosity: cfg.contextWindowMonitor.guardVerbosity,
        maxSessionStateEntries: cfg.contextWindowMonitor.maxSessionStateEntries,
      }),
    ),
    safeHook("preemptive-compaction", () =>
      createPreemptiveCompactionHook({
        directory,
        client: ctx.client,
        enabled: cfg.preemptiveCompaction.enabled,
        warningThreshold: cfg.preemptiveCompaction.warningThreshold,
        compactionCooldownToolCalls:
          cfg.preemptiveCompaction.compactionCooldownToolCalls,
        minTokenDeltaForCompaction:
          cfg.preemptiveCompaction.minTokenDeltaForCompaction,
        defaultContextLimitTokens:
          cfg.preemptiveCompaction.defaultContextLimitTokens,
        guardMarkerMode: cfg.preemptiveCompaction.guardMarkerMode,
        guardVerbosity: cfg.preemptiveCompaction.guardVerbosity,
        maxSessionStateEntries: cfg.preemptiveCompaction.maxSessionStateEntries,
      }),
    ),
    safeHook("compaction-context-injector", () =>
      createCompactionContextInjectorHook({
        directory,
        enabled: cfg.compactionContextInjector.enabled,
      }),
    ),
    safeHook("global-process-pressure", () =>
      createGlobalProcessPressureHook({
        directory,
        stopGuard: stopGuard ?? undefined,
        enabled: cfg.globalProcessPressure.enabled,
        checkCooldownToolCalls:
          cfg.globalProcessPressure.checkCooldownToolCalls,
        reminderCooldownToolCalls:
          cfg.globalProcessPressure.reminderCooldownToolCalls,
        criticalReminderCooldownToolCalls:
          cfg.globalProcessPressure.criticalReminderCooldownToolCalls,
        criticalEscalationWindowToolCalls:
          cfg.globalProcessPressure.criticalEscalationWindowToolCalls,
        criticalPauseAfterEvents:
          cfg.globalProcessPressure.criticalPauseAfterEvents,
        criticalEscalationAfterEvents:
          cfg.globalProcessPressure.criticalEscalationAfterEvents,
        warningContinueSessions:
          cfg.globalProcessPressure.warningContinueSessions,
        warningOpencodeProcesses:
          cfg.globalProcessPressure.warningOpencodeProcesses,
        warningMaxRssMb: cfg.globalProcessPressure.warningMaxRssMb,
        criticalMaxRssMb: cfg.globalProcessPressure.criticalMaxRssMb,
        autoPauseOnCritical: cfg.globalProcessPressure.autoPauseOnCritical,
        notifyOnCritical: cfg.globalProcessPressure.notifyOnCritical,
        guardMarkerMode: cfg.globalProcessPressure.guardMarkerMode,
        guardVerbosity: cfg.globalProcessPressure.guardVerbosity,
        maxSessionStateEntries:
          cfg.globalProcessPressure.maxSessionStateEntries,
        selfSeverityOperator: cfg.globalProcessPressure.selfSeverityOperator,
        selfHighCpuPct: cfg.globalProcessPressure.selfHighCpuPct,
        selfHighRssMb: cfg.globalProcessPressure.selfHighRssMb,
        selfHighElapsed: cfg.globalProcessPressure.selfHighElapsed,
        selfHighLabel: cfg.globalProcessPressure.selfHighLabel,
        selfLowLabel: cfg.globalProcessPressure.selfLowLabel,
        selfAppendMarker: cfg.globalProcessPressure.selfAppendMarker,
      }),
    ),
    safeHook("long-turn-watchdog", () =>
      createLongTurnWatchdogHook({
        directory,
        client: ctx.client,
        enabled: cfg.longTurnWatchdog.enabled,
        warningThresholdMs: cfg.longTurnWatchdog.warningThresholdMs,
        toolCallWarningThreshold: cfg.longTurnWatchdog.toolCallWarningThreshold,
        reminderCooldownMs: cfg.longTurnWatchdog.reminderCooldownMs,
        maxSessionStateEntries: cfg.longTurnWatchdog.maxSessionStateEntries,
        prefix: cfg.longTurnWatchdog.prefix,
      }),
    ),
    safeHook("notify-events", () =>
      createNotifyEventsHook({
        directory,
        enabled: cfg.notifyEvents.enabled,
        cooldownMs: cfg.notifyEvents.cooldownMs,
        style: cfg.notifyEvents.style,
      }),
    ),
    safeHook("pressure-escalation-guard", () =>
      createPressureEscalationGuardHook({
        directory,
        enabled: cfg.pressureEscalationGuard.enabled,
        maxContinueBeforeBlock:
          cfg.pressureEscalationGuard.maxContinueBeforeBlock,
        blockedSubagentTypes: cfg.pressureEscalationGuard.blockedSubagentTypes,
        allowPromptPatterns: cfg.pressureEscalationGuard.allowPromptPatterns,
      }),
    ),
    safeHook("provider-model-budget-enforcer", () =>
      createProviderModelBudgetEnforcerHook({
        directory,
        enabled: cfg.providerModelBudgetEnforcer.enabled,
        windowMs: cfg.providerModelBudgetEnforcer.windowMs,
        maxDelegationsPerWindow:
          cfg.providerModelBudgetEnforcer.maxDelegationsPerWindow,
        maxEstimatedTokensPerWindow:
          cfg.providerModelBudgetEnforcer.maxEstimatedTokensPerWindow,
        maxPerModelDelegationsPerWindow:
          cfg.providerModelBudgetEnforcer.maxPerModelDelegationsPerWindow,
      }),
    ),
    safeHook("delegation-concurrency-guard", () =>
      createDelegationConcurrencyGuardHook({
        directory,
        enabled: cfg.delegationConcurrencyGuard.enabled,
        maxTotalConcurrent: cfg.delegationConcurrencyGuard.maxTotalConcurrent,
        maxExpensiveConcurrent:
          cfg.delegationConcurrencyGuard.maxExpensiveConcurrent,
        maxDeepConcurrent: cfg.delegationConcurrencyGuard.maxDeepConcurrent,
        maxCriticalConcurrent:
          cfg.delegationConcurrencyGuard.maxCriticalConcurrent,
        staleReservationMs: cfg.subagentLifecycleSupervisor.staleRunningMs,
      }),
    ),
    safeHook("agent-denied-tool-enforcer", () =>
      createAgentDeniedToolEnforcerHook({
        directory,
        enabled: true,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.agentDeniedToolEnforcer,
        ),
      }),
    ),
    safeHook("hook-semantic-bridge", () =>
      createHookSemanticBridgeHook({
        directory,
        enabled: true,
      }),
    ),
    safeHook("agent-model-resolver", () =>
      createAgentModelResolverHook({
        directory,
        enabled: true,
        defaultOverrideDelta: cfg.adaptiveDelegationPolicy.defaultOverrideDelta,
        defaultIntentThreshold:
          cfg.adaptiveDelegationPolicy.defaultIntentThreshold,
        agentPolicyOverrides: cfg.adaptiveDelegationPolicy.agentPolicyOverrides,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.agentModelResolver,
        ),
      }),
    ),
    safeHook("delegation-outcome-learner", () =>
      createDelegationOutcomeLearnerHook({
        directory,
        enabled: cfg.adaptiveDelegationPolicy.enabled,
        mode: cfg.adaptiveDelegationPolicy.outcomeLearnerMode,
        windowMs: cfg.adaptiveDelegationPolicy.windowMs,
        minSamples: cfg.adaptiveDelegationPolicy.minSamples,
        highFailureRate: cfg.adaptiveDelegationPolicy.highFailureRate,
        agentPolicyOverrides: cfg.adaptiveDelegationPolicy.agentPolicyOverrides,
      }),
    ),
    safeHook("delegation-fallback-orchestrator", () =>
      createDelegationFallbackOrchestratorHook({
        directory,
        enabled: cfg.delegationFallbackOrchestrator.enabled,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.delegationFallbackOrchestrator,
        ),
      }),
    ),
    safeHook("agent-discoverability-injector", () =>
      createAgentDiscoverabilityInjectorHook({
        directory,
        enabled: true,
        cooldownMs: cfg.adaptiveDelegationPolicy.discoverabilityCooldownMs,
      }),
    ),
    safeHook("subagent-lifecycle-supervisor", () =>
      createSubagentLifecycleSupervisorHook({
        directory,
        client: ctx.client,
        enabled: cfg.subagentLifecycleSupervisor.enabled,
        maxRetriesPerSession:
          cfg.subagentLifecycleSupervisor.maxRetriesPerSession,
        staleRunningMs: cfg.subagentLifecycleSupervisor.staleRunningMs,
        blockOnExhausted: cfg.subagentLifecycleSupervisor.blockOnExhausted,
      }),
    ),
    safeHook("subagent-telemetry-timeline", () =>
      createSubagentTelemetryTimelineHook({
        directory,
        enabled: cfg.subagentTelemetryTimeline.enabled,
        maxTimelineEntries: cfg.subagentTelemetryTimeline.maxTimelineEntries,
        persistState: cfg.adaptiveDelegationPolicy.persistState,
        stateFile: cfg.adaptiveDelegationPolicy.stateFile,
        stateMaxEntries: cfg.adaptiveDelegationPolicy.stateMaxEntries,
      }),
    ),
    safeHook("adaptive-delegation-policy", () =>
      createAdaptiveDelegationPolicyHook({
        directory,
        enabled: cfg.adaptiveDelegationPolicy.enabled,
        windowMs: cfg.adaptiveDelegationPolicy.windowMs,
        minSamples: cfg.adaptiveDelegationPolicy.minSamples,
        highFailureRate: cfg.adaptiveDelegationPolicy.highFailureRate,
        cooldownMs: cfg.adaptiveDelegationPolicy.cooldownMs,
        blockExpensiveDuringCooldown:
          cfg.adaptiveDelegationPolicy.blockExpensiveDuringCooldown,
      }),
    ),
    safeHook("session-recovery", () =>
      createSessionRecoveryHook({
        directory,
        client: ctx.client,
        enabled: cfg.sessionRecovery.enabled,
        autoResume: cfg.sessionRecovery.autoResume,
      }),
    ),
    safeHook("session-runtime-system-context", () =>
      createSessionRuntimeSystemContextHook({
        directory,
        enabled: cfg.sessionRuntimeSystemContext.enabled,
        injectSessionIdContext: cfg.sessionRuntimeSystemContext.injectSessionIdContext,
        injectSessionIdWhenConciseModeOnly:
          cfg.sessionRuntimeSystemContext.injectSessionIdWhenConciseModeOnly,
        conciseModeEnabled: cfg.conciseMode.enabled,
        conciseDefaultMode: cfg.conciseMode.defaultMode,
      }),
    ),
    safeHook("delegate-task-retry", () =>
      createDelegateTaskRetryHook({
        enabled: cfg.delegateTaskRetry.enabled,
      }),
    ),
    safeHook("agent-context-shaper", () =>
      createAgentContextShaperHook({
        directory,
        enabled: true,
      }),
    ),
    safeHook("validation-evidence-ledger", () =>
      createValidationEvidenceLedgerHook({
        directory,
        enabled: cfg.validationEvidenceLedger.enabled,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.validationEvidenceLedger,
        ),
      }),
    ),
    safeHook("mistake-ledger", () =>
      createMistakeLedgerHook({
        directory,
        enabled: cfg.mistakeLedger.enabled,
        path: cfg.mistakeLedger.path,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.mistakeLedger,
        ),
      }),
    ),
    safeHook("parallel-opportunity-detector", () =>
      createParallelOpportunityDetectorHook({
        directory,
        enabled: cfg.parallelOpportunityDetector.enabled,
      }),
    ),
    safeHook("read-budget-optimizer", () =>
      createReadBudgetOptimizerHook({
        directory,
        enabled: cfg.readBudgetOptimizer.enabled,
        smallReadLimit: cfg.readBudgetOptimizer.smallReadLimit,
        maxConsecutiveSmallReads:
          cfg.readBudgetOptimizer.maxConsecutiveSmallReads,
      }),
    ),
    safeHook("adaptive-validation-scheduler", () =>
      createAdaptiveValidationSchedulerHook({
        directory,
        enabled: cfg.adaptiveValidationScheduler.enabled,
        reminderEditThreshold:
          cfg.adaptiveValidationScheduler.reminderEditThreshold,
      }),
    ),
    stopGuard,
    keywordDetector,
    safeHook("think-mode", () =>
      createThinkModeHook({
        enabled: cfg.thinkMode.enabled,
      }),
    ),
    safeHook("thinking-block-validator", () =>
      createThinkingBlockValidatorHook({
        enabled: cfg.thinkingBlockValidator.enabled,
      }),
    ),
    safeHook("auto-slash-command", () =>
      createAutoSlashCommandHook({
        directory,
        enabled: cfg.autoSlashCommand.enabled,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.autoSlashCommand,
        ),
      }),
    ),
    safeHook("context-injector", () =>
      createContextInjectorHook({
        directory,
        enabled: cfg.hooks.enabled,
        collector: contextCollector,
        dedupeEnabled: cfg.contextInjector.dedupeEnabled,
        minDeltaChars: cfg.contextInjector.minDeltaChars,
        dedupeNormalizeWhitespace:
          cfg.contextInjector.dedupeNormalizeWhitespace,
      }),
    ),
    safeHook("rules-injector", () =>
      createRulesInjectorHook({
        directory,
        enabled: cfg.rulesInjector.enabled,
      }),
    ),
    safeHook("directory-agents-injector", () =>
      createDirectoryAgentsInjectorHook({
        directory,
        enabled: cfg.directoryAgentsInjector.enabled,
        maxChars: cfg.directoryAgentsInjector.maxChars,
      }),
    ),
    safeHook("directory-readme-injector", () =>
      createDirectoryReadmeInjectorHook({
        directory,
        enabled: cfg.directoryReadmeInjector.enabled,
        maxChars: cfg.directoryReadmeInjector.maxChars,
      }),
    ),
    safeHook("stale-path-healer", () =>
      createStalePathHealerHook({
        directory,
        enabled: true,
      }),
    ),
    safeHook("noninteractive-shell-guard", () =>
      createNoninteractiveShellGuardHook({
        directory,
        enabled: cfg.noninteractiveShellGuard.enabled,
        injectEnvPrefix: cfg.noninteractiveShellGuard.injectEnvPrefix,
        envPrefixes: cfg.noninteractiveShellGuard.envPrefixes,
        prefixCommands: cfg.noninteractiveShellGuard.prefixCommands,
        blockedPatterns: cfg.noninteractiveShellGuard.blockedPatterns,
      }),
    ),
    safeHook("write-existing-file-guard", () =>
      createWriteExistingFileGuardHook({
        directory,
        enabled: cfg.writeExistingFileGuard.enabled,
      }),
    ),
    safeHook("agent-reservation-guard", () =>
      createAgentReservationGuardHook({
        directory,
        enabled: cfg.agentReservationGuard.enabled,
        enforce: cfg.agentReservationGuard.enforce,
        reservationEnvKeys: cfg.agentReservationGuard.reservationEnvKeys,
        stateFile: cfg.agentReservationGuard.stateFile,
      }),
    ),
    safeHook("subagent-question-blocker", () =>
      createSubagentQuestionBlockerHook({
        directory,
        enabled: cfg.subagentQuestionBlocker.enabled,
        sessionPatterns: cfg.subagentQuestionBlocker.sessionPatterns,
      }),
    ),
    safeHook("tasks-todowrite-disabler", () =>
      createTasksTodowriteDisablerHook({
        directory,
        enabled: cfg.tasksTodowriteDisabler.enabled,
      }),
    ),
    safeHook("assistant-message-timestamp", () =>
      createAssistantMessageTimestampHook({
        enabled: cfg.assistantMessageTimestamp.enabled,
      }),
    ),
    safeHook("task-resume-info", () =>
      createTaskResumeInfoHook({
        enabled: cfg.taskResumeInfo.enabled,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.taskResumeInfo,
        ),
      }),
    ),
    safeHook("todo-continuation-enforcer", () =>
      createTodoContinuationEnforcerHook({
        directory,
        enabled: cfg.todoContinuationEnforcer.enabled,
        client: ctx.client,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.todoContinuationEnforcer,
        ),
        stopGuard: stopGuard ?? undefined,
        cooldownMs: cfg.todoContinuationEnforcer.cooldownMs,
        maxConsecutiveFailures:
          cfg.todoContinuationEnforcer.maxConsecutiveFailures,
      }),
    ),
    safeHook("compaction-todo-preserver", () =>
      createCompactionTodoPreserverHook({
        directory,
        enabled: cfg.compactionTodoPreserver.enabled,
        client: ctx.client,
        maxChars: cfg.compactionTodoPreserver.maxChars,
      }),
    ),
    safeHook("empty-task-response-detector", () =>
      createEmptyTaskResponseDetectorHook({
        enabled: cfg.emptyTaskResponseDetector.enabled,
      }),
    ),
    safeHook("edit-error-recovery", () =>
      createEditErrorRecoveryHook({
        enabled: cfg.editErrorRecovery.enabled,
      }),
    ),
    safeHook("json-error-recovery", () =>
      createJsonErrorRecoveryHook({
        enabled: cfg.jsonErrorRecovery.enabled,
      }),
    ),
    safeHook("provider-token-limit-recovery", () =>
      createProviderTokenLimitRecoveryHook({
        directory,
        enabled: cfg.providerTokenLimitRecovery.enabled,
        client: ctx.client,
        cooldownMs: cfg.providerTokenLimitRecovery.cooldownMs,
      }),
    ),
    safeHook("hashline-read-enhancer", () =>
      createHashlineReadEnhancerHook({
        enabled: cfg.hashlineReadEnhancer.enabled,
      }),
    ),
    safeHook("max-step-recovery", () =>
      createMaxStepRecoveryHook({
        enabled: cfg.maxStepRecovery.enabled,
      }),
    ),
    safeHook("mode-transition-reminder", () =>
      createModeTransitionReminderHook({
        enabled: cfg.modeTransitionReminder.enabled,
      }),
    ),
    safeHook("todoread-cadence-reminder", () =>
      createTodoreadCadenceReminderHook({
        enabled: cfg.todoreadCadenceReminder.enabled,
        cooldownEvents: cfg.todoreadCadenceReminder.cooldownEvents,
      }),
    ),
    safeHook("provider-retry-backoff-guidance", () =>
      createProviderRetryBackoffGuidanceHook({
        directory,
        enabled: cfg.providerRetryBackoffGuidance.enabled,
        client: ctx.client,
        cooldownMs: cfg.providerRetryBackoffGuidance.cooldownMs,
      }),
    ),
    safeHook("provider-error-classifier", () =>
      createProviderErrorClassifierHook({
        directory,
        enabled: cfg.providerErrorClassifier.enabled,
        client: ctx.client,
        cooldownMs: cfg.providerErrorClassifier.cooldownMs,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.providerErrorClassifier,
        ),
      }),
    ),
    safeHook("codex-header-injector", () =>
      createCodexHeaderInjectorHook({
        directory,
        enabled: cfg.codexHeaderInjector.enabled,
      }),
    ),
    safeHook("plan-handoff-reminder", () =>
      createPlanHandoffReminderHook({
        enabled: cfg.planHandoffReminder.enabled,
      }),
    ),
    safeHook("comment-checker", () =>
      createCommentCheckerHook({
        enabled: cfg.commentChecker.enabled,
      }),
    ),
    safeHook("agent-user-reminder", () =>
      createAgentUserReminderHook({
        enabled: cfg.agentUserReminder.enabled,
      }),
    ),
    safeHook("direct-work-warning", () =>
      createDirectWorkWarningHook({
        directory,
        enabled: cfg.directWorkWarning.enabled,
        blockRepeatedEdits: cfg.directWorkWarning.blockRepeatedEdits,
        allowPaths: cfg.directWorkWarning.allowPaths,
      }),
    ),
    safeHook("unstable-agent-babysitter", () =>
      createUnstableAgentBabysitterHook({
        enabled: cfg.unstableAgentBabysitter.enabled,
        riskyPatterns: cfg.unstableAgentBabysitter.riskyPatterns,
      }),
    ),
    safeHook("question-label-truncator", () =>
      createQuestionLabelTruncatorHook({
        enabled: cfg.questionLabelTruncator.enabled,
        maxLength: cfg.questionLabelTruncator.maxLength,
      }),
    ),
    safeHook("dangerous-command-guard", () =>
      createDangerousCommandGuardHook({
        directory,
        enabled: cfg.dangerousCommandGuard.enabled,
        blockedPatterns: cfg.dangerousCommandGuard.blockedPatterns,
      }),
    ),
    cfg.secretLeakGuard.enabled
      ? safeHook("secret-leak-guard", () =>
          createSecretLeakGuardHook({
            directory,
            enabled: true,
            redactionToken: cfg.secretLeakGuard.redactionToken,
            patterns: cfg.secretLeakGuard.patterns,
            isolateCustomPatterns: true,
            limits: {
              maxDepth: cfg.secretLeakGuard.maxDepth,
              maxNodes: cfg.secretLeakGuard.maxNodes,
              maxChars: cfg.secretLeakGuard.maxChars,
            },
          }),
        )
      : null,
    safeHook("primary-worktree-guard", () =>
      createPrimaryWorktreeGuardHook({
        directory,
        enabled: cfg.primaryWorktreeGuard.enabled,
        allowedBranches: cfg.primaryWorktreeGuard.allowedBranches,
        blockEdits: cfg.primaryWorktreeGuard.blockEdits,
        blockBranchSwitches: cfg.primaryWorktreeGuard.blockBranchSwitches,
      }),
    ),
    safeHook("secret-commit-guard", () =>
      createSecretCommitGuardHook({
        directory,
        enabled: cfg.secretCommitGuard.enabled,
        patterns: cfg.secretCommitGuard.patterns,
      }),
    ),
    safeHook("workflow-conformance-guard", () =>
      createWorkflowConformanceGuardHook({
        directory,
        enabled: cfg.workflowConformanceGuard.enabled,
        protectedBranches: cfg.workflowConformanceGuard.protectedBranches,
        blockEditsOnProtectedBranches:
          cfg.workflowConformanceGuard.blockEditsOnProtectedBranches,
      }),
    ),
    safeHook("scope-drift-guard", () =>
      createScopeDriftGuardHook({
        directory,
        enabled: cfg.scopeDriftGuard.enabled,
        allowedPaths: cfg.scopeDriftGuard.allowedPaths,
        blockOnDrift: cfg.scopeDriftGuard.blockOnDrift,
      }),
    ),
    safeHook("done-proof-enforcer", () =>
      createDoneProofEnforcerHook({
        directory,
        enabled: cfg.doneProofEnforcer.enabled,
        requiredMarkers: cfg.doneProofEnforcer.requiredMarkers,
        requireLedgerEvidence: cfg.doneProofEnforcer.requireLedgerEvidence,
        allowTextFallback: cfg.doneProofEnforcer.allowTextFallback,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.doneProofEnforcer,
        ),
      }),
    ),
    safeHook("dependency-risk-guard", () =>
      createDependencyRiskGuardHook({
        directory,
        enabled: cfg.dependencyRiskGuard.enabled,
        lockfilePatterns: cfg.dependencyRiskGuard.lockfilePatterns,
        commandPatterns: cfg.dependencyRiskGuard.commandPatterns,
      }),
    ),
    safeHook("docs-drift-guard", () =>
      createDocsDriftGuardHook({
        directory,
        enabled: cfg.docsDriftGuard.enabled,
        sourcePatterns: cfg.docsDriftGuard.sourcePatterns,
        docsPatterns: cfg.docsDriftGuard.docsPatterns,
        blockOnDrift: cfg.docsDriftGuard.blockOnDrift,
      }),
    ),
    safeHook("hook-test-parity-guard", () =>
      createHookTestParityGuardHook({
        directory,
        enabled: cfg.hookTestParityGuard.enabled,
        sourcePatterns: cfg.hookTestParityGuard.sourcePatterns,
        testPatterns: cfg.hookTestParityGuard.testPatterns,
        blockOnMismatch: cfg.hookTestParityGuard.blockOnMismatch,
      }),
    ),
    safeHook("retry-budget-guard", () =>
      createRetryBudgetGuardHook({
        enabled: cfg.retryBudgetGuard.enabled,
        maxRetries: cfg.retryBudgetGuard.maxRetries,
      }),
    ),
    safeHook("stale-loop-expiry-guard", () =>
      createStaleLoopExpiryGuardHook({
        directory,
        enabled: cfg.staleLoopExpiryGuard.enabled,
        maxAgeMinutes: cfg.staleLoopExpiryGuard.maxAgeMinutes,
      }),
    ),
    safeHook("parallel-writer-conflict-guard", () =>
      createParallelWriterConflictGuardHook({
        directory,
        enabled: cfg.parallelWriterConflictGuard.enabled,
        maxConcurrentWriters:
          cfg.parallelWriterConflictGuard.maxConcurrentWriters,
        writerCountEnvKeys: cfg.parallelWriterConflictGuard.writerCountEnvKeys,
        reservationPathsEnvKeys:
          cfg.parallelWriterConflictGuard.reservationPathsEnvKeys,
        activeReservationPathsEnvKeys:
          cfg.parallelWriterConflictGuard.activeReservationPathsEnvKeys,
        enforceReservationCoverage:
          cfg.parallelWriterConflictGuard.enforceReservationCoverage,
        stateFile: cfg.parallelWriterConflictGuard.stateFile,
      }),
    ),
    safeHook("branch-freshness-guard", () =>
      createBranchFreshnessGuardHook({
        directory,
        enabled: cfg.branchFreshnessGuard.enabled,
        baseRef: cfg.branchFreshnessGuard.baseRef,
        maxBehind: cfg.branchFreshnessGuard.maxBehind,
        enforceOnPrCreate: cfg.branchFreshnessGuard.enforceOnPrCreate,
        enforceOnPrMerge: cfg.branchFreshnessGuard.enforceOnPrMerge,
      }),
    ),
    safeHook("pr-readiness-guard", () =>
      createPrReadinessGuardHook({
        directory,
        enabled: cfg.prReadinessGuard.enabled,
        requireCleanWorktree: cfg.prReadinessGuard.requireCleanWorktree,
        requireValidationEvidence:
          cfg.prReadinessGuard.requireValidationEvidence,
        requiredMarkers: cfg.doneProofEnforcer.requiredMarkers,
      }),
    ),
    safeHook("pr-body-evidence-guard", () =>
      createPrBodyEvidenceGuardHook({
        directory,
        enabled: cfg.prBodyEvidenceGuard.enabled,
        requireSummarySection: cfg.prBodyEvidenceGuard.requireSummarySection,
        requireValidationSection:
          cfg.prBodyEvidenceGuard.requireValidationSection,
        requireValidationEvidence:
          cfg.prBodyEvidenceGuard.requireValidationEvidence,
        allowUninspectableBody: cfg.prBodyEvidenceGuard.allowUninspectableBody,
        requiredMarkers: cfg.doneProofEnforcer.requiredMarkers,
        decisionRuntime: llmDecisionRuntimeForHook(
          GATEWAY_LLM_DECISION_RUNTIME_BINDINGS.prBodyEvidenceGuard,
        ),
      }),
    ),
    safeHook("merge-readiness-guard", () =>
      createMergeReadinessGuardHook({
        directory,
        enabled: cfg.mergeReadinessGuard.enabled,
        requireDeleteBranch: cfg.mergeReadinessGuard.requireDeleteBranch,
        requireStrategy: cfg.mergeReadinessGuard.requireStrategy,
        disallowAdminBypass: cfg.mergeReadinessGuard.disallowAdminBypass,
      }),
    ),
    safeHook("gh-checks-merge-guard", () =>
      createGhChecksMergeGuardHook({
        directory,
        enabled: cfg.ghChecksMergeGuard.enabled,
        blockDraft: cfg.ghChecksMergeGuard.blockDraft,
        requireApprovedReview: cfg.ghChecksMergeGuard.requireApprovedReview,
        requirePassingChecks: cfg.ghChecksMergeGuard.requirePassingChecks,
        blockedMergeStates: cfg.ghChecksMergeGuard.blockedMergeStates,
        failOpenOnError: cfg.ghChecksMergeGuard.failOpenOnError,
      }),
    ),
    safeHook("post-merge-sync-guard", () =>
      createPostMergeSyncGuardHook({
        directory,
        enabled: cfg.postMergeSyncGuard.enabled,
        requireDeleteBranch: cfg.postMergeSyncGuard.requireDeleteBranch,
        enforceMainSyncInline: cfg.postMergeSyncGuard.enforceMainSyncInline,
        reminderCommands: cfg.postMergeSyncGuard.reminderCommands,
      }),
    ),
    safeHook("execution-status", () =>
      createExecutionStatusHook({
        directory,
        enabled: cfg.executionStatus.enabled,
        maxSessions: cfg.executionStatus.maxSessions,
        maxLabelChars: cfg.executionStatus.maxLabelChars,
      }),
    ),
    safeHook("codememory-milestone-bridge", () =>
      createCodememoryMilestoneBridgeHook({
        directory,
        enabled: cfg.codememoryMilestoneBridge.enabled,
        command: cfg.codememoryMilestoneBridge.command,
        timeoutMs: cfg.codememoryMilestoneBridge.timeoutMs,
        maxQueueEntries: cfg.codememoryMilestoneBridge.maxQueueEntries,
      }),
    ),
    safeHook("intent-ingress-outbox", () =>
      createIntentIngressOutboxHook({
        directory,
        enabled: cfg.intentIngressOutbox.enabled,
        captureContent: cfg.intentIngressOutbox.captureContent,
        stateDir: cfg.intentIngressOutbox.stateDir,
        maxInputChars: cfg.intentIngressOutbox.maxInputChars,
        maxContentChars: cfg.intentIngressOutbox.maxContentChars,
        maxEnvelopeBytes: cfg.intentIngressOutbox.maxEnvelopeBytes,
        softMaxPendingEntries:
          cfg.intentIngressOutbox.softMaxPendingEntries,
        redactionToken: cfg.secretLeakGuard.redactionToken,
        secretPatterns: cfg.secretLeakGuard.patterns,
        isolateCustomPatterns: true,
        secretLimits: {
          maxDepth: cfg.secretLeakGuard.maxDepth,
          maxNodes: cfg.secretLeakGuard.maxNodes,
        },
      }),
    ),
  ];
  return [
    taskerCommandGateway,
    ...resolveHookOrder(
      hooks.filter((hook): hook is GatewayHook => hook !== null),
      hookPlan.order,
      cfg.hooks.disabled,
    ),
  ];
}

// Creates gateway plugin entrypoint with deterministic hook dispatch.
export default function GatewayCorePlugin(
  ctx: GatewayContext,
  options?: Record<string, unknown>,
): {
  event(input: GatewayEventPayload): Promise<void>;
  "tool.execute.before"(
    input: ToolBeforeInput,
    output: ToolBeforeOutput,
  ): Promise<void>;
  "command.execute.before"(
    input: CommandBeforeInput,
    output: CommandBeforeOutput,
  ): Promise<void>;
  "command.execute.after"(
    input: CommandAfterInput,
    output: CommandAfterOutput,
  ): Promise<void>;
  "tool.execute.after"(
    input: ToolAfterInput,
    output: ToolAfterOutput,
  ): Promise<void>;
  "tool.definition"(
    input: { toolID: string },
    output: { description: string; parameters: unknown },
  ): Promise<void>;
  "chat.message"(
    input: ChatMessageInput,
    output?: ChatMessageOutput,
  ): Promise<void>;
  "chat.params"(
    input: {
      sessionID: string;
      agent: string;
      model: { providerID?: string; modelID?: string; id?: string };
      provider: { id?: string };
      message: unknown;
    },
    output: {
      temperature: number;
      topP: number;
      topK: number;
      maxOutputTokens: number | undefined;
      options: Record<string, unknown>;
    },
  ): Promise<void>;
  "experimental.chat.messages.transform"(
    input: { sessionID?: string },
    output: ChatMessagesTransformOutput,
  ): Promise<void>;
  "experimental.chat.system.transform"(
    input: {
      sessionID?: string;
      model?: { providerID?: string; modelID?: string; id?: string };
    },
    output: ChatSystemTransformOutput,
  ): Promise<void>;
  "experimental.text.complete"(
    input: TextCompleteInput,
    output: TextCompleteOutput,
  ): Promise<void>;
} {
  const runtime = resolveGatewayRuntime(ctx, options);
  const { directory, cfg } = runtime;
  const promptCacheScopeIdentity = cfg.promptCache.stableKeyEnabled
    ? resolvePromptCacheScopeIdentity(directory)
    : "";
  const providerBoundaryFinalizer =
    cfg.secretLeakGuard.enabled && cfg.secretLeakGuard.providerBoundaryEnabled
      ? createProviderBoundarySecretFinalizer({
          directory,
          redactionToken: cfg.secretLeakGuard.redactionToken,
          patterns: cfg.secretLeakGuard.patterns,
          isolateCustomPatterns: true,
          omittableOpaqueAttachmentPatternIndex:
            cfg.secretLeakGuard.patterns ===
            DEFAULT_GATEWAY_CONFIG.secretLeakGuard.patterns
              ? cfg.secretLeakGuard.patterns.indexOf(
                  "AIza[0-9A-Za-z\\-_]{20,}",
                )
              : null,
          limits: {
            maxDepth: cfg.secretLeakGuard.maxDepth,
            maxNodes: cfg.secretLeakGuard.maxNodes,
            maxChars: cfg.secretLeakGuard.maxChars,
          },
          providerLimits: {
            maxMessages: cfg.secretLeakGuard.providerMaxMessages,
            maxNodes: cfg.secretLeakGuard.providerMaxNodes,
            maxChars: cfg.secretLeakGuard.providerMaxChars,
            maxMessageChars: cfg.secretLeakGuard.providerMaxMessageChars,
          },
        })
      : null;
  const sessionAgents = new Map<string, string>();
  const sessionSandboxes = new Map<string, TaskerSandbox>();
  const deletedSessionAgents = new Set<string>();
  const deletedSessionOrder: string[] = [];
  const rememberSessionAgent = (sessionID: string, agent: string): void => {
    const normalizedSessionID = sessionID.trim();
    const normalizedAgent = agent.trim();
    if (normalizedSessionID && normalizedAgent && !deletedSessionAgents.has(normalizedSessionID)) {
      sessionAgents.set(normalizedSessionID, normalizedAgent);
    }
  };
  const resolveTaskerAgent = async (sessionID: string): Promise<string | undefined> => {
    if (deletedSessionAgents.has(sessionID)) {
      return undefined;
    }
    const cached = sessionAgents.get(sessionID);
    if (cached) {
      return cached;
    }
    if (!sessionID || !ctx.client?.session?.messages) {
      return undefined;
    }
    try {
      const response = await ctx.client.session.messages({
        path: { id: sessionID },
        query: { directory },
      });
      const agent = response.data
        ?.slice()
        .reverse()
        .map((message) => message.info?.agent?.trim())
        .find((value): value is string => Boolean(value));
      if (agent) {
        rememberSessionAgent(sessionID, agent);
      }
      return agent;
    } catch {
      return undefined;
    }
  };
  const rememberTaskerSandbox = (sessionID: string, prompt: string): void => {
    const normalizedSessionID = sessionID.trim();
    const sandbox = taskerSandboxFromPrompt(prompt);
    if (
      normalizedSessionID &&
      sandbox &&
      !sessionSandboxes.has(normalizedSessionID) &&
      !deletedSessionAgents.has(normalizedSessionID)
    ) {
      sessionSandboxes.set(normalizedSessionID, sandbox);
    }
  };
  const resolveTaskerSandbox = async (sessionID: string): Promise<TaskerSandbox | undefined> =>
    sessionSandboxes.get(sessionID);
  const resolveTaskerParent = ctx.client
    ? async (sessionID: string): Promise<string | null | undefined> => {
        try {
          const response = await ctx.client?.session?.get?.({ path: { id: sessionID }, query: { directory } });
          if (response?.data?.id !== sessionID) return undefined;
          return response.data.parentID || null;
        } catch { return undefined; }
      }
    : undefined;
  const wasTasker = ctx.client
    ? async (sessionID: string): Promise<boolean | undefined> => {
        try {
          const response = await ctx.client?.session?.messages({ path: { id: sessionID }, query: { directory } });
          if (!Array.isArray(response?.data)) return undefined;
          return response.data.some((message) => message.info?.agent?.trim().toLowerCase() === "tasker");
        } catch { return undefined; }
      }
    : undefined;
  const initialResearchPrompt = ctx.client
    ? async (sessionID: string): Promise<string | undefined> => {
        try {
          const response = await ctx.client?.session?.messages({ path: { id: sessionID }, query: { directory } });
          return response?.data?.filter((message) => message.info?.role === "user").map((message) => message.parts?.filter((part) => part.type === "text").map((part) => part.text ?? "").join("\n") ?? "").find((text) => text.includes("[Tasker read authority "));
        } catch { return undefined; }
      }
    : undefined;
  const hooks = configuredHooks(ctx, runtime, resolveTaskerAgent, resolveTaskerSandbox, resolveTaskerParent, wasTasker, initialResearchPrompt);
  const autoSlashActive = cfg.autoSlashCommand.enabled &&
    hooks.some((hook) => hook.id === "auto-slash-command");
  const hookDispatchLatency =
    cfg.hookDispatchLatency.enabled && gatewayEventAuditEnabled()
      ? createHookDispatchLatencyCollector({
          enabled: true,
          windowMs: cfg.hookDispatchLatency.windowMs,
          minimumSamples: cfg.hookDispatchLatency.minimumSamples,
          allowedHookIds: hooks.map((hook) => hook.id),
          publish: (records, complete) =>
            enqueueGatewayLocalAggregateAudit(directory, records, complete),
        })
      : undefined;
  const dispatchHook: typeof dispatchGatewayHookEvent = hookDispatchLatency
    ? (input): ReturnType<typeof dispatchGatewayHookEvent> =>
        dispatchGatewayHookEvent({ ...input, latency: hookDispatchLatency })
    : dispatchGatewayHookEvent;
  const noisyDispatchSampleCounters = new Map<string, number>();
  const noisyDispatchSampleRate = dispatchSampleRate();
  const validationEvidenceLedger = hooks.find(
    (hook) => hook.id === "validation-evidence-ledger",
  );

  function shouldWriteDispatchAudit(
    reasonCode: string,
    eventType: string,
  ): boolean {
    if (!DISPATCH_NOISY_REASON_CODES.has(reasonCode)) {
      return true;
    }
    if (!DISPATCH_NOISY_EVENTS.has(eventType)) {
      return true;
    }
    const key = `${reasonCode}:${eventType}`;
    const next = (noisyDispatchSampleCounters.get(key) ?? 0) + 1;
    noisyDispatchSampleCounters.set(key, next);
    return next === 1 || next % noisyDispatchSampleRate === 0;
  }

  // Dispatches plugin lifecycle event to all enabled hooks in order.
  async function event(input: GatewayEventPayload): Promise<void> {
    const eventType = input.event.type;
    if (eventType === "session.deleted" && input.event.properties && typeof input.event.properties === "object") {
      const properties = input.event.properties as Record<string, unknown>;
      const nested = properties.info && typeof properties.info === "object" ? properties.info as Record<string, unknown> : {};
      const sessionID = String(properties.sessionID ?? properties.sessionId ?? properties.id ?? nested.id ?? "").trim();
      if (sessionID) {
        sessionAgents.delete(sessionID);
        sessionSandboxes.delete(sessionID);
        if (!deletedSessionAgents.has(sessionID)) {
          deletedSessionAgents.add(sessionID);
          deletedSessionOrder.push(sessionID);
          if (deletedSessionOrder.length > 4096) {
            const expired = deletedSessionOrder.shift();
            if (expired) {
              deletedSessionAgents.delete(expired);
            }
          }
        }
      }
    }
    const payload = {
      properties: input.event.properties,
      directory,
    };
    if (shouldWriteDispatchAudit("event_dispatch", eventType)) {
      writeGatewayEventAudit(directory, {
        hook: "gateway-core",
        stage: "dispatch",
        reason_code: "event_dispatch",
        event_type: eventType,
        hook_count: hooks.length,
      });
    }
    const selectedHooks = hooksForEvent(hooks, eventType);
    const terminalChildSessionId = delegationTerminalChildSessionId(
      eventType,
      payload,
    );
    const terminalChildLink = terminalChildSessionId
      ? getDelegationChildSessionLink(terminalChildSessionId)
      : null;
    if (terminalChildLink) {
      await dispatchDelegationTerminalHooks({
        hooks: selectedHooks,
        dispatch: (hook) =>
          dispatchHook({
            hook,
            eventType,
            payload,
            directory,
          }),
        cleanup: () => {
          clearDelegationChildSessionLink(terminalChildSessionId);
        },
      });
      return;
    }
    for (const hook of selectedHooks) {
      const result = await dispatchHook({
        hook,
        eventType,
        payload,
        directory,
      });
      if (!result.ok && (result.critical || result.blocked)) {
        throw result.error;
      }
    }
  }

  // Dispatches slash command interception event to ordered hooks.
  async function toolExecuteBefore(
    input: ToolBeforeInput,
    output: ToolBeforeOutput,
  ): Promise<void> {
    if (input.sessionID && input.agent) {
      rememberSessionAgent(input.sessionID, input.agent);
    }
    writeGatewayEventAudit(directory, {
      hook: "gateway-core",
      stage: "dispatch",
      reason_code: "tool_execute_before_dispatch",
      event_type: "tool.execute.before",
      tool: input.tool,
      hook_count: hooks.length,
      has_command:
        typeof output.args?.command === "string" &&
        output.args.command.trim().length > 0,
    });
    const selectedHooks = hooksForEvent(hooks, "tool.execute.before");
    const lookups = {};
    const executedHooks: GatewayHook[] = [];
    try {
      for (const hook of selectedHooks.filter(
        (candidate) => candidate.id !== "validation-evidence-ledger",
      )) {
        const result = await dispatchHook({
          hook,
          eventType: "tool.execute.before",
          payload: { input, output, directory, lookups },
          directory,
        });
        if (!result.ok) {
          if (result.critical || result.blocked) {
            throw result.error;
          }
          continue;
        }
        executedHooks.push(hook);
      }
      if (
        validationEvidenceLedger &&
        selectedHooks.includes(validationEvidenceLedger)
      ) {
        const result = await dispatchHook({
          hook: validationEvidenceLedger,
          eventType: "tool.execute.before",
          payload: { input, output, directory },
          directory,
        });
        if (!result.ok && (result.critical || result.blocked)) {
          throw result.error;
        }
        if (result.ok) {
          executedHooks.push(validationEvidenceLedger);
        }
      }
      const taskerGuard = selectedHooks.find(
        (hook) => hook.id === "tasker-command-gateway",
      );
      if (taskerGuard) {
        const result = await dispatchHook({
          hook: taskerGuard,
          eventType: "tool.execute.before.final",
          payload: { input, output, directory },
          directory,
        });
        if (!result.ok) throw result.error;
      }
      // Nothing may dispatch after this check, including Tasker's final gate:
      // trusted dependency rewrites remain inside the last binding boundary.
      const dependencyGuard = selectedHooks.find(
        (hook) => hook.id === "dependency-risk-guard",
      );
      if (dependencyGuard) {
        const result = await dispatchHook({
          hook: dependencyGuard,
          eventType: "tool.execute.before.final",
          payload: { input, output, directory },
          directory,
        });
        if (!result.ok) throw result.error;
      }
    } catch (error) {
      writeGatewayEventAudit(directory, {
        hook: "gateway-core",
        stage: "dispatch",
        reason_code: "tool_execute_before_failed",
        event_type: "tool.execute.before",
        tool: input.tool,
        hook_count: executedHooks.length,
      });
      const milestoneBridge = selectedHooks.find(
        (hook) => hook.id === "codememory-milestone-bridge",
      );
      if (milestoneBridge && !executedHooks.includes(milestoneBridge)) {
        try {
          await dispatchHook({
            hook: milestoneBridge,
            eventType: "tool.execute.before.error",
            payload: {
              input,
              output,
              directory,
              error,
            },
            directory,
          });
        } catch {
          // Keep the original before-hook failure as the surfaced error.
        }
      }
      for (const hook of executedHooks.reverse()) {
        try {
          const result = await dispatchHook({
            hook,
            eventType: "tool.execute.before.error",
            payload: {
              input,
              output,
              directory,
              error,
            },
            directory,
          });
          if (!result.ok && result.critical) {
            throw result.error;
          }
        } catch {
          // Keep the original before-hook failure as the surfaced error.
        }
      }
      throw error;
    }
  }

  // Dispatches command execution interception event to ordered hooks.
  async function commandExecuteBefore(
    input: CommandBeforeInput,
    output: CommandBeforeOutput,
  ): Promise<void> {
    writeGatewayEventAudit(directory, {
      hook: "gateway-core",
      stage: "dispatch",
      reason_code: "command_execute_before_dispatch",
      event_type: "command.execute.before",
      command: input.command,
      hook_count: hooks.length,
    });
    for (const hook of hooksForEvent(hooks, "command.execute.before")) {
      const result = await dispatchHook({
        hook,
        eventType: "command.execute.before",
        payload: { input, output, directory },
        directory,
      });
      if (!result.ok && (result.critical || result.blocked)) {
        throw result.error;
      }
    }

    if (autoSlashActive) unwrapAutoSlashCommandParts(output.parts);
  }

  // Dispatches command post-execution event to ordered hooks.
  async function commandExecuteAfter(
    input: CommandAfterInput,
    output: CommandAfterOutput,
  ): Promise<void> {
    writeGatewayEventAudit(directory, {
      hook: "gateway-core",
      stage: "dispatch",
      reason_code: "command_execute_after_dispatch",
      event_type: "command.execute.after",
      command: input.command,
      hook_count: hooks.length,
      has_output: output.output !== undefined,
    });
    for (const hook of hooksForEvent(hooks, "command.execute.after")) {
      const result = await dispatchHook({
        hook,
        eventType: "command.execute.after",
        payload: { input, output, directory },
        directory,
      });
      if (!result.ok && (result.critical || result.blocked)) {
        throw result.error;
      }
    }
  }

  // Dispatches slash command post-execution event to ordered hooks.
  async function toolExecuteAfter(
    input: ToolAfterInput,
    output: ToolAfterOutput,
  ): Promise<void> {
    writeGatewayEventAudit(directory, {
      hook: "gateway-core",
      stage: "dispatch",
      reason_code: "tool_execute_after_dispatch",
      event_type: "tool.execute.after",
      tool: input.tool,
      hook_count: hooks.length,
      has_output:
        typeof output.output === "string" && output.output.trim().length > 0,
    });
    const selectedHooks = hooksForEvent(hooks, "tool.execute.after");
    await dispatchToolAfterHooks(
      selectedHooks,
      { input, output, directory },
      dispatchHook,
    );
  }

  async function toolDefinition(
    input: { toolID: string },
    output: { description: string; parameters: unknown },
  ): Promise<void> {
    if (typeof output.description !== "string") {
      return;
    }
    output.description = compactToolDefinitionDescription(
      input.toolID,
      output.description,
    );
  }

  // Dispatches chat message lifecycle signal to ordered hooks.
  async function chatMessage(
    input: ChatMessageInput,
    output?: ChatMessageOutput,
  ): Promise<void> {
    const properties: ChatMessageInput = { ...input };
    if (Array.isArray(output?.parts)) {
      delete properties.prompt;
      delete properties.message;
      delete properties.text;
      properties.parts = output.parts;
      const canonicalPrompt = output.parts
        .filter(
          (part) => part?.type === "text" && typeof part.text === "string",
        )
        .map((part) => part.text?.trim() ?? "")
        .filter(Boolean)
        .join("\n");
      if (canonicalPrompt) {
        properties.prompt = canonicalPrompt;
      }
    }
    if (input.sessionID) {
      const prompt = [
        properties.prompt,
        properties.text,
        properties.message,
        ...(properties.parts ?? []).map((part) => part.text),
      ]
        .filter((value): value is string => typeof value === "string")
        .join("\n");
      rememberTaskerSandbox(input.sessionID, prompt);
    }
    const selectedHooks = hooksForEvent(hooks, "chat.message");
    writeGatewayEventAudit(directory, {
      hook: "gateway-core",
      stage: "dispatch",
      reason_code: "chat_message_dispatch",
      event_type: "chat.message",
      has_session_id:
        typeof input.sessionID === "string" &&
        input.sessionID.trim().length > 0,
      hook_count: selectedHooks.length,
    });
    for (const hook of selectedHooks) {
      const result = await dispatchHook({
        hook,
        eventType: "chat.message",
        payload: {
          properties,
          output,
          directory,
        },
        directory,
      });
      if (!result.ok && (result.critical || result.blocked)) {
        throw result.error;
      }
    }

    if (autoSlashActive) unwrapAutoSlashCommandParts(output?.parts);
  }

  async function chatParams(
    input: {
      sessionID: string;
      agent: string;
      model: { providerID?: string; modelID?: string; id?: string };
      provider: { id?: string };
      message: unknown;
    },
    output: {
      temperature: number;
      topP: number;
      topK: number;
      maxOutputTokens: number | undefined;
      options: Record<string, unknown>;
    },
  ): Promise<void> {
    const modelProviderID = String(input.model?.providerID ?? "").trim().toLowerCase();
    const providerID = String(input.provider?.id ?? "").trim().toLowerCase();
    const modelID = String(input.model?.modelID ?? input.model?.id ?? "").trim();
    const sessionID = String(input.sessionID ?? "").trim();
    const agent = String(input.agent ?? "").trim();
    if (sessionID) {
      rememberSessionAgent(sessionID, agent);
    }
    const currentPromptCacheKey = Object.prototype.hasOwnProperty.call(
      output.options,
      "promptCacheKey",
    )
      ? output.options.promptCacheKey
      : undefined;
    let promptCacheStrategy = cfg.promptCache.stableKeyEnabled
      ? "upstream_key_preserved"
      : "disabled";
    let promptCacheShard: number | undefined;
    if (
      cfg.promptCache.stableKeyEnabled &&
      modelProviderID === "openai" &&
      (!providerID || providerID === "openai") &&
      typeof currentPromptCacheKey === "string" &&
      currentPromptCacheKey === sessionID
    ) {
      const stable = stablePromptCacheKey({
        scopeIdentity: promptCacheScopeIdentity,
        providerID: modelProviderID,
        modelID,
        agent,
        sessionID,
        shardCount: cfg.promptCache.shardCount,
      });
      if (stable) {
        output.options.promptCacheKey = stable.key;
        promptCacheStrategy = "stable_sharded";
        promptCacheShard = stable.shard;
      } else {
        promptCacheStrategy = "invalid_context";
      }
    } else if (
      cfg.promptCache.stableKeyEnabled &&
      (modelProviderID !== "openai" || (providerID && providerID !== "openai"))
    ) {
      promptCacheStrategy = "unsupported_provider";
    }
    const actualModel = hasGatewayAuditSink(directory)
      ? normalizeModelRef(
          input.model?.providerID ?? input.provider?.id,
          input.model?.modelID ?? input.model?.id,
        )
      : "";
    const expected = actualModel ? expectedAgentModel(directory, input.agent) : null;
    if (actualModel) {
      writeGatewayEventAudit(directory, {
        hook: "gateway-core",
        stage: "state",
        reason_code: "agent_runtime_model_observed",
        session_id: input.sessionID,
        agent: input.agent,
        actual_model: actualModel,
        expected_category: expected?.category,
        expected_model: expected?.model,
        prompt_cache_strategy: promptCacheStrategy,
        prompt_cache_shard_count: cfg.promptCache.shardCount,
        prompt_cache_shard: promptCacheShard,
      });
    }
    if (expected && actualModel && expected.model !== actualModel) {
      writeGatewayEventAudit(directory, {
        hook: "gateway-core",
        stage: "guard",
        reason_code: "agent_model_routing_drift_detected",
        session_id: input.sessionID,
        agent: input.agent,
        expected_category: expected.category,
        expected_model: expected.model,
        actual_model: actualModel,
      });
    }
    output.maxOutputTokens = clampChatMaxOutputTokens({
      providerID: input.model?.providerID ?? input.provider?.id,
      modelID: input.model?.modelID ?? input.model?.id,
      maxOutputTokens: output.maxOutputTokens,
    });
  }

  // Dispatches experimental chat transform lifecycle signal to ordered hooks.
  async function chatMessagesTransform(
    input: { sessionID?: string },
    output: ChatMessagesTransformOutput,
  ): Promise<void> {
    const eventType = "experimental.chat.messages.transform";
    const selectedHooks = hooksForEvent(hooks, eventType);
    const auditDispatch = shouldWriteDispatchAudit(
      "chat_messages_transform_dispatch",
      eventType,
    );
    let loopAttemptCount = 0;
    try {
      for (const hook of selectedHooks) {
        loopAttemptCount += 1;
        const result = await dispatchHook({
          hook,
          eventType,
          payload: {
            input,
            output,
            directory,
          },
          directory,
        });
        if (!result.ok && (result.critical || result.blocked)) {
          throw result.error;
        }
      }
    } finally {
      if (auditDispatch) {
        writeGatewayEventAudit(directory, {
          hook: "gateway-core",
          stage: "dispatch",
          reason_code: "chat_messages_transform_dispatch",
          event_type: eventType,
          has_session_id:
            typeof input.sessionID === "string" &&
            input.sessionID.trim().length > 0,
          hook_count: hooks.length,
          selected_hook_count: selectedHooks.length,
          loop_attempt_count: loopAttemptCount,
        });
      }
    }

    if (autoSlashActive) unwrapAutoSlashCommandMessages(output.messages);
    await providerBoundaryFinalizer?.finalizeMessages({ input, output, directory });
  }

  async function chatSystemTransform(
    input: {
      sessionID?: string;
      model?: { providerID?: string; modelID?: string; id?: string };
    },
    output: ChatSystemTransformOutput,
  ): Promise<void> {
    const eventType = "experimental.chat.system.transform";
    const actualModel = normalizeModelRef(
      input.model?.providerID,
      input.model?.modelID ?? input.model?.id,
    );
    if (actualModel) {
      writeGatewayEventAudit(directory, {
        hook: "gateway-core",
        stage: "state",
        reason_code: "agent_runtime_model_observed",
        observation_source: eventType,
        session_id: input.sessionID,
        actual_model: actualModel,
      });
    }
    const selectedHooks = hooksForEvent(hooks, eventType);
    const auditDispatch = shouldWriteDispatchAudit(
      "chat_system_transform_dispatch",
      eventType,
    );
    let loopAttemptCount = 0;
    try {
      for (const hook of selectedHooks) {
        loopAttemptCount += 1;
        const result = await dispatchHook({
          hook,
          eventType,
          payload: {
            input,
            output,
            directory,
          },
          directory,
        });
        if (!result.ok && (result.critical || result.blocked)) {
          throw result.error;
        }
      }
    } finally {
      if (auditDispatch) {
        writeGatewayEventAudit(directory, {
          hook: "gateway-core",
          stage: "dispatch",
          reason_code: "chat_system_transform_dispatch",
          event_type: eventType,
          has_session_id:
            typeof input.sessionID === "string" &&
            input.sessionID.trim().length > 0,
          hook_count: hooks.length,
          selected_hook_count: selectedHooks.length,
          loop_attempt_count: loopAttemptCount,
        });
      }
    }
    await providerBoundaryFinalizer?.finalizeSystem({ input, output, directory });
    if (Array.isArray(output.system) && hasGatewayAuditSink(directory)) {
      const observation = cacheableSystemPrefixObservation(output.system);
      writeGatewayEventAudit(directory, {
        hook: "gateway-core",
        stage: "state",
        reason_code: "prompt_cache_prefix_observed",
        session_id: input.sessionID,
        actual_model: actualModel,
        cacheable_system_prefix_sha256: observation.sha256,
        cacheable_system_prefix_entry_count: observation.entryCount,
        cacheable_system_prefix_char_count: observation.charCount,
        runtime_session_marker_present: observation.sessionMarkerPresent,
      });
    }
  }

  async function textComplete(
    input: TextCompleteInput,
    output: TextCompleteOutput,
  ): Promise<void> {
    const selectedHooks = hooksForEvent(hooks, "experimental.text.complete");
    writeGatewayEventAudit(directory, {
      hook: "gateway-core",
      stage: "dispatch",
      reason_code: "text_complete_dispatch",
      event_type: "experimental.text.complete",
      has_session_id:
        typeof input.sessionID === "string" && input.sessionID.trim().length > 0,
      hook_count: selectedHooks.length,
    });
    for (const hook of selectedHooks) {
      const result = await dispatchHook({
        hook,
        eventType: "experimental.text.complete",
        payload: {
          input,
          output,
          directory,
        },
        directory,
      });
      if (!result.ok && (result.critical || result.blocked)) {
        throw result.error;
      }
    }
  }

  return {
    event,
    "tool.execute.before": toolExecuteBefore,
    "command.execute.before": commandExecuteBefore,
    "command.execute.after": commandExecuteAfter,
    "tool.execute.after": toolExecuteAfter,
    "tool.definition": toolDefinition,
    "chat.message": chatMessage,
    "chat.params": chatParams,
    "experimental.chat.messages.transform": chatMessagesTransform,
    "experimental.chat.system.transform": chatSystemTransform,
    "experimental.text.complete": textComplete,
  };
}
