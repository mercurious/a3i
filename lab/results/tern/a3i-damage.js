var counts = {}, errs = "";
function hook(w) {
    var k = w.resourceClass + " | " + (w.caption || "").slice(0, 50) + " | " + Math.round(w.width) + "x" + Math.round(w.height) + (w.minimized ? " min" : "") + " layer=" + w.layer + " pid=" + w.pid;
    counts[k] = 0;
    try { w.damaged.connect(function () { counts[k] += 1; }); } catch (e) { errs += "nodamage " + k + " " + e + "\n"; }
}
workspace.windowList().forEach(hook);
var t = new QTimer();
t.interval = 10000; t.singleShot = true;
t.timeout.connect(function () {
    var out = errs;
    for (var k in counts) out += counts[k] + " :: " + k + "\n";
    callDBus("org.a3i.Damage", "/r", "org.a3i.Damage", "report", out);
});
t.start();
