import { type ExtensionAPI, isBashToolResult } from "@earendil-works/pi-coding-agent";

// L6 arm B's tool profile for a 32,768-token window (DOSSIER §17.3). Pi gets read, bash and
// edit, no write: a change to a file is an edit's hunks. A read returns at most READ_LINES
// lines, with Pi's own note of where to go on. A command's output keeps its last OUT_LINES
// lines within OUT_BYTES, where Pi keeps 2,000 lines or 50 KB, with a line that says so.
// Every command still runs and every exit status is kept: the tail holds it.
const READ_LINES = 120;
const OUT_LINES = 80;
const OUT_BYTES = 6144;

export default function (pi: ExtensionAPI) {
    pi.on("tool_call", async (event) => {
        if (event.toolName !== "read") return;
        const input = event.input as { limit?: number };
        if (!input.limit || input.limit > READ_LINES) input.limit = READ_LINES;
    });
    pi.on("tool_result", async (event) => {
        if (!isBashToolResult(event)) return;
        const text = event.content.map((p) => (p.type === "text" ? p.text : "")).join("\n");
        const lines = text.split("\n");
        let kept = lines.slice(-OUT_LINES);
        while (kept.length > 1 && Buffer.byteLength(kept.join("\n")) > OUT_BYTES) kept = kept.slice(1);
        if (kept.length === lines.length) return;
        const note = `[a3i: output cut to its last ${kept.length} of ${lines.length} lines; narrow the command to see more]`;
        return { content: [{ type: "text", text: note + "\n" + kept.join("\n") }] };
    });
}
