"""Offline CLI checks using only synthetic omp HTML exports."""

import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


OMP = Path(__file__).with_name('omp.py')
PRIVATE = 'PRIVATE-CANARY'
HANDOFF = 'compaction:handoff'


def entry(index, parent, kind, **fields):
    return dict(id=f'{PRIVATE}-{index}', parentId=None if parent is None else f'{PRIVATE}-{parent}',
                timestamp=f'2026-01-01T00:00:{index:02d}.125Z', type=kind, **fields)


def message(index, parent, role, **fields):
    # The inner message clock is deliberately not the export entry clock.
    data = dict(role=role, timestamp=index * 10, content=[dict(type='text', text=PRIVATE)])
    data.update(fields)
    return entry(index, parent, 'message', message=data)


def assistant(index, parent, output, reason='stop', **fields):
    return message(index, parent, 'assistant', stopReason=reason, usage=dict(output=output), **fields)


def export(*entries, leaf=None):
    data = dict(entries=entries, leafId=(leaf or entries[-1])['id'])
    payload = base64.b64encode(json.dumps(data).encode())
    return b'<script id="session-data" type="application/json">\n' + payload + b'\n</script>'


class Receipts(unittest.TestCase):
    def invoke(self, html, *args):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / f'{PRIVATE}.html'
            path.write_bytes(html)
            result = subprocess.run([sys.executable, OMP, '--receipt', path, *args],
                                    capture_output=True, text=True, timeout=5)
        self.assertNotIn(PRIVATE, result.stdout + result.stderr)
        return result

    def rows(self, html, *args):
        result = self.invoke(html, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def rejected(self, html, *args):
        result = self.invoke(html, *args)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertTrue(result.stderr)
        self.assertNotIn('Traceback', result.stderr)

    def test_resumed_task_separates_handoffs_from_replies_and_compactions(self):
        calls = [dict(type='toolCall', id=f'{PRIVATE}-call-{i}', name='bash',
                      arguments=dict(command=PRIVATE)) for i in range(2)]
        end = assistant(8, 7, 11)
        end['timestamp'] = '2026-01-01T00:00:08.500Z'
        html = export(
            message(1, None, 'user'),
            message(2, 1, 'assistant', stopReason='toolUse', content=calls,
                    contextSnapshot=dict(promptTokens=101),
                    usage=dict(input=2, cacheRead=3, cacheWrite=4, output=5)),
            message(3, 2, 'toolResult', toolCallId=calls[0]['id'], isError=False),
            assistant(4, 3, 8192, 'length', content=[dict(type='thinking', thinking=PRIVATE)]),
            entry(5, 4, 'model_usage', purpose=HANDOFF, usage=dict(output=13), stopReason='stop'),
            entry(6, 5, 'compaction', summary=PRIVATE),
            entry(7, 6, 'model_usage', purpose=HANDOFF, usage=dict(output=17)),
            end,
            entry(9, 8, 'model_usage', purpose='title', usage=dict(output=1000), stopReason='length'),
        )
        row, = self.rows(html)
        expected = dict(task=1, stop='stop', output=8208, calls=2, batches=1, compactions=1,
                        handoff_output=30, length_stops=1, verified=None, wall_ms=7375,
                        prompt_tokens=101, output_limit=None)
        self.assertEqual({key: row[key] for key in expected}, expected)

    def test_handoff_displaces_the_interrupted_reply_not_every_sibling(self):
        # Recovery branches from the interrupted reply's parent, not its ID.
        html = export(
            message(1, None, 'user'),
            assistant(2, 1, 999),
            assistant(3, 1, 41, 'length'),
            entry(4, 1, 'model_usage', purpose=HANDOFF, usage=dict(output=13), stopReason='stop'),
            entry(5, 4, 'compaction', summary=PRIVATE),
            assistant(6, 5, 7),
        )
        row, = self.rows(html)
        self.assertEqual(row['displaced_output'], 41)
        self.assertEqual(row['output'], 48)
        self.assertEqual(row['length_stops'], 1)
        self.assertEqual(row['handoff_output'], 13)
        self.assertEqual(row['stop'], 'stop')

    def test_aborted_handoff_on_active_leaf_counts_even_when_retry_is_selected(self):
        user = message(1, None, 'user')
        for usage, expected in ((dict(output=5), 18), ({}, None)):
            with self.subTest(usage=usage):
                html = export(
                    user,
                    entry(2, 1, 'model_usage', purpose=HANDOFF, usage=usage,
                          stopReason='aborted', activeLeafId=user['id']),
                    entry(3, 1, 'model_usage', purpose=HANDOFF, usage=dict(output=13),
                          stopReason='stop'),
                    entry(4, 3, 'compaction', summary=PRIVATE),
                    assistant(5, 4, 7),
                )
                row, = self.rows(html)
                self.assertEqual(row['handoff_output'], expected)
                self.assertEqual(row['output'], 7)
                self.assertEqual(row['compactions'], 1)

    def test_selected_leaf_and_one_based_task_filter(self):
        end = message(4, 3, 'assistant', stopReason='length',
                      usage=dict(input=7, cacheRead=11, cacheWrite=5, output=29))
        html = export(message(1, None, 'user'), assistant(2, 1, 3), message(3, 2, 'user'), end,
                      message(5, 2, 'user'), assistant(6, 5, 999), leaf=end)
        first, second = self.rows(html)
        self.assertEqual((first['task'], first['output'], first['length_stops']), (1, 3, 0))
        self.assertEqual((second['task'], second['output'], second['prompt_tokens'], second['stop']),
                         (2, 29, 23, 'length'))
        self.assertEqual(second['length_stops'], 1)
        self.assertIsNone(second['output_limit'])
        self.assertEqual(self.rows(html, '--task', '2'), [second])
        for number in ('0', '3'):
            with self.subTest(task=number):
                self.rejected(html, '--task', number)

    def test_missing_usage_does_not_become_zero_or_a_partial_sum(self):
        html = export(
            message(1, None, 'user'),
            message(2, 1, 'assistant', stopReason='aborted', usage=dict(input=10, cacheRead=20)),
            entry(3, 2, 'model_usage', purpose=HANDOFF, usage=dict(output=12)),
            entry(4, 3, 'model_usage', purpose=HANDOFF, usage={}),
            assistant(5, 4, 7, contextSnapshot=dict(promptTokens=999)),
        )
        row, = self.rows(html)
        self.assertIsNone(row['output'])
        self.assertIsNone(row['handoff_output'])
        self.assertIsNone(row['prompt_tokens'])
        self.assertEqual(row['stop'], 'stop')

    def test_untrusted_stop_reason_is_not_printed(self):
        html = export(message(1, None, 'user'), assistant(2, 1, 0, PRIVATE))
        row, = self.rows(html)
        self.assertEqual(row['output'], 0)

    def test_rejects_invalid_exports_and_branches_without_disclosure(self):
        cases = {
            'not an export': PRIVATE.encode(),
            'no selected user': export(assistant(1, None, 5)),
            'missing parent': export(message(1, 7, 'user')),
            'cycle': export(message(1, 2, 'user'), assistant(2, 1, 7)),
        }
        for name, html in cases.items():
            with self.subTest(case=name):
                self.rejected(html)


if __name__ == '__main__':
    unittest.main()
