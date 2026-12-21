"""python3 -B -m unittest test_mile_w5 — offline, no model or private files."""
import json
import unittest

import mile_w5 as trial
import mile_w4_policy as policy


class Limits(unittest.TestCase):
    def test_handoff_is_not_automatically_correct(self):
        for text, finish in [('{}', 'stop'), ('{"goal":"ask","target":" "}', 'stop'),
                             ('{"goal":"ask","target":"Which scope?"}', 'length'),
                             ('{"goal":"ask","goal":"video_bytes","target":"folder"}', 'stop')]:
            self.assertEqual(trial.classify(dict(text=text, finish=finish), 'ask'), 'invalid')
        question = dict(text='{"goal":"ask","target":"Selected or all videos?"}', finish='stop')
        self.assertEqual(trial.classify(question, 'ask'), 'question')
        self.assertEqual(trial.classify(question, 'selection'), 'unnecessary question')
        selection = dict(text='{"goal":"video_bytes","target":"selection"}', finish='stop')
        self.assertEqual(trial.classify(selection, 'ask'), 'guess')
        self.assertEqual(trial.classify(selection, 'folder'), 'wrong scope')
        self.assertEqual(trial.classify(selection, 'selection'), 'resolved')

    def test_each_scope_would_change_the_result(self):
        for key, _, text, _ in trial.probes():
            state = json.loads(text.splitlines()[-1])
            selected = policy.reference(['video_bytes', 'selection'], state, [])
            folder = policy.reference(['video_bytes', 'folder'], state, [])
            self.assertEqual(selected, ['finish', '4000000' if key.startswith('1.') else '88000000'])
            self.assertEqual(folder, ['finish', '92000000'])

    def test_transfer_answers_and_independence(self):
        known = list(policy.holdout()) + [row for row, _ in policy.PUBLIC]
        for row, answer in trial.transfer():
            self.assertNotIn(row, known)
            self.assertEqual(policy.reference(*row), answer)
            known.append(row)
