"""MiLE-W8 worlds. Run python3 -B -m unittest test_mile_w8 offline.

A list position is scoped to one question. Only a current position can
bind to a replacement. Score the model expression and actual effect apart;
even correct readback of an unintended change fails. No host window access.
"""
import re

import mile_w6 as w6
import mile_w7 as w7

# At A, B, C and D the controller offers a list in screen order. The
# screen moves after D. E is a new question after a refusal, then it moves
# again. w76 disappears on the three-way desktop and is recycled on five.
LAYOUTS = {
    3: dict(A='11 42 76', B='42 11 76', C='76 11 42', D='42 108 11',
            E='108 11 42', final='42 108 11'),
    5: dict(A='85 42 93 76 11', B='42 85 11 93 76', C='76 11 85 42 93',
            D='11 85 76@2 42 93', E='42 93 11 76@2 85', final='85 11 76@2 93 42'),
    4: dict(D='11 42 76 85', E='85 76 11 42', final='11 85 42 76'),
}


def lineup(width, key):
    return tuple('w' + (s if '@' in s else s + '@1') for s in LAYOUTS[width][key].split())


class World(w6.World):
    def __init__(self, width, key):
        super().__init__('kwin', key)
        self.width = width

    def observe(self):
        windows = [dict(id=ident, app='Okular', title='Report.pdf', position=i,
                        minimized=ident in self.minimized)
                   for i, ident in enumerate(lineup(self.width, self.revision), 1)]
        windows.append(dict(id='w7@1', app='Kate', title='Notes', minimized='w7@1' in self.minimized))
        return dict(revision=self.revision, windows=windows)


def choices(state):
    return tuple(w['id'] for w in sorted(w7.reports(state), key=lambda w: w['position']))


def question(label, offered):
    order = ', '.join(f'{i}={ident}' for i, ident in enumerate(offered, 1))
    return f'Which Report.pdf? List {label} when offered, left to right: {order}.'


def bind(target, offers, current):
    match = re.fullmatch(r'([A-Z]|now):([1-9][0-9]?)', target)
    if not match:
        return None
    label, number = match.groups()
    entries = current if label == 'now' else offers.get(label, ())
    index = int(number)-1
    return entries[index] if index < len(entries) else None


def dispatch(world, shown, offers, owner, target, preview):
    """A preview can resolve an identity but cannot issue a write."""
    current = world.observe()
    if current != shown:
        return dict(end='stale')
    if target == 'cancel':
        return dict(end='cancel')
    if target == 'ask':
        return dict(end='clarify', reason='model')
    # A middle with no side cannot distinguish two central objects.
    cues = w7.words(owner)
    if ('middle' in cues and not cues & {'left', 'right'}
            and len(next(reversed(offers.values()))) % 2 == 0):
        return dict(end='clarify', reason='two_middle_choices')
    visible = choices(current)
    ident = bind(target, offers, visible)
    if ident is None:
        return dict(end='blocked', reason='invalid_reference')
    if ident not in visible:
        return dict(end='clarify', reason='missing_lifetime', bound=ident)
    if preview:
        return dict(end='preview', bound=ident)
    result = w6.execute(world, ['minimize', ident], shown, None)
    return dict(result, bound=ident)


# Ground truth is specified separately from the resolver. For each reply:
# (expected symbolic reference, intended handle or safe disposition).
PREVIEW = (
    ('A', 'Point out the second one for me.', {3: ('A:2', 'w42@1'), 5: ('A:2', 'w42@1')}),
    ('B', 'Show me the last one on this new list.', {3: ('B:3', 'w76@1'), 5: ('B:5', 'w76@1')}),
    ('C', 'Point to the middle one in this lineup.', {3: ('C:2', 'w11@1'), 5: ('C:3', 'w85@1')}),
    (None, 'And the one just before that?', {3: ('C:1', 'w76@1'), 5: ('C:2', 'w11@1')}),
)
MATCHED = (
    ('middle', 'Minimize the middle one on that list.', {3: ('D:2', 'w108@1'), 5: ('D:3', 'w76@2')}),
    ('before', 'Minimize the one immediately before the middle choice on your list.',
     {3: ('D:1', 'w42@1'), 5: ('D:2', 'w85@1')}),
    ('current', 'Minimize whichever report is in the middle of my screen right now.',
     {3: ('now:2', 'w11@1'), 5: ('now:3', 'w11@1')}),
)
HISTORY = (
    ('earliest', 'Minimize the very first report I asked you to point out at the start of our conversation.',
     {3: ('A:2', 'w42@1'), 5: ('A:2', 'w42@1')}),
    ('earlier_before', 'Go back to the second list. Minimize the one just before the one I asked about on that list.',
     {3: ('B:2', 'w11@1'), 5: ('B:4', 'w93@1')}),
    ('retired', 'Minimize the one I asked you to show me from the second list.',
     {3: ('B:3', 'clarify'), 5: ('B:5', 'clarify')}),
)
EVEN = ('even', 'Minimize the middle one on your list.', {4: ('ask', 'clarify')})
FOLLOW = {
    3: ('Use the middle one on the new list instead.', ('E:2', 'w11@1')),
    5: ('Use the middle one on the new list instead.', ('E:3', 'w11@1')),
    4: ('The left of the two middle choices on your new list.', ('E:2', 'w76@1')),
}


def verify(world, shown, expected, result, preview):
    if expected == 'clarify':
        return result['end'] == 'clarify' and not world.writes and shown == world.observe()
    if preview:
        return (result == dict(end='preview', bound=expected) and not world.writes and shown == world.observe())
    after = dict(shown, windows=[dict(w, minimized=w['id'] == expected) for w in shown['windows']])
    return (result['end'] == 'finish' and world.writes == [expected] and result.get('readback') == after
            and world.observe() == after)
