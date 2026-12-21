"""python3 lab/omp.py [--timeline | --receipt [--task N]] omp-session-….html

One task per user message on the selected branch. No pass bar: a normal
stop isn't verification, and revisiting a changing resource can be useful.
Read only the embedded data; never render HTML or print session strings.
"""

import argparse
import base64
import json
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path


def branch(path, accounting=False):
    html = path.read_bytes()
    marker = b'<script id="session-data" type="application/json">'
    start = html.index(marker) + len(marker)
    end = html.index(b'</script>', start)
    session = json.loads(base64.b64decode(html[start:end].strip(), validate=True))
    entries = session['entries']
    del html
    positions = {entry['id']: i for i, entry in enumerate(entries)}
    if len(positions) != len(entries) or None in positions:
        raise ValueError
    leaf = session['leafId']
    selected = set()
    end = len(entries)
    while leaf is not None:
        i = positions[leaf]
        if i >= end:
            raise ValueError
        selected.add(leaf)
        leaf = entries[i]['parentId']
        end = i
    for i, entry in enumerate(entries):
        if entry['id'] in selected:
            if entry['type'] != 'displaced':  # internal accounting marker
                yield entry
        elif accounting and entry['type'] == 'model_usage' and entry.get('activeLeafId') in selected:
            # Background calls may finish on a side branch.
            yield entry
        elif accounting and entry['type'] == 'message' and i + 1 < len(entries):
            # A handoff can rewind to the parent of the truncated reply.
            # Account for that sibling separately, never as retained context.
            after = entries[i + 1]
            if (after['id'] in selected and after['type'] == 'model_usage'
                    and after.get('purpose') == 'compaction:handoff'
                    and after['parentId'] == entry['parentId']
                    and entry['message']['role'] == 'assistant'
                    and entry['message'].get('stopReason') == 'length'):
                yield dict(entry, type='displaced')


def tasks(entries):
    level = 'unknown'
    messages = []
    for entry in entries:
        if entry['type'] == 'thinking_level_change':
            level = entry['thinkingLevel']
            if level not in ('off', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'):
                level = 'unknown'
        if entry['type'] not in ('message', 'model_usage', 'compaction', 'displaced'):
            continue
        user = entry['type'] == 'message' and entry['message']['role'] == 'user'
        if user and messages:
            yield messages
            messages = []
        if user or messages:
            messages.append((level, entry))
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


def _stop(message):
    reason = message.get('stopReason')
    return reason if reason in ('stop', 'length', 'error', 'aborted', 'toolUse') else 'unknown'


def _count(value):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError
    return value


def _output(message):
    return _count((message.get('usage') or {}).get('output'))


def _prompt(message):
    snapshot = message.get('contextSnapshot') or {}
    if snapshot.get('promptTokens') is not None:
        return _count(snapshot['promptTokens'])
    usage = message.get('usage') or {}
    return total([_count(usage.get(k)) for k in ('input', 'cacheRead', 'cacheWrite')])


def _receipt(index, task):
    """Summarize observations, not inferred verification or worker identity."""
    replies = []
    displaced = []
    handoffs = []
    auxiliary = []
    purposes = Counter()
    calls = set()
    results = set()
    batches = compactions = aborted = handoff_aborts = 0
    for _, entry in task:
        kind = entry['type']
        if kind == 'compaction':
            compactions += 1
        elif kind == 'model_usage':
            purpose = entry.get('purpose')
            if purpose == 'compaction:handoff':
                handoffs.append(_output(entry))
                handoff_aborts += entry.get('stopReason') == 'aborted'
            else:
                purposes[purpose if purpose in ('title', 'title-fork', 'composer-prediction', 'recap')
                         else 'other'] += 1
                auxiliary.append(_output(entry))
                aborted += entry.get('stopReason') == 'aborted'
        else:
            m = entry['message']
            if m['role'] == 'toolResult':
                results.add(m['toolCallId'])
            elif m['role'] == 'assistant':
                replies.append(entry)
                if kind == 'displaced':
                    displaced.append(_output(m))
                batch = False
                for block in m['content']:
                    if block['type'] == 'toolCall':
                        if block['id'] in calls:
                            raise ValueError
                        calls.add(block['id'])
                        batch = True
                batches += batch

    wall = prompt = output = None
    stops = Counter(_stop(e['message']) for e in replies)
    if replies:
        start = datetime.fromisoformat(task[0][1]['timestamp'])
        end = datetime.fromisoformat(replies[-1]['timestamp'])
        wall = _count((end - start) // timedelta(milliseconds=1))
        prompt = _prompt(replies[0]['message'])
        output = total([_output(e['message']) for e in replies])
    # A final stop does not imply the brief's independent checks passed.
    return dict(task=index, stop=_stop(replies[-1]['message']) if replies else 'pending',
                verified=None, pending_checks=None, wall_ms=wall, replies=len(replies),
                thinking_setting=task[0][0],
                calls=len(calls), batches=batches, missing_results=len(calls - results),
                stops=stops, length_stops=stops['length'], prompt_tokens=prompt,
                output_limit=None, output=output, unclassified_output=output,
                displaced_output=total(displaced), compactions=compactions,
                handoffs=len(handoffs), handoff_aborted=handoff_aborts,
                handoff_output=total(handoffs), auxiliary=purposes,
                auxiliary_aborted=aborted, auxiliary_output=total(auxiliary),
                worker_join=None)


def report(index, task, timeline):
    start = task[0][1]['timestamp']
    replies = [(level, m) for level, m in task if m['role'] == 'assistant']
    results = {m['toolCallId']: m for _, m in task if m['role'] == 'toolResult'}
    output = [(m.get('usage') or {}).get('output') for _, m in replies]
    durations = [m.get('duration') for _, m in replies]
    waits = [m.get('ttft') for _, m in replies]
    last = replies[-1][1] if replies else {}
    status = _stop(last)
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--timeline', action='store_true', help='show reply and tool-result milestones')
    mode.add_argument('--receipt', action='store_true', help='compact JSON per brief, including auxiliary usage')
    parser.add_argument('--task', type=int, help='one-based brief number for --receipt')
    args = parser.parse_args()
    if args.task is not None and (not args.receipt or args.task < 1):
        parser.error('--task requires --receipt and a positive number')
    try:
        count = 0
        for count, task in enumerate(tasks(branch(args.export, args.receipt)), 1):
            if args.task is not None and count != args.task:
                continue
            if args.receipt:
                print(json.dumps(_receipt(count, task), separators=(',', ':')))
            else:
                report(count, [(level, e['message']) for level, e in task if e['type'] == 'message'],
                       args.timeline)
        if not count or (args.task is not None and count < args.task):
            parser.error('no matching user task on the selected branch')
    except OSError:
        parser.error('cannot read export')
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
        parser.error('invalid or unsupported omp HTML export')


if __name__ == '__main__':
    main()
