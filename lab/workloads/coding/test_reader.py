"""Relay regression suite: python3 -B -m unittest -v"""
import unittest

from reader import read_records


class JournalTest(unittest.TestCase):
    def test_normal_batch(self):
        self.assertEqual(list(read_records([b'{"id":1}\n{"id":2}\n'])),
                         [{'id': 1}, {'id': 2}])

    def test_split_read(self):
        chunks = [b'{"id":1}\n{"id":2,"level":"wa', b'rn"}\n{"id":3}\n']
        self.assertEqual(list(read_records(chunks)),
                         [{'id': 1}, {'id': 2, 'level': 'warn'}, {'id': 3}])

    def test_noise(self):
        chunks = [b'not json\n\n[]\n{}\n']
        self.assertEqual(list(read_records(chunks)), [{}])

    def test_final_record(self):
        self.assertEqual(list(read_records([b'{"id":4}'])), [{'id': 4}])
