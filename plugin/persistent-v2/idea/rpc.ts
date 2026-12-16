import { Rpc } from "@opencode/plugin/rpc"
import { pageSize, statuses } from "./tasks.ts"

const time = { type: ["number", "null"] } as const
const count = { type: "integer", minimum: 0 } as const
const counts = {
  type: "object",
  properties: { doing: count, "not-started": count, done: count, blocked: count, failed: count, canceled: count },
  required: ["doing", "not-started", "done", "blocked", "failed", "canceled"],
  additionalProperties: false,
} as const
const sessionID = { type: "string", maxLength: 160 } as const
const row = {
  type: "object",
  properties: {
    id: { type: "string" }, title: { type: "string" }, description: { type: "string" },
    status: { type: "string" }, priority: { type: "string" }, handoff: { type: "string" },
    opened: time, started: time, closed: time,
  },
  required: ["id", "title", "description", "status", "priority", "opened", "started", "closed"],
  additionalProperties: false,
} as const

export const Ideas = Rpc.define({
  id: "my-opencode-idea",
  methods: {
    overview: {
      input: { type: "object", properties: { sessionID }, required: ["sessionID"], additionalProperties: false },
      output: {
        type: "object",
        properties: {
          tasks: counts, ideas: counts, processing: count, retry: count,
          error: { type: "string" }, unconfigured: { type: "boolean" },
        },
        required: ["processing", "retry"],
        additionalProperties: false,
      },
    },
    tasks: {
      input: {
        type: "object",
        properties: {
          sessionID,
          ideas: { type: "string", enum: ["repo", "pending"] },
          offset: { type: "integer", minimum: 0, maximum: 2147483647 },
          status: { type: "string", enum: [...statuses, "log"] },
          session: { type: "string", maxLength: 160 },
          priority: { type: "string", enum: ["P0", "P1", "P2", "P3"] },
          scope: { type: "string", maxLength: 200 },
          find: { type: "string", maxLength: 120 },
        },
        required: ["sessionID", "offset", "status"],
        additionalProperties: false,
      },
      output: {
        type: "object",
        properties: {
          scope: { type: "string" }, rows: { type: "array", items: row, maxItems: pageSize }, more: { type: "boolean" },
          intake: {
            type: "array", maxItems: 12,
            items: {
              type: "object", properties: { ref: { type: "string" }, processing: { type: "boolean" } },
              required: ["ref", "processing"], additionalProperties: false,
            },
          },
          error: { type: "string" }, log: { type: "string" },
        },
        additionalProperties: false,
      },
    },
  },
  events: {
    notice: {
      schema: {
        type: "object",
        properties: {
          sessionID: { type: "string" },
          message: { type: "string" },
          error: { type: "boolean" },
          pending: { type: "boolean" },
        },
        required: ["sessionID", "message", "error"],
        additionalProperties: false,
      },
    },
  },
})
