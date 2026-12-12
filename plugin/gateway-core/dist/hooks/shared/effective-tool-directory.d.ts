import type { ToolLookups } from "./tool-lookups.js";
interface ToolArgs {
    workdir?: string;
    cwd?: string;
    filePath?: string;
    path?: string;
    file_path?: string;
    patchText?: string;
    patch_text?: string;
}
interface ToolPayload {
    lookups?: ToolLookups;
    output?: {
        args?: ToolArgs;
    };
    directory?: string;
}
export declare function isPrimaryWorktree(directory: string, lookups?: ToolLookups): boolean;
export declare function effectiveToolDirectory(payload: ToolPayload, fallbackDirectory: string): string;
export {};
