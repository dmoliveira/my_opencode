import { writeGatewayEventAudit } from "../../audit/event-audit.js"
import type { GatewayHook } from "../registry.js"
import { inspectToolAfterOutputText, writeToolAfterOutputText } from "../shared/tool-after-output.js"

// Declares post-tool payload shape for truncation hook.
interface ToolAfterPayload {
  input?: {
    tool?: string
    sessionID?: string
    sessionId?: string
  }
  output?: {
    output?: unknown
  }
  properties?: {
    tool?: string
  }
  directory?: string
}

// Truncates text by max lines and max chars.
function truncateText(text: string, maxChars: number, maxLines: number, keepTail: boolean): {
  text: string
  lineTruncated: boolean
  charTruncated: boolean
} {
  const charTruncated = text.length > maxChars
  const lines = text.slice(0, maxChars).split(/\r?\n/, maxLines + 1)
  const lineTruncated = lines.length > maxLines
  if (keepTail && (charTruncated || lineTruncated)) {
    // Shell failures usually end with the actionable diagnostic or test summary.
    const marker = "\n… output omitted …\n"
    const headLines = Math.floor((maxLines - 1) / 2)
    const headChars = Math.floor((maxChars - marker.length) / 2)
    const head = lines.slice(0, headLines).join("\n").slice(0, headChars)
    const tail = text.slice(-(maxChars - marker.length - head.length))
      .split(/\r?\n/).slice(-(maxLines - headLines - 1)).join("\n")
    return { text: head + marker + tail, lineTruncated, charTruncated }
  }
  return {
    text: lines.slice(0, maxLines).join("\n"),
    lineTruncated,
    charTruncated,
  }
}

// Resolves tool label from post-tool payload variants.
function resolveTool(payload: ToolAfterPayload): string {
  const candidates = [payload.input?.tool, payload.properties?.tool]
  for (const value of candidates) {
    if (typeof value === "string" && value.trim()) {
      return value.trim()
    }
  }
  return ""
}

// Creates tool output truncation hook for context-pressure safety.
export function createToolOutputTruncatorHook(options: {
  directory: string
  enabled: boolean
  maxChars: number
  maxLines: number
  tools: string[]
}): GatewayHook {
  const configuredTools = new Set(options.tools)
  const maxChars = options.maxChars >= 200 ? options.maxChars : 12000
  const maxLines = options.maxLines >= 20 ? options.maxLines : 220
  return {
    id: "tool-output-truncator",
    priority: 250,
    events: ["tool.execute.after"],
    async event(type: string, payload: unknown): Promise<void> {
      if (type !== "tool.execute.after") {
        return
      }
      if (!options.enabled) {
        return
      }
      const eventPayload = (payload ?? {}) as ToolAfterPayload
      const directory =
        typeof eventPayload.directory === "string" && eventPayload.directory.trim()
          ? eventPayload.directory
          : options.directory
      const tool = resolveTool(eventPayload)
      if (!tool || !configuredTools.has(tool)) {
        return
      }
      const { text: raw, channel } = inspectToolAfterOutputText(eventPayload.output?.output)
      if (!raw) {
        writeGatewayEventAudit(directory, {
          hook: "tool-output-truncator",
          stage: "skip",
          reason_code: "output_not_text",
          tool,
        })
        return
      }
      const truncated = truncateText(raw, maxChars, maxLines, /^(bash|shell)$/i.test(tool))
      if (!truncated.lineTruncated && !truncated.charTruncated) {
        return
      }
      if (!writeToolAfterOutputText(eventPayload.output?.output, truncated.text, channel) && eventPayload.output) {
        eventPayload.output.output = truncated.text
      }
      writeGatewayEventAudit(directory, {
        hook: "tool-output-truncator",
        stage: "state",
        reason_code: "tool_output_truncated",
        tool,
        output_chars_before: raw.length,
        output_chars_after: truncated.text.length,
        line_truncated: truncated.lineTruncated,
        char_truncated: truncated.charTruncated,
      })
    },
  }
}
