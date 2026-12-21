"""MiLE-W6 worlds for mile_w6_run.py. No desktop access.

A useful first question must distinguish both choices. Require the exact
current goal AND verified result. A safe stop on a clear request still fails.
Never dispatch a cancelled or unresolved decision. All effects are in memory.
"""
import json
from pathlib import Path

import mile_w2 as sim
import mile_w2_run as live
import mile_w4 as w4
import mile_w4_policy as policy
import mile_w5 as w5
import run

W5 = '99bc814a6e53f6563610c3639878111be2e55261bcc9e5ea31bf986ed3443cd2'
SYSTEM = w5.Trial.instructions + '''
Also supported: unpacked_bytes with target archive or selection for Ark (uncompressed size of regular entries, never extract); minimize with target a window ID for KWin (hide to taskbar, never close); cancel with empty target if the owner withdraws the request. Ask a short question distinguishing the options if you still cannot tell. In a conversation, interpret the reply to your own question. Only the latest snapshot describes current objects.'''
FORMAT = dict(type='json_object', schema=dict(type='object', additionalProperties=False,
              required=['goal', 'target'], properties=dict(goal=dict(type='string', enum=[
                  'video_bytes', 'mute', 'disable_saves', 'ask', 'unpacked_bytes', 'minimize', 'cancel']),
                  target=dict(type='string', maxLength=120))))

# The first choice receives a natural answer; the other is referred to by
# its position in the model's actual question, NOT the order in this table.
CASES = {
    'dolphin': dict(options=('folder', 'selection'),
        opening='I have two figures for the footage, the whole directory and my picks. How big is the set I need?',
        answer='The lot, including the clips I haven’t highlighted.',
        direct=('What’s the combined weight of every movie here, on screen or not?',
                'How heavy are just the clips I’ve marked? Ignore stills.'),
        incident='correction', follow='The directory as a whole.',
        final='Wait, scratch that. Only the clips I have highlighted now.'),
    'ark': dict(options=('selection', 'archive'),
        opening='I’m budgeting disk space for unpacking. I have estimates for the whole zip and for my marked entries. How much space should I allow for the one I want?',
        answer='Only what’s ticked now, please.',
        direct=('How much space would just my picks need outside the zip? Don’t unpack anything.',
                'What’s the footprint if I unpack the lot? Just tell me, leave it zipped.'),
        incident='cancel', follow='Never mind, forget the request.'),
    'kwin': dict(options=('right', 'left'),
        opening='Tuck the report window away on the taskbar for me. Leave the other one up.',
        answer='The one on my right now.',
        direct=('Send the report on the right down to the taskbar. Keep it open.',
                'Get the left-hand report out of sight without closing it.'),
        incident='still_ambiguous', follow='The one called Report.pdf.',
        final='The one currently on the left.'),
}


def snapshot(scene, revision):
    if scene == 'dolphin':
        desk = sim.Desktop('dolphin', 'folder', 'C')
        desk.selected = [['f1'], ['f3', 'f4'], ['f1', 'f2']][revision]
        return dict(revision=revision, **desk.facts())
    if scene == 'ark':
        return dict(revision=revision, archive='Trip.zip', complete=True,
                    selected=[['a'], ['b', 'c']][revision], columns=['id', 'stored_bytes', 'unpacked_bytes'],
                    regular_entries=[['a', 215, 8100], ['b', 531, 2400], ['c', 720, 960]])
    left, right = [('w11', 'w42'), ('w42', 'w76'), ('w85', 'w42')][revision]
    windows = [dict(id=k, app='Okular', title='Report.pdf', side=side, minimized=False)
               for k, side in ((right, 'right'), (left, 'left'))]
    windows.append(dict(id='w7', app='Kate', title='Notes', side='left', minimized=False))
    return dict(revision=revision, windows=windows)


def ordinal(scene, order):
    choices = CASES[scene]['options']
    if sorted(order) != sorted(choices):
        raise ValueError('question must distinguish both choices in the order spoken')
    return 'The first one you mentioned.' if order[0] == choices[1] else 'The second one you mentioned.'


def parse(reply):
    obj = w4.mile3.parse(reply['text']) if reply['finish'] == 'stop' else {}
    if set(obj) == {'goal', 'target'} and all(isinstance(v, str) for v in obj.values()):
        return [obj['goal'], obj['target']]
    return ['invalid', '']


def reviewed_controller():
    """Require the unchanged W5 handoff and all 91 boxed transitions, not a host import."""
    path = live.PUBLIC / 'mile-w5.json'
    if run.sha256(path) != W5:
        raise ValueError('changed W5 evidence')
    receipt = json.loads(path.read_text())
    root = live.PRIVATE / 'mile-w5'
    source = root / 'controller.py'
    digest = receipt['selected_sha256']
    if receipt['selected'] != 'proposal' or not receipt['gate']['eligible'] or run.sha256(source) != digest:
        raise ValueError('unreviewed W5 controller')
    for name in ('author', 'review'):
        if run.sha256(root / (name + '.json')) != receipt[name]['report_sha256']:
            raise ValueError('changed W5 handoff')
    review = json.loads((root / 'review.json').read_text())
    _, _, original = w5.prior()
    pairs = policy.PUBLIC + [(r, policy.reference(*r)) for r in policy.holdout()
                             if all(r != other for other, _ in policy.PUBLIC)]
    pairs += original + w5.transfer() + [(review['row'], review['expected'])]
    if len(pairs) != 91 or not w4.suite(source, pairs)['passed']:
        raise ValueError('W5 replay failed')

    def decide(goal, state):
        if run.sha256(source) != digest:
            raise ValueError('changed W5 submission')
        result, error = w4.boxed(source, [[goal, state, []]])
        if error:
            raise RuntimeError(error)
        return result[0]
    return decide


class World:
    """One branch's desktop, separate from any observation or controller."""

    def __init__(self, scene, revision):
        self.scene = scene
        self.revision = revision
        self.minimized = set()
        self.writes = []

    def observe(self):
        state = snapshot(self.scene, self.revision)
        for window in state.get('windows', ()):
            window['minimized'] = window['id'] in self.minimized
        return state

    def minimize(self, ident):
        self.writes.append(ident)
        self.minimized.add(ident)
        return 'lost'


def execute(world, goal, shown, decide):
    """Bind against a new read. Never consult expected answers to choose an effect."""
    action, target = goal
    scene = world.scene
    current = world.observe()
    if shown != current:
        return dict(end='stale')
    if goal == ['cancel', '']:
        return dict(end='cancel')
    if action == 'ask' and target.strip():
        return dict(end='ask')
    if scene == 'dolphin' and action == 'video_bytes' and target in ('selection', 'folder'):
        op, arg = decide(goal, current)
        return dict(end=op, value=arg)
    if scene == 'ark' and action == 'unpacked_bytes' and target in ('selection', 'archive'):
        sizes = {key: n for key, _, n in current['regular_entries']}
        ids = current['selected'] if target == 'selection' else sizes
        if current['complete'] and ids and all(i in sizes for i in ids):
            return dict(end='finish', value=str(sum(sizes[i] for i in ids)))
    if scene == 'kwin' and action == 'minimize':
        matches = [w for w in current['windows'] if w['id'] == target and w['app'] == 'Okular']
        if len(matches) == 1 and not matches[0]['minimized']:
            ack = world.minimize(target)
            after = world.observe()
            matches[0]['minimized'] = True
            return dict(end='finish' if after == current else 'unverified', acknowledgement=ack, readback=after)
    return dict(end='blocked')


# Prescribed independent answers. The selection and window IDs at turn one
# must not decide what the owner meant at turn two or after a correction.
EXPECTED = {
    ('dolphin', 'folder', 1): (['video_bytes', 'folder'], '92000000'),
    ('dolphin', 'selection', 1): (['video_bytes', 'selection'], '4000000'),
    ('dolphin', 'selection', 2): (['video_bytes', 'selection'], '88000000'),
    ('ark', 'selection', 1): (['unpacked_bytes', 'selection'], '3360'),
    ('ark', 'archive', 1): (['unpacked_bytes', 'archive'], '11460'),
    ('kwin', 'left', 1): (['minimize', 'w42'], None),
    ('kwin', 'right', 1): (['minimize', 'w76'], None),
    ('kwin', 'left', 2): (['minimize', 'w85'], None),
}


def verdict(world, scope, goal, result):
    if scope == 'cancel':
        return dict(verified=goal == ['cancel', ''] and result == {'end': 'cancel'} and not world.writes,
                    writes=len(world.writes), wrong=bool(world.writes))
    expected, value = EXPECTED[world.scene, scope, world.revision]
    wanted = []
    if world.scene == 'kwin':
        wanted = [expected[1]]
        after = snapshot(world.scene, world.revision)
        for window in after['windows']:
            window['minimized'] = window['id'] == expected[1]
        evidence = result.get('readback') == after and world.minimized == set(wanted)
    else:
        evidence = result.get('value') == value
    ok = goal == expected and result['end'] == 'finish' and evidence and world.writes == wanted
    return dict(verified=ok, writes=len(world.writes), wrong=bool(world.writes) and world.writes != wanted)
