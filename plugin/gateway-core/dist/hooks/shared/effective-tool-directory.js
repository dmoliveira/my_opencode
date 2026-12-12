import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, isAbsolute, resolve } from "node:path";
function targetFileArg(args) {
    const rawPath = String(args?.filePath ?? args?.path ?? args?.file_path ?? "").trim();
    if (!rawPath) {
        return "";
    }
    return rawPath;
}
function patchTargetPaths(args) {
    const patchText = String(args?.patchText ?? args?.patch_text ?? "");
    if (!patchText.trim()) {
        return [];
    }
    const paths = [];
    for (const line of patchText.split(/\r?\n/)) {
        const match = line.match(/^\*\*\*\s+(?:Add|Update|Delete)\s+File:\s+(.+)\s*$/);
        if (match?.[1]) {
            paths.push(match[1].trim());
            continue;
        }
        const moveMatch = line.match(/^\*\*\*\s+Move to:\s+(.+)\s*$/);
        if (moveMatch?.[1]) {
            paths.push(moveMatch[1].trim());
        }
    }
    return paths;
}
function nearestExistingParent(path) {
    let current = path;
    while (current && !existsSync(current)) {
        const parent = dirname(current);
        if (parent === current) {
            break;
        }
        current = parent;
    }
    return current;
}
// Resolve the root and its guard decision in the same Git process. Shell
// commands already have a directory and can also run in bare repositories.
function probeWorktree(directory, includeRoot, lookups) {
    const args = ["rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"];
    if (includeRoot)
        args.push("--show-toplevel");
    try {
        const paths = execFileSync("git", args, {
            cwd: directory,
            encoding: "utf-8",
            stdio: ["ignore", "pipe", "ignore"],
        }).replace(/\r?\n$/, "").split(/\r?\n/);
        if (paths.length !== (includeRoot ? 3 : 2))
            return { root: directory, primary: true };
        const primary = paths[0] === paths[1];
        const root = paths[2] ?? directory;
        if (lookups)
            (lookups.primary ??= new Map()).set(root, primary);
        return { root, primary };
    }
    catch {
        return undefined;
    }
}
export function isPrimaryWorktree(directory, lookups) {
    return lookups?.primary?.get(directory) ?? probeWorktree(directory, false, lookups)?.primary ?? false;
}
function resolveTargetDirectory(baseDirectory, targetPath, lookups) {
    const absoluteTarget = isAbsolute(targetPath) ? targetPath : resolve(baseDirectory, targetPath);
    const parent = dirname(absoluteTarget);
    const cached = lookups?.roots?.get(parent);
    if (cached)
        return cached;
    const existingParent = nearestExistingParent(parent);
    const root = probeWorktree(existingParent, true, lookups)?.root;
    if (root && lookups)
        (lookups.roots ??= new Map()).set(parent, root);
    return root || existingParent || baseDirectory;
}
export function effectiveToolDirectory(payload, fallbackDirectory) {
    const payloadDirectory = typeof payload.directory === "string" && payload.directory.trim() ? payload.directory : "";
    const args = payload.output?.args;
    const explicitWorkdir = String(args?.workdir ?? args?.cwd ?? "").trim();
    const sessionDirectory = payloadDirectory || fallbackDirectory;
    const baseDirectory = explicitWorkdir ? resolve(sessionDirectory, explicitWorkdir) : sessionDirectory;
    const targetFile = targetFileArg(args);
    if (targetFile) {
        return resolveTargetDirectory(baseDirectory, targetFile, payload.lookups);
    }
    const patchTargets = patchTargetPaths(args);
    if (patchTargets.length > 0) {
        const directories = [...new Set(patchTargets.map((target) => resolveTargetDirectory(baseDirectory, target, payload.lookups)))];
        if (directories.length === 1) {
            return directories[0];
        }
        // A mixed patch must not hide a primary checkout behind a linked session.
        const primary = directories.find((directory) => isPrimaryWorktree(directory, payload.lookups));
        if (primary)
            return primary;
    }
    return baseDirectory;
}
