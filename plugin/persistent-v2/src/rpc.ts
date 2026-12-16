import { Rpc } from "@opencode/plugin/rpc"
import { accessModes } from "./permissions.ts"

const session = {
  type: "object",
  properties: { sessionID: { type: "string", maxLength: 160 } },
  required: ["sessionID"],
  additionalProperties: false,
} as const

const access = { type: "string", enum: Object.keys(accessModes) } as const
const global = { type: "boolean" } as const

const timing = {
  mode: { type: "string", enum: ["goal", "continuous", "monitor"] },
  interval: { type: "number" },
  preset: { type: "string" },
  deadline: { type: "number" },
  wake: { type: "number" },
  iteration: { type: "number" },
  milestones: { type: "number" },
  lastActivity: { type: "number" },
  activity: { type: "string" },
} as const

// Commands own all actions. The display API exposes no prompts or permission rules.
export const Persistent = Rpc.define({
  id: "my-opencode-persistent",
  methods: {
    status: {
      input: session,
      output: {
        type: "object",
        properties: {
          state: { type: "string", enum: ["off", "active", "paused", "resting"] },
          access,
          globalAccess: access,
          ...timing,
        },
        required: ["state"],
        additionalProperties: false,
      },
    },
    list: {
      input: { type: "object", additionalProperties: false },
      output: {
        type: "array",
        items: {
          type: "object",
          properties: {
            ...session.properties,
            ...timing,
            state: { type: "string", enum: ["active", "paused", "resting"] },
          },
          required: ["sessionID", "state", "preset", "deadline"],
          additionalProperties: false,
        },
      },
    },
  },
  events: {
    changed: { schema: { ...session, properties: { ...session.properties, global } } },
    permissions: {
      schema: {
        type: "object",
        properties: { ...session.properties, mode: access, globalAccess: access, global, open: { type: "boolean" } },
        required: ["sessionID", "mode", "open"],
        additionalProperties: false,
      },
    },
    notice: {
      schema: {
        type: "object",
        properties: {
          sessionID: { type: "string" },
          message: { type: "string" },
          menu: { type: "string", enum: ["off", "active", "paused", "resting", "list"] },
          deadline: timing.deadline,
          wake: timing.wake,
        },
        required: ["sessionID", "message"],
        additionalProperties: false,
      },
    },
  },
})
