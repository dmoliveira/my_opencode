import assert from "node:assert/strict"
import { existsSync, mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import test from "node:test"

import GatewayCorePlugin from "../dist/index.js"

const config = { hooks: { order: ["autopilot-loop", "context-injector"] } }

test("default gateway leaves prompts alone, redacts output and never continues idle sessions", async () => {
  const directory = mkdtempSync(join(tmpdir(), "gateway-direct-"))
  const sessionID = "session-quiet"
  const calls = []
  const client = { session: {
    async messages() { calls.push("messages"); return { data: [] } },
    async promptAsync() { calls.push("prompt") },
  } }
  try {
    const plugin = GatewayCorePlugin({ directory, client })
    const text = "<auto-slash-command>/doctor</auto-slash-command>"
    const parts = [{ type: "text", text }]
    await plugin["chat.message"]({ sessionID }, { parts })
    await plugin["command.execute.before"]({ command: "autopilot-go", arguments: "--goal test", sessionID }, { parts })
    const output = { messages: [{ info: { role: "user", id: "m", sessionID }, parts }] }
    await plugin["experimental.chat.messages.transform"]({ sessionID }, output)
    assert.deepEqual(output.messages[0].parts, [{ type: "text", text }])
    const system = { system: ["base"] }
    await plugin["experimental.chat.system.transform"]({ sessionID }, system)
    assert.deepEqual(system.system, ["base"])
    const result = { output: "example ghp_012345678901234567890123456789" }
    await plugin["tool.execute.after"]({ tool: "read", sessionID }, result)
    assert.doesNotMatch(result.output, /ghp_/)
    await plugin.event({ event: { type: "session.idle", properties: { sessionID } } })
    assert.deepEqual(calls, [])
    assert.equal(existsSync(join(directory, ".opencode")), false)
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
})

function assertTailText(parts, expected) {
  assert.match(String(parts.at(-1)?.text), new RegExp(`${expected.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`))
}

test("integration: tool command registers collector context then transform injects synthetic part", async () => {
  const directory = mkdtempSync(join(tmpdir(), "gateway-integration-flow-"))
  try {
    const plugin = GatewayCorePlugin({ directory, config })
    const sessionID = "session-integration-tool"

    await plugin["tool.execute.before"](
      { tool: "command", sessionID },
      {
        args: {
          command:
            'python3 "$HOME/.config/opencode/my_opencode/scripts/autopilot_command.py" go --goal "ship integration" --json',
        },
      }
    )

    const output = {
      messages: [{ info: { role: "user", id: "m1", sessionID }, parts: [{ type: "text", text: "Continue task" }] }],
    }
    await plugin["experimental.chat.messages.transform"]({ sessionID }, output)

    const parts = output.messages[0]?.parts ?? []
    assert.equal(parts[0]?.synthetic, true)
    assert.match(String(parts[0]?.text), /Autopilot objective activated\./)
    assertTailText(parts, "Continue task")
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
})

test("integration: command.execute.before path registers collector context then transform injects", async () => {
  const directory = mkdtempSync(join(tmpdir(), "gateway-integration-flow-"))
  try {
    const plugin = GatewayCorePlugin({ directory, config })
    const sessionID = "session-integration-command"

    await plugin["command.execute.before"](
      {
        command: "autopilot-go",
        arguments: '--goal "ship command flow"',
        sessionID,
      },
      {}
    )

    const output = {
      messages: [{ info: { role: "user", id: "m1", sessionID }, parts: [{ type: "text", text: "Continue command flow" }] }],
    }
    await plugin["experimental.chat.messages.transform"]({ sessionID }, output)

    const parts = output.messages[0]?.parts ?? []
    assert.equal(parts[0]?.synthetic, true)
    assert.match(String(parts[0]?.text), /ship command flow/)
    assertTailText(parts, "Continue command flow")
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
})

test("integration: non-start command does not register collector context for transform", async () => {
  const directory = mkdtempSync(join(tmpdir(), "gateway-integration-flow-"))
  try {
    const plugin = GatewayCorePlugin({ directory, config })
    const sessionID = "session-integration-negative"

    await plugin["tool.execute.before"](
      { tool: "slashcommand", sessionID },
      { args: { command: "/autopilot status --json" } }
    )

    const output = {
      messages: [{ info: { role: "user", id: "m1", sessionID }, parts: [{ type: "text", text: "Status check" }] }],
    }
    await plugin["experimental.chat.messages.transform"]({ sessionID }, output)

    const parts = output.messages[0]?.parts ?? []
    assert.equal(parts[0]?.synthetic, undefined)
    assertTailText(parts, "Status check")
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
})

test("integration: transform consumes collector context only once", async () => {
  const directory = mkdtempSync(join(tmpdir(), "gateway-integration-flow-"))
  try {
    const plugin = GatewayCorePlugin({ directory, config })
    const sessionID = "session-integration-consume"

    await plugin["command.execute.before"](
      {
        command: "autopilot-go",
        arguments: '--goal "consume once"',
        sessionID,
      },
      {}
    )

    const first = {
      messages: [{ info: { role: "user", id: "m1", sessionID }, parts: [{ type: "text", text: "First" }] }],
    }
    await plugin["experimental.chat.messages.transform"]({ sessionID }, first)
    assert.equal(first.messages[0]?.parts?.[0]?.synthetic, true)

    const second = {
      messages: [{ info: { role: "user", id: "m2", sessionID }, parts: [{ type: "text", text: "Second" }] }],
    }
    await plugin["experimental.chat.messages.transform"]({ sessionID }, second)

    assert.equal(second.messages[0]?.parts?.[0]?.synthetic, undefined)
    assertTailText(second.messages[0]?.parts ?? [], "Second")
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
})
