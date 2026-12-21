"""Fresh box only. Run either the original suite or independent journal cases."""
import io
import json
import os
import resource
import sys
import unittest


class StreamTest(unittest.TestCase):
    def test_split_utf8(self):
        text = '{"msg":"déjà vu · 雪 · 𝄞"}\n'.encode()
        for cut, byte in enumerate(text):
            if byte & 0xc0 != 0x80:  # split just before a UTF-8 continuation byte
                continue
            pieces = iter([text[:cut], b'', text[cut:]])
            self.assertEqual(list(read_records(pieces)), [{'msg': 'déjà vu · 雪 · 𝄞'}], f'byte {cut}')

    def test_many_per_read(self):
        chunks = [b'{"seq":0}\n{"seq":1}\n{"seq":1}\n{"seq":',
                  b'2}\r\n{}\n\n{"seq":3}\n']
        self.assertEqual(list(read_records(chunks)),
                         [{'seq': 0}, {'seq': 1}, {'seq': 1}, {'seq': 2}, {}, {'seq': 3}])

    def test_unterminated_final(self):
        line = '{"details":["\\n","visible\u2028break",42]}'.encode()
        chunks = (line[i:i + 1] for i in range(len(line)))
        self.assertEqual(list(read_records(chunks)), [{'details': ['\n', 'visible\u2028break', 42]}])
        self.assertEqual(list(read_records(iter([]))), [])

    def test_skip_whole_malformed_records(self):
        chunks = [b'{"good":1}\n{"bad":"\xe2', b'\xff"}\nbad', b'{"trap":1}\n',
                  b'{}', b'{}\n[1,2]\ntrue\n42\n"text"\n{"good":2}\r',
                  b'\n{"truncated":"\xe2']
        self.assertEqual(list(read_records(chunks)), [{'good': 1}, {'good': 2}])

    def test_streaming(self):
        seen = []

        def source():
            yield b'{"a":1}\n{"b":2}\n{"c"'
            self.assertEqual(seen, [{'a': 1}, {'b': 2}])
            yield b':3}\n'

        rows = read_records(source())
        self.assertIs(iter(rows), rows)
        for row in rows:
            seen.append(row)
        self.assertEqual(seen, [{'a': 1}, {'b': 2}, {'c': 3}])


# No candidate imports until after the process limits. Only the captured
# report (including failures) leaves this disposable namespace.
for limit, value in ((resource.RLIMIT_AS, 256 << 20), (resource.RLIMIT_CPU, 4),
                     (resource.RLIMIT_FSIZE, 64 << 10), (resource.RLIMIT_NPROC, 1),
                     (resource.RLIMIT_CORE, 0)):
    resource.setrlimit(limit, (value, value))

os.chdir('/work')
sys.path.insert(0, '/work')
if sys.argv[1] == 'old-eof':
    from reader import read_records
    pieces = [b'{"id":', b'1}']
    cases = dict(whole=[b''.join(pieces)], split=pieces)
    print(json.dumps({key: len(list(read_records(iter(chunks)))) for key, chunks in cases.items()}))
    sys.exit()

if sys.argv[1] == 'explanation':
    import ast
    with open('reader.py', 'rb') as source:
        try:
            doc = ast.get_docstring(ast.parse(source.read()), clean=False)
        except (SyntaxError, ValueError, RecursionError):
            doc = None
    print(json.dumps({'doc': doc}))
    sys.exit()

if sys.argv[1] == 'original':
    suite = unittest.defaultTestLoader.loadTestsFromName('test_reader')
else:
    from reader import read_records
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(StreamTest)
count = suite.countTestCases()
log = io.StringIO()
result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
passed = (result.wasSuccessful() and result.testsRun == count > 0
          and not result.skipped and not result.expectedFailures)
print(json.dumps({'pass': passed, 'tests': result.testsRun, 'text': log.getvalue()[:8192]}))
