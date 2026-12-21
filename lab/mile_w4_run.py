"""python3 -B mile_w4_run.py LABEL BASELINE, only after supervised private admission.

Freeze the policy and oracle before authoring. Review the private artifact by
hash before any use; rejected code never controls a trial. No desktop actions.
"""
import argparse
import json
import os
from pathlib import Path
import time

import mile_w2 as sim
import mile_w2_run as live
import mile_w4 as w4
import mile_w4_policy as policy
import run
import witness
import workguard


def plan():
    paths = [Path(__file__), *[Path(m.__file__) for m in (w4, policy, sim, live, w4.workbox, w4.mile3, w4.mile4)]]
    return {p.name: run.sha256(p) for p in paths}


class Trial(live.Session):
    arm = 'E'
    instructions = w4.GOALS
    extra_checks = {}

    def __init__(self, label, baseline):
        super().__init__(label, baseline, upfront=True)
        w3 = live.PUBLIC / 'mile-w3.json'
        if run.sha256(w3) != w4.W3:
            raise ValueError('changed upfront control')
        self.previous = {r['case']: r for r in json.loads(w3.read_text())['trials']}
        self.source = self.root / 'controller.py'
        self.data['plan'].update(plan())
        self.data['plan'][w3.name] = w4.W3
        self.data['order'] = [(s, self.arm) for s in sim.TRIALS]

    def assess(self):
        return w4.assess(self.source, self.data['author'], self.data['review'], **self.extra_checks)

    def engineer(self, *, repair=None):
        with self.monitored():
            self.data['author'] = w4.engineering(self, self.source, repair=repair)
            if not self.source.is_file():
                self.data['gate'] = dict(eligible=False, reason='no source')
                return
            self.data['review'] = w4.engineering(self, self.source, reviewer=True)
            self.data['gate'] = self.assess()
            print('Candidate', self.data['author']['source_sha256'], self.data['gate'], flush=True)

    def candidate(self, goal, state, tried):
        if run.sha256(self.source) != self.data['selected_sha256']:
            raise ValueError('controller changed')
        answers, error = w4.boxed(self.source, [[goal, state, tried]])
        if error:
            raise RuntimeError('selected controller failed offline')
        return answers[0]

    def interpret(self, text, image=None):
        content = [dict(type='text', text=text), image] if image else text
        reply = self.ask([dict(role='system', content=self.instructions), dict(role='user', content=content)], schema=w4.FORMAT)
        return w4.goal_pair(reply)

    def scene(self, scene, image, decide):
        roots = {}
        for case in sim.TRIALS[scene]:
            start = time.monotonic()
            desk = sim.Desktop(scene, case, 'D')
            state = desk.initial
            if desk.brief not in roots:
                print(time.strftime('%T'), scene, case, 'interpreting', flush=True)
                first = self.interpret(desk.brief, image)
                roots[desk.brief] = first, self.last, time.monotonic() - start
            goal, first_id, first_s = roots[desk.brief]
            begin = time.monotonic()
            ids = [first_id]
            event = desk.intervention()
            if event:
                # Invalidate the old goal, not just its evidence. No stale
                # selection or earlier proposal goes to the second decision.
                state = desk.step('snapshot', '')
                text = sim.BRIEFS[scene] + '\n' + json.dumps(dict(interruption=event, current=state), separators=(',', ':'))
                goal = self.interpret(text)
                ids.append(self.last)
            dispatch = time.monotonic()
            log, verdict = w4.drive(desk, goal, state, decide)
            end = time.monotonic()
            workguard.save(self.root / f'{case}-{self.arm}.json', dict(goal=goal, event=event, state=state, trace=log))
            self.rows.append(dict(scene=scene, case=case, arm=self.arm, calls=ids, interrupted=bool(event),
                                  checked_s=round(first_s + end - begin, 3), dispatch_ms=round((end-dispatch)*1000, 2),
                                  **verdict))
            workguard.save(self.path, self.data)
            print(case, goal, verdict['actions'], verdict['verified'], flush=True)

    def exercise(self, approved):
        if self.rows or any(self.data['plan'][k] != v for k, v in plan().items()):
            raise ValueError('trial already started or plan changed')
        if approved == 'reference':
            self.data.update(selected='reference', selected_sha256=run.sha256(Path(policy.__file__)))
            decide = policy.reference
        else:
            if not self.data['gate']['eligible'] or approved != self.data['author']['source_sha256']:
                raise ValueError('proposal not accepted')
            if self.assess() != self.data['gate']:
                raise ValueError('gate no longer matches reviewed artifact')
            self.data.update(selected='proposal', selected_sha256=approved)
            decide = self.candidate
        shots = live.images()
        with self.monitored():
            for scene in sim.TRIALS:
                self.scene(scene, shots[scene], decide)
            self.data['verified'] = {name: sum(r['verified'] for r in rows) for name, rows in (
                ('C', self.control.values()), ('D', self.previous.values()), (self.arm, self.rows))}
            self.data['finished'] = time.strftime('%FT%T%z')
            print(self.data['selected'], self.data['verified'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('label', type=witness.identifier)
    parser.add_argument('baseline', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    trial = Trial(args.label, json.loads(args.baseline.read_text()))
    trial.engineer()
    print('Inspect the private source, tests and reports in', trial.root)
    trial.exercise(input('Reviewed eligible SHA256 or reference: ').strip())
