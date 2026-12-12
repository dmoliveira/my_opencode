import { readFileSync } from "node:fs"
import { resolve } from "node:path"

export interface ReservationState {
  reservationActive?: boolean
  active?: boolean
  writerCount?: number
  writer_count?: number
  ownPaths?: string[]
  own_paths?: string[]
  activePaths?: string[]
  active_paths?: string[]
}

// Created inside one before-tool dispatch, never retained in a session or tool args.
export interface ToolLookups {
  roots?: Map<string, string>
  primary?: Map<string, boolean>
  reservation?: { path: string; state: ReservationState }
}

export function readReservationState(directory: string, stateFile: string, lookups?: ToolLookups): ReservationState {
  const path = resolve(directory, stateFile)
  if (lookups?.reservation?.path === path) return lookups.reservation.state
  let state: ReservationState = {}
  try {
    const parsed = JSON.parse(readFileSync(path, "utf-8"))
    if (parsed && typeof parsed === "object") state = parsed
  } catch {
    // An absent or unreadable reservation is never an active reservation.
  }
  if (lookups) lookups.reservation = { path, state }
  return state
}
