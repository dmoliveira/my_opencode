import { Plugin } from "@opencode/plugin/tui"
import { Ideas } from "./rpc.ts"

export default Plugin.define({
  id: "my-opencode-idea-tui",
  setup(ctx) {
    return ctx.client.rpc(Ideas).events.on("notice", ({ data }) => {
      const { sessionID, message, error } = data
      if (typeof sessionID !== "string" || typeof message !== "string") return
      ctx.ui.toast.show({
        sessionID, title: "Ideas · Codememory", message,
        variant: error ? "error" : "info", duration: error ? 9000 : 5000,
      })
    })
  },
})
