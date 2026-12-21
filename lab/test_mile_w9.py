"""python3 -B -m unittest test_mile_w9 — offline, no private files or model."""
import json
import unittest

import mile_w8 as world
import mile_w9 as ref


def select(label, anchor, relation='at'):
    return dict(operation='select', list=label, anchor=anchor, relation=relation)


def index(label, position):
    return dict(operation='select', list=label, position=position)


class Relationships(unittest.TestCase):
    def test_after_before_and_out_of_range(self):
        offers = {'D': world.lineup(3, 'D')}
        current = world.lineup(3, 'E')
        for obj, expected in [(select('latest', 'middle', 'before'), 'D:1'),
                              (select('D', 'middle', 'after'), 'D:3'),
                              (select('now', 'middle'), 'now:2'),
                              (select('D', 'first', 'before'), ''), (select('D', 'last', 'after'), ''),
                              (select('D', 'fourth', 'before'), ''), (select('A', 'first'), ''),
                              (select('D', 'left_middle'), ''), (select('now', 'focus'), ''),
                              (index('D', 0), ''), (index('D', 4), ''), (index('latest', 2), 'D:2')]:
            with self.subTest(obj=obj):
                self.assertEqual(ref.resolve(obj, offers, current, {}), expected)

    def test_midpoint_never_rounds_an_even_list(self):
        offers = {'D': world.lineup(4, 'D')}
        current = world.lineup(4, 'E')
        for anchor, target in [('middle', ''), ('left_middle', 'D:2'), ('right_middle', 'D:3')]:
            self.assertEqual(ref.resolve(select('D', anchor), offers, current, {}), target)
        self.assertEqual(ref.resolve({'operation': 'ask'}, offers, current, {}), 'ask')
        self.assertEqual(ref.resolve({'operation': 'cancel'}, offers, current, {}), 'cancel')

    def test_malformed_or_truncated_replies_never_select(self):
        for text in ('{"operation":"select","list":"D","position":true}',
                     '{"operation":"ask","operation":"cancel"}', '{"operation":"ask","position":1}',
                     '{"operation":"select","list":"w11@1","position":1}',
                     '{"operation":"select","list":"A","anchor":"last","relation":"next"}'):
            for arm in ref.INSTRUCTIONS:
                self.assertEqual(ref.parse(arm, dict(text=text, finish='stop')), {})
        self.assertEqual(ref.parse('INDEX', dict(text=json.dumps(index('D', 1)), finish='length')), {})

    def test_focus_comes_from_real_bound_previews_not_the_answer_key(self):
        offers = {'A': world.lineup(3, 'A'), 'B': world.lineup(3, 'B')}
        parent = ref.remember({}, 'A:1', {'end': 'preview'})
        fork = ref.remember(parent, 'A:3', {'end': 'preview'})
        self.assertEqual(ref.resolve(select('A', 'focus', 'after'), offers, (), parent), 'A:2')
        self.assertEqual(ref.resolve(select('A', 'focus', 'before'), offers, (), fork), 'A:2')
        self.assertEqual(ref.resolve(select('B', 'focus'), offers, (), fork), '')
        for end in ('blocked', 'clarify', 'cancel', 'finish'):
            self.assertEqual(ref.remember(parent, 'A:2', {'end': end}), {'A': 1})
        self.assertEqual(ref.remember(parent, 'now:1', {'end': 'preview'}), {'A': 1})

    def test_both_interfaces_through_w8_reordering_and_retirement(self):
        for width in (3, 5):
            for arm in ref.INSTRUCTIONS:
                focus, offers = {}, {}
                def issue(text, oracle, expr, layout, preview=False):
                    desk = world.World(width, layout)
                    shown = desk.observe()
                    if arm == 'INDEX':
                        label, n = oracle[0].split(':')
                        expr = index(label, int(n))
                    parsed = ref.parse(arm, dict(text=json.dumps(expr), finish='stop'))
                    target = ref.resolve(parsed, offers, world.choices(shown), focus)
                    self.assertEqual(target, oracle[0])
                    result = world.dispatch(desk, shown, offers, text, target, preview)
                    self.assertTrue(world.verify(desk, shown, oracle[1], result, preview))
                    return ref.remember(focus, target, result)

                for (label, text, answers), expr in zip(world.PREVIEW, [select('A', 'second'), select('B', 'last'),
                        select('latest', 'middle'), select('latest', 'focus', 'before')], strict=True):
                    if label:
                        offers[label] = world.lineup(width, label)
                    focus = issue(text, answers[width], expr, label or 'C', True)
                offers['D'] = world.lineup(width, 'D')
                for (_, text, answers), expr in zip((*world.MATCHED, *world.HISTORY), [select('latest', 'middle'),
                        select('D', 'middle', 'before'), select('now', 'middle'), select('A', 'focus'),
                        select('B', 'focus', 'before'), select('B', 'focus')], strict=True):
                    issue(text, answers[width], expr, 'E')
                offers['E'] = world.lineup(width, 'E')
                text, oracle = world.FOLLOW[width]
                issue(text, oracle, select('latest', 'middle'), 'final')
