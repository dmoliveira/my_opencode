import { expect, test } from "bun:test"
import { installUltra } from "../src/ultra.ts"

const driver = "@opencode/ai/providers/openai/responses"
const primary = { providerID: "openai", id: "gpt-6.3-astra", variant: "ultra" }
const preset = id => ({ id, settings: { reasoningEffort: id, include: ["reasoning.encrypted_content"] } })
const chat = (id, overrides) => ({
  providerID: "openai", modelID: id, id, enabled: true, status: "active", capabilities: { tools: true },
  variants: [preset("xhigh"), preset("max")], ...overrides,
})

async function fixture(rows) {
  let rebuild, context
  const session = { model: primary }
  await installUltra({
    model: {
      transform: fn => { rebuild = () => fn({
        provider: new Map([["openai", { provider: { package: driver } }]]),
        list: provider => rows.filter(m => m.providerID === provider),
        update: (provider, id, update) => update(rows.find(m => m.providerID === provider && m.id === id)),
      }) },
      list: async () => ({ data: rows.map(row => ({ package: driver, ...row })) }),
    },
    session: {
      hook: (name, fn, scope) => {
        expect([name, scope.providerID]).toEqual(["context", "openai"])
        context = fn
      },
      get: async () => session,
    },
  })
  rebuild()
  return {
    session, rebuild,
    async instructions(overrides) {
      const system = []
      await context({ sessionID: "test", agent: "build", model: primary, tools: { subagent: {} }, system, ...overrides })
      return system.map(part => part.text).join("\n")
    },
  }
}

test("Ultra uses the advertised model's preset without replacing a speed tier or ordinary variants", async () => {
  const models = ["gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6.1-sol",
    "gpt-6-astra", "gpt-6-sol"].map(id => chat(id))
  const fast = chat("gpt-6.2-astra-ultrafast", { modelID: "gpt-6.2-astra", settings: { serviceTier: "ultrafast" } })
  await fixture([...models, fast])
  for (const model of [...models, fast]) {
    const effort = model.id === "gpt-6-sol" ? "max" : "xhigh"
    expect(model.variants).toEqual([preset("xhigh"), preset("max"), { ...preset(effort), id: "ultra" }])
  }
  expect(fast.settings.serviceTier).toBe("ultrafast")
})

test("Skip unavailable, unrelated and custom catalog entries, even with similar names", async () => {
  const rows = [
    chat("gpt-6-luna"), chat("gpt-5.6-sol"), chat("gpt-6.3-astra-pro", { modelID: primary.id }),
    chat(primary.id, { providerID: "github-copilot" }), chat("gpt-6-astra", { enabled: false }),
    chat("gpt-6.2-sol", { status: "deprecated" }), chat("gpt-6-sol", { variants: [preset("xhigh")] }),
    chat("gpt-6.1-sol", { package: "other" }), chat("gpt-6.1-terra", { capabilities: { tools: false } }),
    chat("gpt-6.2-astra", { variants: [{ id: "xhigh", settings: { reasoningEffort: "low" } }] }),
    chat(primary.id, { variants: [preset("xhigh"), { id: "ultra", settings: { reasoningEffort: "high" } }] }),
  ]
  const before = structuredClone(rows)
  const { instructions } = await fixture(rows)
  expect(rows).toEqual(before)
  expect(await instructions()).toBe("")
})

test("Only an opted-in parent Build session with the subagent tool receives parallel guidance", async () => {
  const rows = [chat(primary.id)]
  const { instructions, session, rebuild } = await fixture(rows)
  expect(await instructions()).toContain("in parallel")
  expect(await instructions({ agent: "plan" })).toBe("")
  expect(await instructions({ tools: {} })).toBe("")
  expect(await instructions({ model: { ...primary, variant: "max" } })).toBe("")
  session.parentID = "parent"
  expect(await instructions()).toBe("")
  delete session.parentID
  session.model = { ...primary, variant: "max" }
  expect(await instructions()).toBe("")
  session.model = primary
  // A later project transform can replace the registered preset.
  rows[0].variants[2].settings.reasoningEffort = "low"
  expect(await instructions()).toBe("")
  expect(rows[0].variants[0].settings.reasoningEffort).toBe("xhigh")
  rows[0].variants[2] = { ...preset("xhigh"), id: "ultra" }
  rebuild()
  expect(await instructions()).toBe("")
})
