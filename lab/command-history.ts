import { type ExtensionAPI, isBashToolResult } from "@earendil-works/pi-coding-agent";

// Count consecutive completed tool results, not drafts. Run every command,
// preserve every byte and its exit status. No judgment of the tests or fix.
export default function (pi: ExtensionAPI) {
    let last = "";
    let count = 0;
    let errors = 0;
    pi.on("tool_result", async (event) => {
        if (!isBashToolResult(event)) {
            count = 0;
            return;
        }
        if (!count || event.input.command !== last) {
            last = event.input.command;
            count = errors = 0;
        }
        count++;
        if (event.isError) errors++;
        if (count >= 3) {
            return { content: [...event.content, {type: "text", text:
                `[Pi command history: ${count} consecutive results for this exact command; ${errors} tool errors.]`}] };
        }
    });
}
