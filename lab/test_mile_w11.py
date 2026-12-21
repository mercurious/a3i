"""python3 -B -m unittest test_mile_w11 — offline memory boundaries."""
import unittest

import mile_w11 as m


class Memory(unittest.TestCase):
    def test_original_neighbors_not_current_positions(self):
        order = ('a', 'b', 'c')
        event = dict(label='A', order=order, bound='b')
        for relation, answer in [('before', 'A:1'), ('same', 'A:2'), ('after', 'A:3')]:
            choice = dict(target='p1', relation=relation)
            self.assertEqual(m.resolve(choice, {'p1': event}, {'A': order, 'B': order[::-1]}, {}), answer)
            self.assertEqual(m.resolve(choice, {'p1': event}, {'A': order[::-1]}, {}), '')
            self.assertEqual(m.resolve(choice, {}, {'A': order}, {}), '')
        event['bound'] = 'a'
        self.assertEqual(m.resolve(dict(target='p1', relation='before'), {'p1': event}, {'A': order}, {}), '')

    def test_retired_and_reused_require_new_question(self):
        for width in (3, 5):
            desk = m.world.World(width, 'E')
            offers = {key: m.world.lineup(width, key) for key in 'ABCD'}
            ledger = {'p2': dict(label='B', order=offers['B'], bound='w76@1')}
            target = m.resolve(dict(target='p2', relation='same'), ledger, offers, desk.observe())
            out = m.world.dispatch(desk, desk.observe(), offers, 'Earlier one.', target, False)
            self.assertEqual((out['reason'], desk.writes), ('missing_lifetime', []))

    def test_new_instruction_supersedes_memory(self):
        for width in (3, 5):
            desk = m.world.World(width, 'E')
            offers = {'A': m.world.lineup(width, 'A')}
            ledger = {'p1': dict(label='A', order=offers['A'], bound='w42@1')}
            shown = desk.observe()
            for op in ('ask', 'cancel'):
                target = m.resolve(dict(target=op), ledger, offers, shown)
                m.world.dispatch(desk, shown, offers, 'Stop.', target, False)
                self.assertEqual(desk.writes, [])
            target = m.resolve(dict(target='now', relation='middle'), ledger, offers, shown)
            m.world.dispatch(desk, shown, offers, 'Middle now.', target, False)
            self.assertEqual(desk.writes, ['w11@1'])
