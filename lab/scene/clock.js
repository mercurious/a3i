// The check replays the same rAF schedule with and without input. Keep real
// browser input, loading, JS exceptions and rasterization; don't fake a draw.
(() => {
    let frame = 0;
    let id = 0;
    const callbacks = new Map();
    const now = () => frame * (1000 / 60);
    const epoch = Date.UTC(2026, 11, 1);
    Date.now = () => epoch + now();
    performance.now = now;
    window.requestAnimationFrame = fn => {
        callbacks.set(++id, fn);
        return id;
    };
    window.cancelAnimationFrame = handle => callbacks.delete(handle);
    Object.defineProperty(window, '__labFrame', {value() {
        ++frame;
        for (const [handle, fn] of Array.from(callbacks)) {
            if (callbacks.delete(handle)) {
                try { fn.call(window, now()); }
                catch (err) { reportError(err); }
            }
        }
    }});
})();
