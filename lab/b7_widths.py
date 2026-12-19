#!/usr/bin/env python3
"""python3 b7_widths.py LABEL [--dense|--preview|--agent] WIDTH...  (Qwen3.8 host-weighted products)

For each new width, test all 33 distinct wide products from §4.59 against
CPU, with the same quantization and strides. Require every match before
server timing. No new tile, no speed comparison. Fedora, the shipped Vulkan
backend (or the selected private router's backend) and the §4.59 harness
with initialized sentinels. Router empty.
"""
import json
import re
import shutil
import sys

import b7_profile
import b7_turn
import gate1
import perop
import progress
import run


def products(widths):
    profile = json.loads((perop.directory('qwen38') / 'asahi.json').read_text())['models']['qwen38']
    if profile['ops_sha256'] != run.sha256(perop.OPS / 'qwen38.ops'):
        raise RuntimeError('Qwen3.8 export differs from the placement profile')
    rows = []
    for i, line in enumerate(perop.ops_text('qwen38').splitlines()):
        spec, name, count, _ = perop.parse(line)
        fields = spec.split()
        if fields[0] != '28' or fields[3] != '512':
            continue
        if (fields[4:6] != ['1', '1'] or fields[-9] != '0' or fields[-7:-3] != ['512', '1', '1', '4'] or
                not int(fields[-8]) * 4 == int(fields[-3]) == int(fields[-2]) // 512 == int(fields[-1]) // 512):
            raise RuntimeError(f'not a contiguous 2D product at {name}')
        rows.append((fields, f'{name}#{i}', count))
    if len(rows) != 33 or sum(count for _, _, count in rows) != 493:
        raise RuntimeError('expected the 493 wide products in the hybrid prompt')
    inputs = {}
    for width in widths:
        for fields, name, _ in rows:
            fields[3] = fields[-7] = str(width)
            fields[-2] = fields[-1] = str(width * int(fields[-3]))
            inputs[f'{name}x{width}'] = ' '.join(fields)
    return inputs


def main(label, widths, variant):
    run.RES = run.LAB / 'results/b7' / label
    run.RES.mkdir(parents=True)
    b7_profile.watched()
    data = b7_profile.conditions(0)
    data['widths'] = widths
    inputs = products(widths)
    path = run.RES / 'check.ops'
    path.write_text(''.join(f'{spec} {name}\n' for name, spec in inputs.items()))
    # Dynamic backend discovery starts beside the executable. Use the harness
    # in isolation; never place a test binary beside the live model server.
    builds = b7_profile.BIN.parents[1]
    root = builds / (variant + '-check') / 'bin'
    root.mkdir(parents=True, exist_ok=True)
    exe = root / 'test-backend-ops'
    shutil.copy2(b7_profile.BIN / exe.name, exe)
    data['harness'] = run.sha256(exe)
    if not any(line.startswith(data['harness'] + '  ') and line.endswith('/bin/test-backend-ops') for line in data['build']):
        raise RuntimeError('test harness does not match §4.59')
    installed = (gate1.PACED_DIR if variant == 'host' else builds / variant) / 'bin'
    if variant != 'host':
        data[variant] = (installed.parent / 'build.txt').read_text().splitlines()
    for lib in installed.glob('libggml-*.so'):
        link = root / lib.name
        if not link.is_symlink():
            link.symlink_to(lib)
    fedora = '/usr/lib64/libvulkan_asahi.so'
    prior = json.loads(b7_turn.PRODUCTS.read_text())
    driver, = [r['mapped'][fedora] for r in prior['runs'] if r['phase'] == 'test' and r['variant'] == 'system']
    backend = installed / 'libggml-vulkan.so'
    expected = {fedora: driver, str(backend): run.sha256(backend)}
    env = dict(b7_profile.PACE, LD_LIBRARY_PATH=str(installed), TEST_ARG_PARALLEL_WORKERS='1')
    data.update(env=env, driver=run.driver(), harness_dir=str(root))

    def check(row):
        b7_profile.watched()
        log = run.RES / 'test.log'
        progress.note(f'CPU agreement before short-turn offload: {len(inputs)} dense products on Fedora')
        b7_profile.backend_ops(data, row, 'test', path, list(inputs), log, env, expected, root)
        lines = perop.ANSI.sub('', log.read_text()).splitlines()
        row['passed'] = sum(line.startswith('  MUL_MAT(name=') and line.endswith('): OK') for line in lines)
        if row['passed'] != len(inputs) or 'queue global priority LOW' not in log.with_suffix('.stderr').read_text():
            raise RuntimeError('incomplete CPU agreement or missing LOW queue')
        print(row['passed'], 'CPU matches on', backend)

    b7_profile.capture(data, 'widths', 'widths', check)


if __name__ == '__main__':
    variant = sys.argv[2][2:] if len(sys.argv) >= 3 and sys.argv[2] in ('--dense', '--preview', '--agent') else 'host'
    values = sys.argv[2:] if variant == 'host' else sys.argv[3:]
    if not values or not re.fullmatch(r'\w[\w-]*', sys.argv[1]) or not all(s.isdigit() and 1 <= int(s) <= 512 for s in values):
        sys.exit(__doc__)
    main(sys.argv[1], list(map(int, values)), variant)
