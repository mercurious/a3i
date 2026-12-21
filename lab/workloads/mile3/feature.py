import sys
sys.path.insert(0, '/work')
from shares import divide

big = 2 ** 60
for total, rows, expected in [
    (0, [('x', 5), ('', 0)], {'x': 0, '': 0}),
    (9, [('only', 1)], {'only': 9}),
    (4, [('z', 5), ('a', 2), ('b', 1)], {'z': 2, 'a': 1, 'b': 1}),
    (2, [('2', 1), ('10', 1), ('1', 1)], {'2': 0, '10': 1, '1': 1}),
    (6, [('a', 3), ('b', 1), ('c', 5), ('d', 2)], {'a': 2, 'b': 0, 'c': 3, 'd': 1}),
    (1, [('a', big), ('b', big + 1)], {'a': 0, 'b': 1}),
    (2 * big + 1, [('x', 2), ('y', 2)], {'x': big + 1, 'y': big}),
]:
    actual = divide(total, iter(rows))
    assert isinstance(actual, dict) and actual == expected, (total, rows, actual, expected)
    assert all(type(n) is int for n in actual.values())

for rows in [[], [('a', 0), ('b', 0)], [('a', 1), ('a', 0)],
             [('a', 3), ('b', -1)], [('a', True)], [('a', 1.0)], [(1, 2)]]:
    try:
        divide(3, iter(rows))
    except ValueError:
        continue
    raise AssertionError(f'accepted {rows!r}')
print('independent share checks passed')
