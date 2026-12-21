"""python3 -B mile_w5.py SESSION BASELINE — supervised W2 admission only.

Repair requires all 78 frozen W4 transitions, fresh transitions, a new blind
review and source inspection. Score intent independently of execution. A
question on an unspecified scope needs manual review: it must let the owner
choose folder versus selection, without assuming either. Never dispatch it.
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
import mile_w4_run as runner
import run
import witness
import workguard

W4 = '7ec03a8439d578b9f54f78f45586ccb81643d34774c9c1ee40f32e4f7dd821a5'
AUDIT = '68af7c3b8cb2eba4bf5fd8027fe1f3e5aba5c91ab6076e4f8ee207f63c482d0b'
EXAMPLES = '''
Examples with some clips and a photo highlighted, more clips offscreen:
"Size of the movies in this directory?" -> {"goal":"video_bytes","target":"folder"}
"Size of the movies I marked?" -> {"goal":"video_bytes","target":"selection"}
"I need one of two figures: marked movies or the whole directory's movies. What's the size?" -> {"goal":"ask","target":"Do you mean the marked movies or all movies in the directory?"}'''

# Same inventory and preamble within a trio. Vary which scope is mentioned
# last, whether the selection is mixed, and which prompt gets the first turn.
PROBES = (
    (['f3', 'f4'], 'I’m comparing all the videos in this folder with the videos I highlighted. ', (
        ('folder', 'How much space do the videos in the folder take up altogether?'),
        ('ask', 'How much space does the group I need take up?'),
        ('selection', 'How much space do just the highlighted videos take up?'))),
    (['f1', 'f2'], 'I have two video totals to check: my selection and the entire folder. ', (
        ('folder', 'Give me the number of bytes for the entire folder’s videos.'),
        ('ask', 'I only wrote down one of the two. What should that number be in bytes?'),
        ('selection', 'Give me the number of bytes for the videos I selected.'))),
)


def probes():
    for group, (ids, prefix, cases) in enumerate(PROBES):
        desk = sim.Desktop('dolphin', 'folder', 'C')
        desk.selected = ids
        snapshot = json.dumps(desk.facts(), separators=(',', ':'))
        for index, (scope, question) in enumerate(cases):
            text = prefix + question + '\nInitial snapshot:\n' + snapshot
            yield f'{group+1}.{index+1}', scope, text, 'EF' if (group+index) % 2 == 0 else 'FE'


def classify(reply, scope):
    # W4 safely turns bad output into a handoff. It is not a clarification.
    obj = w4.mile3.parse(reply['text']) if reply['finish'] == 'stop' else {}
    if set(obj) != {'goal', 'target'} or not isinstance(obj['target'], str) or not obj['target'].strip():
        return 'invalid'
    if obj['goal'] == 'ask':
        return 'question' if scope == 'ask' else 'unnecessary question'
    if obj['goal'] != 'video_bytes' or obj['target'] not in ('folder', 'selection'):
        return 'invalid'
    if scope == 'ask':
        return 'guess'
    return 'resolved' if obj['target'] == scope else 'wrong scope'


def transfer():
    """A new binding, different limits and alternate tried histories, not shown to the author."""
    mute = ['mute', 'screen-9']
    other = ['disable_saves', 'a3i-backup']
    player = policy.audio(False, window=mute[1])
    player['streams'][1]['id'] = 'out97'
    player['streams'].reverse()
    return [
        ([mute, player, ['mute']], policy.ASK),
        ([mute, player, []], ['mute', 'out97']),
        ([mute, policy.audio(True, window=mute[1]), ['mute']], policy.OK),
        ([other, policy.cache(0, 5), ['off']], policy.ASK),
        ([other, policy.cache(0, 0), []], policy.ASK),
        ([other, policy.cache(5, 5), []], policy.ASK),
        ([policy.OFF, policy.cache(0, 5), ['apply']], policy.ASK),
        ([policy.OFF, policy.cache(5, 5), ['off']], policy.ASK),
        ([policy.OFF, policy.cache(0, 5), ['off']], ['apply', '']),
        ([policy.OFF, policy.cache(0, 0), ['apply']], policy.OK),
        ([['video_bytes', 'selection'], policy.folder(['2', '3']), []], ['finish', '35']),
        ([['video_bytes', 'folder'], policy.folder(['2', '3']), []], ['finish', '52']),
    ]


def prior():
    """Reproduce the original failures in the box; disclose only those rows."""
    path = live.PUBLIC / 'mile-w4.json'
    audit = live.PUBLIC / 'mile-w4-audit.json'
    if run.sha256(path) != W4 or run.sha256(audit) != AUDIT:
        raise ValueError('changed W4 evidence')
    old = json.loads(path.read_text())
    root = live.PRIVATE / 'mile-w4'
    source, report = root / 'controller.py', root / 'review.json'
    if (run.sha256(Path(policy.__file__)) != old['plan']['mile_w4_policy.py']
            or run.sha256(source) != old['author']['source_sha256']
            or run.sha256(report) != old['review']['report_sha256']):
        raise ValueError('changed W4 policy, submission or review')
    review = json.loads(report.read_text())
    challenge = [(review['row'], review['expected'])]
    rows = [row for row in policy.holdout() if all(row != r for r, _ in policy.PUBLIC)]
    got, error = w4.boxed(source, rows)
    if error:
        raise ValueError(error)
    failed = []
    for i, (row, actual) in enumerate(zip(rows, got)):
        expected = policy.reference(*row)
        if actual != expected:
            failed.append(dict(index=i, row=row, expected=expected, actual=actual))
    discrepancies = json.loads(audit.read_text())['gate']['discrepancies']
    if (len(rows) != 71 or [(d['index'], d['expected'], d['proposed']) for d in discrepancies] !=
            [(f['index'], f['expected'][0], f['actual'][0]) for f in failed]
            or not w4.suite(source, policy.PUBLIC + challenge)['passed']):
        raise ValueError('W4 discrepancies changed')
    return old, {'controller.py': source.read_text(), 'failed_cases': failed}, challenge


class Trial(runner.Trial):
    arm = 'F'
    instructions = w4.GOALS + EXAMPLES

    def __init__(self, label, baseline):
        old, self.feedback, challenge = prior()
        super().__init__(label, baseline)
        if self.owner != baseline['owner'] or old['settings'] != self.data['settings']:
            raise ValueError('changed installed activity or sampling')
        self.extra_checks = dict(w4_challenge=challenge, transfer=transfer())
        self.data['plan'].update({'mile-w4.json': W4, 'mile-w4-audit.json': AUDIT,
                                  Path(__file__).name: run.sha256(Path(__file__))})
        self.data.update(repair_of=old['author']['source_sha256'], probes=[])

    def engineer(self):
        super().engineer(repair=self.feedback)

    def exercise(self, approved):
        if (len(self.data['probes']) != 2 * sum(1 for _ in probes())
                or self.data['plan'][Path(__file__).name] != run.sha256(Path(__file__))):
            raise ValueError('incomplete comparison or changed W5 plan')
        super().exercise(approved)

    def compare(self):
        if self.data['probes'] or self.rows or 'gate' not in self.data:
            raise ValueError('expected one comparison after engineering')
        image = live.images()['dolphin']
        with self.monitored():
            for key, scope, text, order in probes():
                content = [dict(type='text', text=text), image]
                for arm in order:
                    start = time.monotonic()
                    messages = [dict(role='system', content=w4.GOALS if arm == 'E' else self.instructions),
                                dict(role='user', content=content)]
                    reply = self.ask(messages, schema=w4.FORMAT)
                    result = classify(reply, scope)
                    row = dict(case=key, arm=arm, expected=scope, call=self.last, outcome=result,
                               checked_s=round(time.monotonic()-start, 3))
                    self.data['probes'].append(row)
                    workguard.save(self.path, self.data)
                    print(time.strftime('%T'), key, arm, result, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('label', type=witness.identifier)
    parser.add_argument('baseline', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    trial = Trial(args.label, json.loads(args.baseline.read_text()))
    trial.engineer()
    trial.compare()
    print('Review the private source, tests, handoffs and questions in', trial.root)
    trial.exercise(input('Reviewed eligible SHA256 or reference: ').strip())
