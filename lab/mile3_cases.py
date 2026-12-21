"""MiLE-3 task prompts and structured evidence checks. No candidate execution."""

TARGET = {'investigation': None, 'repair': 'meters.py', 'feature': 'shares.py'}

BRIEFS = {
    'investigation': (
        'Investigate the gallery playback alert without editing. Use POLICY and both traces. '
        'Report room (name), late (list of all late live frame IDs in presentation order), '
        'and explain the first miss: ready_ms (corrected time), over_ms (lateness), '
        'stage (stage name that exceeded its budget), excess_ms (by how much), '
        'action (policy code). Use integers for times.'),
    'repair': (
        'Repair usage in meters.py per its docstring. Explain the original failure on '
        'the public readings by reporting meter (affected ID), before (its original total), '
        'after (correct total), and deltas (list of correct increments for that meter, '
        'one per row including zeros). Name the fault in stale_effect: counted, '
        'baseline_changed or both.'),
    'feature': (
        'Implement divide in shares.py per its docstring. Explain the allocation for '
        'divide(17, [("z", 4), ("b", 1), ("y", 4), ("a", 1)]) by reporting '
        'base (object of whole quotas before extras), remainders (object of integer '
        'numerators modulo total weight), extras (ordered list of IDs awarded an extra), '
        'and result (final allocation object).'),
}


EXPECTED = {
    'investigation': dict(room='Atrium', late=['F3', 'F6'], ready_ms=1127,
                          over_ms=7, stage='decode', excess_ms=9, action='D2'),
    'repair': dict(meter='west', before=24, after=14, deltas=[0, 7, 0, 5, 2],
                   stale_effect='baseline_changed'),
    'feature': dict(base={'y': 6, 'a': 1, 'z': 6, 'b': 1},
                    remainders={'y': 8, 'a': 7, 'z': 8, 'b': 7}, extras=['y', 'z', 'a'],
                    result={'y': 7, 'a': 2, 'z': 7, 'b': 1}),
}


def _matches(value, expected):
    # JSON booleans must not earn credit for integer measurements.
    if type(value) is not type(expected):
        return False
    if isinstance(expected, dict):
        return value.keys() == expected.keys() and all(
            _matches(value[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(value) == len(expected) and all(map(_matches, value, expected))
    return value == expected


def grade(task, report):
    return {key: isinstance(report, dict) and _matches(report.get(key), value)
            for key, value in EXPECTED[task].items()}
