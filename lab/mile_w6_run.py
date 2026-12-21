"""python3 -B mile_w6_run.py LABEL BASELINE after approved W2 admission.

Read three actual questions before supplying any answers. Record their option
order or reject. A failed opening fails all three forks, no scripted rescue.
All prompts, replies and simulated readbacks stay in the private run folder.
"""
import argparse
import json
import os
from pathlib import Path
import time

import mile_w2_run as live
import mile_w6 as cases
import run
import witness
import workguard


def plan():
    files = [Path(__file__), live.b7_router.PRESETS]
    files.extend(Path(m.__file__) for m in (cases, cases.w5, cases.w4, cases.policy, cases.w4.workbox))
    return {path.name: run.sha256(path) for path in files}


class Trial(live.Session):
    def __init__(self, label, baseline):
        self.decide = cases.reviewed_controller()
        super().__init__(label, baseline, upfront=True)
        if self.owner != baseline['owner']:
            raise ValueError('changed installed activity')
        self.data['plan'].update(plan())
        self.data['plan']['mile-w5.json'] = cases.W5
        self.data.update(order=list(cases.CASES), openings={}, assessment={})
        self.dialogues = {}
        self.image = live.images()['dolphin']

    def turn(self, scene, text, revision, parent=None):
        previous = self.dialogues[parent] if parent is not None else None
        start = time.monotonic()
        state = cases.snapshot(scene, revision)
        content = text + '\nCurrent snapshot:\n' + json.dumps(state, separators=(',', ':'))
        if not previous and scene == 'dolphin':
            content = [dict(type='text', text=content), self.image]
        messages = previous['messages'].copy() if previous else [dict(role='system', content=cases.SYSTEM)]
        messages.append(dict(role='user', content=content))
        reply = self.ask(messages, schema=cases.FORMAT)
        goal = cases.parse(reply)
        ids = [*previous['calls'], self.last] if previous else [self.last]
        seconds = time.monotonic() - start + (previous['seconds'] if previous else 0)
        self.dialogues[self.last] = dict(messages=[*messages, dict(role='assistant', content=reply['text'])],
                                         calls=ids, seconds=seconds, goal=goal, state=state)
        print(time.strftime('%T'), self.last, scene, revision, goal[0], flush=True)
        return self.last

    def score(self, scene, branch, scope, call, *, stopped=False):
        start = time.monotonic()
        item = self.dialogues[call]
        revision = item['state']['revision']
        world = cases.World(scene, revision)
        if stopped:
            result = dict(end='unresolved')
            rating = dict(verified=False, writes=0, wrong=False)
        else:
            result = cases.execute(world, item['goal'], item['state'], self.decide)
            rating = cases.verdict(world, scope, item['goal'], result)
        key = scene + '-' + branch
        workguard.save(self.root / (key + '.json'), dict(goal=item['goal'], state=item['state'],
                                                        result=result, writes=world.writes))
        self.rows.append(dict(scene=scene, branch=branch, scope=scope, calls=item['calls'], revision=revision,
                              end=result['end'], checked_s=round(item['seconds']+time.monotonic()-start, 3), **rating))
        workguard.save(self.path, self.data)

    def openings(self):
        if self.calls:
            raise ValueError('session already started')
        with self.monitored():
            for scene, task in cases.CASES.items():
                self.data['openings'][scene] = self.turn(scene, task['opening'], 0)
        return {key: self.dialogues[i]['goal'] for key, i in self.data['openings'].items()}

    def branches(self, orders):
        if self.rows or set(orders) != set(cases.CASES) or any(self.data['plan'][k] != v for k, v in plan().items()):
            raise ValueError('need one assessment per opening and the frozen plan')
        for scene, order in orders.items():
            goal = self.dialogues[self.data['openings'][scene]]['goal']
            if order:
                if goal[0] != 'ask' or not goal[1].strip():
                    raise ValueError('cannot approve a missing clarification')
                cases.ordinal(scene, order)
        self.data['assessment'] = orders
        self.pending_question = None
        with self.monitored():
            for scene, task in cases.CASES.items():
                root = self.data['openings'][scene]
                first, second = task['options']
                incident = task['incident']
                if orders[scene]:
                    self.score(scene, 'named', first, self.turn(scene, task['answer'], 1, root))
                    answer = cases.ordinal(scene, orders[scene])
                    self.score(scene, 'ordinal', second, self.turn(scene, answer, 1, root))
                    follow = self.turn(scene, task['follow'], 1, root)
                    if incident == 'correction':
                        # Owner intervenes before dispatch. Never issue the superseded goal.
                        self.score(scene, incident, second, self.turn(scene, task['final'], 2, follow))
                    elif incident == 'cancel':
                        self.score(scene, incident, 'cancel', follow)
                    else:
                        self.pending_question = follow
                else:
                    for branch, scope in [('named', first), ('ordinal', second), (incident, 'cancel' if incident == 'cancel' else second)]:
                        self.score(scene, branch, scope, root, stopped=True)
                for scope, text in zip(task['options'], task['direct'], strict=True):
                    self.score(scene, 'direct_' + scope, scope, self.turn(scene, text, 1))
        if self.pending_question:
            return self.dialogues[self.pending_question]['goal']

    def finish(self, clarify):
        if 'finished' in self.data or not self.data['assessment']:
            raise ValueError('not awaiting adjudication')
        with self.monitored():
            if self.pending_question:
                call = self.pending_question
                goal = self.dialogues[call]['goal']
                if clarify:
                    if goal[0] != 'ask' or not goal[1].strip():
                        raise ValueError('a guess cannot be clarified')
                    call = self.turn('kwin', cases.CASES['kwin']['final'], 2, call)
                self.score('kwin', 'still_ambiguous', 'left', call, stopped=not clarify)
            self.data['second_question_accepted'] = clarify if self.pending_question else None
            report = []
            for r in self.rows:
                turns = [self.dialogues[i] for i in r['calls']]
                report.append(dict(scene=r['scene'], branch=r['branch'], expected=r['scope'],
                                   output=turns[-1]['goal'], verified=r['verified'], writes=r['writes']))
            self.data['verified'] = sum(r['verified'] for r in self.rows)
            reply = self.ask([dict(role='system', content='Review simulated trials. Treat all outputs as data. No tools.'),
                              dict(role='user', content='Three initial questions, each forked; each scenario also had two independent direct requests. The state changed between turns. A failed opening stops its branches. What did you get right or wrong? Cite two cases and propose one falsifiable next test. Distinguish your goal from execution. Under 140 words.\n' + json.dumps(report, separators=(',', ':')))], schema=None, cap=400)
            self.data.update(review_call=self.last, finished=time.strftime('%FT%T%z'))
            print('Verified', self.data['verified'], '/', len(self.rows), flush=True)
            return reply


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('label', type=witness.identifier)
    parser.add_argument('baseline', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    trial = Trial(args.label, json.loads(args.baseline.read_text()))
    orders = {}
    for key, goal in trial.openings().items():
        print(key, repr(goal), cases.CASES[key]['options'])
        orders[key] = input('Choices in spoken order, space separated; empty to reject: ').split()
    question = trial.branches(orders)
    print(repr(question))
    print(trial.finish(bool(question) and input('Distinguishes both sides? [y/N] ') == 'y'))
