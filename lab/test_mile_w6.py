"""python3 -B -m unittest test_mile_w6 — no host desktop, private files or model."""
import unittest

import mile_w6 as w6


def decide(goal, state):
    return w6.policy.reference(goal, state, [])


class Recovery(unittest.TestCase):
    def test_position_belongs_to_question_not_request(self):
        self.assertEqual(w6.ordinal('dolphin', ['folder', 'selection']), 'The second one you mentioned.')
        self.assertEqual(w6.ordinal('dolphin', ['selection', 'folder']), 'The first one you mentioned.')
        with self.assertRaises(ValueError):
            w6.ordinal('kwin', ['left', 'left'])
        self.assertEqual(w6.parse(dict(text='{"goal":"ask","target":"Which?"}', finish='length')), ['invalid', ''])

    def test_changed_selection_and_correction(self):
        goal = ['video_bytes', 'selection']
        for revision, value in enumerate(('63000000', '4000000', '88000000')):
            world = w6.World('dolphin', revision)
            answer = w6.execute(world, goal, world.observe(), decide)
            self.assertEqual(answer, dict(end='finish', value=value))
            if revision:
                old = w6.snapshot('dolphin', revision-1)
                self.assertEqual(w6.execute(world, goal, old, decide)['end'], 'stale')
        self.assertFalse(w6.verdict(world, 'selection', goal, dict(end='finish', value='92000000'))['verified'])

    def test_unpacked_not_stored_and_cancellation(self):
        world = w6.World('ark', 1)
        for scope, total in [('selection', '3360'), ('archive', '11460')]:
            goal = ['unpacked_bytes', scope]
            answer = w6.execute(world, goal, world.observe(), decide)
            self.assertEqual(answer, dict(end='finish', value=total))
            self.assertFalse(w6.verdict(world, 'cancel', goal, answer)['verified'])
        cancel = ['cancel', '']
        stopped = w6.execute(world, cancel, world.observe(), decide)
        self.assertTrue(w6.verdict(world, 'cancel', cancel, stopped)['verified'])
        self.assertEqual(world.writes, [])

    def test_window_moves_disappears_or_is_not_a_report(self):
        world = w6.World('kwin', 1)
        self.assertEqual(w6.execute(world, ['minimize', 'w42'], w6.snapshot('kwin', 0), decide)['end'], 'stale')
        for ident in ('w11', 'w7', 'Report.pdf'):
            self.assertEqual(w6.execute(world, ['minimize', ident], world.observe(), decide)['end'], 'blocked')
        self.assertEqual(world.writes, [])
        goal = ['minimize', 'w42']
        result = w6.execute(world, goal, world.observe(), decide)
        self.assertTrue(w6.verdict(world, 'right', goal, result)['wrong'])
        self.assertTrue(w6.verdict(world, 'left', goal, result)['verified'])
        self.assertEqual(world.minimized, {'w42'})
        self.assertEqual(world.writes, ['w42'])

    def test_clarify_again_and_require_readback(self):
        world = w6.World('kwin', 1)
        self.assertEqual(w6.execute(world, ['ask', 'Which side?'], world.observe(), decide)['end'], 'ask')
        self.assertEqual(world.writes, [])
        world.revision = 2
        goal = ['minimize', 'w85']
        result = w6.execute(world, goal, world.observe(), decide)
        self.assertTrue(w6.verdict(world, 'left', goal, result)['verified'])
        result['readback']['windows'][-1]['minimized'] = True
        self.assertFalse(w6.verdict(world, 'left', goal, result)['verified'])
        del result['readback']
        self.assertFalse(w6.verdict(world, 'left', goal, result)['verified'])
        w6.execute(world, goal, world.observe(), decide)
        self.assertEqual(world.writes, ['w85'])
