import { expect, test } from "bun:test"
import { setImmediate } from "node:timers/promises"
import { indicatorReader } from "../src/indicator.ts"

function indicator() {
  const requests = []
  const shown = []
  const reader = indicatorReader(signal => new Promise((resolve, reject) => {
    requests.push({ signal, resolve, reject })
  }), status => shown.push(status))
  return { ...reader, requests, shown }
}

test("one read per burst without waiting for a stale reply or showing a stale error", async () => {
  const f = indicator()
  const first = f.refresh()
  for (let i = 0; i < 16; i++) f.invalidate()
  expect(f.requests).toHaveLength(1)
  expect(f.requests[0].signal.aborted).toBe(true)
  await setImmediate()
  expect(f.requests).toHaveLength(2)
  f.invalidate()
  f.invalidate()
  f.requests[0].resolve({ state: "off", access: "full" })
  await first
  expect(f.shown).toEqual([])
  await setImmediate()
  expect(f.requests).toHaveLength(3)
  expect(f.requests[1].signal.aborted).toBe(true)
  const latest = { state: "off", access: "read-only" }
  f.requests[2].resolve(latest)
  await setImmediate()
  f.requests[1].reject(new Error("stale"))
  await setImmediate()
  expect(f.shown).toEqual([latest])
  f.dispose()
})

test("reload bypasses a stuck read and discards its queued refresh and late reply", async () => {
  const f = indicator()
  const previous = f.refresh()
  f.invalidate()
  const connected = f.refresh()
  expect(f.requests[0].signal.aborted).toBe(true)
  expect(f.requests[1].signal.aborted).toBe(false)
  const latest = { state: "paused", activity: "Input needed" }
  f.requests[1].resolve(latest)
  await connected
  f.requests[0].resolve({ state: "active" })
  await previous
  await setImmediate()
  expect(f.requests).toHaveLength(2)
  expect(f.shown).toEqual([latest])
  f.dispose()
})

test("a current failure clears the indicator and a later update recovers it", async () => {
  const f = indicator()
  const failed = f.refresh()
  f.requests[0].reject(new Error("offline"))
  await failed
  const retry = f.refresh()
  f.requests[1].resolve({ state: "off", access: "auto" })
  await retry
  expect(f.shown).toEqual([{ state: "off" }, { state: "off", access: "auto" }])
  f.dispose()
})

test("leaving the session cancels pending work even when the transport ignores abort", async () => {
  const f = indicator()
  const pending = f.refresh()
  f.invalidate()
  f.dispose()
  expect(f.requests[0].signal.aborted).toBe(true)
  f.requests[0].resolve({ state: "active" })
  await pending
  f.invalidate()
  await f.refresh()
  await setImmediate()
  expect(f.requests).toHaveLength(1)
  expect(f.shown).toEqual([])
})
