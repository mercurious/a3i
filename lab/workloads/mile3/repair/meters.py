def usage(readings):
    """Return a dict of total usage per meter, including zero totals.

    readings yields (meter ID, timestamp, counter) once in arrival order.
    IDs are strings, timestamps and counters nonnegative integers.
    Each meter's first sample establishes its baseline and contributes zero.
    Ignore samples no newer than that meter's latest accepted timestamp.
    Otherwise add the counter increase, or the new counter itself if it
    dropped (reset to zero), then advance that meter's baseline.
    Keep only per-meter state, not history.
    """
    last = {}
    totals = {}
    for meter, time, value in readings:
        totals.setdefault(meter, 0)
        if meter in last:
            stamp, old = last[meter]
            if time > stamp:
                totals[meter] += value - old if value >= old else value
        last[meter] = time, value
    return totals
