"""One serialized conversation per ephemeral omp invocation on Strata."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import time


# --no-tools would also unload the d12 provider. Check the empty allowlist
# again at dispatch, and stop rather than letting omp enter a tool loop.
_GUARD = """
export default function(pi) {
    let sent = false;
    pi.on('tool_call', () => process.exit(71));
    pi.on('before_provider_request', ({payload}) => {
        if (sent || pi.getActiveTools().length || payload.tools?.length) process.exit(72);
        sent = true;
        if (process.env.MILE_RESPONSE_FORMAT) {
            payload.response_format = JSON.parse(process.env.MILE_RESPONSE_FORMAT);
        }
        process.stderr.write('mile3:single-request\\n');
    });
}
"""
_PROMPT = (
    'The input is a JSON array of conversation messages in chronological order. '
    'Follow its system message. Return only the next assistant message content, '
    'not a transcript or role wrapper. Do not call tools or access files.'
)
_COUNTS = ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens', 'reasoningTokens')


def reply(messages, timeout, check, response_format=None):
    # Use stdin, not prompt arguments or @file attachments. Escape omp markers
    # without changing what a JSON reader sees.
    transcript = json.dumps(messages, ensure_ascii=False, separators=(',', ':'))
    transcript = transcript.replace('@', r'\u0040').replace('$', r'\u0024')
    with tempfile.TemporaryDirectory(prefix='mile3-') as root:
        cwd = Path(root, 'empty')
        cwd.mkdir()
        guard = Path(root, 'guard.ts')
        guard.write_text(_GUARD)
        command = [
            'omp', '-p', '--model', 'd12/d12-qwen-flash', '--thinking', 'low',
            '--offline', '--no-session', '--no-context-files', '--no-rules',
            '--no-skills', '--mode', 'json', '--no-lsp', '--no-title',
            '--tools', ',', '--only-mcp', Path(root).name, '--approval-mode',
            'always-ask', '--extension', str(guard), '--system-prompt', _PROMPT,
        ]
        deadline = time.monotonic() + timeout
        env = dict(os.environ, PI_AUTO_QA='0',
                   MILE_RESPONSE_FORMAT=json.dumps(response_format) if response_format else '')
        with subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=env) as proc:
            payload = transcript.encode()
            try:
                while True:
                    check()
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise TimeoutError('Strata reply timed out')
                    try:
                        stdout, stderr = proc.communicate(payload, timeout=min(left, 1))
                        break
                    except subprocess.TimeoutExpired:
                        payload = None
            finally:
                if proc.poll() is None:
                    proc.kill()
    if proc.returncode:
        raise RuntimeError(f'Strata omp exited with status {proc.returncode}')
    if stderr.count(b'mile3:single-request\n') != 1:
        raise RuntimeError('Strata request guard did not observe exactly one request')

    answer = None
    for line in stdout.splitlines():
        event = json.loads(line)
        if event['type'] == 'message_end' and event['message']['role'] == 'assistant':
            if answer is not None:
                raise RuntimeError('Multiple Strata replies')
            answer = event['message']
    if not answer or (answer['provider'], answer['model']) != ('d12', 'd12-qwen-flash'):
        raise RuntimeError('Missing or unexpected Strata model reply')
    stop = answer['stopReason']
    if stop not in ('stop', 'length'):
        raise RuntimeError(f'Strata reply failed: {stop}')
    text = ''.join(part['text'] for part in answer['content'] if part['type'] == 'text')
    usage = {key: answer['usage'][key] for key in _COUNTS if key in answer['usage']}
    usage['stopReason'] = stop
    return text, usage
