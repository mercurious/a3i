"""python3 lab/omp.py [--timeline] omp-session-….html

One task per user message on the selected branch. No pass bar: a normal
stop isn't verification, and revisiting a changing resource can be useful.
Read only the embedded data; never render HTML or print session strings.
"""

import argparse
import base64
import json
import re
from collections import Counter
from pathlib import Path


def branch(path):
    html = path.read_bytes()
    marker = b'<script id="session-data" type="application/json">'
    start = html.index(marker) + len(marker)
    end = html.index(b'</script>', start)
    session = json.loads(base64.b64decode(html[start:end].strip(), validate=True))
    entries = {entry['id']: entry for entry in session['entries']}
    leaf = session['leafId']
    selected = []
    while leaf is not None:
        entry = entries.pop(leaf)
        selected.append(entry)
        leaf = entry['parentId']
    return reversed(selected)


def tasks(entries):
    level = 'unknown'
    messages = []
    for entry in entries:
        if entry['type'] == 'thinking_level_change':
            level = entry['thinkingLevel']
            if level not in ('off', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'):
                level = 'unknown'
        if entry['type'] != 'message':  # excludes title and composer usage
            continue
        message = entry['message']
        if message['role'] == 'user' and messages:
            yield messages
            messages = []
        if message['role'] == 'user' or messages:
            messages.append((level, message))
    if messages:
        yield messages


def number(value):
    if value is None:
        return '-'
    if type(value) is not int or value < 0:
        raise ValueError
    return str(value)


def seconds(ms):
    return '-' if ms is None else f'{ms / 1000:.3f}s'


def total(values):
    return None if None in values else sum(values)


def report(index, task, timeline):
    start = task[0][1]['timestamp']
    replies = [(level, m) for level, m in task if m['role'] == 'assistant']
    results = {m['toolCallId']: m for _, m in task if m['role'] == 'toolResult'}
    output = [(m.get('usage') or {}).get('output') for _, m in replies]
    durations = [m.get('duration') for _, m in replies]
    waits = [m.get('ttft') for _, m in replies]
    last = replies[-1][1] if replies else {}
    reason = last.get('stopReason')
    status = reason if reason in ('stop', 'length', 'error', 'aborted', 'toolUse') else 'unknown'
    end = max(m.get('completedAt') or m['timestamp'] for _, m in task)
    elapsed = seconds(end - start) if last.get('completedAt') is not None else '-'
    print(f'Task {index}: {status}, elapsed {elapsed}, '
          f'{len(replies)} assistant replies, {number(total(output))} output tokens')
    print(f'  Assistant duration {seconds(total(durations))}, including TTFT {seconds(total(waits))}')
    levels = dict.fromkeys(level for level, _ in replies)
    thinking = text = tool_text = call_count = errors = 0
    seen = set()
    urls = Counter()
    result_times = []
    if timeline:
        print('  Reply    end from user   prompt    output      TTFT    duration   calls (result from user)')
    for i, (_, message) in enumerate(replies):
        blocks = message['content']
        calls = [b for b in blocks if b['type'] == 'toolCall']
        thinking += sum(b['type'] == 'thinking' for b in blocks)
        chars = sum(len(b['text']) for b in blocks if b['type'] == 'text')
        text += chars
        if calls:
            tool_text += chars
        labels = []
        for call in calls:
            call_count += 1
            args = call['arguments']
            # Intent describes the invocation; it doesn't change the operation.
            key = (call['name'], json.dumps({k: v for k, v in args.items() if k != 'i'}, sort_keys=True))
            repeat = key in seen
            seen.add(key)
            if call['name'] == 'bash':
                urls.update(re.findall(r'''https?://[^\s'"<>|;]+''', args.get('command', '')))
            result = results.get(call['id'])
            if result is not None:
                elapsed = result['timestamp'] - start
                result_times.append(elapsed)
                errors += result['isError']
            if timeline:
                label = f'#{call_count}' + (' repeat' if repeat else '')
                if result is None:
                    label += ' missing'
                else:
                    label += ' ' + seconds(elapsed) + (' error' if result['isError'] else '')
                labels.append(label)
        if timeline:
            prompt = (message.get('contextSnapshot') or {}).get('promptTokens')
            completed = message.get('completedAt')
            elapsed = None if completed is None else completed - start
            print(f'  {i + 1:5} {seconds(elapsed):>16} {number(prompt):>8} {number(output[i]):>9} '
                  f'{seconds(waits[i]):>10} {seconds(durations[i]):>11}   {", ".join(labels)}')
    print(f'  Thinking setting: {", ".join(levels) or "-"}; {thinking} thinking blocks; '
          f'{text} text characters ({tool_text} in tool-calling replies)')
    print(f'  {call_count} calls, {len(result_times)} results, {errors} errors; '
          f'first result {seconds(min(result_times, default=None))}, last {seconds(max(result_times, default=None))}')
    print(f'  {call_count - len(seen)} repeat calls excluding intent; '
          f'{urls.total()} literal HTTP(S) URL mentions in bash, {len(urls)} distinct')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('export', type=Path)
    parser.add_argument('--timeline', action='store_true', help='show reply and tool-result milestones')
    args = parser.parse_args()
    try:
        count = 0
        for count, task in enumerate(tasks(branch(args.export)), 1):
            report(count, task, args.timeline)
        if not count:
            parser.error('no user tasks on the selected branch')
    except OSError:
        parser.error('cannot read export')
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
        parser.error('invalid or unsupported omp HTML export')


if __name__ == '__main__':
    main()
