pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts

import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as Plasma5Support
import org.kde.plasma.plasmoid

PlasmoidItem {
    id: root

    readonly property string baseUrl: {
        var url = String(Plasmoid.configuration.governorUrl || "").trim().replace(/\/+$/, "");
        return url.length > 0 ? url : "http://127.0.0.1:8088";
    }
    readonly property int pollMs: Math.max(1, Number(Plasmoid.configuration.pollSeconds) || 2) * 1000
    readonly property bool horizontalPanel: Plasmoid.formFactor === PlasmaCore.Types.Horizontal

    // ConditionResult reads "no" until the condition is first checked (timestamp 0): at login
    // the panel is up seconds before graphical-session.target starts a3i-llama.
    // Then install.sh's update state as one more block, with alive=1 while the run that wrote it
    // is still going: a state it left behind when killed is not shown.
    readonly property string unitsCommand: "systemctl --user show -p Id,LoadState,ActiveState,SubState,Result,ConditionResult,ConditionTimestampMonotonic,UnitFileState a3i-llama.service a3i-governor.service a3i-update.timer;"
        + " f=\"${XDG_STATE_HOME:-$HOME/.local/state}/a3i/update\"; printf '\\nId=a3i-update-state\\n'; cat \"$f\" 2>/dev/null;"
        + " p=$(sed -n 's/^pid=//p' \"$f\" 2>/dev/null); [ -n \"$p\" ] && kill -0 \"$p\" 2>/dev/null && echo alive=1;"
        + " [ -x \"$HOME/a3i/deps/wingsuit/a3i-wingsuit\" ] && printf '\\n\\nId=a3i-wingsuit\\n'; true"
    // Writes the governor's drop-in and sets the running governor's limit; the units name ~/a3i too.
    readonly property string slotCacheCommand: "\"$HOME/a3i/systemd/a3i-slot-cache\""

    // What the polls found.
    property bool governorUp: false
    property bool routerUp: false
    // The last /a3i/status answer, or null without one.
    property var pace: null
    // The last /a3i/gpu answer: the GPU's clock, power and heat from the asahi driver's gpu_stats.
    // null without one: another kernel, or a governor from before the endpoint.
    property var gpu: null
    // /a3i/gpu answered 404: not asked again until the governor has been away.
    property bool gpuAbsent: false
    // The governor's slot cache, {dir, limit_gb, files, bytes}; null from a governor without one.
    readonly property var slotCache: root.pace && root.pace.slot_cache ? root.pace.slot_cache : null
    // A limit asked for that /a3i/status does not show yet; -1 none.
    property int cacheAsked: -1
    // GiB the cache may take, 0 when it is off.
    readonly property int cacheLimit: root.cacheAsked >= 0 ? root.cacheAsked : root.slotCache ? root.slotCache.limit_gb : 0
    // Bytes free on the cache's file system, from df; -1 unknown.
    property real diskFree: -1
    property var prevPace: null
    property real prevPaceAt: 0
    property var models: []
    // The loaded model's slot, and which model it belongs to.
    property var slot: null
    property string slotModelId: ""
    // systemctl show, keyed by unit Id. Empty before the first answer.
    property var units: ({})
    // The share of wall time the GPU spent in paced submissions since the last poll; -1 unknown.
    property int pacedPct: -1
    // Paced submissions happened since the last poll: a prompt is being read.
    property bool submitsMoved: false
    property int tokCount: 0
    property real tokRate: -1
    property var prevTok: null
    property string actionMessage: ""
    property bool actionIsError: false
    // A benchmark of the loaded model is running.
    property bool benchmarking: false
    // In-flight requests by key: {xhr, started, limitMs, finished}.
    property var pending: ({})
    // The last benchmark of each model, by id: {read, write, at}, tokens a second.
    readonly property var benchmarks: {
        try {
            return JSON.parse(String(Plasmoid.configuration.benchmarks || "{}"));
        } catch (error) {
            return {};
        }
    }
    // A model is resident, so chat and the benchmark have something to talk to.
    readonly property bool canTalk: root.governorUp && !!root.loadedModel
    readonly property bool canBenchmark: root.canTalk && !root.busy && !root.benchmarking
    readonly property bool hasWingsuit: !!root.units["a3i-wingsuit"]
    readonly property string wingsuitReason: {
        if (root.baseUrl !== "http://127.0.0.1:8088") {
            return i18n("Requires the default governor")
        }
        if (!root.governorUp || !root.routerUp) {
            return i18n("a3i is offline")
        }
        if (root.busy || root.benchmarking) {
            return i18n("Model busy — try again")
        }
        var model = root.loadedModel
        var inputs = model && model.architecture && model.architecture.input_modalities
        return model && model.status.value === "loaded" && inputs && inputs.indexOf("image") >= 0
            ? "" : i18n("Load a vision model in a3i")
    }

    readonly property var loadedModel: root.firstModel(["loaded", "sleeping"])
    readonly property var loadingModel: root.firstModel(["loading", "downloading"])
    readonly property var failedModel: {
        for (var i = 0; i < root.models.length; i++) {
            var status = root.models[i].status || {};
            if (status.failed === true) {
                return root.models[i];
            }
        }
        return null;
    }
    readonly property var currentSlot: root.loadedModel && root.slotModelId === root.loadedModel.id ? root.slot : null
    readonly property int nDecoded: root.decodedOf(root.currentSlot)
    readonly property bool processing: !!(root.currentSlot && root.currentSlot.is_processing)
    // The loaded slot's context as the icon draws it: what it holds and what the prompt cache
    // already keeps of that, set from /slots (see acceptSlots). 0 until a slot has been read.
    property int ctxUsed: 0
    property int ctxCached: 0
    property int ctxCap: 0
    // The slot decodes with draft proposals (`A3I_MTP`, `../DOSSIER.md` §4.31), so a verified group is three tokens.
    readonly property bool slotSpeculative: !!(root.currentSlot && root.currentSlot.speculative)
    // The speedometer behind the icon's map: the recent answer rates of the loaded
    // model against the fastest rate benched on this machine. The average rides the
    // governor's request log (`/a3i/requests`, the same `timings` the dashboard
    // reads); the ceiling is the best written rate of the benchmarks the widget has
    // kept, or 30 tok/s until the first benchmark teaches it a number.
    property real speedAvg: -1
    property string speedModelId: ""
    // The kept answer rates of the loaded model, {tok, ms}, newest last, at most 12.
    property var speedRates: []
    // The last `/a3i/requests` id read, and the governor instance it belongs to; a
    // restarted governor numbers its requests again.
    property int requestsSeen: -1
    property string requestsInstance: ""
    readonly property real speedTop: {
        var best = 0;
        for (var id in root.benchmarks) {
            var write = Number((root.benchmarks[id] || {}).write);
            if (write > best) {
                best = write;
            }
        }
        return best > 0 ? best : 30;
    }
    // Reading uses the recent answer rate, never the much faster prompt rate.
    readonly property real speed: {
        if (!root.currentSlot || !root.busy) {
            return 0;
        }
        var avg = root.speedModelId === root.slotModelId ? root.speedAvg : -1;
        if (!(avg > 0)) {
            avg = Number((root.benchmarks[String(root.slotModelId)] || {}).write);
        }
        var live = root.phase === "writing" ? root.tokRate : -1;
        var rate = live > 0 && avg > 0 ? 0.35 * avg + 0.65 * live : live > 0 ? live : avg;
        return rate > 0 ? Math.min(1, rate / root.speedTop) : 0;
    }

    readonly property var llamaUnit: root.units["a3i-llama.service"] || null
    readonly property var governorUnit: root.units["a3i-governor.service"] || null
    readonly property var updateTimer: root.units["a3i-update.timer"] || null
    readonly property bool updateInstalled: !!root.updateTimer && root.updateTimer.LoadState === "loaded"
    // The setting is the timer itself, which install.sh reads too. A switch's change holds
    // until systemctl show has the timer's new state.
    property int autoUpdateAsked: -1
    readonly property bool autoUpdate: root.autoUpdateAsked >= 0 ? root.autoUpdateAsked === 1
        : root.updateInstalled && root.updateTimer.UnitFileState === "enabled"
    // install.sh's update state (state, release, from, reason, alive). An update holds the frame
    // orange while it builds and while it restarts the services, over the red their restart would
    // show; one that needs root holds it orange until someone runs it. A built update that waits
    // for a quiet moment to restart can wait all day: the icon goes back to the model, and the
    // tooltip and the popup say what it waits for.
    readonly property var update: root.units["a3i-update-state"] || {}
    readonly property bool updating: root.update.alive === "1" && root.update.state === "applying"
    readonly property bool updateWaiting: root.update.alive === "1" && root.update.state === "waiting"
    // Percent of llama-server's build done; -1 while an update does anything else.
    readonly property int buildProgress: root.updating && root.update.progress ? Number(root.update.progress) : -1
    readonly property bool updateNeedsPermission: root.update.state === "needs-permission"
    readonly property bool updateFailed: root.update.state === "failed" && root.update.alive !== "1"
    readonly property string updateLine: {
        if (root.updateWaiting) {
            return i18n("a3i %1 is ready. It restarts by itself once no model is loaded or nobody is at the desktop; eject the model to finish now", root.update.release);
        }
        if (root.buildProgress >= 0) {
            return i18n("Building a3i %1 · %2%", root.update.release, root.buildProgress);
        }
        if (root.updating) {
            return i18n("Updating a3i to %1…", root.update.release);
        }
        if (root.updateNeedsPermission) {
            return i18n("a3i %1 needs your password (%2): Apply update", root.update.release, root.update.reason);
        }
        if (root.updateFailed) {
            return i18n("Update to %1 failed: %2", root.update.release, root.update.reason);
        }
        return "";
    }
    // Between a click on Check for updates and the end of the run it started.
    property bool checking: false
    // How the last run ended, from the same state: an update over before anyone looked, or one
    // that restarted Plasma Shell and this widget with it, still says so.
    readonly property string updateResult: {
        if (root.checking) {
            return i18n("Looking for an update…");
        }
        if (root.update.state === "skipped") {
            return i18n("No update, %1: %2", root.updateTime, root.update.reason);
        }
        if (root.update.state !== "current") {
            return "";
        }
        if (root.update.from && root.update.from !== root.update.release) {
            return i18n("Updated a3i from %1 to %2, %3", root.update.from, root.update.release, root.updateTime);
        }
        return i18n("a3i %1 is the newest, checked %2", root.update.release, root.updateTime);
    }
    // The time of day, with the date before it unless it is today's.
    readonly property string updateTime: {
        var at = new Date(root.update.at || "");
        if (isNaN(at.getTime())) {
            return "";
        }
        var time = at.toLocaleTimeString(Qt.locale(), Locale.ShortFormat);
        return at.toDateString() === new Date().toDateString() ? time
            : at.toLocaleDateString(Qt.locale(), Locale.ShortFormat) + " " + time;
    }
    // The icon's frame: an error, or an update that is going on or waits for a password.
    readonly property string rim: root.updating ? "update"
        : root.phase === "error" || root.updateFailed ? "error"
        : root.updateNeedsPermission ? "update"
        : ""
    // Running, or not known yet.
    readonly property bool llamaRunning: !root.llamaUnit || !root.llamaUnit.ActiveState
        || ["active", "activating", "reloading"].indexOf(root.llamaUnit.ActiveState) !== -1

    // The first rule that matches decides the phase and the headline.
    readonly property var stateInfo: {
        var llama = root.llamaUnit || {};
        var governor = root.governorUnit || {};
        if (llama.LoadState === "not-found") {
            return { phase: "offline", headline: i18n("a3i services are not installed") };
        }
        if (llama.ActiveState === "inactive" && llama.ConditionTimestampMonotonic === "0") {
            return { phase: "offline", headline: i18n("a3i has not started yet") };
        }
        if (llama.ConditionResult === "no") {
            return { phase: "error", headline: i18n("Kernel argument missing: a3i-llama will not start") };
        }
        if (llama.ActiveState === "failed") {
            return { phase: "error", headline: i18n("a3i-llama failed") };
        }
        if (governor.ActiveState === "failed") {
            return { phase: "error", headline: i18n("a3i-governor failed") };
        }
        if (!root.llamaRunning) {
            return { phase: "offline", headline: i18n("a3i is stopped") };
        }
        if (startGrace.running && !(root.governorUp && root.routerUp)) {
            return { phase: "starting", headline: i18n("Starting a3i…") };
        }
        if (!root.governorUp) {
            return { phase: "offline", headline: i18n("Governor not reachable") };
        }
        if (!root.routerUp) {
            return { phase: "offline", headline: i18n("llama-server not reachable") };
        }
        if (root.loadingModel) {
            return { phase: "loading", headline: i18n("Loading %1…", root.loadingModel.id) };
        }
        if (root.loadedModel) {
            var id = root.loadedModel.id;
            if ((root.processing && root.nDecoded === 0) || root.submitsMoved) {
                return { phase: "reading", headline: i18n("%1 · reading the prompt", id) };
            }
            if (root.processing && root.nDecoded > 0) {
                return { phase: "writing", headline: i18n("%1 · writing", id) };
            }
            if (root.loadedModel.status.value === "sleeping") {
                return { phase: "ready", headline: i18n("%1 · sleeping", id) };
            }
            return { phase: "ready", headline: i18n("%1 · ready", id) };
        }
        if (root.failedModel) {
            return { phase: "error", headline: i18n("%1 failed to load", root.failedModel.id) };
        }
        return { phase: "empty", headline: i18n("No model loaded") };
    }
    readonly property string phase: root.stateInfo.phase
    LabActivity {
        id: lab
        installedPhase: root.phase
    }
    // What the icon and the map draw. An update has its own animation, except over a model at
    // work: the build leaves that running, and the orange frame says the rest.
    readonly property string glyphPhase: root.updating
        && ["loading", "reading", "writing"].indexOf(lab.phase) === -1 ? "updating" : lab.phase
    readonly property string labLine: !lab.active ? ""
        : lab.phase === "loading" ? i18n("Private lab · loading a model")
        : lab.phase === "reading" ? i18n("Private lab · reading the prompt")
        : i18n("Private lab · generating")
    // Why background work waits for power, from the governor: mode mains, battery or low.
    readonly property var power: root.pace && root.pace.power ? root.pace.power : ({})
    readonly property string powerWhy: root.power.why === "saver" ? " · " + i18n("power saver is on")
        : root.power.mode !== "low" ? ""
        : " · " + (root.power.unplugged ? i18n("battery below 20%") : i18n("battery is charging"))
    // Held jobs may use the battery when asked to, unless it is low.
    readonly property bool canRunMemory: root.power.mode === "battery" && !root.power.run_now
        && !!root.pace.memory_queue && root.pace.memory_queue.pending > 0 && root.pace.memory_queue.state === "held"
    readonly property string memoryLine: {
        var queue = root.pace && root.pace.memory_queue;
        if (!queue || !queue.pending) {
            return "";
        }
        switch (queue.state) {
        case "waiting":
            return i18np("%1 memory job waiting", "%1 memory jobs waiting", queue.pending);
        case "running":
            return i18np("%1 memory job running", "%1 memory jobs pending · 1 running", queue.pending);
        case "held":
            return i18np("%1 memory job waiting for power", "%1 memory jobs waiting for power", queue.pending) + root.powerWhy;
        case "paused":
            return i18np("%1 memory job paused: omp has changed", "%1 memory jobs paused: omp has changed", queue.pending);
        default:
            return "";
        }
    }
    readonly property string headline: root.updating ? root.updateLine : root.stateInfo.headline
    readonly property bool busy: root.phase === "reading" || root.phase === "writing"

    // Resident and loading models first, the rest in the router's order.
    readonly property var sortedModels: {
        var first = [];
        var rest = [];
        root.models.forEach(function (model) {
            var value = (model.status || {}).value;
            if (["loaded", "sleeping", "loading", "downloading"].indexOf(value) !== -1) {
                first.push(model);
            } else {
                rest.push(model);
            }
        });
        return first.concat(rest);
    }

    readonly property string servicesLine: {
        if (!root.llamaUnit && !root.governorUnit) {
            return i18n("Services: unknown");
        }
        return "a3i-llama " + ((root.llamaUnit || {}).ActiveState || "?")
            + " · a3i-governor " + ((root.governorUnit || {}).ActiveState || "?");
    }

    Plasmoid.icon: "cpu"
    Plasmoid.status: root.rim !== "" ? PlasmaCore.Types.NeedsAttentionStatus
        : ["starting", "loading", "reading", "writing"].indexOf(lab.phase) !== -1 ? PlasmaCore.Types.ActiveStatus
        : PlasmaCore.Types.PassiveStatus
    toolTipMainText: "a3i"
    toolTipSubText: [root.labLine, root.headline, root.updating ? "" : root.updateLine,
        root.activityLine(), root.memoryLine, root.paceLine(), root.gpuLine()].filter(function (line) {
        return line.length > 0;
    }).join("\n")

    function firstModel(values) {
        for (var i = 0; i < root.models.length; i++) {
            var status = root.models[i].status || {};
            if (values.indexOf(status.value) !== -1) {
                return root.models[i];
            }
        }
        return null;
    }

    // next_token is an array of one object; tolerate a bare object.
    function decodedOf(slot) {
        if (!slot || !slot.next_token) {
            return 0;
        }
        var next = Array.isArray(slot.next_token) ? slot.next_token[0] : slot.next_token;
        return next && typeof next.n_decoded === "number" ? next.n_decoded : 0;
    }

    function formatCount(n) {
        return Number(n).toLocaleString(Qt.locale(), 'f', 0);
    }

    function formatMs(us) {
        return Number((us / 1000).toFixed(1)).toString();
    }

    function activityLine() {
        var rate = root.tokRate >= 0 ? " · " + i18n("%1 tok/s", Number(root.tokRate).toLocaleString(Qt.locale(), 'f', 1)) : "";
        if (root.phase === "reading") {
            return i18n("%1 prompt tokens", root.formatCount(root.tokCount)) + rate;
        }
        if (root.phase === "writing") {
            return i18n("%1 tokens", root.formatCount(root.tokCount)) + rate;
        }
        return "";
    }

    function formatGiB(bytes) {
        var gib = bytes / 1073741824;
        return Number(gib).toLocaleString(Qt.locale(), 'f', gib >= 10 ? 0 : 1);
    }

    function cacheLine() {
        var cache = root.slotCache;
        if (!cache) {
            return "";
        }
        var parts = [cache.files > 0
            ? i18np("%1 conversation saved, %2 GiB", "%1 conversations saved, %2 GiB", cache.files, root.formatGiB(cache.bytes))
            : i18n("Nothing saved")];
        if (root.diskFree >= 0) {
            parts.push(i18n("%1 GiB free on disk", root.formatGiB(root.diskFree)));
        }
        return parts.join(" · ");
    }

    // The limit is more than the disk could still hold.
    readonly property bool cacheTooLarge: root.cacheLimit > 0 && root.diskFree >= 0 && !!root.slotCache
        && root.cacheLimit * 1073741824 > root.diskFree + root.slotCache.bytes

    function paceLine() {
        if (!root.pace) {
            return "";
        }
        var line;
        if (root.pace.desktop === "in use") {
            line = i18n("Desktop in use · %1 ms slices", root.formatMs(root.pace.budget_us));
        } else if (root.pace.desktop === "idle") {
            line = root.pace.idle_budget_us > 0
                ? i18n("Desktop idle · %1 ms slices", root.formatMs(root.pace.idle_budget_us))
                : i18n("Desktop idle · pacing off");
        } else {
            line = i18n("Idle detection off · %1 ms slices", root.formatMs(root.pace.budget_us));
        }
        if (root.pacedPct > 0) {
            line += " · " + i18n("GPU %1%", root.pacedPct);
        }
        return line;
    }

    // What the GPU itself did between the governor's last two readings.
    function gpuLine() {
        var gpu = root.gpu;
        if (!gpu || gpu.off === null || gpu.off === undefined) {
            return "";
        }
        var parts = [gpu.mhz === null
            ? i18n("GPU off")
            : i18n("GPU %1 MHz, on %2%", Math.round(gpu.mhz), Math.round(100 * (1 - gpu.off)))];
        parts.push(i18n("%1 W", gpu.gpu_w.toFixed(1)));
        if (gpu.die_c > 0) {
            parts.push(i18n("%1 °C", Math.round(gpu.die_c)));
        }
        return parts.join(" · ");
    }

    // One request to the governor. done(status, text) runs once; status 0 means
    // unreachable, aborted, or given up on by poll() after limitMs (30 s unless
    // given; 0 waits for as long as it takes).
    function http(method, path, body, done, key, limitMs) {
        var xhr = new XMLHttpRequest();
        var entry = { xhr: xhr, started: Date.now(), limitMs: limitMs === undefined ? 30000 : limitMs, finished: false, done: done };
        root.pending[key] = entry;
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== XMLHttpRequest.DONE || entry.finished) {
                return;
            }
            entry.finished = true;
            if (root.pending[key] === entry) {
                delete root.pending[key];
            }
            done(xhr.status, xhr.responseText);
        };
        xhr.open(method, root.baseUrl + path);
        if (body !== null) {
            xhr.setRequestHeader("Content-Type", "application/json");
            xhr.send(JSON.stringify(body));
        } else {
            xhr.send();
        }
    }

    function poll() {
        var now = Date.now();
        Object.keys(root.pending).forEach(function (key) {
            var entry = root.pending[key];
            if (entry.limitMs > 0 && now - entry.started > entry.limitMs && !entry.finished) {
                entry.finished = true;
                delete root.pending[key];
                entry.xhr.abort();
                entry.done(0, "");
            }
        });
        if (!root.pending["status"]) {
            root.http("GET", "/a3i/status", null, root.acceptStatus, "status");
        }
        if (!root.pending["models"]) {
            root.http("GET", "/models", null, root.acceptModels, "models");
        }
        if (!root.gpuAbsent && !root.pending["gpu"]) {
            root.http("GET", "/a3i/gpu", null, root.acceptGpu, "gpu");
        }
        var loaded = root.loadedModel;
        if (loaded && loaded.status.value === "loaded") {
            if (!root.pending["slots"]) {
                var id = String(loaded.id);
                // autoload=false: a GET that names a model loads it otherwise.
                root.http("GET", "/slots?model=" + encodeURIComponent(id) + "&autoload=false", null, function (code, text) {
                    root.acceptSlots(id, code, text);
                }, "slots");
            }
            if (!root.pending["requests"]) {
                // The answer rates the icon's speedometer averages. since= only asks
                // for what is new; the first read of a governor (or after its restart,
                // marked by `instance`) takes the whole retained list.
                var path = "/a3i/requests";
                if (root.requestsSeen >= 0) {
                    path += "?since=" + root.requestsSeen;
                }
                root.http("GET", path, null, root.acceptRequests, "requests");
            }
        } else if (!loaded) {
            root.slot = null;
            root.tokRate = -1;
            root.prevTok = null;
        }
    }

    // The icon's speedometer: tokens written per second over the recent
    // completions of the loaded model, from the governor's retained answers.
    // Weighted by tokens, so a short answer does not outvote a long one.
    function acceptRequests(code, text) {
        if (code !== 200) {
            return;
        }
        var parsed;
        try {
            parsed = JSON.parse(text);
        } catch (error) {
            return;
        }
        if (parsed.instance && parsed.instance !== root.requestsInstance) {
            root.requestsInstance = String(parsed.instance);
            root.requestsSeen = -1;
        }
        if (typeof parsed.last === "number") {
            root.requestsSeen = parsed.last;
        }
        var loaded = root.loadedModel;
        var id = loaded ? String(loaded.id) : "";
        var rows = Array.isArray(parsed.requests) ? parsed.requests : [];
        // The rates kept, oldest first: the list is bounded and the average rides
        // the recent ones, so the token weights are capped at the newest dozen.
        // A different model starts the ring again: a faster model's turns are not
        // this one's slowness.
        var rates = id === root.speedModelId ? root.speedRates : [];
        for (var i = 0; i < rows.length; i++) {
            var r = rows[i];
            var t = r.timings || {};
            var tok = Number(t.predicted_n) || 0;
            var ms = Number(t.predicted_ms) || 0;
            if (String(r.model || "") !== id || tok <= 0 || ms <= 0) {
                continue;
            }
            rates.push({ tok: tok, ms: ms });
        }
        while (rates.length > 12) {
            rates.shift();
        }
        root.speedRates = rates;
        if (rates.length > 0) {
            var tokens = 0, millis = 0;
            for (var k = 0; k < rates.length; k++) {
                tokens += rates[k].tok;
                millis += rates[k].ms;
            }
            root.speedAvg = tokens * 1000 / millis;
            root.speedModelId = id;
        }
    }

    function acceptStatus(code, text) {
        if (code === 200) {
            var parsed;
            try {
                parsed = JSON.parse(text);
            } catch (error) {
                root.pace = null;
                return;
            }
            var now = Date.now();
            var prev = root.prevPace;
            if (prev && prev.pace && parsed.pace) {
                var dBusy = parsed.pace.busy_us - prev.pace.busy_us;
                var dMs = now - root.prevPaceAt;
                root.submitsMoved = parsed.pace.submits > prev.pace.submits;
                root.pacedPct = dBusy < 0 || parsed.pace.submits < prev.pace.submits || dMs <= 0
                    ? -1 : Math.max(0, Math.min(100, Math.round(100 * dBusy / (dMs * 1000))));
            } else {
                root.submitsMoved = false;
                root.pacedPct = -1;
            }
            root.prevPace = parsed;
            root.prevPaceAt = now;
            root.pace = parsed;
            root.governorUp = true;
            if (root.cacheAsked >= 0 && parsed.slot_cache && parsed.slot_cache.limit_gb === root.cacheAsked) {
                root.cacheAsked = -1;
            }
            // A popup open before the first status has had no directory to ask df about.
            if (root.expanded && root.diskFree < 0) {
                root.pollDisk();
            }
        } else if (code === 0 || code === 502) {
            root.governorUp = false;
            root.gpuAbsent = false;
            root.pace = null;
            root.prevPace = null;
            root.pacedPct = -1;
            root.submitsMoved = false;
            root.pollServices();
        } else {
            // A governor without /a3i/status, or one that cannot read the block.
            root.governorUp = true;
            root.pace = null;
            root.prevPace = null;
            root.pacedPct = -1;
            root.submitsMoved = false;
        }
    }

    function acceptGpu(code, text) {
        root.gpu = null;
        if (code === 200) {
            try {
                root.gpu = JSON.parse(text);
            } catch (error) {
                console.warn("a3i: unreadable /a3i/gpu: " + error);
            }
        } else if (code !== 0 && code !== 502) {
            root.gpuAbsent = true;
        }
    }

    function acceptModels(code, text) {
        if (code === 200) {
            try {
                root.models = JSON.parse(text).data || [];
                root.routerUp = true;
                return;
            } catch (error) {
                console.warn("a3i: unreadable /models: " + error);
            }
        }
        root.routerUp = false;
        root.models = [];
        root.slot = null;
        root.pollServices();
    }

    function acceptSlots(id, code, text) {
        if (code !== 200) {
            return;
        }
        var parsed;
        try {
            parsed = JSON.parse(text);
        } catch (error) {
            return;
        }
        if (!Array.isArray(parsed) || parsed.length === 0) {
            return;
        }
        var slot = parsed[0];
        var decoded = root.decodedOf(slot);
        // n_prompt_tokens is the whole context: cached, read and written tokens
        // (cache + processed + n_decoded equals it). It can be reported negative while
        // predicting, so an implausible answer keeps the last one the icon drew.
        if (id !== root.slotModelId) {
            root.ctxUsed = 0;
            root.ctxCached = 0;
            root.ctxCap = 0;
        }
        var used = Math.max(0, slot.n_prompt_tokens || 0);
        var cap = Math.max(0, slot.n_ctx || 0);
        if (used > 0 && cap > 0) {
            root.ctxUsed = used;
            root.ctxCached = Math.min(used, Math.max(0, slot.n_prompt_tokens_cache || 0));
            root.ctxCap = cap;
        }
        var kind = decoded > 0 ? "decoded" : "prompt";
        var count = decoded > 0 ? decoded : (slot.n_prompt_tokens_processed || 0);
        var now = Date.now();
        var prev = root.prevTok;
        if (id !== root.slotModelId) {
            prev = null;
        }
        if (prev && prev.kind === kind && count > prev.count && now > prev.at) {
            root.tokRate = (count - prev.count) / ((now - prev.at) / 1000);
        } else {
            root.tokRate = -1;
        }
        // An unchanged count keeps the older sample, so the next rate spans the whole stretch.
        if (!prev || prev.kind !== kind || count !== prev.count) {
            root.prevTok = { kind: kind, count: count, at: now };
        }
        root.tokCount = count;
        root.slotModelId = id;
        root.slot = slot;
    }

    function pollServices() {
        unitsSource.connectSource(root.unitsCommand);
    }

    function acceptUnits(stdout) {
        var found = {};
        String(stdout || "").split(/\n\s*\n/).forEach(function (block) {
            var unit = {};
            block.split("\n").forEach(function (line) {
                var split = line.indexOf("=");
                if (split > 0) {
                    unit[line.slice(0, split)] = line.slice(split + 1);
                }
            });
            if (unit.Id) {
                found[unit.Id] = unit;
            }
        });
        root.units = found;
        // A unit systemd restarts after a crash is not a start: that stays "not reachable".
        if (["a3i-llama.service", "a3i-governor.service"].some(function (id) {
            var unit = found[id];
            return !!unit && unit.ActiveState === "activating" && String(unit.SubState).indexOf("auto-restart") !== 0;
        })) {
            startGrace.restart();
        }
        var timer = found["a3i-update.timer"];
        if (root.autoUpdateAsked >= 0 && timer && (timer.UnitFileState === "enabled") === (root.autoUpdateAsked === 1)) {
            root.autoUpdateAsked = -1;
        }
    }

    function showMessage(text, isError) {
        root.actionMessage = text;
        root.actionIsError = isError;
        messageTimer.restart();
    }

    function modelAction(path, id) {
        root.http("POST", path, { model: id }, function (code, text) {
            var parsed = null;
            try {
                parsed = JSON.parse(text);
            } catch (error) {
            }
            if (code === 200 && parsed && parsed.success) {
                root.poll();
                return;
            }
            if (code === 0) {
                root.showMessage(i18n("Governor not reachable"), true);
            } else if (parsed && parsed.error && parsed.error.message) {
                root.showMessage(String(parsed.error.message), true);
            } else {
                root.showMessage(i18n("HTTP %1", code), true);
            }
            root.poll();
        }, path + " " + id);
    }

    function ejectModel(id) {
        root.modelAction("/models/unload", id);
    }

    function loadModel(id) {
        root.modelAction("/models/load", id);
    }

    function runAction(command) {
        actionSource.connectSource(command);
    }

    // Turns the cache on with `gb` GiB, or off with 0, now and for the governor's next start.
    function setSlotCache(gb) {
        root.cacheAsked = gb;
        cacheSource.connectSource(root.slotCacheCommand + " " + gb);
    }

    function runMemory() {
        root.http("POST", "/a3i/memory/run", null, function (code, text) {
            root.showMessage(code === 200 ? i18n("Memory jobs start within 15 seconds")
                : code === 0 ? i18n("Governor not reachable") : i18n("Not now: HTTP %1", code), code !== 200);
            root.poll();
        }, "memory");
    }

    function clearSlotCache() {
        root.http("DELETE", "/a3i/slots", null, function (code, text) {
            var removed = -1;
            try {
                removed = JSON.parse(text).removed;
            } catch (error) {
            }
            if (code === 200 && removed >= 0) {
                root.showMessage(i18np("Deleted %1 saved conversation", "Deleted %1 saved conversations", removed), false);
            } else {
                root.showMessage(code === 0 ? i18n("Governor not reachable") : i18n("Deleting failed: HTTP %1", code), true);
            }
            root.poll();
            root.pollDisk();
        }, "clear");
    }

    function pollDisk() {
        if (root.slotCache) {
            var dir = String(root.slotCache.dir).replace(/'/g, "'\\''");
            diskSource.connectSource("df -B1 --output=avail -- '" + dir + "'");
        }
    }

    function restartServices() {
        root.runAction("systemctl --user restart a3i-llama.service a3i-governor.service");
    }

    function stopServices() {
        root.runAction("systemctl --user stop a3i-governor.service a3i-llama.service");
    }

    function startServices() {
        root.runAction("systemctl --user start a3i-llama.service a3i-governor.service");
    }

    // In Konsole, where sudo can ask for the password: the newest main, as from the
    // README's install line.
    function applyUpdate() {
        root.runAction("setsid -f konsole -e bash -c '\"$HOME/a3i/install.sh\"; echo; read -rp \"a3i: Enter closes this window \"'");
    }

    function setAutoUpdate(on) {
        root.autoUpdateAsked = on ? 1 : 0;
        root.runAction("systemctl --user " + (on ? "enable" : "disable") + " --now a3i-update.timer");
    }

    function checkForUpdates() {
        root.checking = true;
        // From the icon's menu the popup is closed, and it is where the answer appears.
        root.expanded = true;
        checkSource.connectSource("systemctl --user start a3i-update.service");
    }

    function openLogs() {
        // setsid -f returns at once, so the data source does not wait on Konsole.
        root.runAction("setsid -f konsole -e journalctl --user -f -u a3i-llama.service -u a3i-governor.service");
    }

    function copyUrl() {
        var url = root.baseUrl + "/v1";
        clip.text = url;
        clip.selectAll();
        clip.copy();
        root.showMessage(i18n("Copied %1", url), false);
    }

    function ejectCurrent() {
        var model = root.loadedModel || root.loadingModel;
        if (model) {
            root.ejectModel(model.id);
        }
    }

    function openWingsuit() {
        if (root.hasWingsuit && !root.wingsuitReason) {
            actionSource.connectSource("systemd-run --user --quiet --collect --property=LimitCORE=0"
                + " --unit=app-io.github.mercurious.a3i.Wingsuit \"$HOME/a3i/deps/wingsuit/a3i-wingsuit\"")
        }
    }

    function openChat() {
        if (root.loadedModel) {
            Qt.openUrlExternally(root.baseUrl + "/a3i/chat?model=" + encodeURIComponent(root.loadedModel.id));
        }
    }

    // The governor's dashboard. Its button needs the governor alone, so a load can be watched.
    function openDashboard() {
        Qt.openUrlExternally(root.baseUrl + "/a3i/dashboard");
    }

    function openAbout() {
        Qt.openUrlExternally("https://github.com/mercurious/a3i");
    }

    function formatRate(rate) {
        return Number(rate).toLocaleString(Qt.locale(), 'f', rate >= 100 ? 0 : 1);
    }

    // Reads a fixed prompt of about 500 tokens without the prompt cache, then
    // writes 128 tokens, and keeps both rates for the model. It runs under the
    // pace in force, which with someone clicking the button is the desktop's.
    function runBenchmark() {
        if (!root.canBenchmark) {
            return;
        }
        var id = String(root.loadedModel.id);
        var sentence = "A time slice is a short stretch of GPU work submitted on its own, so the desktop can draw between slices. ";
        var prompt = "Benchmark " + Date.now() + ". " + sentence.repeat(22) + "\nContinue:";
        root.benchmarking = true;
        root.actionMessage = i18n("Benchmarking %1…", id);
        root.actionIsError = false;
        messageTimer.stop();
        root.http("POST", "/completion", {
            model: id,
            prompt: prompt,
            n_predict: 128,
            ignore_eos: true,
            cache_prompt: false
        }, function (code, text) {
            root.benchmarking = false;
            var timings = null;
            try {
                var parsed = JSON.parse(text);
                timings = parsed.timings || null;
                if (!timings && parsed.error) {
                    root.showMessage(String(parsed.error.message), true);
                    return;
                }
            } catch (error) {
            }
            if (code !== 200 || !timings) {
                root.showMessage(code === 0 ? i18n("Governor not reachable") : i18n("Benchmark failed: HTTP %1", code), true);
                return;
            }
            var all = Object.assign({}, root.benchmarks);
            all[id] = { read: timings.prompt_per_second, write: timings.predicted_per_second, at: Date.now() };
            Plasmoid.configuration.benchmarks = JSON.stringify(all);
            root.showMessage(i18n("%1 reads %2 and writes %3 tokens a second", id,
                root.formatRate(timings.prompt_per_second), root.formatRate(timings.predicted_per_second)), false);
        }, "benchmark", 0);
    }

    onExpandedChanged: if (root.expanded) {
        root.pollServices();
        root.pollDisk();
    }

    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            readonly property var target: root.loadedModel || root.loadingModel
            text: !target ? "" : root.busy
                ? i18n("Eject %1 (stops the running request)", target.id)
                : i18n("Eject %1", target.id)
            icon.name: "media-eject"
            visible: !!target
            onTriggered: root.ejectCurrent()
        },
        PlasmaCore.Action {
            text: root.loadedModel ? i18n("Chat with %1", root.loadedModel.id) : ""
            icon.name: "view-conversation-balloon"
            visible: root.canTalk
            onTriggered: root.openChat()
        },
        PlasmaCore.Action {
            text: root.wingsuitReason ? i18n("Open Wingsuit (%1)", root.wingsuitReason) : i18n("Open Wingsuit")
            icon.name: "audio-input-microphone"
            visible: root.hasWingsuit
            enabled: !root.wingsuitReason
            onTriggered: root.openWingsuit()
        },
        PlasmaCore.Action {
            text: i18n("Open dashboard")
            icon.name: "office-chart-line"
            visible: root.governorUp
            onTriggered: root.openDashboard()
        },
        PlasmaCore.Action {
            text: root.loadedModel ? i18n("Benchmark %1", root.loadedModel.id) : ""
            icon.name: "speedometer"
            visible: root.canTalk
            enabled: root.canBenchmark
            onTriggered: root.runBenchmark()
        },
        PlasmaCore.Action {
            text: i18n("Copy API URL")
            icon.name: "edit-copy"
            onTriggered: root.copyUrl()
        },
        PlasmaCore.Action {
            isSeparator: true
        },
        PlasmaCore.Action {
            text: i18n("Restart a3i")
            icon.name: "view-refresh"
            onTriggered: root.restartServices()
        },
        PlasmaCore.Action {
            text: root.llamaRunning ? i18n("Stop a3i") : i18n("Start a3i")
            icon.name: root.llamaRunning ? "media-playback-stop" : "media-playback-start"
            onTriggered: root.llamaRunning ? root.stopServices() : root.startServices()
        },
        PlasmaCore.Action {
            text: i18n("Show log")
            icon.name: "utilities-terminal"
            onTriggered: root.openLogs()
        },
        PlasmaCore.Action {
            isSeparator: true
        },
        PlasmaCore.Action {
            text: root.updateNeedsPermission || root.updateFailed
                ? i18n("Apply update %1…", root.update.release) : i18n("Update a3i…")
            icon.name: "system-software-update"
            enabled: !root.updating && !root.updateWaiting
            onTriggered: root.applyUpdate()
        },
        PlasmaCore.Action {
            text: i18n("Check for updates")
            icon.name: "system-software-update"
            visible: root.updateInstalled
            enabled: !root.checking && !root.updating && !root.updateWaiting
            onTriggered: root.checkForUpdates()
        }
    ]

    // The clipboard is reached through a text control's copy().
    TextEdit {
        id: clip
        visible: false
    }

    Plasma5Support.DataSource {
        id: unitsSource
        engine: "executable"
        connectedSources: []
        onNewData: function (sourceName, data) {
            root.acceptUnits(data.stdout);
            disconnectSource(sourceName);
        }
    }

    Plasma5Support.DataSource {
        id: cacheSource
        engine: "executable"
        connectedSources: []
        onNewData: function (sourceName, data) {
            disconnectSource(sourceName);
            if (data["exit code"] !== 0) {
                root.cacheAsked = -1;
                root.showMessage(String(data.stderr || "").trim() || i18n("Command failed"), true);
            }
            root.poll();
            root.pollDisk();
        }
    }

    Plasma5Support.DataSource {
        id: diskSource
        engine: "executable"
        connectedSources: []
        onNewData: function (sourceName, data) {
            disconnectSource(sourceName);
            var lines = String(data.stdout || "").trim().split("\n");
            var free = lines.length > 1 ? Number(lines[1].trim()) : NaN;
            root.diskFree = isNaN(free) ? -1 : free;
        }
    }

    Plasma5Support.DataSource {
        id: actionSource
        engine: "executable"
        connectedSources: []
        onNewData: function (sourceName, data) {
            disconnectSource(sourceName);
            if (data["exit code"] !== 0) {
                root.autoUpdateAsked = -1;
                root.showMessage(String(data.stderr || "").trim() || i18n("Command failed"), true);
            }
            root.pollServices();
            root.poll();
        }
    }

    // Returns when the run is over, which can be hours if a built update waits to restart.
    Plasma5Support.DataSource {
        id: checkSource
        engine: "executable"
        connectedSources: []
        onNewData: function (sourceName, data) {
            disconnectSource(sourceName);
            root.checking = false;
            if (data["exit code"] !== 0) {
                root.showMessage(String(data.stderr || "").trim() || i18n("Command failed"), true);
            }
            root.pollServices();
            root.poll();
        }
    }

    Timer {
        interval: root.pollMs
        repeat: true
        running: true
        triggeredOnStart: true
        onTriggered: root.poll()
    }

    // The services are coming up: restarted while systemd has one activating, and run out this
    // long after, by when both answer or the reason they do not is worth showing.
    Timer {
        id: startGrace
        interval: 10000
    }

    Timer {
        // An update or a start is over in seconds, so its animation ends with it.
        interval: root.updating || root.phase === "starting" ? 2000 : 10000
        repeat: true
        running: true
        triggeredOnStart: true
        onTriggered: {
            root.pollServices();
            if (root.expanded) {
                root.pollDisk();
            }
        }
    }

    Timer {
        id: messageTimer
        interval: 6000
        onTriggered: root.actionMessage = ""
    }

    // The private worker reports activity, never context or model identity.
    component StatusGlyph: Glyph {
        phase: root.glyphPhase
        rim: root.rim
        buildProgress: root.buildProgress
        ctxUsed: lab.active ? 0 : root.ctxUsed
        ctxCached: lab.active ? 0 : root.ctxCached
        ctxCap: lab.active ? 0 : root.ctxCap
        speculative: !lab.active && root.slotSpeculative
        speed: lab.active ? 0 : root.speed
    }

    compactRepresentation: Item {
        id: compact

        Layout.minimumWidth: root.horizontalPanel ? height : 0
        Layout.preferredWidth: root.horizontalPanel ? height : -1
        Layout.maximumWidth: root.horizontalPanel ? height : Infinity
        Layout.minimumHeight: root.horizontalPanel ? 0 : width
        Layout.preferredHeight: root.horizontalPanel ? -1 : width
        Layout.maximumHeight: root.horizontalPanel ? Infinity : width
        Accessible.name: "a3i: " + (root.labLine || root.headline)

        Rectangle {
            anchors.fill: parent
            radius: 5
            color: Kirigami.Theme.textColor
            opacity: compactMouse.containsMouse ? 0.12 : 0.06
        }

        StatusGlyph {
            anchors.centerIn: parent
            size: Math.max(8, 2 * Math.floor((Math.min(compact.width, compact.height) - 2 * Kirigami.Units.smallSpacing) / 2))
        }

        MouseArea {
            id: compactMouse
            // A press on the icon takes focus from an open popup, which closes it
            // before the click arrives; toggle from the state at the press.
            property bool wasExpanded: false
            anchors.fill: parent
            hoverEnabled: true
            onPressed: wasExpanded = root.expanded
            onClicked: root.expanded = !wasExpanded
        }
    }

    fullRepresentation: Item {
        id: popup

        implicitWidth: 460
        // Tall enough for up to six model rows; more scroll.
        implicitHeight: content.implicitHeight + 32
        Layout.minimumWidth: implicitWidth
        Layout.minimumHeight: implicitHeight

        ColumnLayout {
            id: content
            anchors.fill: parent
            anchors.margins: 16
            spacing: 12

            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                StatusGlyph {
                    size: 28
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    QQC2.Label {
                        text: "a3i"
                        font.bold: true
                        font.pixelSize: 17
                    }
                    QQC2.Label {
                        Layout.fillWidth: true
                        text: root.labLine || root.headline
                        color: Kirigami.Theme.disabledTextColor
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }
                }

                RowLayout {
                    spacing: 4

                    IconButton {
                        icon.name: "view-conversation-balloon"
                        text: root.loadedModel ? i18n("Chat with %1", root.loadedModel.id) : i18n("Chat (load a model first)")
                        enabled: root.canTalk
                        onClicked: root.openChat()
                    }
                    IconButton {
                        icon.name: "office-chart-line"
                        text: root.governorUp ? i18n("Open dashboard") : i18n("Dashboard (governor not reachable)")
                        enabled: root.governorUp
                        onClicked: root.openDashboard()
                    }
                    IconButton {
                        icon.name: "speedometer"
                        text: root.benchmarking ? i18n("Benchmarking…")
                            : root.loadedModel ? i18n("Benchmark %1", root.loadedModel.id)
                            : i18n("Benchmark (load a model first)")
                        enabled: root.canBenchmark
                        onClicked: root.runBenchmark()
                    }
                    IconButton {
                        icon.name: "edit-copy"
                        text: i18n("Copy API URL")
                        onClicked: root.copyUrl()
                    }
                    IconButton {
                        icon.name: "utilities-terminal"
                        text: i18n("Show log")
                        onClicked: root.openLogs()
                    }
                    IconButton {
                        icon.name: "help-about"
                        text: i18n("About a3i")
                        onClicked: root.openAbout()
                    }
                }
            }

            // The engine's work as a map as wide as the popup: the icon's drawing
            // (Glyph) over the whole width — the resident row, the context upward,
            // the cached stretch in accent, the same reading sweep and writing
            // field — with as many cells of about 15 px as the width holds.
            StatusGlyph {
                visible: root.glyphPhase !== "empty"
                Layout.fillWidth: true
                Layout.preferredHeight: 128
                field: 15
            }

            ColumnLayout {
                id: activity
                readonly property string activityText: root.activityLine()
                readonly property string paceText: root.paceLine()
                readonly property string gpuText: root.gpuLine()
                Layout.fillWidth: true
                spacing: 2
                visible: activityText.length > 0 || root.memoryLine.length > 0 || paceText.length > 0 || gpuText.length > 0

                QQC2.Label {
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: activity.activityText
                    font.pixelSize: 12
                    elide: Text.ElideRight
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: root.memoryLine.length > 0
                    spacing: 8

                    QQC2.Label {
                        Layout.fillWidth: true
                        text: root.memoryLine
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                    }
                    QQC2.Button {
                        visible: root.canRunMemory
                        text: i18n("Run now")
                        QQC2.ToolTip.text: i18n("Uses the battery: loads the memory model if needed, and may unload another")
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        onClicked: root.runMemory()
                    }
                }
                QQC2.Label {
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: activity.paceText
                    color: Kirigami.Theme.disabledTextColor
                    font.pixelSize: 11
                    elide: Text.ElideRight
                }
                QQC2.Label {
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: activity.gpuText
                    color: Kirigami.Theme.disabledTextColor
                    font.pixelSize: 11
                    elide: Text.ElideRight
                }
            }

            RowLayout {
                visible: root.hasWingsuit
                Layout.fillWidth: true
                spacing: 8

                QQC2.Button {
                    icon.name: "audio-input-microphone"
                    text: i18n("Open Wingsuit")
                    enabled: !root.wingsuitReason
                    Accessible.description: wingsuitStatus.text
                    onClicked: root.openWingsuit()
                }
                QQC2.Label {
                    id: wingsuitStatus
                    Layout.fillWidth: true
                    text: root.wingsuitReason || i18n("Experimental")
                    color: root.wingsuitReason ? Kirigami.Theme.textColor : Kirigami.Theme.disabledTextColor
                    font.pixelSize: 11
                    wrapMode: Text.WordWrap
                }
            }

            QQC2.Label {
                text: i18n("Models")
                color: Kirigami.Theme.disabledTextColor
                font.pixelSize: 11
                font.bold: true
            }

            QQC2.ScrollView {
                id: modelList
                Layout.fillWidth: true
                contentWidth: availableWidth
                // The rows are all the same height, so six of them are this share of the list.
                Layout.preferredHeight: root.models.length > 6
                    ? rows.implicitHeight * 6 / root.models.length : rows.implicitHeight
                clip: true
                QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff

                ColumnLayout {
                    id: rows
                    width: modelList.availableWidth
                    spacing: 6

                    Repeater {
                        model: root.routerUp ? root.sortedModels : []
                        delegate: ModelRow {
                            required property var modelData
                            entry: modelData
                            busy: root.busy
                            loadedId: root.loadedModel ? String(root.loadedModel.id) : ""
                            bench: root.benchmarks[String(modelData.id)] || null
                            onEject: function (id) {
                                root.ejectModel(id);
                            }
                            onLoad: function (id) {
                                root.loadModel(id);
                            }
                        }
                    }

                    QQC2.Label {
                        visible: root.routerUp && root.models.length === 0
                        Layout.fillWidth: true
                        text: i18n("No models under ~/models")
                        color: Kirigami.Theme.disabledTextColor
                        wrapMode: Text.WordWrap
                    }
                }
            }

            ColumnLayout {
                id: cache
                Layout.fillWidth: true
                spacing: 2
                visible: !!root.slotCache
                // What the size box shows: the governor's limit while the cache is on, the
                // widget's setting while it is off. A change by hand ends the binding; it is set
                // again once the change has gone out.
                readonly property int shownSize: root.cacheLimit > 0 ? root.cacheLimit : Plasmoid.configuration.slotCacheGb

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    QQC2.Switch {
                        id: cacheSwitch
                        Layout.fillWidth: true
                        text: i18n("Keep conversations on disk")
                        checked: root.cacheLimit > 0
                        QQC2.ToolTip.text: i18n("Saves a model's last conversation when another model is loaded or a3i stops, so coming back to it reads only what is new")
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        onToggled: {
                            root.setSlotCache(checked ? cacheSize.value : 0);
                            checked = Qt.binding(function () {
                                return root.cacheLimit > 0;
                            });
                        }
                    }

                    QQC2.SpinBox {
                        id: cacheSize
                        from: 1
                        to: 9999
                        editable: true
                        value: cache.shownSize
                        textFromValue: function (value) {
                            return i18nc("gibibytes", "%1 GiB", value);
                        }
                        valueFromText: function (text) {
                            return parseInt(text, 10) || cache.shownSize;
                        }
                        QQC2.ToolTip.text: i18n("Disk space the saved conversations may take; the least recently used go first")
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        onValueModified: {
                            Plasmoid.configuration.slotCacheGb = value;
                            if (root.cacheLimit > 0) {
                                sizeApply.restart();
                            } else {
                                value = Qt.binding(function () {
                                    return cache.shownSize;
                                });
                            }
                        }
                    }

                    IconButton {
                        icon.name: "edit-clear-history"
                        text: i18n("Delete the saved conversations")
                        enabled: !!root.slotCache && root.slotCache.files > 0
                        onClicked: root.clearSlotCache()
                    }
                }

                QQC2.Label {
                    Layout.fillWidth: true
                    text: root.cacheTooLarge
                        ? root.cacheLine() + " · " + i18n("more than the disk has free")
                        : root.cacheLine()
                    color: root.cacheTooLarge ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.disabledTextColor
                    font.pixelSize: 10
                    elide: Text.ElideRight
                }

                // Typing or holding an arrow sends one change, after a pause.
                Timer {
                    id: sizeApply
                    interval: 800
                    onTriggered: {
                        root.setSlotCache(cacheSize.value);
                        cacheSize.value = Qt.binding(function () {
                            return cache.shownSize;
                        });
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                visible: root.updateInstalled

                QQC2.Switch {
                    id: updateSwitch
                    Layout.fillWidth: true
                    text: i18n("Update a3i automatically")
                    checked: root.autoUpdate
                    QQC2.ToolTip.text: i18n("After login and once a day, moves to the newest a3i and restarts once no model is loaded or nobody is at the desktop")
                    QQC2.ToolTip.visible: hovered
                    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                    onToggled: {
                        root.setAutoUpdate(checked);
                        checked = Qt.binding(function () {
                            return root.autoUpdate;
                        });
                    }
                }

                IconButton {
                    icon.name: "system-software-update"
                    text: i18n("Check for updates")
                    enabled: !root.checking && !root.updating && !root.updateWaiting
                    onClicked: root.checkForUpdates()
                }
            }

            QQC2.Label {
                Layout.fillWidth: true
                visible: root.updateInstalled && root.updateLine.length === 0 && root.updateResult.length > 0
                text: root.updateResult
                color: Kirigami.Theme.disabledTextColor
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                visible: root.updateLine.length > 0 && !root.updating

                QQC2.Label {
                    Layout.fillWidth: true
                    text: root.updateLine
                    color: root.updateFailed ? Kirigami.Theme.negativeTextColor
                        : root.updateWaiting ? Kirigami.Theme.disabledTextColor
                        : Kirigami.Theme.neutralTextColor
                    wrapMode: Text.WordWrap
                }

                QQC2.Button {
                    visible: !root.updateWaiting
                    icon.name: "system-software-update"
                    text: i18n("Apply update…")
                    onClicked: root.applyUpdate()
                }
            }

            QQC2.Label {
                id: message
                Layout.fillWidth: true
                visible: root.actionMessage.length > 0
                text: root.actionMessage
                color: root.actionIsError ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.textColor
                wrapMode: Text.WordWrap
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 1
                color: Kirigami.Theme.textColor
                opacity: 0.12
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                QQC2.Label {
                    Layout.fillWidth: true
                    text: root.servicesLine
                    color: Kirigami.Theme.disabledTextColor
                    font.pixelSize: 10
                    elide: Text.ElideRight
                }

                IconButton {
                    icon.name: "view-refresh"
                    text: i18n("Restart a3i")
                    onClicked: root.restartServices()
                }

                IconButton {
                    icon.name: root.llamaRunning ? "media-playback-stop" : "media-playback-start"
                    text: root.llamaRunning ? i18n("Stop a3i (frees the model's memory)") : i18n("Start a3i")
                    onClicked: root.llamaRunning ? root.stopServices() : root.startServices()
                }
            }
        }
    }

    // 28×28 and icon-only, with the text as its tooltip. A RowLayout sizes its
    // children from the attached Layout properties; width and height are
    // ignored in there.
    component IconButton: QQC2.Button {
        Layout.preferredWidth: 28
        Layout.preferredHeight: 28
        display: QQC2.AbstractButton.IconOnly
        QQC2.ToolTip.text: text
        QQC2.ToolTip.visible: hovered
        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
    }
}
