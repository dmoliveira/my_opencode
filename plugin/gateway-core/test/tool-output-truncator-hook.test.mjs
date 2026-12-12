import assert from "node:assert/strict"
import { mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import test from "node:test"

import GatewayCorePlugin from "../dist/index.js"
import { createToolOutputTruncatorHook } from "../dist/hooks/tool-output-truncator/index.js"

test("tool-output-truncator hook truncates configured tool output", async () => {
  const directory = mkdtempSync(join(tmpdir(), "gateway-truncator-hook-"))
  try {
    const hook = createToolOutputTruncatorHook({
      directory,
      enabled: true,
      maxChars: 500,
      maxLines: 20,
      tools: ["bash"],
    })
    const output = {
      output: Array.from({ length: 25 }, (_, idx) => `line-${idx + 1}`).join("\n"),
    }

    await hook.event("tool.execute.after", {
      input: {
        tool: "bash",
        sessionID: "session-1",
      },
      output,
      directory,
    })

    assert.equal(output.output.split("\n").length, 20)
    assert.match(output.output, /^line-1\n/)
    assert.match(output.output, /output omitted/)
    assert.match(output.output, /line-25$/)
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
})

test("shell previews retain the failure and redact before cutting a token", async () => {
  const directory = mkdtempSync(join(tmpdir(), "gateway-safe-preview-"))
  try {
    const plugin = GatewayCorePlugin({
      directory,
      config: {
        hooks: { order: ["tool-output-truncator", "secret-leak-guard"] },
        toolOutputTruncator: { maxChars: 220, maxLines: 20, tools: ["bash"] },
        secretLeakGuard: { enabled: true, patterns: ["probe-[a-z]{60}"] },
      },
    })
    const output = { output: "start " + ".".repeat(80) + "probe-" + "x".repeat(60) + ".".repeat(400) + "FAIL: expected 12" }
    await plugin["tool.execute.after"]({ tool: "bash", sessionID: "shell" }, output)
    assert.ok(output.output.length <= 220)
    assert.doesNotMatch(output.output, /probe-/)
    assert.match(output.output, /FAIL: expected 12$/)
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
})

test("tool-output-truncator ignores unsupported tool names", async () => {
  const directory = mkdtempSync(join(tmpdir(), "gateway-truncator-hook-"))
  try {
    const hook = createToolOutputTruncatorHook({
      directory,
      enabled: true,
      maxChars: 20,
      maxLines: 2,
      tools: ["bash"],
    })
    const output = {
      output: "line-1\nline-2\nline-3",
    }

    await hook.event("tool.execute.after", {
      input: {
        tool: "read",
        sessionID: "session-1",
      },
      output,
      directory,
    })

    assert.equal(output.output, "line-1\nline-2\nline-3")
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
})

test("gateway plugin dispatches tool.execute.after to truncator hook", async () => {
  const directory = mkdtempSync(join(tmpdir(), "gateway-truncator-plugin-"))
  try {
    const plugin = GatewayCorePlugin({
      directory,
      config: {
        hooks: {
          enabled: true,
          order: ["tool-output-truncator"],
          disabled: ["global-process-pressure"],
        },
        autopilotLoop: {
          enabled: false,
          maxIterations: 0,
          completionMode: "promise",
          completionPromise: "DONE",
          orphanMaxAgeHours: 12,
        },
        toolOutputTruncator: {
          enabled: true,
          maxChars: 500,
          maxLines: 20,
          tools: ["bash"],
        },
      },
    })

    const output = {
      output: Array.from({ length: 25 }, (_, idx) => `line-${idx + 1}`).join("\n"),
    }
    await plugin["tool.execute.after"]({ tool: "bash", sessionID: "s-1" }, output)
    assert.equal(output.output.split("\n").length, 20)
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
})

test("tool-output-truncator truncates structured stdout payloads in place", async () => {
  const directory = mkdtempSync(join(tmpdir(), "gateway-truncator-hook-"))
  try {
    const hook = createToolOutputTruncatorHook({
      directory,
      enabled: true,
      maxChars: 500,
      maxLines: 20,
      tools: ["bash"],
    })
    const output = {
      output: {
        stdout: Array.from({ length: 25 }, (_, idx) => `line-${idx + 1}`).join("\n"),
        stderr: "warning text",
      },
    }
    await hook.event("tool.execute.after", {
      input: { tool: "bash", sessionID: "session-structured" },
      output,
      directory,
    })
    assert.equal(String(output.output.stdout).split("\n").length, 20)
    assert.equal(String(output.output.stderr), "warning text")
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
})
