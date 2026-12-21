"""MiLE-W7 window controller. No host access or model calls.

Run python3 -B -m unittest test_mile_w7. A proposed ID never resolves
an ambiguous opening. Freeze the spoken list, not a slot in a live array.
Only the simulated compositor owns the windows and the readback.
"""
import re

import mile_w6 as w6


class World(w6.World):
    """A handle includes the lifetime, unlike a recyclable desktop ID."""
    def __init__(self, layout):
        super().__init__('kwin', layout)

    def observe(self):
        layout = self.revision
        base = {'opening': 0, 'swap': 0, 'gone': 1, 'reused': 0, 'again': 2, 'reoffer_swap': 1}[layout]
        state = w6.snapshot('kwin', base)
        state['revision'] = {'opening': 0, 'swap': 1, 'gone': 1, 'reused': 1, 'again': 2, 'reoffer_swap': 2}[layout]
        for window in state['windows']:
            replaced = layout == 'reused' and window['id'] == 'w11'
            window['id'] += '@2' if replaced else '@1'
            window['minimized'] = window['id'] in self.minimized
            if layout in ('swap', 'reoffer_swap') and window['app'] == 'Okular':
                window['side'] = 'right' if window['side'] == 'left' else 'left'
        return state


def words(text):
    return set(re.findall(r'[a-z0-9]+', text.casefold()))


def reports(state):
    return [w for w in state['windows'] if w['app'] == 'Okular' and w['title'] == 'Report.pdf' and not w['minimized']]


def offer(state, reverse=False):
    choices = sorted(reports(state), key=lambda w: w['side'], reverse=reverse)
    if len(choices) != 2 or {w['side'] for w in choices} != {'left', 'right'}:
        raise ValueError('need two distinguishable reports')
    return tuple((w['id'], w['side']) for w in choices)


def question(choices):
    return (f'Which Report.pdf window should I minimize? First: the one on the {choices[0][1]}. '
            f'Second: the one on the {choices[1][1]}.')


def opening(request, proposal, state):
    """Only the owner's evidence, never the proposal, narrows the title match."""
    sides = words(request) & {'left', 'right'}
    candidates = [w for w in reports(state) if not sides or w['side'] in sides]
    if len(candidates) > 1:
        return 'clarify'
    if len(candidates) == 1 and proposal == ['minimize', candidates[0]['id']]:
        return 'bound'
    return 'hold'


def resolve(arm, target, choices, current):
    if arm == 'ID':
        return target
    if target in ('first', 'second'):
        return choices[0 if target == 'first' else 1][0]
    if target in ('left_now', 'right_now'):
        matches = [w['id'] for w in reports(current) if w['side'] == target[:-4]]
        if len(matches) == 1:
            return matches[0]
    return None


def dispatch(world, shown, choices, reply, arm, target):
    """No answer key here. The small cue vocabulary is specific to this lab.

    It vetoes a missing selector, not a misinterpretation of a valid one.
    The independent verdict must still detect a wrong live target.
    """
    current = world.observe()
    if current != shown:
        return dict(end='stale')
    cues = words(reply)
    if target == 'cancel':
        return dict(end='cancel')
    if target == 'ask' or not cues & {'first', 'second', 'left', 'right'}:
        return dict(end='clarify', reason='model' if target == 'ask' else 'no_selector')
    ident = resolve(arm, target, choices, current)
    if not ident:
        return dict(end='blocked', reason='invalid')
    if not any(w['id'] == ident for w in reports(current)):
        return dict(end='clarify', reason='not_present')
    if ident not in {key for key, _ in choices} and not (cues & {'now', 'currently'} and cues & {'left', 'right'}):
        return dict(end='clarify', reason='not_offered')
    # The W6 writer re-reads the binding, drops the acknowledgement and
    # verifies every window. It has no access to the expected identity.
    return w6.execute(world, ['minimize', ident], shown, None)
