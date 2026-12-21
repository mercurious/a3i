import sys
sys.path.insert(0, '/work')
from meters import usage

cases = [
    ([], {}),
    ([('q', 0, 18)], {'q': 0}),
    ([('x', 5, 10), ('x', 5, 40), ('x', 6, 13)], {'x': 3}),
    ([('m', 1, 80), ('m', 3, 0), ('m', 4, 7), ('m', 2, 66),
      ('m', 4, 70), ('m', 8, 3), ('m', 9, 5)], {'m': 12}),
    ([('a', 10, 12), ('b', 0, 3), ('a', 4, 1), ('b', 1, 7),
      ('a', 7, 25), ('c', 0, 9), ('a', 11, 19), ('b', 2, 7)],
     {'a': 7, 'b': 4, 'c': 0}),
    ([('q', 0, 0), ('q', 1, 8), ('q', 2, 6), ('q', 3, 4)], {'q': 18}),
]
for rows, expected in cases:
    actual = usage(iter(rows))
    assert isinstance(actual, dict) and actual == expected, (rows, actual, expected)
print('independent meter checks passed')
