import { Type } from "typebox";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// A discoverable handle for the same zero-argument socket client. No
// diagnostics or acceptance logic live on the model's side of the bridge.
export default function (pi: ExtensionAPI) {
    pi.registerTool({
        name: "scene-check",
        label: "Offline browser",
        description: "Open the current /work/index.html in a separate offline Chrome. Return load, console, scene pixel, camera drag and R reset evidence. No browser installation or local server is needed. Checks the files as they are now.",
        promptSnippet: "Test the current index.html with a real camera drag and reset in offline Chrome",
        executionMode: "sequential",
        parameters: Type.Object({}),
        async execute(_id, _args, signal) {
            const r = await pi.exec("/opt/lab/scene-check", [], { signal, timeout: 50000, maxBuffer: 16384 });
            const text = (r.stdout + r.stderr).trim();
            if (r.code !== 0) throw new Error(text || `scene-check exited ${r.code}`);
            return { content: [{ type: "text", text }], details: { exit: r.code } };
        },
    });
}
