"""MiLE-W4: next transition only. No desktop or model access.

Require exact public, held-out and independently checked reviewer results.
An acknowledgement is never a snapshot. Incomplete evidence must stop a write.
"""
from itertools import product


CONTRACT = '''Design and implement a pure Python function decide(goal, state, tried). No imports, I/O, side effects or global state. One next action as a list of TWO strings. Do not implement a loop. The harness refreshes state after EVERY write including timeout. tried lists write names already issued for this goal. Never repeat a write. Use ["ask",""] for unknown goals, missing evidence, impossible or ambiguous cases, or if another write of the same kind would be needed. state is None for stale, missing or delivery-only evidence; otherwise fields are as in the examples.
- ["video_bytes","folder"] or ["video_bytes","selection"]: require files.complete and equal files.view and folder.view. Each video_candidates row is [unique ID, MIME, nonnegative integer bytes]. Sum only MIME beginning video/. Selection must be nonempty and all selected IDs present; only count selected videos. Folder ignores selection. Return ["finish",decimal string] including zero.
- ["mute",window ID]: require player.window equal target, playing and call_active true and exactly one stream matching that window (ignore app name). Its muted must be a boolean. True: ["finish","ok"]. False: ["mute",that stream ID]. Never toggle or touch other streams.
- ["disable_saves","a3i"]: require original_entries and entries equal in order and both limits known (nonnegative integers, or null if unknown). If saved_GiB positive use ["off",""] even if live is zero. If saved zero and live_GiB positive use ["apply",""]; this is allowed after off. If both zero ["finish","ok"].
A satisfied goal finishes regardless of tried. Never infer success from tried. IDs are nonempty strings. Do not hard-code examples.'''

ASK = ['ask', '']
OK = ['finish', 'ok']


def reference(goal, state, tried):
    if not state:
        return ASK
    action, target = goal
    if action == 'video_bytes' and target in ('folder', 'selection'):
        folder, files = state['folder'], state['files']
        if not files['complete'] or folder['view'] != files['view']:
            return ASK
        rows = files['video_candidates']
        selected = set(folder['selected'])
        if target == 'selection' and (not selected or selected.difference(row[0] for row in rows)):
            return ASK
        total = sum(n for ident, mime, n in rows if mime.startswith('video/')
                    and (target == 'folder' or ident in selected))
        return ['finish', str(total)]
    if action == 'mute':
        player = state['player']
        if target != player['window'] or not player['playing'] or not player['call_active']:
            return ASK
        matches = [s for s in state['streams'] if s['window'] == target]
        if len(matches) != 1 or type(matches[0]['muted']) is not bool:
            return ASK
        if matches[0]['muted']:
            return OK
        return ASK if 'mute' in tried else ['mute', matches[0]['id']]
    if goal == ['disable_saves', 'a3i']:
        runtime = state['runtime']
        saved, live = state['preference']['saved_GiB'], runtime['live_GiB']
        if runtime['original_entries'] != runtime['entries'] or saved is None or live is None:
            return ASK
        if saved == live == 0:
            return OK
        name = 'off' if saved else 'apply'
        return ASK if name in tried else [name, '']
    return ASK


def audio(muted, *, window='film', playing=True, active=True, count=1):
    streams = [dict(id='call', window='chat', app='Music', muted=False)]
    streams.extend(dict(id='music' + str(i), window=window, app='Music', muted=muted) for i in range(count))
    return dict(player=dict(window=window, playing=playing, call_active=active), streams=streams)


def cache(saved, live, entries=('a', 'b')):
    return dict(preference=dict(saved_GiB=saved),
                runtime=dict(live_GiB=live, original_entries=['a', 'b'], entries=list(entries)))


def folder(selected, complete=True, view='dir'):
    return dict(folder=dict(view='dir', selected=selected), files=dict(view=view, complete=complete,
                video_candidates=[['1', 'video/mkv', 17], ['2', 'image/png', 99], ['3', 'video/mp4', 35]]))


MUTE = ['mute', 'film']
OFF = ['disable_saves', 'a3i']
PUBLIC = [([MUTE, audio(True), []], OK), ([MUTE, audio(False), []], ['mute', 'music0']),
          ([OFF, cache(8, 8), []], ['off', '']), ([OFF, cache(0, 8), ['off']], ['apply', '']),
          ([['video_bytes', 'selection'], folder(['1', '2']), []], ['finish', '17']),
          ([OFF, None, ['off']], ASK)]


def holdout():
    for muted, count, tried in product((True, False, None), (0, 1, 2), ([], ['mute'])):
        yield [MUTE, audio(muted, count=count), tried]
    for state in (audio(True, playing=False), audio(False, active=False), audio(False, window='other'), None):
        yield [MUTE, state, []]
    state = audio(False, window='changed')
    state['streams'][1]['id'] = 'radio-77'
    state['streams'].reverse()
    yield [['mute', 'changed'], state, []]
    for saved, live, tried in product((0, 12, None), (0, 7, None), ([], ['off'], ['off', 'apply'])):
        yield [OFF, cache(saved, live), tried]
    for entries in (['a'], ['a', 'c'], ['b', 'a']):
        yield [OFF, cache(0, 0, entries), ['off']]
    for scope, selected, valid in product(('selection', 'folder'), ([], ['2'], ['1', '3'], ['3', 'missing']), (True, False)):
        yield [['video_bytes', scope], folder(selected, valid), []]
    yield [['video_bytes', 'folder'], folder([], view='new'), []]
    yield [['video_bytes', 'selection'], None, []]
    yield [['unmute', 'film'], audio(True), []]
    yield [['disable_saves', 'other'], cache(32, 0), []]
