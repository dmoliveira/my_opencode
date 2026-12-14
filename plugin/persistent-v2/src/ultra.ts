import { Model, type Plugin } from "@opencode/plugin"
import { isDeepStrictEqual } from "node:util"

// Codex 0.177.4 `debug models`: visible Ultra presets and their
// multi_agent_reasoning_effort. GPT-6 Sol has no override, so Codex uses max.
const efforts = new Map([
  ["gpt-6.3-astra", "xhigh"],
  ["gpt-6.2-astra", "xhigh"],
  ["gpt-6.2-sol", "xhigh"],
  ["gpt-6.1-terra", "xhigh"],
  ["gpt-6.1-sol", "xhigh"],
  ["gpt-6-astra", "xhigh"],
  ["gpt-6-sol", "max"],
])

const guidance = "Ultra: if permitted, delegate substantial independent work in parallel (fewest useful workers, " +
  "up to 8). Follow project pane and tracking rules. Separate writer worktrees; no nested delegation. " +
  "Verify and integrate results."

type CatalogEntry = Awaited<ReturnType<Plugin.Context["model"]["list"]>>["data"][number]

function ultraEffort(model: Model.Info | CatalogEntry, driver?: string) {
  if (!model.enabled || model.status !== "active" || !model.capabilities.tools ||
      (model.type && model.type !== "chat")) return
  if ((model.package ?? driver) !== "@opencode/ai/providers/openai/responses") return
  if (!["", "-fast", "-ultrafast"].some(suffix => model.id === model.modelID + suffix)) return
  return efforts.get(model.modelID)
}

export async function installUltra(ctx: Plugin.Context) {
  const managed = new Map<string, Model.Variant>()
  await ctx.model.transform(editor => {
    managed.clear()
    const driver = editor.provider.get("openai")?.provider.package
    for (const model of editor.list("openai")) {
      const effort = ultraEffort(model, driver)
      if (!effort || model.variants.some(v => v.id === "ultra")) continue
      // Reuse the provider's complete preset, including reasoning summary and
      // encrypted reasoning settings. "ultra" is never a wire effort.
      const preset = model.variants.find(v => v.id === effort && v.settings?.reasoningEffort === effort)
      if (!preset) continue
      const ultra = { ...preset, id: Model.VariantID.make("ultra") }
      editor.update("openai", model.id, target => { target.variants.push(structuredClone(ultra)) })
      managed.set(model.id, ultra)
    }
  })

  await ctx.session.hook("context", async ({ sessionID, agent, model, tools, system }) => {
    if (agent !== "build" || model.variant !== "ultra" || !managed.has(model.id) || !tools.subagent) return
    // A child may inherit the variant. A project may also replace it after
    // model transforms run. Check the session and the final catalog together.
    const request = { signal: AbortSignal.timeout(2000) }
    const selected = await Promise.all([
      ctx.session.get({ sessionID }, request),
      ctx.model.list({}, request),
    ]).catch(() => undefined)
    if (!selected) return
    const [session, catalog] = selected
    if (session.parentID || session.model?.providerID !== "openai" ||
        session.model.id !== model.id || session.model.variant !== "ultra") return
    const entry = catalog.data.find(m => m.providerID === "openai" && m.id === model.id)
    if (!entry || !ultraEffort(entry)) return
    const variant = entry.variants.find(v => v.id === "ultra")
    if (!variant || !isDeepStrictEqual(variant, managed.get(model.id))) return
    system.push({ type: "text", text: guidance })
  }, { providerID: "openai" })
}
