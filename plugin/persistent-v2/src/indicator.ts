import type { Status } from "./mode.ts"

// Each mounted session/location owns its reader. Group changes delivered in
// one event-loop turn without waiting for a superseded connection to reply.
export function indicatorReader(read: (signal: AbortSignal) => Promise<Status>, show: (status: Status) => void) {
  let active: AbortController | undefined
  let queued: ReturnType<typeof setImmediate> | undefined
  let disposed = false

  function cancel() {
    active?.abort()
    if (queued !== undefined) clearImmediate(queued)
    queued = undefined
  }

  function refresh(defer: boolean) {
    if (disposed || (defer && queued !== undefined)) return
    cancel()
    const request = new AbortController()
    active = request
    const load = async () => {
      queued = undefined
      const status = await read(request.signal).catch(() => undefined)
      if (request.signal.aborted) return
      active = undefined
      show(status ?? { state: "off" })
    }
    if (defer) queued = setImmediate(load)
    else return load()
  }

  return {
    refresh: () => refresh(false),
    invalidate: () => refresh(true),
    dispose() {
      disposed = true
      cancel()
    },
  }
}
