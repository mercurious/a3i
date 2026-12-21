"""Gate 2, shared by gate2.py and calibrate.py replay. No machine setup.

Each phase must hold both the reference speed share and the worst-window
FPS in its bar. Use the recorded phase speeds, not the rounded verdict.
"""
import math


def bars(hz):
    """Only the two Gate 2 display policies of DOSSIER.md §4.12 and §4.14."""
    if hz == 120:
        return {"prefill": ("paced", 0.90, 105.0), "decode": ("off", 0.90, 110.0)}
    if hz == 60:
        return {"prefill": ("paced", 0.90, 52.5), "decode": ("off", 0.90, 55.0)}
    return None


def reading(value):
    if type(value) in (int, float) and 0 <= value < math.inf:
        return value
    return None


def compare(block, route, phase, bar):
    if not isinstance(bar, (list, tuple)) or len(bar) != 3:
        bar = (None, None, None)
    reference, share_bar, fps_bar = bar
    if reference not in ("paced", "off"):
        reference = None
    share_bar, fps_bar = reading(share_bar), reading(fps_bar)

    sample = (block.get(route) or {}).get(phase) or {}
    baseline = (block.get(reference) or {}).get(phase) or {}
    speed, base = reading(sample.get("tok_s")), reading(baseline.get("tok_s"))
    share = speed / base if speed is not None and base else None
    windows = sample.get("gears_fps_windows")
    fps = None
    if isinstance(windows, list) and windows and all(reading(w) is not None for w in windows):
        fps = min(windows)

    missing, failed = [], []
    if reference is None or share_bar is None or fps_bar is None:
        missing.append("missing_bar")
    if reference is not None and not base:
        missing.append("missing_reference_speed")
    if speed is None:
        missing.append("missing_speed")
    if fps is None:
        missing.append("missing_frame_window")
    if share is not None and share_bar is not None and share < share_bar:
        failed.append("speed_below_bar")
    if fps is not None and fps_bar is not None and fps < fps_bar:
        failed.append("fps_below_bar")
    return dict(reference=reference, tok_s=speed, reference_tok_s=base, share=share, min_fps=fps,
                thresholds=dict(share=share_bar, min_fps=fps_bar),
                decision="unknown" if missing else "fail" if failed else "pass",
                reasons=missing + failed or ["meets_both_bars"])


def cells(models, bars):
    """Keep the gate's row order, including split's backend rows. A missing
    governor route, desktop or phase must not shrink the required matrix."""
    for model, blocks in models.items():
        for desktop in ("clean", "scroll"):
            block = blocks.get(desktop) or {}
            for route in dict.fromkeys((*block, "governor", "governor stream")):
                if route in ("off", "paced"):
                    continue
                for phase in ("prefill", "decode"):
                    result = compare(block, route, phase, bars.get(phase))
                    result.update(model=model, desktop=desktop, route=route, phase=phase)
                    yield f"{model}/{desktop}/{route}/{phase}", result


def gate_case(cell):
    """The original result format rounds the share only after comparison."""
    share = cell["share"]
    return {"pass": cell["decision"] == "pass", "share": round(share, 3) if share is not None else None,
            "of": cell["reference"], "min_fps": cell["min_fps"]}
