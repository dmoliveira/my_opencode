import { readFileSync } from "node:fs";
import { resolve } from "node:path";
export function readReservationState(directory, stateFile, lookups) {
    const path = resolve(directory, stateFile);
    if (lookups?.reservation?.path === path)
        return lookups.reservation.state;
    let state = {};
    try {
        const parsed = JSON.parse(readFileSync(path, "utf-8"));
        if (parsed && typeof parsed === "object")
            state = parsed;
    }
    catch {
        // An absent or unreadable reservation is never an active reservation.
    }
    if (lookups)
        lookups.reservation = { path, state };
    return state;
}
