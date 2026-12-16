import { afterEach, expect, test } from "bun:test"
import { chmodSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import {
  DashboardProviderError,
  readDashboardSnapshot,
  type DashboardProviderErrorKind,
} from "../src/provider.ts"

type FakeResponses = {
  current?: Record<string, unknown>
  epics?: Record<string, Record<string, unknown>>
  next?: Record<string, unknown>
  behavior?: "normal" | "hang-next" | "hang-epic" | "large-next" | "large-stderr-next" | "fail-next"
}

const roots: string[] = []

afterEach(() => {
  for (const root of roots.splice(0)) rmSync(root, { recursive: true, force: true })
})

function fakeOc(root: string, responses: FakeResponses): { executable: string; callsFile: string } {
  const executable = join(root, "fake oc")
  const callsFile = join(root, "arguments.jsonl")
  const source = `#!/usr/bin/env node
const fs = require("node:fs")
const callsFile = ${JSON.stringify(callsFile)}
const fixture = JSON.parse(${JSON.stringify(JSON.stringify(responses))})
const args = process.argv.slice(2)
fs.appendFileSync(callsFile, JSON.stringify(args) + "\\n")
const command = args[0] === "--config" ? args.slice(2) : args
if ((fixture.behavior === "hang-next" && command[0] === "next") ||
    (fixture.behavior === "hang-epic" && command.includes("blocked"))) {
  setInterval(() => {}, 1000)
} else if (fixture.behavior === "large-next" && command[0] === "next") {
  process.stdout.write("x".repeat(65537))
} else if (fixture.behavior === "large-stderr-next" && command[0] === "next") {
  process.stderr.write("x".repeat(4097))
} else if (fixture.behavior === "fail-next" && command[0] === "next") {
  process.stderr.write("private diagnostic")
  process.exitCode = 3
} else if (command[0] === "current") {
  process.stdout.write(JSON.stringify(fixture.current))
} else if (command[0] === "list" && command[1] === "epic") {
  const statusIndex = command.indexOf("--status")
  const status = command[statusIndex + 1]
  process.stdout.write(JSON.stringify(fixture.epics?.[status]))
} else if (command[0] === "next") {
  process.stdout.write(JSON.stringify(fixture.next))
} else {
  process.stderr.write("unexpected fake command")
  process.exitCode = 9
}
`
  writeFileSync(executable, source, { mode: 0o700 })
  chmodSync(executable, 0o700)
  return { executable, callsFile }
}

function createRoot(): string {
  const root = mkdtempSync(join(tmpdir(), "codememory-provider-"))
  roots.push(root)
  return root
}

function listResponse(
  scope: string,
  items: Array<{ id: string; display: string; kind: string }>,
): Record<string, unknown> {
  return { type: "list_result", entity_type: "epic", scope_key: scope, items }
}

function nextResponse(
  scope: string,
  topTask: Record<string, unknown> | null,
  queuePreview: Array<Record<string, unknown>> = [],
): Record<string, unknown> {
  return {
    type: "next_action",
    scope_key: scope,
    top_task: topTask,
    queue_preview: queuePreview,
  }
}

function task(
  id: string,
  ready: boolean,
  extra: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    id,
    title: `Task ${id}`,
    status: ready ? "not-started" : "doing",
    priority: "P2",
    ready,
    ...extra,
  }
}

function standardResponses(scope: string): FakeResponses {
  return {
    current: { type: "current_context", scope_key: scope },
    epics: {
      "not-started": listResponse(scope, [
        { id: "epic_1", display: "New  epic\twith whitespace", kind: "feature" },
      ]),
      doing: listResponse(scope, [
        { id: "epic_2", display: "Current epic", kind: "improvement" },
      ]),
      "in-progress": listResponse(scope, []),
      blocked: listResponse(scope, []),
    },
    next: nextResponse(
      scope,
      task("task_claimed", false, { why_not_ready: "already claimed" }),
      [task("task_ready", true, { epic_id: "epic_1", epic_title: "New epic" })],
    ),
  }
}

function readCalls(callsFile: string): string[][] {
  return readFileSync(callsFile, "utf8")
    .trim()
    .split("\n")
    .filter(Boolean)
    .map((line) => JSON.parse(line) as string[])
}

async function expectProviderError(
  promise: Promise<unknown>,
  kind: DashboardProviderErrorKind,
): Promise<DashboardProviderError> {
  try {
    await promise
  } catch (error) {
    expect(error).toBeInstanceOf(DashboardProviderError)
    expect((error as DashboardProviderError).kind).toBe(kind)
    return error as DashboardProviderError
  }
  throw new Error(`expected provider error: ${kind}`)
}

test("normalizes bounded read-only epic and next-task responses", async () => {
  const root = createRoot()
  const scope = "org/repo;touch"
  const configPath = join(root, "config with spaces.yaml")
  const fake = fakeOc(root, standardResponses(scope))

  const snapshot = await readDashboardSnapshot({
    cwd: root,
    ocPath: fake.executable,
    configPath,
    scope,
  })

  expect(snapshot.version).toBe(1)
  expect(snapshot.scope).toBe(scope)
  expect(Number.isNaN(Date.parse(snapshot.generatedAt))).toBe(false)
  expect(snapshot.epics).toEqual([
    { id: "epic_1", title: "New epic with whitespace", status: "not-started", kind: "feature" },
    { id: "epic_2", title: "Current epic", status: "doing", kind: "improvement" },
  ])
  expect(snapshot.nextTask).toEqual({
    id: "task_ready",
    title: "Task task_ready",
    status: "not-started",
    priority: "P2",
    ready: true,
    epicId: "epic_1",
    epicTitle: "New epic",
  })

  const calls = readCalls(fake.callsFile)
  expect(calls).toHaveLength(5)
  expect(calls.every((args) => args[0] === "--config" && args[1] === configPath)).toBe(true)
  expect(calls.some((args) => args.includes("current"))).toBe(false)
  expect(calls.every((args) => !["add", "done", "cancel", "transition", "link"].includes(args[2] ?? args[0]!))).toBe(true)
  const commands = calls.map((args) => args.slice(2))
  const queriedStatuses = commands
    .filter((args) => args[0] === "list")
    .map((args) => args[5])
    .sort()
  expect(queriedStatuses).toEqual(["blocked", "doing", "in-progress", "not-started"])
  expect(commands.find((args) => args[0] === "next")).toEqual([
    "next",
    "--scope",
    scope,
    "--limit",
    "5",
    "--format",
    "json",
  ])
  for (const command of commands) {
    expect(command).toContain("--scope")
    expect(command[command.indexOf("--scope") + 1]).toBe(scope)
  }
})

test("deduplicates epics returned by multiple status queries", async () => {
  const root = createRoot()
  const responses = standardResponses("org/repo")
  responses.epics!.doing = listResponse("org/repo", [
    { id: "epic_1", display: "Epic after a status change", kind: "feature" },
    { id: "epic_2", display: "Current epic", kind: "improvement" },
  ])
  const fake = fakeOc(root, responses)

  const snapshot = await readDashboardSnapshot({
    cwd: root,
    ocPath: fake.executable,
    scope: "org/repo",
  })

  expect(snapshot.epics).toEqual([
    { id: "epic_1", title: "New epic with whitespace", status: "not-started", kind: "feature" },
    { id: "epic_2", title: "Current epic", status: "doing", kind: "improvement" },
  ])
})

test("discovers scope from current context before issuing scoped reads", async () => {
  const root = createRoot()
  const configPath = join(root, "codememory.sqlite.yaml")
  const fake = fakeOc(root, standardResponses("org/repo"))

  const snapshot = await readDashboardSnapshot({
    cwd: root,
    ocPath: fake.executable,
    configPath,
  })

  expect(snapshot.scope).toBe("org/repo")
  const calls = readCalls(fake.callsFile)
  expect(calls.every((args) => args[0] === "--config" && args[1] === configPath)).toBe(true)
  const commands = calls.map((args) => args.slice(2))
  expect(commands[0]).toEqual(["current", "--format", "json"])
  expect(commands.slice(1)).toHaveLength(5)
  expect(commands.slice(1).every((args) => args.includes("org/repo"))).toBe(true)
})

test("uses the blocked top task when no preview task is ready", async () => {
  const root = createRoot()
  const scope = "org/repo"
  const responses = standardResponses(scope)
  responses.next = nextResponse(
    scope,
    task("task_blocked", false, { why_not_ready: "dependency is open" }),
    [task("task_later", false)],
  )
  const fake = fakeOc(root, responses)

  const snapshot = await readDashboardSnapshot({
    cwd: root,
    ocPath: fake.executable,
    scope,
  })

  expect(snapshot.nextTask?.id).toBe("task_blocked")
  expect(snapshot.nextTask?.ready).toBe(false)
  expect(snapshot.nextTask?.reason).toBe("dependency is open")
})

test("fails closed on a response from a different scope", async () => {
  const root = createRoot()
  const fake = fakeOc(root, standardResponses("other/repo"))

  await expectProviderError(
    readDashboardSnapshot({ cwd: root, ocPath: fake.executable, scope: "org/repo" }),
    "invalid-response",
  )
})

test("rejects a wrong-scope epic before a stalled next query times out", async () => {
  const root = createRoot()
  const responses = standardResponses("org/repo")
  responses.behavior = "hang-next"
  responses.epics!.doing = listResponse("other/repo", [])
  const fake = fakeOc(root, responses)

  await expectProviderError(
    readDashboardSnapshot({ cwd: root, ocPath: fake.executable, scope: "org/repo" }),
    "invalid-response",
  )
})

test("rejects a malformed task before a stalled epic query times out", async () => {
  const root = createRoot()
  const responses = standardResponses("org/repo")
  responses.behavior = "hang-epic"
  responses.next = nextResponse("org/repo", { ready: true })
  const fake = fakeOc(root, responses)

  await expectProviderError(
    readDashboardSnapshot({ cwd: root, ocPath: fake.executable, scope: "org/repo" }),
    "invalid-response",
  )
})

test("rejects malformed JSON without exposing process output", async () => {
  const root = createRoot()
  const responses = standardResponses("org/repo")
  responses.next = "not-json" as unknown as Record<string, unknown>
  const fake = fakeOc(root, responses)

  await expectProviderError(
    readDashboardSnapshot({ cwd: root, ocPath: fake.executable, scope: "org/repo" }),
    "invalid-response",
  )
})

test("contains a failing CLI command and does not expose stderr", async () => {
  const root = createRoot()
  const responses = { ...standardResponses("org/repo"), behavior: "fail-next" as const }
  const fake = fakeOc(root, responses)

  const error = await expectProviderError(
    readDashboardSnapshot({ cwd: root, ocPath: fake.executable, scope: "org/repo" }),
    "command-failed",
  )
  expect(error.message).not.toContain("private diagnostic")
})

test("kills a timed-out CLI process", async () => {
  const root = createRoot()
  const responses = { ...standardResponses("org/repo"), behavior: "hang-next" as const }
  const fake = fakeOc(root, responses)

  await expectProviderError(
    readDashboardSnapshot({ cwd: root, ocPath: fake.executable, scope: "org/repo" }),
    "timeout",
  )
})

test("rejects oversized stdout and aborts the rest of the query batch", async () => {
  const root = createRoot()
  const responses = { ...standardResponses("org/repo"), behavior: "large-next" as const }
  const fake = fakeOc(root, responses)

  await expectProviderError(
    readDashboardSnapshot({ cwd: root, ocPath: fake.executable, scope: "org/repo" }),
    "output-limit",
  )
})

test("rejects oversized stderr without retaining its contents", async () => {
  const root = createRoot()
  const responses = { ...standardResponses("org/repo"), behavior: "large-stderr-next" as const }
  const fake = fakeOc(root, responses)

  await expectProviderError(
    readDashboardSnapshot({ cwd: root, ocPath: fake.executable, scope: "org/repo" }),
    "output-limit",
  )
})

test("rejects scope options that could be parsed as another CLI flag", async () => {
  const root = createRoot()
  const fake = fakeOc(root, standardResponses("org/repo"))

  await expectProviderError(
    readDashboardSnapshot({ cwd: root, ocPath: fake.executable, scope: "--help" }),
    "configuration",
  )
  expect(existsSync(fake.callsFile)).toBe(false)
})

test("cancels in-flight CLI work when the caller aborts", async () => {
  const root = createRoot()
  const responses = { ...standardResponses("org/repo"), behavior: "hang-next" as const }
  const fake = fakeOc(root, responses)
  const controller = new AbortController()
  const pending = readDashboardSnapshot({
    cwd: root,
    ocPath: fake.executable,
    scope: "org/repo",
    signal: controller.signal,
  })
  setTimeout(() => controller.abort(), 30)

  await expectProviderError(pending, "aborted")
})
