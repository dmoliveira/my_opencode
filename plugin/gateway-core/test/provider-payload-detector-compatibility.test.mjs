import assert from "node:assert/strict"
import test from "node:test"

import { SECRET_REDACTION_DEFAULTS } from "../dist/config/schema.js"
import { createSecretRedactor } from "../dist/hooks/shared/secret-redaction.js"
import { MAX_OPAQUE_ATTACHMENT_DATA_URL_CHARS } from "../dist/hooks/shared/provider-attachment-data-url.js"
import {
  attachmentCollisionFixtures,
  collisionBase64Payload,
  GOOGLE_KEY_COLLISION,
} from "./fixtures/provider-boundary-fixtures.mjs"

const DEFAULT_DETECTOR_MANIFEST = [
  {
    source: "\\bsk-[A-Za-z0-9_\\-]{20,}",
    sample: `sk-${"A".repeat(20)}`,
    nonMatches: ["task-validation-accounting"],
  },
  {
    source: "ghp_[A-Za-z0-9]{20,}",
    sample: `ghp_${"A".repeat(20)}`,
  },
  {
    source: "github_pat_[A-Za-z0-9_]{20,}",
    sample: `github_pat_${"A".repeat(20)}`,
  },
  {
    source: "AIza[0-9A-Za-z\\-_]{20,}",
    sample: GOOGLE_KEY_COLLISION,
  },
  {
    source:
      "(?s)-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----.*?-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
    sample: "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----",
  },
  {
    source:
      "(?i)(api[_-]?key|token|secret|password)\\s*[:=]\\s*['\"]?[A-Za-z0-9_\\-]{12,}",
    sample: `token=${"A".repeat(12)}`,
  },
]

const ATTACHMENT_CASES = attachmentCollisionFixtures()

function compilePattern(rawPattern) {
  let source = rawPattern
  const flags = new Set(["g"])
  while (true) {
    const match = source.match(/^\(\?([ims]+)\)/)
    if (!match) break
    for (const flag of match[1]) flags.add(flag)
    source = source.slice(match[0].length)
  }
  return new RegExp(
    source,
    ["g", "i", "m", "s"].filter((flag) => flags.has(flag)).join(""),
  )
}

function assertDefaultDetectorManifest(patterns) {
  assert.deepEqual(
    patterns,
    DEFAULT_DETECTOR_MANIFEST.map((entry) => entry.source),
  )
  for (const entry of DEFAULT_DETECTOR_MANIFEST) {
    assert.match(entry.sample, compilePattern(entry.source))
    for (const candidate of entry.nonMatches ?? []) {
      assert.doesNotMatch(candidate, compilePattern(entry.source))
    }
  }
}

function attachmentMessage(fixture) {
  const sessionID = "ses_detector_compatibility"
  const messageID = `msg_detector_${fixture.id}`
  return {
    info: {
      id: messageID,
      sessionID,
      role: "assistant",
      providerID: "openai",
      modelID: "mock",
    },
    parts: [
      {
        id: `prt_detector_tool_${fixture.id}`,
        sessionID,
        messageID,
        type: "tool",
        tool: "read",
        callID: `call_detector_${fixture.id}`,
        state: {
          status: "completed",
          input: { filePath: `/tmp/fixture.${fixture.id}` },
          output: "safe",
          time: { start: 1, end: 2 },
          attachments: [
            {
              id: `prt_detector_file_${fixture.id}`,
              sessionID,
              messageID,
              type: "file",
              mime: fixture.mime,
              url: fixture.url,
            },
          ],
        },
      },
    ],
  }
}

function directUserFileMessage(fixture) {
  const sessionID = "ses_detector_compatibility"
  const messageID = `msg_detector_direct_${fixture.id}`
  return {
    info: {
      id: messageID,
      sessionID,
      role: "user",
    },
    parts: [
      {
        id: `prt_detector_direct_${fixture.id}`,
        sessionID,
        messageID,
        type: "file",
        filename: `fixture.${fixture.id}`,
        mime: fixture.mime,
        url: fixture.url,
      },
    ],
  }
}

function maximumSizeDirectUserPdfFixture(collisionPosition = "end", extraPayloadQuanta = 0) {
  const prefix = "data:application/pdf;base64,"
  const payloadChars = MAX_OPAQUE_ATTACHMENT_DATA_URL_CHARS - prefix.length
  assert.equal(payloadChars % 4, 0)
  const bytes = Buffer.alloc((payloadChars / 4) * 3 - 1 + extraPayloadQuanta * 3, 0x41)
  const collisionBytes = Buffer.from(GOOGLE_KEY_COLLISION, "base64")
  const collisionOffset =
    collisionPosition === "start"
      ? 0
      : bytes.length - collisionBytes.length - 2
  collisionBytes.copy(bytes, collisionOffset)
  const url = `${prefix}${bytes.toString("base64")}`
  assert.equal(
    url.length,
    MAX_OPAQUE_ATTACHMENT_DATA_URL_CHARS + extraPayloadQuanta * 4,
  )
  assert.equal(url.includes(GOOGLE_KEY_COLLISION), true)
  return { id: `pdf-max-size-${collisionPosition}`, mime: "application/pdf", url }
}

function canonicalPdfUrlContainingPattern(candidate, trailingBytes = Buffer.alloc(0)) {
  const payload = Buffer.concat([
    Buffer.from("PDF", "ascii"),
    Buffer.from(candidate, "base64"),
    trailingBytes,
  ]).toString("base64")
  assert.equal(payload.slice(4, 4 + candidate.length), candidate)
  return `data:application/pdf;base64,${payload}`
}

function deterministicBytes(length, seed) {
  const bytes = Buffer.alloc(length)
  let state = seed >>> 0
  for (let index = 0; index < bytes.length; index += 1) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    bytes[index] = state & 0xff
  }
  return bytes
}

function jsonStringChars(value) {
  if (typeof value === "string") return value.length
  if (Array.isArray(value)) {
    return value.reduce((total, child) => total + jsonStringChars(child), 0)
  }
  if (!value || typeof value !== "object") return 0
  return Object.entries(value).reduce(
    (total, [key, child]) => total + key.length + jsonStringChars(child),
    0,
  )
}

function defaultAttachmentRedactor(
  providerLimits = {},
  patterns = SECRET_REDACTION_DEFAULTS.patterns,
  omittablePatternIndex = 3,
) {
  const config = SECRET_REDACTION_DEFAULTS
  return createSecretRedactor({
    patterns,
    omittableOpaqueAttachmentPatternIndex: omittablePatternIndex,
    redactionToken: config.redactionToken,
    limits: {
      maxDepth: config.maxDepth,
      maxNodes: config.maxNodes,
      maxChars: config.maxChars,
    },
    providerLimits: {
      maxMessages: config.providerMaxMessages,
      maxNodes: config.providerMaxNodes,
      maxChars: config.providerMaxChars,
      maxMessageChars: config.providerMaxMessageChars,
      ...providerLimits,
    },
  })
}

test("default detector compatibility manifest is complete and mutation-sensitive", () => {
  const patterns = SECRET_REDACTION_DEFAULTS.patterns
  assertDefaultDetectorManifest(patterns)
  assert.throws(
    () => assertDefaultDetectorManifest([...patterns, "iVBORw0KGgo[A-Za-z0-9+/=]+"]),
    /Expected values to be strictly deep-equal/,
  )
})

test("direct redactor uses bounded scanning for an early maximum-size attachment collision", () => {
  const fixture = maximumSizeDirectUserPdfFixture("start")
  const message = directUserFileMessage(fixture)
  const stats = defaultAttachmentRedactor().redactProviderMessages([message])

  assert.equal(message.parts[0].url, fixture.url)
  assert.equal(stats.matches, 0)
  assert.equal(stats.omittedOpaqueAttachmentMatches, 1)
})

test("bounded attachment scanning preserves native detector match boundaries", () => {
  const cases = [
    {
      id: "pdf-short-pattern",
      candidate: `AIza${"A".repeat(19)}`,
      trailingBytes: Buffer.alloc(0),
    },
    {
      id: "pdf-minimum-pattern",
      candidate: GOOGLE_KEY_COLLISION,
      trailingBytes: Buffer.alloc(0),
    },
    {
      id: "pdf-greedy-pattern",
      candidate: GOOGLE_KEY_COLLISION,
      trailingBytes: Buffer.from("A", "ascii"),
    },
  ]

  for (const fixture of cases) {
    const url = canonicalPdfUrlContainingPattern(fixture.candidate, fixture.trailingBytes)
    const expectedMatches = [...url.matchAll(/AIza[0-9A-Za-z\-_]{20,}/g)]
    const stats = defaultAttachmentRedactor().redactProviderMessages([
      directUserFileMessage({ id: fixture.id, mime: "application/pdf", url }),
    ])

    assert.equal(stats.matches, 0)
    assert.equal(stats.omittedOpaqueAttachmentMatches, expectedMatches.length)
  }
})

test("bounded attachment scanning matches the native detector across deterministic payloads", () => {
  for (let index = 0; index < 40; index += 1) {
    const candidate = `AIza${"A".repeat(index % 2 === 0 ? 20 : 24)}`
    const bytes = Buffer.concat([
      deterministicBytes((index % 7) * 3, index + 1),
      Buffer.from(candidate, "base64"),
      deterministicBytes((index % 11) * 3, index + 101),
    ])
    const payload = bytes.toString("base64")
    const url = `data:application/pdf;base64,${payload}`
    const expectedMatches = [...url.matchAll(/AIza[0-9A-Za-z\-_]{20,}/g)]
    const stats = defaultAttachmentRedactor(
      {},
      ["AIza[0-9A-Za-z\\-_]{20,}"],
      0,
    ).redactProviderMessages([
      directUserFileMessage({ id: `pdf-random-${index}`, mime: "application/pdf", url }),
    ])

    assert.equal(stats.matches, 0)
    assert.equal(stats.omittedOpaqueAttachmentMatches, expectedMatches.length)
  }
})

test("over-limit canonical attachment collisions remain blocking", () => {
  const fixture = maximumSizeDirectUserPdfFixture("start", 1)
  const prefix = "data:application/pdf;base64,"
  const payload = fixture.url.slice(prefix.length)
  const message = directUserFileMessage({
    ...fixture,
    id: "pdf-over-limit",
  })

  assert.equal(message.parts[0].url.length, MAX_OPAQUE_ATTACHMENT_DATA_URL_CHARS + 4)
  assert.equal(Buffer.from(payload, "base64").toString("base64"), payload)
  assert.throws(
    () => defaultAttachmentRedactor().redactProviderMessages([message]),
    (error) =>
      error.code === "immutable_match" &&
      error.patternIndex === 3 &&
      error.locationCode === "immutable_protocol_field",
  )
})

test("duplicate exact attachment detectors remain blocking on an early maximum-size collision", () => {
  const patterns = [
    ...SECRET_REDACTION_DEFAULTS.patterns,
    "AIza[0-9A-Za-z\\-_]{20,}",
  ]
  const message = directUserFileMessage(maximumSizeDirectUserPdfFixture("start"))

  assert.throws(
    () => defaultAttachmentRedactor({}, patterns).redactProviderMessages([message]),
    (error) =>
      error.code === "immutable_match" &&
      error.patternIndex === patterns.length - 1 &&
      error.locationCode === "immutable_protocol_field",
  )
})

test("attachment collision matches are confined to the canonical payload", () => {
  const googlePattern = compilePattern(DEFAULT_DETECTOR_MANIFEST[3].source)
  for (const fixture of ATTACHMENT_CASES) {
    const payloadStart = fixture.url.indexOf(",") + 1
    const matches = [...fixture.url.matchAll(googlePattern)]
    assert.equal(matches.length, 1)
    assert.equal(matches[0].index >= payloadStart, true)
    assert.equal(matches[0].index + matches[0][0].length <= fixture.url.length, true)
  }
})

test("multiple attachment collisions are omitted and counted", () => {
  const prefix = Buffer.from("%PDF-1.7\n", "ascii")
  const separator = Buffer.from([0xfb, 0x00, 0x00])
  const payload = collisionBase64Payload(
    prefix,
    Buffer.concat([
      separator,
      Buffer.from(GOOGLE_KEY_COLLISION, "base64"),
      Buffer.from("\n%%EOF\n", "ascii"),
    ]),
  )
  const fixture = {
    id: "pdf-multiple",
    mime: "application/pdf",
    url: `data:application/pdf;base64,${payload}`,
  }
  assert.equal(fixture.url.split(GOOGLE_KEY_COLLISION).length - 1, 2)

  const stats = defaultAttachmentRedactor().redactProviderMessages([
    attachmentMessage(fixture),
  ])
  assert.equal(stats.omittedOpaqueAttachmentMatches, 2)
  assert.equal(stats.matches, 0)

  const directStats = defaultAttachmentRedactor().redactProviderMessages([
    directUserFileMessage(fixture),
  ])
  assert.equal(directStats.omittedOpaqueAttachmentMatches, 2)
  assert.equal(directStats.matches, 0)
})


test("attachment budgets are enforced before Base64 decoding", () => {
  const fixture = ATTACHMENT_CASES.find((entry) => entry.mime === "application/pdf")
  assert.ok(fixture)
  const message = attachmentMessage(fixture)
  const exactMessageChars = jsonStringChars(message)
  const descriptor = Object.getOwnPropertyDescriptor(Buffer, "from")
  assert.ok(descriptor)
  assert.equal(typeof descriptor.value, "function")
  const originalFrom = descriptor.value
  let base64Decodes = 0

  Object.defineProperty(Buffer, "from", {
    ...descriptor,
    value(...args) {
      if (args[1] === "base64") base64Decodes += 1
      return Reflect.apply(originalFrom, this, args)
    },
  })
  try {
    const exactLimits = {
      maxChars: exactMessageChars,
      maxMessageChars: exactMessageChars,
    }
    assert.doesNotThrow(() =>
      defaultAttachmentRedactor(exactLimits).redactProviderMessages([message]),
    )
    assert.equal(base64Decodes, 1)

    base64Decodes = 0
    assert.throws(
      () =>
        defaultAttachmentRedactor({
          maxChars: exactMessageChars,
          maxMessageChars: exactMessageChars - 1,
        }).redactProviderMessages([attachmentMessage(fixture)]),
      (error) => error.code === "text_limit",
    )
    assert.equal(base64Decodes, 0)

    base64Decodes = 0
    assert.throws(
      () =>
        defaultAttachmentRedactor({
          maxMessages: 2,
          maxChars: exactMessageChars,
          maxMessageChars: exactMessageChars,
        }).redactProviderMessages(["x", attachmentMessage(fixture)]),
      (error) => error.code === "text_limit",
    )
    assert.equal(base64Decodes, 0)
  } finally {
    Object.defineProperty(Buffer, "from", descriptor)
  }
})
