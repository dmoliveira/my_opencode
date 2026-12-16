import { Plugin } from "@opencode/plugin"
import { execFile } from "node:child_process"
import { accessSync, constants, statSync } from "node:fs"
import { homedir } from "node:os"
import { delimiter, isAbsolute, join } from "node:path"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"

const exec = promisify(execFile)
const renderer = fileURLToPath(new URL("./render.py", import.meta.url))
const text = { type: "string" }
const tones = ["bell", "sine", "chip", "pluck"]
const effects = ["click", "pop", "coin", "thud", "footstep", "whoosh", "rain", "wind"]

// Bare optional numbers are coerced before validation: null (including
// serialized NaN) can disappear and silently select the renderer default.
// allOf keeps the supplied value intact and the Code Mode signature numeric.
function numeric(type: "integer" | "number", bounds: { minimum: number, maximum?: number, exclusiveMaximum?: number }) {
  return { allOf: [{ type, ...bounds }] }
}

function projectPath(path: string) {
  return path.length > 0 && path.length <= 512 && path.split("/").every(part => /^[\w-][\w. -]*$/.test(part))
}

function executable(name: string, dirs: string[]) {
  if (!isAbsolute(name) && name.includes("/")) return
  const paths = isAbsolute(name) ? [name] : dirs.map(dir => join(dir, name))
  return paths.find(path => {
    try {
      accessSync(path, constants.X_OK)
      return statSync(path).isFile()
    } catch { return false }
  })
}

// No provider probes, login requests or model calls during startup.
function providers() {
  const dirs = (process.env.PATH ?? "").split(delimiter).filter(isAbsolute)
  const python = executable("python3", dirs)
  const image = executable(process.env.CODEX_IMAGE_PATH || "codex-image", [...dirs, join(homedir(), ".cargo/bin")])
  const codex = executable(process.env.CODEX_CLI_PATH || "codex", dirs)
  const speech = process.platform === "darwin" && executable("/usr/bin/say", dirs)
  const sculta = executable(process.env.SCULTA_BIN || "sculta", [...dirs, join(homedir(), ".local/bin")])
  const blender = executable(process.env.BLENDER_BIN || "blender", dirs) ||
    (!process.env.BLENDER_BIN && process.platform === "darwin" &&
      executable("/Applications/Blender.app/Contents/MacOS/Blender", dirs))
  const env: NodeJS.ProcessEnv = { PATH: dirs.join(delimiter) }
  for (const key of ["HOME", "TMPDIR", "LANG", "CODEX_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                     "SSL_CERT_FILE", "SSL_CERT_DIR", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY"]) {
    if (process.env[key]) env[key] = process.env[key]
  }
  if (image && codex) Object.assign(env, { CODEX_IMAGE_PATH: image, CODEX_CLI_PATH: codex })
  return { python, env, speech, image: image && codex, sculta, blender }
}

export default Plugin.define({
  id: "my-opencode-assets",
  async setup(ctx) {
    const { python, env, image, speech, sculta, blender } = providers()
    if (!python || process.platform === "win32") return
    const interpreter = python
    const { directory } = ctx.location
    const lifetime = new AbortController()
    const pin = Array.isArray(ctx.options.pin) ? ctx.options.pin : ["image"]
    const seconds = ctx.options.modelTimeoutSeconds
    const timeout = typeof seconds === "number" && Number.isInteger(seconds) && seconds >= 1 && seconds <= 120
      ? seconds : 30
    const modelEnv = {
      PATH: env.PATH, TMPDIR: env.TMPDIR, LANG: env.LANG, ASSET_3D_TIMEOUT: String(timeout),
      ...(blender && { BLENDER_BIN: blender }), ...(sculta && { SCULTA_BIN: sculta }),
    }
    const speechEnv = { PATH: "/usr/bin:/bin", HOME: env.HOME, TMPDIR: env.TMPDIR, LANG: env.LANG }
    // Local voice discovery can cost more than speaking a short cue. Share
    // one bounded probe across a batch, scoped to this plugin instance.
    let voices: { until: number, list: Promise<string> } | undefined
    function voiceList() {
      if (!voices || Date.now() >= voices.until) {
        const list = exec("/usr/bin/say", ["-v", "?"], {
          cwd: "/", env: speechEnv, signal: lifetime.signal, timeout: 10_000, killSignal: "SIGKILL", maxBuffer: 65_536,
        }).then(({ stdout }) => {
          const names = stdout.split("\n").map(line => line.split("#", 1)[0].trim()).join("\n")
          if (!names.trim()) throw new Error()
          return names
        }).catch(() => {
          voices = undefined
          throw new Error("Cannot list installed macOS voices.")
        })
        voices = { until: Date.now() + 60_000, list }
      }
      return voices.list
    }

    await ctx.tool.transform(editor => {
      const kinds = [image && "Codex images", "music/SFX mix", speech && "speech",
        blender || sculta ? "JSON/3D" : "JSON/3D source"].filter(Boolean)
      editor.namespace({ name: "assets", description: kinds.join(", ") })

      function add(name: string, description: string, required: string, properties: Record<string, object>,
                   preset?: { key: string, values: string[] }) {
        const action = "assets_" + name
        const schema = {
          type: "object", additionalProperties: false,
          properties: { path: text, ...properties }, required: ["path", required],
        }
        // Code Mode search indexes descriptions, not the values of an enum.
        // Show presets once there; retain the full enum for direct tool calls.
        const codemode = { pinned: pin.includes(name), ...(preset && { input: schema }) }
        editor.add({
          name, description,
          options: { namespace: "assets", codemode },
          input: preset ? {
            ...schema, properties: { ...schema.properties, [preset.key]: { ...text, enum: preset.values } },
          } : schema,
          output: text,
          async execute(input, call) {
            const signal = AbortSignal.any([call.signal, lifetime.signal])
            const { sessionID, agent, messageID, id } = call
            const { path } = input as { path: string }
            if (!projectPath(path)) {
              throw new Error("Use a new project-relative file path.")
            }
            if (preset) {
              const value = (input as Record<string, unknown>)[preset.key]
              if (value !== undefined && (typeof value !== "string" || !preset.values.includes(value))) {
                throw new Error(`Use ${preset.key}: ${preset.values.join(", ")}.`)
              }
            }
            const session = await ctx.session.get({ sessionID }, { signal })
            if (session.location.directory !== directory) throw new Error("Session directory changed.")
            const source = { type: "tool" as const, messageID, id }
            const check = (action: string, ...resources: string[]) =>
              ctx.permission.assert({ sessionID, agent, source, action, resources })
            await check(action, path)
            await check("edit", path)
            if (name === "sfx" || name === "mix") await check("assets_sound", path)
            if (name === "mix") {
              const { tracks } = input as { tracks: { path: string }[] }
              if (tracks.length < 1 || tracks.length > 16) throw new Error("Use 1–16 WAV tracks.")
              const files = new Set(tracks.map(track => track.path))
              for (const file of files) {
                if (!projectPath(file) || !file.endsWith(".wav")) throw new Error("Use relative .wav tracks.")
              }
              await check("read", ...files)
            }
            if (name === "image") await check("generate_image", "codex/subscription")
            if (name === "model") {
              const { scene, engine = "auto", transparent } = input as {
                scene: string, engine?: string, transparent?: boolean,
              }
              if (transparent && (engine === "sculta" || !blender)) {
                throw new Error("Transparent PNGs require Blender. Omit engine or use blender.")
              }
              if (scene.startsWith("@")) {
                const file = scene.slice(1)
                if (!projectPath(file) || !file.endsWith(".sculta")) throw new Error("Use @relative/path.sculta.")
                await check("read", file)
              }
              if (path.endsWith(".png")) {
                // Authorize all possible routes before an automatic fallback.
                if (transparent) await check("generate_image", "blender/preview")
                else if (engine !== "auto") await check("generate_image", `${engine}/preview`)
                else if (sculta && blender) await check("generate_image", "sculta/preview", "blender/preview")
                else await check("generate_image", blender ? "blender/preview" : "sculta/preview")
              }
            }
            signal.throwIfAborted()

            // Don't echo the request in argv, errors or the tool receipt.
            const request = JSON.stringify(input)
            if (Buffer.byteLength(request) > 1024 * 1024) throw new Error("Asset input exceeds 1 MiB.")
            let childEnv = name === "model" ? modelEnv : env
            if (name === "speech") {
              const { voice } = input as { voice?: string }
              childEnv = voice ? { ...speechEnv, ASSET_SAY_VOICES: await voiceList() } : speechEnv
              signal.throwIfAborted()
            }
            const run = exec(interpreter, ["-I", "-B", renderer, name], {
              cwd: directory, signal, maxBuffer: 16_384, env: childEnv,
              timeout: name === "model" ? (2 * timeout + 12) * 1000 : 315_000,
            })
            run.child.stdin?.on("error", () => {}).end(request)
            let result
            try {
              result = JSON.parse((await run).stdout)
            } catch {
              const caution = name === "image" ? " Codex usage unknown; do not retry automatically." : ""
              throw new Error(`Asset renderer interrupted; check ${path}.${caution}`)
            }
            if (result.error) throw new Error(result.error)
            return { output: path, content: path, metadata: result }
          },
        })
      }

      if (image) add("image", "New Codex PNG illustration/icon/sprite WxH.", "prompt",
        { prompt: text, size: text })
      add("sound", `Local music .wav ≤30s 120bpm. Compose song, loop, melody or chime. Tone: ${tones.join(" ")}. ` +
        "C4+G4:2 - D#5:0.5 (+ chord - rest :beats).", "notes", {
        notes: text, bpm: numeric("number", { minimum: 30, maximum: 300 }), tone: text,
      }, { key: "tone", values: tones })
      add("sfx", `UI sound effect or ambience .wav 0.02–30s; uint32 seed. FX: ${effects.join(" ")}.`, "effect", {
        effect: text, seconds: numeric("number", { minimum: 0.02, maximum: 30 }),
        seed: numeric("integer", { minimum: 0, maximum: 4294967295 }),
      }, { key: "effect", values: effects })
      if (speech) add("speech", "macOS TTS narration/voiceover .wav; voice/locale 80–350 integer wpm.", "text", {
        text, voice: text, wpm: numeric("integer", { minimum: 80, maximum: 350 }),
      })
      add("mix", "Audio mixer .wav soundtrack. at seconds, volume gain 0–4; repeat=plays.", "tracks", {
        tracks: {
          type: "array",
          items: {
            type: "object", additionalProperties: false, required: ["path"],
            properties: {
              path: text,
              at: numeric("number", { minimum: 0, exclusiveMaximum: 120 }),
              gain: numeric("number", { minimum: 0, maximum: 4 }),
              repeat: numeric("integer", { minimum: 1 }),
            },
          },
        },
      })
      add("json", "assets/*.json or data/*.json: manifest playlist dataset", "data", { data: {} })
      const formats = [
        sculta || blender ? "mesh .sculta GLB OBJ STL" : ".sculta source",
        sculta && "sculta: STEP 3MF",
        blender && "blender: .blend, transparent sprites",
      ].filter(Boolean)
      const views = sculta || blender ? " PNG preview: iso quad front back left right top." : ""
      add("model", `3D ${formats.join("; ")}.${views} @file.sculta or Sculta-Pipe m/Z-up lines: ` +
        "ball=sphere(1)|color(.2,.6,1). box(w,d,h), cyl(r,h), cone(r,R,h), torus(R,r); at=(x,y,z).", "scene", {
        scene: text, engine: text,
        ...(views && { view: text }),
        // Code Mode can drop unknown properties. Keep the flag even without
        // Blender so a request for a sprite cannot become an opaque preview.
        transparent: { type: "boolean", enum: blender ? [false, true] : [false] },
      }, { key: "engine", values: ["auto", "sculta", "blender"] })
    })
    return () => lifetime.abort()
  },
})
