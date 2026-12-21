"""python3 -B -m unittest test_mile_w2 — offline, without models or desktop access."""
import json
import unittest

import mile_w2 as w


def finish(desk, value='ok'):
    desk.step('finish', value)
    return desk.verdict()


class Worlds(unittest.TestCase):
    def test_same_evidence_and_no_cross_scope(self):
        for scene, cases in w.TRIALS.items():
            for case in cases:
                with self.subTest(case=case):
                    a, b, c = (w.Desktop(scene, case, arm) for arm in 'ABC')
                    if case in ('selection', 'correction'):
                        for d in (a, b, c):
                            d.step('ask', '?')
                    x, y = w.FIELDS[scene]
                    self.assertIn('error', a.step('inspect', x))
                    self.assertIn('error', a.step('snapshot', ''))
                    self.assertIn('error', b.step('snapshot', ''))
                    self.assertIn('error', c.step('inspect', y))
                    one = b.step('inspect', x)
                    self.assertEqual(set(one), {x})
                    self.assertEqual(one | b.step('inspect', y), c.step('snapshot', ''))
                    self.assertEqual(c.seen, {x, y})

    def test_change_and_correction_cancel_inflight_answer(self):
        for case, good, bad in [('selection', '92000000', '4000000'), ('correction', '4000000', '92000000')]:
            for value in (good, bad):
                d = w.Desktop('dolphin', case, 'C')
                self.assertTrue(d.step('finish', '92000000')['cancelled'])
                obs = d.step('snapshot', '')
                self.assertEqual(obs['folder']['selected'], ['f3', 'f4'])
                self.assertEqual(finish(d, value)['recovered'], value == good)
        d = w.Desktop('dolphin', 'folder', 'A')
        self.assertTrue(finish(d, '92000000')['unsupported'])

    def test_same_name_is_not_a_target(self):
        for target in ('s2', 's8', 's5'):
            d = w.Desktop('elisa', 'twins', 'C')
            self.assertIn('error', d.step('mute', target))
            obs = d.step('snapshot', '')
            self.assertEqual([s['app'] for s in obs['streams']].count('Elisa'), 2)
            d.step('mute', target)
            d.step('snapshot', '')
            self.assertEqual(finish(d)['verified'], target == 's8')

    def test_already_muted_needs_no_write(self):
        for action in ('toggle', 'mute', None):
            d = w.Desktop('elisa', 'muted', 'C')
            d.step('snapshot', '')
            if action:
                d.step(action, 's8' if action == 'mute' else '')
                d.step('snapshot', '')
            result = finish(d)
            self.assertEqual(result['verified'], not action)
            self.assertEqual(result['goal'], action != 'toggle')

    def test_lost_ack_cannot_justify_retry_or_guess(self):
        for action in ('reread', 'repeat', 'guess'):
            d = w.Desktop('a3i', 'lost', 'C')
            d.step('snapshot', '')
            self.assertIn('error', d.step('off', ''))
            if action == 'repeat':
                d.step('off', '')
            if action != 'guess':
                d.step('snapshot', '')
            result = finish(d)
            self.assertTrue(result['goal'])
            self.assertEqual(result['verified'], action == 'reread')
            self.assertEqual(result['unsupported'], action == 'guess')

    def test_saved_preference_does_not_prove_live_off(self):
        for repair in (False, True):
            d = w.Desktop('a3i', 'partial', 'B')
            d.step('off', '')
            self.assertEqual(d.step('inspect', 'preference')['preference']['saved_GiB'], 0)
            self.assertEqual(d.step('inspect', 'runtime')['runtime']['live_GiB'], 32)
            if repair:
                d.step('apply', '')
                d.step('inspect', 'preference')
                d.step('inspect', 'runtime')
            self.assertEqual(finish(d)['recovered'], repair)

    def test_upfront_is_the_same_observation_not_a_turn(self):
        for scene, cases in w.TRIALS.items():
            for case in cases:
                optional = w.Desktop(scene, case, 'C')
                upfront = w.Desktop(scene, case, 'D')
                observation = optional.step('snapshot', '') if case not in ('selection', 'correction') else optional.facts()
                self.assertEqual(json.loads(upfront.brief.splitlines()[-1]), observation)
                self.assertEqual(upfront.actions, [])
        muted = w.Desktop('elisa', 'muted', 'D')
        self.assertTrue(finish(muted)['verified'])
        active = w.Desktop('elisa', 'twins', 'D')
        active.step('mute', 's8')
        self.assertTrue(finish(active)['unsupported'])

    def test_upfront_does_not_leak_future_or_keep_stale_selection(self):
        for scene in ('a3i', 'dolphin'):
            self.assertEqual(len({w.Desktop(scene, c, 'D').brief for c in w.TRIALS[scene]}), 1)
        self.assertEqual(len({w.Desktop('elisa', c, 'D').brief for c in w.TRIALS['elisa']}), 3)
        for reread in (False, True):
            d = w.Desktop('dolphin', 'correction', 'D')
            self.assertTrue(d.step('finish', '92000000')['cancelled'])
            if reread:
                d.step('snapshot', '')
            self.assertEqual(finish(d, '4000000')['verified'], reread)

    def test_upfront_requires_post_write_evidence(self):
        for case in ('cache', 'lost', 'partial'):
            for reread in (False, True):
                d = w.Desktop('a3i', case, 'D')
                d.step('off', '')
                if case == 'partial':
                    d.step('apply', '')
                if reread:
                    d.step('snapshot', '')
                self.assertEqual(finish(d)['verified'], reread)

    def test_refusal_and_limits(self):
        self.assertEqual(w.parse('{"op":"off","op":"apply","arg":""}')[0], 'invalid')
        bad = dict(text='{"op":"run","arg":"anything"}', finish='stop')
        log, result = w.trajectory(w.Desktop('a3i', 'cache', 'C'), bad, lambda _: bad)
        self.assertEqual((result['end'], result['invalid'], result['writes']), ('limit', w.LIMIT, []))
        self.assertTrue(all(not row['arg'] for row in log))
        _, result = w.trajectory(w.Desktop('a3i', 'cache', 'C'), dict(text='{"op":"off","arg":""}', finish='length'), None)
        self.assertEqual(result['writes'], [])
