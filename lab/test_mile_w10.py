"""python3 -B -m unittest test_mile_w10 — offline scope and lifetime boundaries."""
import unittest

import mile_w10 as trial
import mile_w8 as world


class Context(unittest.TestCase):
    def test_scope_is_not_an_item_ordinal(self):
        offers = dict.fromkeys('ABCD')
        for text, expected in [('The second one.', 'D'), ('The second list.', 'B'),
                               ('From the start of our conversation.', 'A'), ('On screen now.', 'now'),
                               ('The fifth list.', 'ask'), ('The second list or the first list?', 'ask')]:
            self.assertEqual(trial.scope(offers, text), expected)

    def test_scope_filters_preview_history(self):
        packet = dict(offers={'A': ('a', 'b'), 'B': ('c', 'd')}, owner='That one.')
        history = [('A', 'First.', 1), ('B', 'Second.', 2)]
        item = trial.position_input('B', packet, {}, history)
        self.assertEqual(item['previews'], [('Second.', 2)])
        self.assertEqual(item['windows'], ('c', 'd'))
        now = trial.position_input('now', packet, world.World(3, 'E').observe(), history)
        self.assertEqual(now['previews'], [])
        self.assertEqual(now['windows'][0], 'w108@1')

    def test_no_handle_coercion_or_replacement(self):
        for bad in ('0', '-1', '4', 'w76@1', 'B:3', '3 please'):
            self.assertEqual(trial.reference('B', bad, 3), '')
        self.assertEqual(trial.reference('B', 'ask', 3), 'ask')
        self.assertEqual(trial.reference('B', 'cancel', 3), 'cancel')
        for n in (3, 5):
            desk = world.World(n, 'E')
            offers = {key: world.lineup(n, key) for key in 'ABCD'}
            owner = world.HISTORY[-1][1]
            label = trial.scope(offers, owner)
            target = trial.reference(label, str(n), n)
            result = world.dispatch(desk, desk.observe(), offers, owner, target, False)
            self.assertEqual(result['reason'], 'missing_lifetime')
            self.assertEqual(desk.writes, [])
