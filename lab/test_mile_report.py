"""python3 -B -m unittest test_mile_report — offline MiLE-5 acceptance checks."""
from pathlib import Path
import shutil
import tempfile
import unittest

import mile3
import mile5
import mile_report


class ReceiptTests(unittest.TestCase):
    def test_mismatch_cannot_hide_known_miss(self):
        row = {'calls': [{'action': 'finish'}, {'action': 'finish'}],
               'requests': [{'observed': {'timings': {'predicted_n': 10}}}],
               'aggregate': {'worst': 60}}
        self.assertEqual(mile_report.summarize(row),
                         dict(calls=2, invalid=0, incomplete=0, output=None, desktop='fail'))

    def test_evidence_preserves_zero_and_surplus_reads(self):
        row = dict(calls=[{}], requests=[
            dict(read=dict(chrome=dict(late_pct=0))),
            dict(read=dict(chrome=dict(late_pct=1.1))),
            dict(read=dict(chrome=dict(late_pct=1.2))),
            dict(read=None),
        ])
        self.assertEqual(mile_report.desktop_evidence(row),
                         dict(fps=None, late=[3], missing=[4], extra=[2, 3, 4]))
        row['meta'] = {'key': 'd12'}
        self.assertIsNone(mile_report.desktop_evidence(row))

    def test_evidence_after_known_failure(self):
        row = dict(calls=[{}, {}, {}], aggregate={'worst': 60},
                   requests=[{}, dict(read=dict(chrome=dict(late_pct=2)))])
        self.assertEqual(mile_report.desktop_evidence(row),
                         dict(fps=60, late=[2], missing=[1, 3], extra=[]))

    def test_frozen_suites(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / 'work'
            root = mile5.Handoff.root
            shutil.copytree(root / 'receipt', folder)
            shutil.copyfile(mile_report.__file__, folder / 'receipt.py')
            for hidden in (False, True):
                with self.subTest(hidden=hidden):
                    passed, log = mile3.suite(folder, 'receipt', hidden, root=root)
                    self.assertTrue(passed, log)
