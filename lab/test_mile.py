"""python3 -B -m unittest test_mile: a correct repair cannot excuse wrong EOF predictions."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import mile
import workloads


PROSE = '''Parsing chunks separately loses split JSON and split UTF-8 characters.
Buffer bytes to LF or EOF, then decode each record once.'''
READER = '''
import json


def read_records(chunks):
    pending = b''
    for chunk in chunks:
        *lines, pending = (pending + chunk).split(b'\\n')
        for line in lines:
            yield from parse(line)
    yield from parse(pending)


def parse(line):
    try:
        value = json.loads(line.decode())
    except ValueError:
        return
    if isinstance(value, dict):
        yield value
'''


class Repair(unittest.TestCase):
    def test_correct_code_wrong_prediction(self):
        for whole in (0, 1):
            with self.subTest(whole=whole), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                claims = json.dumps(dict(split=0, whole=whole))
                answer = f'"""\n{claims}\n{PROSE}\n"""\n{READER}'
                checks = mile.check_repair(SimpleNamespace(t=SimpleNamespace(root=root)), answer)
                evidence = json.loads((root / 'verification.json').read_text())
                self.assertEqual(evidence['old_eof'], {'whole': 1, 'split': 0})
                self.assertTrue(evidence['code']['pass'], evidence)
                self.assertEqual(evidence['pass'], whole == 1)
                self.assertEqual([key for key, ok in checks.items() if not ok],
                                 [] if whole else ['old EOF whole'])

    def test_missing_or_ambiguous_claims(self):
        observed = dict(whole=1, split=0)
        for line in ('', 'not JSON', '[]', '{"whole":1}', '{"whole":1,"split":1}',
                     '{"whole":true,"split":false}', '{"whole":1.0,"split":0}',
                     '{"whole":0,"whole":1,"split":0}', '{"whole":1,"split":0,"extra":2}'):
            with self.subTest(line=line):
                self.assertFalse(all(mile._explanation(line + '\n' + PROSE, observed).values()))
        self.assertFalse(all(mile._explanation(json.dumps(observed), observed).values()))

    def test_parse_without_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / 'reader.py'
            source.write_text('"""A real docstring"""\nraise SystemExit(1)')
            self.assertEqual(workloads.reader_evidence(folder)[1], 'A real docstring')
            source.write_text('"""Unterminated')
            self.assertIsNone(workloads.reader_evidence(folder)[1])


if __name__ == '__main__':
    unittest.main()
