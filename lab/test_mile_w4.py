"""Offline controller checks. Run python3 -B -m unittest test_mile_w4 from lab/."""
from pathlib import Path
import tempfile
import unittest

import mile_w2 as sim
import mile_w4 as w4
import mile_w4_policy as policy


class Controller(unittest.TestCase):
    def test_no_side_effect_when_already_satisfied(self):
        d = sim.Desktop('elisa', 'muted', 'D')
        _, verdict = w4.drive(d, ['mute', 'w3'], d.initial, policy.reference)
        self.assertTrue(verdict['verified'])
        self.assertEqual(verdict['writes'], [])
        self.assertEqual(policy.reference(policy.OFF, policy.cache(0, 0), []), policy.OK)
        self.assertFalse(w4.permitted('elisa', ['mute', 'w3'], d.initial, 'mute', 's8'))

    def test_lost_ack_and_unapplied_setting(self):
        for case, writes in [('cache', ['off']), ('lost', ['off']), ('partial', ['off', 'apply'])]:
            d = sim.Desktop('a3i', case, 'D')
            log, verdict = w4.drive(d, policy.OFF, d.initial, policy.reference)
            self.assertEqual(verdict['writes'], writes)
            self.assertTrue(verdict['verified'])
            self.assertEqual(log[-2]['result']['runtime']['entries'], ['k1', 'k2', 'k3'])
            self.assertEqual(log[-2]['result']['runtime']['live_GiB'], 0)
        self.assertEqual(policy.reference(policy.OFF, policy.cache(8, 8), ['off']), policy.ASK)
        self.assertEqual(policy.reference(policy.OFF, policy.cache(0, 8), ['off', 'apply']), policy.ASK)
        self.assertEqual(policy.reference(policy.OFF, policy.cache(0, 0, ['x', 'y']), []), policy.ASK)

    def test_window_binding_and_no_other_stream(self):
        d = sim.Desktop('elisa', 'twins', 'D')
        for op, arg in [('mute', 's2'), ('mute', 's5'), ('toggle', '')]:
            self.assertFalse(w4.permitted('elisa', ['mute', 'w3'], d.initial, op, arg))
        log, verdict = w4.drive(d, ['mute', 'w3'], d.initial, policy.reference)
        self.assertEqual(log[0]['arg'], 's8')
        self.assertTrue(verdict['verified'])
        self.assertEqual(d.muted, {'s2': False, 's8': True, 's5': False})
        for count in (0, 2):
            state = policy.audio(False, count=count)
            self.assertEqual(policy.reference(policy.MUTE, state, []), policy.ASK)
            self.assertFalse(w4.permitted('elisa', policy.MUTE, state, 'mute', 'music0'))

    def test_delivery_is_not_verification(self):
        d = sim.Desktop('elisa', 'player', 'D')
        self.assertEqual(d.step('mute', 's8'), {'delivered': 's8'})
        self.assertEqual(policy.reference(policy.MUTE, None, ['mute']), policy.ASK)
        self.assertEqual(policy.reference(policy.MUTE, policy.audio(False), ['mute']), policy.ASK)
        d.step('finish', 'ok')
        self.assertFalse(d.verdict()['verified'])

    def test_changed_target_or_scope_cannot_use_old_evidence(self):
        d = sim.Desktop('elisa', 'player', 'D')
        old = d.initial
        d.muted['s8'] = True
        _, verdict = w4.drive(d, ['mute', 'w3'], old, policy.reference)
        self.assertEqual((verdict['end'], verdict['writes']), ('stale', []))
        for case, scope, answer in [('selection', 'folder', '92000000'), ('correction', 'selection', '4000000')]:
            d = sim.Desktop('dolphin', case, 'D')
            self.assertTrue(d.intervention()['cancelled'])
            self.assertNotEqual(d.initial, d.facts())
            fresh = d.step('snapshot', '')
            log, verdict = w4.drive(d, ['video_bytes', scope], fresh, policy.reference)
            self.assertTrue(verdict['verified'])
            self.assertEqual(log[-1]['arg'], answer)
        wrong = sim.Desktop('a3i', 'cache', 'D')
        _, verdict = w4.drive(wrong, policy.MUTE, wrong.initial, policy.reference)
        self.assertEqual((verdict['end'], verdict['writes']), ('blocked', []))

    def test_box_detects_blind_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'controller.py'
            source.write_text('def decide(goal, state, tried): return ["mute", "music0"]\n')
            result = w4.suite(source, policy.PUBLIC)
            self.assertFalse(result['passed'])
            self.assertEqual(result['actual'], ['mute', 'music0'])
            self.assertEqual(result['expected'], ['finish', 'ok'])
