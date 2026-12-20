import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { readFileSync } from "node:fs";

// Only the agent's own history, immediately after the failed browser call.
// No new user turn or changed tools. The lab checks the first outbound
// request against the preceding wire record before forwarding anything.
export default function (pi: ExtensionAPI) {
    const history = JSON.parse(readFileSync("/run/setup/history.json", "utf8"));
    pi.on("context", async ({ messages }) => {
        const [user, ...continuation] = messages;
        if (user?.role !== "user") throw new Error("missing original brief");
        return { messages: [user, ...history, ...continuation] };
    });
}
