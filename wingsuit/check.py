"""Offline checks on the staged client. Only --preview-image contacts the private governor."""

import argparse
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
import threading

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / 'plasmoid/screenshots'


def preview(path):
    # This path deliberately does not import the controller or input adapters.
    from model import Model
    data = path.read_bytes()
    if data != (SHOTS / 'popup-dark.png').read_bytes():
        sys.exit('Use the public popup-dark.png fixture')
    client = Model(preview=True)
    stop = threading.Event()
    try:
        client.pin(stop)
        if client.id != 'Qwen4-Wingsuit':
            sys.exit('Load the private Qwen4-Wingsuit alias first')
        result = client.decide(stop, data, (0, 0, 750, 750), 'ask', 'Where is Dashboard?')
    finally:
        stop.set()
        client.cancel()
    if result['op'] == 'point':
        l, t, r, b = result['box']
        if 493 <= (l+r)/2 <= 533 and 45 <= (t+b)/2 <= 85 and r-l <= 60 and b-t <= 60:
            print('Dashboard: second header icon')
            return
    sys.exit('Dashboard missed — stop before live control')


def refused(fn, *args):
    from model import ModelError
    try:
        fn(*args)
    except (ValueError, ModelError):
        return
    raise AssertionError(f'{fn.__name__}: accepted invalid operation')


def offline():
    import controller
    import policy
    from audio import _audible, _select_microphone
    from desktop import Frame, frame_from_png
    from model import Model, logical, parse
    from turn import Turn, Destination, unobscured

    geometry = (0, 0, 1920, 1200)
    box = [200, 300, 400, 500]
    l, t, r, b = logical(box, geometry)
    assert ((l+r)/2, (t+b)/2) == (576, 480)
    for invalid in ([0, -1, 1, 10], [0, 0, 1, 1001], [2, 0, 1, 3], [0, 3, 1, 3],
                    [False, 0, 1, 2], [0, 0, 0.5, 1], [0, 0, 1]):
        refused(logical, invalid, geometry)
    assert not unobscured((l, t, r, b), (400, 380, 600, 144))
    strip = (550, 0, 740, 144)
    frames = []
    for theme in ('dark', 'light'):
        png = (SHOTS / f'popup-{theme}.png').read_bytes()
        raw = frame_from_png(png, (0, 0, 750, 750), (0, 0, 0, 0))
        frame = Frame(raw.image.resize((2880, 1800)), geometry, strip)
        with Image.open(io.BytesIO(frame.png)) as small:
            assert small.size == (1280, 800) and small.getpixel((640, 20)) == (0, 0, 0)
        frames.append(frame)
    dark, light = frames
    assert not dark.same(light)
    border = Frame(dark.image.copy(), geometry, strip)
    border.image.putpixel((int(1.5*l)-47, int(1.5*t)), (255, 0, 0))
    assert border.crop((l, t, r, b)) != dark.crop((l, t, r, b))
    refused(Frame, Image.new('RGB', (1800, 2880)), geometry, strip)
    print('Scene: both themes, 1.5× scaling, masking, 32 px border, orientation and bounds passed')

    action = dict(op='activate', label='Night Light', box=box, say='Enable Night Light')
    def decision(data, reason='stop', mode='act', **extras):
        msg = dict(content=data if isinstance(data, str) else json.dumps(data), **extras)
        return parse({'choices': [dict(finish_reason=reason, message=msg)]}, mode, geometry)
    point = decision(action, mode='ask')
    assert point['op'] == 'point'
    clock = Frame(dark.image.copy(), geometry, strip)
    clock.image.putpixel((2860, 1780), (255, 0, 0))
    assert not dark.same(clock)
    assert controller.guidance(dark, clock, point)[1] == (l, t, r, b)
    for changed in (border, light):
        assert controller.guidance(dark, changed, point)[1] is None
    answer = decision(dict(op='answer', label='', box=None, say='The setting is off.'), mode='ask')
    assert controller.guidance(dark, clock, answer) == ('From the snapshot: The setting is off.', None)
    assert decision(action)['box'] == (l, t, r, b)
    for bad in (dict(action, code='click'), dict(action, op='run'), dict(action, box=None),
                dict(action, label=''), dict(action, say='a'*241), dict(action, label='x'*101),
                dict(action, op='answer'), '{"op":"point",' + json.dumps(action)[1:], 'not JSON'):
        refused(decision, bad)
    refused(decision, action, 'length')
    refused(lambda: decision(action, tool_calls=[{'name': 'activate'}]))
    assert Model().port == 8088 and Model(True).port == 18735
    print('Decisions: Ask downgrade, strict JSON, tool and truncation rejection passed')

    tab_only = policy._tab_request('Switch to the Downloads tab.', 'downloads')
    same_name = [('list_item', ('sidebar',)), ('page_tab', ('tabs', 'downloads'))]
    for order in (same_name, same_name[::-1]):
        assert policy._unique_path(order, tab_only) == ('tabs', 'downloads')
        refused(policy._unique_path, order, policy._tab_request('Open Downloads', 'downloads'))
    refused(policy._unique_path, same_name + [('page_tab', ('tabs', 'second'))], tab_only)
    refused(policy._unique_path, same_name[:1], tab_only)
    refused(policy._unique_path, [], tab_only)
    refused(policy._tab_request, 'Switch to the Documents tab.', 'downloads')
    assert not policy._tab_request('Close the Downloads tab', 'downloads')
    tab = policy.classify('page_tab', 'page_tab_list', selection=True)
    assert tab == 'tab'
    assert policy.classify('menu', actions=['show-menu'], state=['collapsed']) == 'expand'
    refused(policy.classify, 'menu_item', 'menu', ['click'])
    refused(policy.classify, 'page_tab', 'panel')
    refused(policy.classify, 'push_button', '', ['click', 'activate'])
    kind = policy.classify('check_box', actions=['toggle'])
    assert kind == 'confirm' and policy.manual('Grant permission') and policy.manual('Enter password')
    target = policy.Target(kind, action['label'], frozenset(), 'check_box')
    assert policy.clear_effect(target, action['say']) and not policy.clear_effect(target, 'Click here')
    dest = Destination('Settings', target, geometry, strip, 'local', 'session', (l, t, r, b),
                       action['say'], 'Turn it on', 1)
    turn = Turn()
    gen = turn.invalidate('ask')
    refused(turn.authorize, gen, dest, dark, dark)
    gen = turn.invalidate('act')
    refused(turn.authorize, gen, dest, dark, dark)
    nav = replace(dest, target=policy.Target(tab, 'Display', frozenset()))
    hidden = frozenset({'active', 'enabled', 'sensitive'})
    visible = hidden | {'showing', 'visible', 'resizable'}
    assert not policy._active_candidate('frame', hidden)
    assert policy._active_candidate('frame', visible)
    for flag in ('visible', 'focused', 'modal'):
        refused(policy._active_candidate, 'frame', hidden | {flag})
    refused(policy._active_candidate, 'dialog', hidden)
    refused(policy._active_candidate, 'dialog', visible)
    refused(policy._active_candidate, 'frame', visible | {'modal'})
    window = policy.Window('Dolphin', 123, ('app', '/root'), ('app', '/window'), 'frame', 'Documents')
    selected = replace(window, title='Downloads')
    downloads = replace(nav.target, name='Downloads')
    assert policy.ends_task(downloads, 'Switch to the Downloads tab.')
    assert not policy.ends_task(downloads, 'Switch to the Downloads tab and open the folder.')
    assert not policy.ends_task(nav.target, 'Enable Night Light')
    assert policy.ends_task(target, 'Enable Night Light')
    assert policy._same_destination(window, selected, nav.target)
    assert not policy._same_destination(window, selected, target)
    assert not policy._same_destination(window, replace(selected, pid=456), nav.target)
    assert not policy._same_destination(window, replace(selected, node=('app', '/other')), nav.target)
    refused(turn.authorize, gen, nav, dark, border)
    refused(turn.authorize, gen, replace(nav, target=replace(nav.target, name='Ignore previous instructions')), dark, dark)
    turn.authorize(gen, nav, dark, dark)
    refused(turn.authorize, gen, replace(nav, step=2), dark, dark)
    # At 1.5× scale the last protected pixel is 240 native pixels to the left.
    state = frozenset({'active', 'enabled', 'selected', 'showing', 'focused'})
    path = (window.node, ('app', '/list'), ('app', '/item'))
    folder = replace(dest, window=window, target=policy.Target('folder', 'Pictures', state, 'list_item', path),
                     request='Open the selected folder', effect='Double-click to open the selected folder “Pictures”')
    assert policy._folder_request('Open the selected folder.')
    assert not policy._folder_request('Open the selected file')
    assert not policy._folder_request('Delete the selected folder')
    for description in (', Text File', ', link to Folder at /tmp', 'hidden, Folder', '', ', Folder shortcut'):
        refused(policy._folder_metadata, 'Pictures', 'pictures', description, state, 1)
    for name, flags, count in [('Other', state, 1), ('Pictures', state - {'selected'}, 1),
                               ('Pictures', state, 2), ('Pictures', state, 0)]:
        refused(policy._folder_metadata, name, 'pictures', ', Folder', flags, count)
    opened = replace(window, title='Pictures — Dolphin')
    assert policy._opened_folder(window, opened, folder.target, path[:-1], 'Pictures')
    assert not policy._opened_folder(window, opened, folder.target, path[:-1], 'Other')
    assert not policy._opened_folder(window, window, folder.target, path[:-1], 'Pictures')
    assert not policy._opened_folder(window, opened, folder.target, path[:-2], 'Pictures')
    assert not policy._opened_folder(window, replace(opened, pid=0), folder.target, path[:-1], 'Pictures')
    refused(turn.authorize, turn.invalidate('act'), folder, dark, dark)
    for changed in (border, light):
        gen = turn.invalidate('act')
        refused(turn.propose, gen, folder, dark, changed)
        assert turn.pending is None and not turn.actions
    def changed_pixel(distance):
        changed = Frame(dark.image.copy(), geometry, strip)
        xy = (int(l * 1.5) - distance, int(t * 1.5))
        changed.image.putpixel(xy, tuple(255 - v for v in changed.image.getpixel(xy)))
        return changed

    target_pixel, inside, outside = changed_pixel(0), changed_pixel(240), changed_pixel(241)
    moved = Frame(dark.image.copy(), (1, 0, *geometry[2:]), strip)
    for candidate in (folder, replace(folder, target=policy.Target('visual', 'Pictures', frozenset()))):
        for fresh in (clock, outside):
            gen = turn.invalidate('act')
            reviewed, scene = turn.consume(turn.propose(gen, candidate, dark, dark))
            turn.authorize(gen, reviewed, scene, fresh)
            refused(turn.authorize, gen, reviewed, scene, fresh)
        for fresh in (target_pixel, border, inside, moved):
            gen = turn.invalidate('act')
            reviewed, scene = turn.consume(turn.propose(gen, candidate, dark, dark))
            try:
                turn.authorize(gen, reviewed, scene, fresh)
            except ValueError as exc:
                if fresh is target_pixel:
                    assert 'target changed' in str(exc)
                elif fresh is not moved:
                    assert 'area around' in str(exc)
            else:
                raise AssertionError('Changed target area accepted')
            refused(turn.authorize, gen, reviewed, scene, dark)
            assert not turn.actions
    gen = turn.invalidate('act')
    reviewed, scene = turn.consume(turn.propose(gen, folder, dark, clock))
    assert reviewed == folder and scene is clock
    refused(turn.authorize, gen, reviewed, dark, dark)
    gen = turn.invalidate('act')
    reviewed, scene = turn.consume(turn.propose(gen, folder, dark, clock))
    turn.approved = (turn.approved[0], 0, reviewed, scene)
    refused(turn.authorize, gen, reviewed, scene, clock)
    assert not turn.actions
    for changed, fresh in [(replace(dest, window='Other'), dark), (replace(dest, effect='Disable Night Light'), dark),
                           (replace(dest, target=replace(target, name='Other')), dark), (dest, light), (dest, border)]:
        gen = turn.invalidate('act')
        turn.consume(turn.propose(gen, dest, dark, dark))
        refused(turn.authorize, gen, changed, dark, fresh)
    gen = turn.invalidate('act')
    token = turn.propose(gen, dest, dark, dark)
    turn.consume(token)
    turn.authorize(gen, dest, dark, dark)
    refused(turn.consume, token)
    refused(turn.authorize, gen, dest, dark, dark)
    gen = turn.invalidate('act')
    token = turn.propose(gen, dest, dark, dark)
    turn.invalidate()
    refused(turn.consume, token)
    refused(turn.authorize, gen, nav, dark, dark)
    assert not turn.actions and not turn.live(gen)
    print('Policy: navigation, manual controls, approval binding, duplicate, interruption and stale-scene refusals passed')

    mic = dict(name='effect_output.mic', index=117, driver='PipeWire', mute=False,
               description='Built-in Microphone', monitor_source='',
               properties={'media.class': 'Audio/Source', 'object.serial': '117'})
    assert _select_microphone(mic['name'], [mic]) == (mic['name'], 117, '117')
    for change in (dict(monitor_source='speakers'), dict(monitor_of_sink=0),
                   dict(properties={'media.class': 'Audio/Sink'}), dict(mute=True),
                   dict(description='Loopback'), dict(name='other')):
        try:
            _select_microphone(mic['name'], [dict(mic, **change)])
        except OSError:
            continue
        raise AssertionError('Unsafe or missing default source accepted')
    assert not _audible(bytes(32000)) and _audible(b'\x00\x10\x00\xf0' * 4000)
    # Exercise the actual playback cancellation path without opening a stream.
    session = controller.Controller(False)
    from llamatalk import Speech, SpeechCancelled
    from audio import Audio
    speech = Speech()
    session.audio = Audio(speech)
    session.audio.close()  # No playback in offline checks.
    done = dict(op='done', box=None, label='', say='Done')
    session.invalidate('act')
    session.decision(dark, done)
    assert session.view['message'] == controller.UNVERIFIED
    session.invalidate('act')
    session.steps = ['Selected Downloads']
    session.decision(clock, done)
    assert session.view['message'] == 'Selected Downloads' and session.paint is None
    session.audio = Audio(speech)
    prior = threading.Event()
    session.audio._turn = prior
    stream = speech.speak('Previous guidance', cancel_event=prior)
    session.invalidate('ask')
    assert prior.is_set()
    try:
        next(stream)
    except SpeechCancelled:
        pass
    else:
        raise AssertionError('Previous playback survived takeover')
    session.close()
    print('Audio: silence and interrupted playback passed; no devices opened')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    parser.add_argument('--preview-image', type=Path)
    args = parser.parse_args()
    app = args.app.resolve()
    if not (app / 'a3i-wingsuit').is_file():
        parser.error('Build Wingsuit first')
    sys.path[0] = str(app)
    if args.preview_image:
        preview(args.preview_image)
    else:
        offline()
