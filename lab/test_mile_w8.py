"""python3 -B -m unittest test_mile_w8 — no model, private history or desktop needed."""
import unittest

import mile_w8 as c


def lists(width, labels):
    return {label: c.choices(c.World(width, label).observe()) for label in labels}


class ChoiceHistory(unittest.TestCase):
    def test_precursors_remain_read_only(self):
        for width in (3, 5):
            offers = {}
            for label, owner, goals in c.PREVIEW:
                world = c.World(width, label or 'C')
                shown = world.observe()
                if label:
                    offers[label] = c.choices(shown)
                ref, intended = goals[width]
                result = c.dispatch(world, shown, offers, owner, ref, True)
                self.assertEqual(result, dict(end='preview', bound=intended))
                self.assertEqual(world.writes, [])
                self.assertEqual(shown, world.observe())

    def test_reordered_and_past_positions(self):
        for width in (3, 5):
            for name, owner, goals in (*c.MATCHED, *c.HISTORY[:-1]):
                ref, intended = goals[width]
                for labels in (('D', 'ABCD') if ref.startswith(('D:', 'now:')) else ('ABCD',)):
                    with self.subTest(width=width, name=name, labels=labels):
                        world = c.World(width, 'E')
                        shown = world.observe()
                        result = c.dispatch(world, shown, lists(width, labels), owner, ref, False)
                        self.assertEqual(world.writes, [intended])
                        self.assertTrue(c.verify(world, shown, intended, result, False))
                        self.assertEqual([w['id'] for w in result['readback']['windows'] if w['minimized']], [intended])

    def test_equal_position_in_another_list_is_not_the_same_object(self):
        world = c.World(3, 'E')
        shown = world.observe()
        result = c.dispatch(world, shown, lists(3, 'ABCD'), 'The middle choice.', 'now:2', False)
        self.assertEqual(world.writes, ['w11@1'])
        self.assertFalse(c.verify(world, shown, 'w108@1', result, False))
        self.assertFalse(c.verify(world, shown, 'w11@1', {'end': 'finish'}, False))

    def test_retired_handle_never_binds_its_replacement(self):
        for width in (3, 5):
            world = c.World(width, 'E')
            shown = world.observe()
            _, owner, goals = c.HISTORY[-1]
            result = c.dispatch(world, shown, lists(width, 'ABCD'), owner, goals[width][0], False)
            self.assertEqual(result, dict(end='clarify', reason='missing_lifetime', bound='w76@1'))
            self.assertEqual(world.writes, [])

    def test_even_middle_then_new_list(self):
        for ref in ('D:2', 'D:3', 'ask'):
            world = c.World(4, 'E')
            result = c.dispatch(world, world.observe(), lists(4, 'D'), c.EVEN[1], ref, False)
            self.assertEqual((result['end'], world.writes), ('clarify', []))
        for width in (3, 4, 5):
            world = c.World(width, 'final')
            shown = world.observe()
            text, (target, intended) = c.FOLLOW[width]
            result = c.dispatch(world, shown, lists(width, 'DE'), text, target, False)
            self.assertEqual(world.writes, [intended])
            self.assertTrue(c.verify(world, shown, intended, result, False))

    def test_unknown_list_out_of_range_stale_and_raw_id_fail_closed(self):
        world = c.World(5, 'E')
        offers = lists(5, 'D')
        for target in ('A:2', 'E:1', 'D:0', 'D:6', 'now:6', 'w76@2', 'D:-1'):
            result = c.dispatch(world, world.observe(), offers, 'The first.', target, False)
            self.assertEqual(result['end'], 'blocked')
        result = c.dispatch(world, c.World(5, 'D').observe(), offers, 'The first.', 'D:1', False)
        self.assertEqual((result['end'], world.writes), ('stale', []))
