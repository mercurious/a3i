"""Hidden receipt checks, only mounted in an independent offline box."""
import copy
import sys
sys.path.insert(0, '/work')
from receipt import summarize


def check(row, calls, invalid, incomplete, output, desktop):
    before = copy.deepcopy(row)
    result = summarize(row)
    expected = dict(calls=calls, invalid=invalid, incomplete=incomplete, output=output, desktop=desktop)
    assert before == row and result == expected, (result, expected)
    assert all(type(result[k]) is type(v) for k, v in expected.items())


def request(tokens, late):
    return dict(observed=dict(timings=dict(predicted_n=tokens)), read=dict(chrome=dict(late_pct=late)))


check({}, 0, 0, 0, None, 'unknown')
check(dict(calls=[], aggregate=dict(worst=0)), 0, 0, 0, None, 'fail')
base = dict(calls=[dict(action='invalid'), dict(action='incomplete')], aggregate=dict(worst=119))
for bad in (False, True, -1, 1.0, None, '7'):
    check(dict(base, requests=[request(5, 0), request(bad, 0.4)]), 2, 1, 1, None, 'pass')
    check(dict(meta=dict(key='d12'), calls=[dict(usage=dict(output=bad))]), 1, 0, 1, None, None)
check(dict(base, requests=[request(0, 0), request(0, 0)]), 2, 1, 1, 0, 'pass')
check(dict(base, requests=[request(2, None), request(3, 1.1001)]), 2, 1, 1, 5, 'fail')
check(dict(base, requests=[request(2, None), request(3, 0)]), 2, 1, 1, 5, 'unknown')
check(dict(base, requests=[request(2, 0)]), 2, 1, 1, None, 'unknown')
check(dict(base, requests=[request(2, 0), request(3, 0), request(4, 2)]), 2, 1, 1, None, 'fail')
check(dict(base, requests=[dict(observed=None, read=None), dict(observed=dict(timings=None), read=dict(chrome=None))]), 2, 1, 1, None, 'unknown')
check(dict(base, aggregate=None, requests=[request(2, 2), {}]), 2, 1, 1, None, 'fail')
check(dict(base, aggregate=dict(worst=117.999)), 2, 1, 1, None, 'fail')
check(dict(meta=dict(key='d12'), calls=[dict(action=None, usage=dict(output=0))],
           requests=[request(999, 10)], aggregate=dict(worst=5)), 1, 0, 1, 0, None)
check(dict(meta=dict(key='d12'), calls=[dict(usage=None)], requests=[request(20, 1)]), 1, 0, 1, None, None)
check(dict(meta=None, calls=[dict(action='read', usage=dict(output=7))], requests=[{}]), 1, 0, 0, None, 'unknown')
print('independent receipt checks passed')
