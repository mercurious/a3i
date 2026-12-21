import sys
sys.path.insert(0, '/work')
from meters import usage

readings = [('west', 3, 20), ('east', 1, 5), ('west', 5, 27),
            ('west', 4, 17), ('east', 2, 9), ('west', 6, 32), ('west', 7, 2)]
actual = usage(iter(readings))
expected = {'west': 14, 'east': 4}
assert actual == expected, (actual, expected)
print('meter readings passed')
