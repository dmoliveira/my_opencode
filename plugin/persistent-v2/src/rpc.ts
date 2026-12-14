import { Rpc } from "@opencode/plugin/rpc"

const session = {
  type: "object",
  properties: { sessionID: { type: "string", maxLength: 160 } },
  required: ["sessionID"],
  additionalProperties: false,
} as const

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

// Only timing and progress metadata cross the display API. Commands own all actions.
export const Persistent = Rpc.define({
  id: "my-opencode-persistent",
  methods: {
    status: {
      input: session,
      output: {
        type: "object",
        properties: {
          state: { type: "string", enum: ["off", "active", "paused", "resting"] },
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
    changed: { schema: session },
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
