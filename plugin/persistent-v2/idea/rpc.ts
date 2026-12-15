import { Rpc } from "@opencode/plugin/rpc"

export const Ideas = Rpc.define({
  id: "my-opencode-idea",
  methods: {},
  events: {
    notice: {
      schema: {
        type: "object",
        properties: {
          sessionID: { type: "string" },
          message: { type: "string" },
          error: { type: "boolean" },
        },
        required: ["sessionID", "message", "error"],
        additionalProperties: false,
      },
    },
  },
})
