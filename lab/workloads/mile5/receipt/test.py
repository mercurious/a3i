import json
from pathlib import Path
import sys
sys.path.insert(0, '/work')
from receipt import summarize


def check(row, expected):
    actual = summarize(row)
    assert actual == expected, (actual, expected)


check({'calls': [{'action': 'finish'}], 'aggregate': {'worst': 118},
       'requests': [{'observed': {'timings': {'predicted_n': 120}}, 'read': {'chrome': {'late_pct': 1.1}}}]},
      dict(calls=1, invalid=0, incomplete=0, output=120, desktop='pass'))
check({'meta': {'key': 'd12'}, 'calls': [{'action': 'invalid', 'usage': {'output': 10}},
                                         {'action': 'read', 'usage': {'output': 12}}]},
      dict(calls=2, invalid=1, incomplete=0, output=22, desktop=None))
check({'calls': [{}]}, dict(calls=1, invalid=0, incomplete=1, output=None, desktop='unknown'))
regression = Path('/work/regression.json')
if regression.exists():
    check(**json.loads(regression.read_text()))
print('public receipt checks passed')
