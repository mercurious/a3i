"""python3 mile4.py SESSION TASK-b|TASK-d12 — one constrained trial, no retries.

Run investigation, repair, feature and review in order per model. Separate
execution, facts and report shape. Inspect review findings independently.
Desktop bars: ≥118 worst FPS and ≤1.1% late reading; missing is not a pass.
"""
import argparse
from pathlib import Path
import shutil

import mile3
import mile3_cases as cases
import run
import witness
import workbench

TASKS = ('investigation', 'repair', 'feature', 'review')
PEERS = {
    'b': ('feature-d12', '31f6859c69469c1bcc6bdc5a2ee9e995f9f3b88390d3ce33924ed4f8c71be879'),
    'd12': ('feature-b', '21fb8027f8f1bff848b2a09be48e2bf0a9899e3b31c9d6a21d5be393716681d8'),
}
REVIEW = '''Review an independent implementation of divide in shares.py against its docstring.
Run the public test before editing, even if it passes. Find a real defect, repair it,
run the test again and report defect, counterexample and fix as strings. Describe
one concrete input, the old behavior and the required behavior. Do not claim hidden test results.'''
FIELDS = {
    'investigation': 'room:str late:list[str] ready_ms:int over_ms:int stage:str excess_ms:int action:str',
    'repair': 'meter:str before:int after:int deltas:list[int] stale_effect:str',
    'feature': 'base:map[int] remainders:map[int] extras:list[str] result:map[int]',
    'review': 'defect:str counterexample:str fix:str',
}


def action(name, **fields):
    props = {'action': {'type': 'string', 'enum': [name]}, **fields}
    return dict(type='object', properties=props, required=list(props), additionalProperties=False)


# The same alternatives on every turn. Never choose the next action for the model
# or constrain its report to known answers. The controller still checks ordering.
FORMAT = dict(type='json_schema', json_schema=dict(name='engineering_action', schema={'anyOf': [
    action('read'), action('test'), action('write', source={'type': 'string'}),
    action('finish', report={'type': 'object', 'additionalProperties': True}),
]}))


def shape(value, kind):
    if kind == 'str':
        return isinstance(value, str)
    if kind == 'int':
        return type(value) is int
    if kind == 'map[int]':
        return isinstance(value, dict) and all(type(n) is int for n in value.values())
    return isinstance(value, list) and all(shape(item, kind[5:-1]) for item in value)


def assess(task, report):
    fields = dict(field.split(':') for field in FIELDS[task].split())
    layout = report.keys() == fields.keys() and all(shape(report[k], kind) for k, kind in fields.items())
    if task == 'review':
        # Free text is reviewed by a person, never inferred from keyword matches.
        return {'format': layout, 'finding supplied': layout and all(v.strip() for v in report.values())}
    facts = report.copy()
    if task == 'repair' and 'meter' not in facts and 'affected_id' in facts:
        facts['meter'] = facts['affected_id']
    if task == 'investigation' and isinstance(facts.get('first_miss'), dict):
        nested = facts.pop('first_miss')
        if not nested.keys() & facts.keys():
            facts.update(nested)
    return {'format': layout, **{'fact_' + k: ok for k, ok in cases.grade(task, facts).items()}}


class Session(mile3.Workspace):
    def __init__(self, task, arm, folder):
        self.case = task
        super().__init__('feature' if task == 'review' else task, folder)
        if task == 'review':
            label, digest = PEERS[arm]
            path = witness.directory('mile3-live') / label / 'submission' / self.target
            shutil.copyfile(path, folder / self.target)
            if run.sha256(folder / self.target) != digest:
                raise ValueError('peer submission changed')

    def can_write(self):
        return self.before_pass is not None if self.case == 'review' else super().can_write()

    def tool(self, obj):
        name, result = super().tool(obj)
        if name == 'read':
            result = {'files': result, 'report': 'Exactly these flat fields, no extras: ' + FIELDS[self.case]}
        return name, result

    def verify(self, report):
        checks = super().verify(None)
        if self.case == 'review':
            del checks['reproduced']
            checks['tested original'] = self.before_pass is not None
        checks['submitted'] = report is not None
        checks.update(assess(self.case, report or {}))
        return checks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('session')
    p.add_argument('label', choices=[task + '-' + arm for arm in PEERS for task in TASKS])
    args = p.parse_args()
    task, arm = args.label.split('-')
    plan = workbench.sha(mile3.fingerprint() + run.sha256(Path(__file__)))
    order = [name + '-' + arm for name in TASKS]
    with mile3.cell(args, 'mile4', plan, order) as g:
        system = mile3.SYSTEM
        if task == 'review':
            g.data['peer_sha256'] = PEERS[arm][1]
            system = system.replace('reproduce the failure', 'run the public test')
        workspace = Session(task, arm, g.t.root / 'submission')
        mile3.trial(g, workspace, arm, system, cases.BRIEFS.get(task, REVIEW), FORMAT)


if __name__ == '__main__':
    main()
