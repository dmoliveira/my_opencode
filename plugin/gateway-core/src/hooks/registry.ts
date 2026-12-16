// Declares hook handler contract for gateway events.
export interface GatewayHook {
  id: string
  priority: number
  events?: readonly string[]
  event(type: string, payload: unknown): Promise<void>
}
