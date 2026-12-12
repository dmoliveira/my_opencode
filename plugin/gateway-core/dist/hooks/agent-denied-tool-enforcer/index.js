import { writeGatewayEventAudit } from "../../audit/event-audit.js";
import { loadAgentMetadata } from "../shared/agent-metadata.js";
import { resolveDelegationTraceId } from "../shared/delegation-trace.js";
import { buildCompactDecisionCacheKey, writeDecisionComparisonAudit, } from "../shared/llm-decision-runtime.js";
function sessionId(payload) {
    return String(payload.input?.sessionID ?? payload.input?.sessionId ?? "").trim();
}
function escapeRegex(value) {
    return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
function referencesDeniedTool(text, tool) {
    const escaped = escapeRegex(tool);
    const patterns = [
        new RegExp(`\\b(use|run|execute|call|invoke)\\s+(?:the\\s+)?(?:tool\\s+)?${escaped}\\b`, "i"),
        new RegExp(`\\b${escaped}\\s+tool\\b`, "i"),
        new RegExp(`\\bfunctions\\.${escaped}\\b`, "i"),
        new RegExp(`(?:^|\\s)["'\`]${escaped}["'\`](?:$|\\s)`, "i"),
    ];
    return patterns.some((pattern) => pattern.test(text));
}
const MUTATING_INTENT_RULES = [
    { label: "git_commit", pattern: /\bgit\s+commit\b|\bcommit\s+(changes?|code|files?)\b/i },
    {
        label: "pull_request",
        pattern: /\b(create|open|file|submit|merge|close|update)\s+(a\s+)?(pr|pull\s*request)\b|\bgh\s+pr\s+(create|merge)\b/i,
    },
    { label: "git_push", pattern: /\bgit\s+push\b|\bpush\s+(to\s+)?(origin|remote)\b/i },
    { label: "git_rewrite", pattern: /\bgit\s+(rebase|cherry-pick|reset|amend)\b/i },
    {
        label: "code_edit",
        pattern: /\b(edit|modify|rewrite|refactor|implement|apply\s+patch|write)\s+(the\s+)?(code|file|files|docs?|documentation)\b/i,
    },
];
const MUTATION_TOOL_MARKERS = new Set(["bash", "write", "edit", "task"]);
const NEGATED_MUTATION_PATTERNS = [
    /\b(without|do\s+not|don't|avoid|no)\s+(editing|edits?|modifying|changes?|rewriting|refactoring|implementing|writing)\s+(the\s+)?(code|file|files|docs?|documentation)\b/gi,
    /\b(no\s+file\s+edits?|without\s+file\s+edits?|no\s+code\s+changes?|without\s+code\s+changes?)\b/gi,
    /\b(read-?only|non-?mutating)\b/gi,
];
const EPHEMERAL_ARTIFACT_HINT_PATTERN = /\b(--output\b|runtime\/|\/tmp\b|temp\b|sqlite\b|\.db\b|\.log\b|artifact\b|cache\b|generated\b)\b/i;
function detectMutatingIntent(text) {
    const normalized = NEGATED_MUTATION_PATTERNS.reduce((acc, pattern) => acc.replace(pattern, " "), text);
    return MUTATING_INTENT_RULES.filter((rule) => rule.pattern.test(normalized)).map((rule) => rule.label);
}
function enforcesReadOnlySurface(deniedTools) {
    return deniedTools.some((tool) => MUTATION_TOOL_MARKERS.has(String(tool).toLowerCase().trim()));
}
function allowsEphemeralVerifierIntent(subagentType, text, signals) {
    if (subagentType !== "verifier") {
        return false;
    }
    if (signals.some((label) => label !== "code_edit")) {
        return false;
    }
    return EPHEMERAL_ARTIFACT_HINT_PATTERN.test(text);
}
function collectStrings(value, depth = 0) {
    if (depth > 4) {
        return [];
    }
    if (typeof value === "string") {
        return [value];
    }
    if (Array.isArray(value)) {
        return value.flatMap((item) => collectStrings(item, depth + 1));
    }
    if (value && typeof value === "object") {
        return Object.values(value).flatMap((nested) => collectStrings(nested, depth + 1));
    }
    return [];
}
function suggestAllowedTool(deniedTool, allowedTools) {
    if (!allowedTools.length) {
        return null;
    }
    const replacementMatrix = {
        bash: ["read", "glob", "grep"],
        write: ["edit", "read"],
        edit: ["read", "write"],
        task: ["read", "glob", "grep"],
        webfetch: ["read", "grep"],
        todowrite: ["todoread", "read"],
    };
    const preferred = replacementMatrix[deniedTool] ?? [];
    for (const candidate of preferred) {
        if (allowedTools.includes(candidate)) {
            return candidate;
        }
    }
    return allowedTools[0] ?? null;
}
function compactDecisionText(prompt, description) {
    return [
        `prompt=${prompt.trim() || "(empty)"}`,
        `description=${description.trim() || "(empty)"}`,
    ].join(" ");
}
function buildMutationInstruction() {
    return "Classify this delegation for a read-only subagent. M=mutating work requested, R=read-only-safe, N=unclear.";
}
function buildToolInstruction(denied, allowed) {
    return `Decide if the request implies a denied tool. D=denied tool implied, A=allowed or no issue, N=unclear. Denied=${denied.join(",") || "none"}. Allowed=${allowed.join(",") || "none"}.`;
}
export function createAgentDeniedToolEnforcerHook(options) {
    return {
        id: "agent-denied-tool-enforcer",
        priority: 290,
        events: ["tool.execute.before"],
        async event(type, payload) {
            if (!options.enabled || type !== "tool.execute.before") {
                return;
            }
            const eventPayload = (payload ?? {});
            const tool = String(eventPayload.input?.tool ?? "").toLowerCase().trim();
            if (tool !== "task") {
                return;
            }
            const directory = typeof eventPayload.directory === "string" && eventPayload.directory.trim()
                ? eventPayload.directory
                : options.directory;
            const args = eventPayload.output?.args;
            if (!args || typeof args !== "object") {
                return;
            }
            const originalPrompt = String(args.prompt ?? "");
            const originalDescription = String(args.description ?? "");
            const traceId = resolveDelegationTraceId(args);
            const subagentType = String(args.subagent_type ?? "").toLowerCase().trim();
            if (!subagentType) {
                return;
            }
            const metadata = loadAgentMetadata(directory).get(subagentType);
            const allowed = Array.isArray(metadata?.allowed_tools) ? metadata?.allowed_tools : [];
            const denied = Array.isArray(metadata?.denied_tools) ? metadata?.denied_tools : [];
            if (!denied || denied.length === 0) {
                return;
            }
            const combinedText = collectStrings({
                prompt: originalPrompt,
                description: originalDescription,
            }).join("\n");
            const promptText = originalPrompt;
            const descriptionText = originalDescription;
            const mutatingSignals = detectMutatingIntent(combinedText);
            const readOnlySurface = enforcesReadOnlySurface(denied);
            if (mutatingSignals.length > 0 &&
                readOnlySurface &&
                !allowsEphemeralVerifierIntent(subagentType, combinedText, mutatingSignals)) {
                writeGatewayEventAudit(directory, {
                    hook: "agent-denied-tool-enforcer",
                    stage: "guard",
                    reason_code: "delegation_mutation_intent_blocked",
                    session_id: sessionId(eventPayload),
                    trace_id: traceId,
                    subagent_type: subagentType,
                    mutating_signals: mutatingSignals.join(","),
                });
                throw new Error(`Blocked task delegation for ${subagentType}: prompt requests mutating work (${mutatingSignals.join(", ")}) but this subagent is read-only. Run commit/PR/edit actions directly with the primary agent.`);
            }
            if (options.decisionRuntime &&
                readOnlySurface &&
                mutatingSignals.length === 0 &&
                !allowsEphemeralVerifierIntent(subagentType, combinedText, ["code_edit"])) {
                const mutationDecision = await options.decisionRuntime.decide({
                    hookId: "agent-denied-tool-enforcer",
                    sessionId: sessionId(eventPayload),
                    traceId,
                    templateId: "mutation-safety-v1",
                    instruction: buildMutationInstruction(),
                    context: compactDecisionText(promptText, descriptionText),
                    allowedChars: ["M", "R", "N"],
                    decisionMeaning: {
                        M: "mutating_requested",
                        R: "read_only_safe",
                        N: "unclear",
                    },
                    cacheKey: buildCompactDecisionCacheKey({
                        prefix: "mutation",
                        parts: [subagentType || "none"],
                        text: compactDecisionText(promptText, descriptionText),
                    }),
                });
                if (mutationDecision.accepted && mutationDecision.char === "M") {
                    writeDecisionComparisonAudit({
                        directory,
                        hookId: "agent-denied-tool-enforcer",
                        sessionId: sessionId(eventPayload),
                        traceId,
                        mode: options.decisionRuntime.config.mode,
                        deterministicMeaning: "read_only_safe",
                        aiMeaning: mutationDecision.meaning || "mutating_requested",
                        deterministicValue: "R",
                        aiValue: mutationDecision.char,
                    });
                    writeGatewayEventAudit(directory, {
                        hook: "agent-denied-tool-enforcer",
                        stage: "state",
                        reason_code: "llm_mutation_decision_recorded",
                        session_id: sessionId(eventPayload),
                        trace_id: traceId,
                        subagent_type: subagentType,
                        llm_decision_char: mutationDecision.char,
                        llm_decision_meaning: mutationDecision.meaning,
                        llm_decision_mode: options.decisionRuntime.config.mode,
                    });
                    if (options.decisionRuntime.config.mode === "enforce") {
                        throw new Error(`Blocked task delegation for ${subagentType}: LLM mutation classifier marked the request as mutating for a read-only subagent. Run commit/PR/edit actions directly with the primary agent.`);
                    }
                }
            }
            const violating = denied.filter((deniedTool) => referencesDeniedTool(combinedText, String(deniedTool).toLowerCase().trim()));
            if (violating.length === 0) {
                if (options.decisionRuntime && denied.length > 0) {
                    const toolDecision = await options.decisionRuntime.decide({
                        hookId: "agent-denied-tool-enforcer",
                        sessionId: sessionId(eventPayload),
                        traceId,
                        templateId: "denied-tool-intent-v1",
                        instruction: buildToolInstruction(denied.map((item) => String(item).toLowerCase().trim()), allowed.map((item) => String(item).toLowerCase().trim())),
                        context: compactDecisionText(promptText, descriptionText),
                        allowedChars: ["D", "A", "N"],
                        decisionMeaning: {
                            D: "denied_tool_implied",
                            A: "allowed_or_no_issue",
                            N: "unclear",
                        },
                        cacheKey: buildCompactDecisionCacheKey({
                            prefix: "tool",
                            parts: [subagentType || "none", denied.join(",") || "none"],
                            text: compactDecisionText(promptText, descriptionText),
                        }),
                    });
                    if (toolDecision.accepted && toolDecision.char === "D") {
                        const suggestion = suggestAllowedTool(String(denied[0]), allowed);
                        writeDecisionComparisonAudit({
                            directory,
                            hookId: "agent-denied-tool-enforcer",
                            sessionId: sessionId(eventPayload),
                            traceId,
                            mode: options.decisionRuntime.config.mode,
                            deterministicMeaning: "allowed_or_no_issue",
                            aiMeaning: toolDecision.meaning || "denied_tool_implied",
                            deterministicValue: "A",
                            aiValue: toolDecision.char,
                        });
                        writeGatewayEventAudit(directory, {
                            hook: "agent-denied-tool-enforcer",
                            stage: "state",
                            reason_code: "llm_denied_tool_decision_recorded",
                            session_id: sessionId(eventPayload),
                            trace_id: traceId,
                            subagent_type: subagentType,
                            denied_tools: denied.join(","),
                            llm_decision_char: toolDecision.char,
                            llm_decision_meaning: toolDecision.meaning,
                            llm_decision_mode: options.decisionRuntime.config.mode,
                        });
                        if (options.decisionRuntime.config.mode === "enforce") {
                            throw new Error(`Blocked task delegation for ${subagentType}: LLM tool-surface classifier marked the request as implying denied tooling.${suggestion ? ` Use allowed tool '${suggestion}' instead.` : ""}`);
                        }
                    }
                }
                return;
            }
            const suggestion = suggestAllowedTool(String(violating[0]), allowed);
            writeGatewayEventAudit(directory, {
                hook: "agent-denied-tool-enforcer",
                stage: "guard",
                reason_code: "tool_surface_enforced_runtime",
                session_id: sessionId(eventPayload),
                trace_id: traceId,
                subagent_type: subagentType,
                denied_tools: violating.join(","),
                suggested_tool: suggestion ?? undefined,
            });
            throw new Error(`Blocked task delegation for ${subagentType}: prompt requests denied tools (${violating.join(", ")}).${suggestion ? ` Use allowed tool '${suggestion}' instead.` : ""} Remove forbidden tool instructions and retry.`);
        },
    };
}
