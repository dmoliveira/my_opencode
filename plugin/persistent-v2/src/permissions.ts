import type { Plugin } from "@opencode/plugin"

export const accessModes = {
  default: { title: "Default", description: "Use existing permission rules" },
  "read-only": { title: "Read-only", description: "Inspect and research; no edits or shell" },
  auto: { title: "Auto", description: "Approve code and shell; keep external prompts" },
  full: { title: "Full access", description: "Approve all prompts; denials still apply" },
  deny: { title: "Deny prompts", description: "Reject requests; keep already allowed actions" },
} as const
export type Access = keyof typeof accessModes
export type AccessStatus = { access?: Access; globalAccess?: Access }

export function isAccess(value: unknown): value is Access {
  return typeof value === "string" && Object.hasOwn(accessModes, value)
}

const inspection = new Set(["read", "glob", "grep", "webfetch", "websearch", "question"])
const routine = new Set(["read", "glob", "grep", "edit", "shell"])
const key = (id: string) => `access/${id}`
// Plugin storage is shared by locations. Keep this outside the session namespace.
const globalKey = "global/access"

export async function installPermissions(ctx: Plugin.Context) {
  const { directory, project, workspaceID } = ctx.location
  const scope = JSON.stringify([project.id, workspaceID, project.id === "global" ? directory : undefined])

  // A session.update permissions array replaces existing rules, wins over
  // agent denies and is inherited by children. Keep this choice separate.
  async function sessionMode(id: string): Promise<Access> {
    const record = await ctx.storage.get(key(id))
    if (record === undefined || record === null) return "default"
    if (typeof record !== "object" || !("mode" in record) || !isAccess(record.mode)) return "read-only"
    if (record.mode === "read-only" || record.mode === "deny") return record.mode
    return "scope" in record && record.scope === scope ? record.mode : "default"
  }

  async function globalMode(id: string, effect?: "allow" | "ask"): Promise<Access> {
    const mode = await ctx.storage.get(globalKey)
    if (mode === undefined || mode === null) return "default"
    if (!isAccess(mode)) return "read-only"
    // Only Read-only can restrict an available tool or an existing allow.
    // Avoid fetching the session on every tool call just to return it unchanged.
    if (effect === "allow" && mode !== "read-only") return "default"
    // Subagents keep their own permissions, even when the parent follows Global.
    const info = await ctx.session.get({ sessionID: id })
    return info.parentID ? "default" : mode
  }

  async function status(id: string): Promise<AccessStatus> {
    const [access, globalAccess] = await Promise.all([sessionMode(id), globalMode(id)])
    return {
      ...(access !== "default" && { access }),
      ...(globalAccess !== "default" && { globalAccess }),
    }
  }

  async function set(id: string, mode: Access) {
    if (mode === "default") await ctx.storage.remove(key(id))
    else await ctx.storage.set(key(id), { mode, scope })
  }

  async function setGlobal(mode: Access) {
    if (mode === "default") await ctx.storage.remove(globalKey)
    else await ctx.storage.set(globalKey, mode)
  }

  // Do not cache privileges: another client can change the mode between a
  // model request and tool execution. Missing storage must not grant access.
  async function effective(id: string, effect: "allow" | "ask" = "allow"): Promise<Access> {
    try {
      const mode = await sessionMode(id)
      return mode === "default" ? await globalMode(id, effect) : mode
    } catch {
      return "read-only"
    }
  }
  await ctx.session.hook("context", async ({ sessionID, tools }) => {
    // Even read-only leaves a tool-free or inspection-only agent unchanged.
    if (Object.keys(tools).every(name => inspection.has(name))) return
    if (await effective(sessionID) !== "read-only") return
    for (const name of Object.keys(tools)) {
      if (!inspection.has(name)) delete tools[name]
    }
  })
  await ctx.tool.hook("execute.before", async ({ sessionID, tool }) => {
    if (!inspection.has(tool) && await effective(sessionID) === "read-only") {
      throw new Error("Read-only session. Use /permissions to change access.")
    }
  })
  await ctx.permission.hook("evaluate", async event => {
    if (event.effect === "deny") return
    const restricted = event.action !== "external_directory" && !inspection.has(event.action)
    // No mode changes an existing allow for these actions. Always resolve asks.
    if (event.effect === "allow" && !restricted) return
    const mode = await effective(event.sessionID, event.effect)
    if (mode === "read-only" && restricted) {
      event.effect = "deny"
      event.message = "Read-only session. Use /permissions to change access."
      return
    }
    if (event.effect !== "ask") return
    if (mode === "deny") {
      event.effect = "deny"
      event.message = "Permission requests are set to Deny prompts. Check /permissions status."
      return
    }
    // Keep external directory, integration and sensitive file prompts in Auto.
    const sensitive = (event.action === "read" || event.action === "edit") &&
      event.resources.some(path => /\.env(?:\..*)?$/i.test(path))
    if (mode === "full" || (mode === "auto" && routine.has(event.action) && !sensitive)) {
      event.effect = "allow"
    }
  })
  return { status, set, setGlobal }
}
