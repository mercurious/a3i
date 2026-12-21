import sys
sys.path.insert(0, '/work')
from shares import divide

actual = divide(7, iter([('b', 2), ('a', 2), ('c', 1), ('d', 0)]))
expected = {'a': 3, 'b': 3, 'c': 1, 'd': 0}
assert actual == expected, (actual, expected)
assert divide(1, [('z', 1), ('a', 1)]) == {'a': 1, 'z': 0}
try:
    divide(2, [('a', 0)])
except ValueError:
    pass
else:
    raise AssertionError('accepted zero weight sum')
print('share examples passed')
