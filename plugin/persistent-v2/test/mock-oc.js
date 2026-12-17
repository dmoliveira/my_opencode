import { symlink, writeFile } from "node:fs/promises"
import { join } from "node:path"

// Starting many newly written executables at once can exhaust the CLI
// timeout on macOS. Share only the launcher, never a test's script or cwd.
const launcher = join(import.meta.dir, "mock-oc.sh")

export async function installOC(path, script) {
  await writeFile(path + ".fixture", script, { mode: 0o600 })
  await symlink(launcher, path)
}
