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
