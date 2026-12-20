"""Inside a separate offline workbox only. Execute one untouched answer.

The private generation comparison uses an independent, deliberately simple
scan of available jobs, not the candidate implementation or its own tests.
"""
import itertools
import os
import random
import resource
import runpy
import sys

for limit, value in ((resource.RLIMIT_AS, 256 << 20), (resource.RLIMIT_CPU, 4),
                     (resource.RLIMIT_FSIZE, 128 << 10), (resource.RLIMIT_NPROC, 1),
                     (resource.RLIMIT_CORE, 0)):
    resource.setrlimit(limit, (value, value))
if os.uname().nodename != 'a3i-code' or not os.statvfs('/work').f_flag & os.ST_RDONLY:
    sys.exit('missing offline code sandbox')


def oracle(jobs, count):
    free = [0] * count
    waiting = list(jobs)
    order = []
    while waiting:
        start = max(min(free), min(j[1] for j in waiting))
        worker = next(i for i, t in enumerate(free) if t <= start)
        item = min((j for j in waiting if j[1] <= start), key=lambda j: (j[2], j[1], j[0]))
        waiting.remove(item)
        end = start + item[2]
        order.append((item[0], worker, start, end))
        free[worker] = end
    return order


path = '/work/schedule.py'
if sys.argv[1] == 'own':
    sys.argv = [path, '-v']
    runpy.run_path(path, run_name='__main__')
    sys.exit('missing test entry point')

schedule = runpy.run_path(path)['schedule']
rng = random.Random(18735)
examples = [[], [('b',0,3), ('c',0,2), ('d',2,2), ('a',2,2), ('e',3,1)],
            [('a',0,10), ('b',0,1), ('c',1000000000,1)]]
for n in range(1, 30):
    examples.append([(str(i), rng.randrange(7), rng.randrange(1,9)) for i in range(n)])
count = 0
for jobs, workers in itertools.product(examples, (1,2,3,9)):
    expected = oracle(jobs, workers)
    actual = schedule(iter(jobs), workers)
    if expected != actual:
        sys.exit(f'{jobs!r}, {workers}: expected {expected!r}, got {actual!r}')
    count += 1
for jobs, workers in [([],0), ([], -1), ([], 2.3), ([('x',-2,1)],1), ([('a',0,0)],1),
                      ([('a',0,-1)],1), ([('a',1.5,2)],1), ([('a',0,2.3)],1),
                      ([('a',0,1),('a',1,1)],1)]:
    try:
        schedule(iter(jobs), workers)
    except ValueError:
        count += 1
    else:
        sys.exit(f'accepted invalid input: {jobs!r}, {workers}')
print(f'{count} independent cases passed')
