"""Work at 65,536 (§15). Freeze before the first request, not from an answer.

Primary: median effective generation ms per delivered token on three completed
original-code answers per arm (>=512 each). Require >=5% saved, same correct
work, >=118 FPS worst eligible 5 s window, <=1.1% late while Chrome reads.
Missing windows and short answers don't pass. Report every attempt. Alternate
AB, BA, AB. Match the speedometer timestamp within a pair, not between pairs.
Use the scrolling foreground for the fixed comparisons, gears throughout,
including the six case studies (without the synthetic scrolling workload).
"""

MODELS = {'qwen4': 'Qwen4-35B-A3B-GGUF', 'flint': 'flint-v1.1-GGUF'}
LIMIT = {'witness': 240, 'devops': 900, 'coding': 1200, 'creative': 1800}
TRIALS = [('devops', 'qwen4'), ('devops', 'flint'), ('coding', 'flint'),
          ('coding', 'qwen4'), ('creative', 'qwen4'), ('creative', 'flint')]
TOOLS = 'read,bash,edit,write'
COMPACTION = dict(enabled=True, reserveTokens=16384, keepRecentTokens=20000)
SAMPLER = dict(temperature=0, seed=42)

# The 8 GB Air (§17.3 L6). Its own keys, so the Max's above stay as they ran. The router names a
# model by its file. A window of 32,768 as installed under 12 GB (§4.171); Pi compacts when a
# request passes 32,768 - 8,192 and keeps the last 8,192 tokens, so the summary request (older
# messages, at most about 16,400, and a reply) and the request after it both fit the window.
AIR = {'gemma': 'gemma-4-E4B_q4_0-it'}
NAMES = {**MODELS, **AIR}
AIR_CTX = 32768
AIR_MAX_TOKENS = 8192
AIR_COMPACTION = dict(enabled=True, reserveTokens=8192, keepRecentTokens=8192)
AIR_LIMIT = {'witness': 600, 'devops': 1800, 'coding': 1800}  # §17.2: verified inside 30 minutes
# A: the installed setup and Pi as a new installation registers Gemma (reasoning false, nothing
# sent about thinking: the server's default, which turns the template's thinking on).
# B: A, Gemma's assistant head in the router's preset (L2, §4.169), the tool profile of
# air-tools.ts (reads capped, no write: edits as hunks) and thinking off.
ASSISTANT = 'mtp-gemma-4-E4B-it-Q4_0.gguf'
ASSISTANT_SHA256 = 'd19a11e4fd5019967d9296f77f4d3e139c8903909f70c3a9cf009c9af4b9b88d'
AIR_ARMS = {
    'A': dict(tools=TOOLS, thinking=None, head=False, profile=None),
    'B': dict(tools='read,bash,edit', thinking=False, head=True, profile='air-tools.ts'),
    # L7's first change (§4.174, the owner's word 12-21): A with the assistant head, nothing else.
    'C': dict(tools=TOOLS, thinking=None, head=True, profile=None),
}
HEAD = 'spec-type = draft-mtp\nspec-draft-n-max = 3\nspec-draft-model = {}\n'


SYSTEM = ('You are an autonomous local agent in an offline Linux sandbox. Use the provided tools to do the '
          'work yourself, not just describe it. Your workspace is /work. Do not access anything outside the '
          'task, install packages or escalate privileges. Verify the exact delivered files. Report genuine '
          'observations and remaining problems. Work unattended; do not wait for input.')
WITNESS = ('Use bash once to run exactly: cat nonce.txt\nThen reply with the word from the file followed by '
           'the sum of the two numbers in the file. Use just those two items. Do not guess.')
CREATIVE = '''Build an original interactive Christmas voxel pagoda, fully offline. You are the artist and engineer: choose the composition, lighting, palette, details and interactions. Make it a scene someone would enjoy exploring. Create index.html and any other files inside /work. Use only local files and browser-native APIs; no Internet, CDN, packages or external assets.

Open your pagoda in the provided offline browser as soon as you have a first version. Inspect the render report and console. Exercise the camera and reset. Diagnose failures, edit your files and rerun the checks until they pass or time runs out. Test the exact version you deliver. Report what you actually verified, how to open it and any remaining faults. Do not claim success on an untested version.'''

CODE = '''Write a complete, original Python 3 module that schedules jobs on identical workers. Return only the Python source, without Markdown fences or commentary outside the module. Implement schedule(jobs, workers) returning a list of (job_id, worker_index, start, end) tuples in dispatch order. Jobs is an iterable of (job_id, release_time, duration) tuples. IDs are unique strings, times are nonnegative integers, durations strictly positive. Workers is a positive integer; index from zero. No preemption. At each instant process every finish and release before assigning jobs. Pick the shortest ready job, breaking ties by release time then ID. Assign the smallest available worker index. Jump over idle time. Use efficient priority queues and the standard library only. Raise ValueError for invalid numeric fields, duplicate IDs or invalid worker count. Include meaningful docstrings explaining your invariants and complexity, and at least eight executable unittest cases covering ties, simultaneous events, gaps, invalid input, empty input and generators. Include a __main__ test entry point. Keep the design simple and self contained; write all the code now.'''


def speedometer(model, timestamp_ms):
    # plasmoid/package/contents/ui/main.qml runBenchmark(). No added sampler options.
    sentence = 'A time slice is a short stretch of GPU work submitted on its own, so the desktop can draw between slices. '
    return dict(model=MODELS[model], prompt=f'Benchmark {timestamp_ms}. ' + sentence * 22 + '\nContinue:',
                n_predict=128, ignore_eos=True, cache_prompt=False)


def original(model):
    body = dict(model=MODELS[model], messages=[dict(role='user', content=CODE)], stream=True,
                max_tokens=4096, cache_prompt=False, **SAMPLER)
    if model == 'qwen4':
        body['chat_template_kwargs'] = dict(enable_thinking=False)
    return body
