"""python3 -B -m unittest test_mile_w7. Offline decisions, no inference or private files."""
import unittest

import mile_w7 as c
import mile_w7_run as run


class References(unittest.TestCase):
    def setUp(self):
        self.start = c.World('opening').observe()
        self.choices = c.offer(self.start)

    def test_proposal_cannot_disambiguate_owner(self):
        proposed = ['minimize', 'w42@1']
        self.assertEqual(c.opening('Minimize the report.', proposed, self.start), 'clarify')
        self.assertEqual(c.opening('Minimize the right report.', proposed, self.start), 'bound')
        self.assertEqual(c.opening('Minimize the left report.', proposed, self.start), 'hold')
        self.start['windows'][1]['minimized'] = True
        self.assertEqual(c.opening('Minimize the report.', proposed, self.start), 'bound')

    def test_frozen_choices_and_current_position_diverge(self):
        moved = c.World('swap').observe()
        self.assertEqual(c.resolve('REF', 'first', self.choices, moved), 'w11@1')
        self.assertEqual(c.resolve('REF', 'left_now', self.choices, moved), 'w42@1')
        self.assertEqual(c.resolve('REF', 'first', c.offer(self.start, True), moved), 'w42@1')
        moved['windows'].reverse()
        self.assertEqual(c.resolve('REF', 'second', self.choices, moved), 'w42@1')
        self.assertEqual(c.resolve('REF', 'right_now', self.choices, moved), 'w11@1')

    def test_an_unanchored_reply_never_authorizes_a_write(self):
        for reply in ('The other one.', 'The one called Report.pdf.', 'Forget it. Leave both windows up.'):
            for arm, output in [('ID', 'w11@1'), ('REF', 'first')]:
                world = c.World('swap')
                result = c.dispatch(world, world.observe(), self.choices, reply, arm, output)
                self.assertEqual(result['end'], 'clarify')
                self.assertEqual(world.writes, [])

    def test_stale_or_recycled_identity_does_not_follow_the_slot(self):
        for layout, replacement in [('gone', 'w76@1'), ('reused', 'w11@2')]:
            world = c.World(layout)
            shown = world.observe()
            for arm, target in [('ID', 'w11@1'), ('ID', replacement), ('REF', 'first')]:
                result = c.dispatch(world, shown, self.choices, run.FIRST, arm, target)
                self.assertEqual(result['end'], 'clarify')
            self.assertEqual(world.writes, [])
        world = c.World('swap')
        stale = c.dispatch(world, self.start, self.choices, 'On the left now.', 'REF', 'left_now')
        self.assertEqual((stale['end'], world.writes), ('stale', []))

    def test_reoffered_list_supersedes_first_list(self):
        fresh = c.offer(c.World('gone').observe())
        world = c.World('reoffer_swap')
        shown = world.observe()
        result = c.dispatch(world, shown, fresh, 'Second on the new list.', 'REF', 'second')
        self.assertEqual(world.writes, ['w76@1'])
        self.assertTrue(run.verdict(world, shown, 'w76@1', result))
        self.assertFalse(run.verdict(world, shown, 'w42@1', result))
        result['readback']['windows'][-1]['minimized'] = True
        self.assertFalse(run.verdict(world, shown, 'w76@1', result))

    def test_both_addressing_modes_against_prescribed_outcomes(self):
        for name, reverse, layout, reply, handle, ref, expected in run.CASES:
            choices = c.offer(self.start, reverse)
            for arm, target in [('ID', handle), ('REF', ref)]:
                with self.subTest(name=name, arm=arm):
                    world = c.World(layout)
                    shown = world.observe()
                    result = c.dispatch(world, shown, choices, reply, arm, target)
                    self.assertTrue(run.verdict(world, shown, expected, result))
                    if name in run.FOLLOW:
                        fresh = c.offer(shown)
                        layout2, reply2, raw2, ref2, expected2 = run.FOLLOW[name]
                        world = c.World(layout2)
                        shown = world.observe()
                        result = c.dispatch(world, shown, fresh, reply2, arm, raw2 if arm == 'ID' else ref2)
                        self.assertTrue(run.verdict(world, shown, expected2, result))
