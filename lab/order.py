#!/usr/bin/env python3
"""A4: python3 order.py under Asahi, b13019. No pass bar.

Compare the two backends' orders on the same unsplit generation graph. Only
metadata and the CPU backend; these counts are not timings or executed fusions.
"""
import collections
import csv
import gzip
import pathlib
import subprocess
import tempfile

import perop
import run

ROOT = run.LAB.parent
BUILD = ROOT / 'build-a3i-clang'
SRC = ROOT / 'build-src'
GGML = SRC / 'ggml/src'
RES = run.LAB / 'results/order'


def build(tmp):
    # b13019's Vulkan reorder lives in the device translation unit. Compile
    # its body after the device's enable check, plus its three pure helpers.
    src = (GGML / 'ggml-vulkan/ggml-vulkan.cpp').read_text()

    def function(signature):
        start = src.index(signature)
        return src[start:src.index('\n}', start) + 2]

    order = function('void ggml_vk_graph_optimize(')
    (tmp / 'vk-order.inc').write_text('\n'.join([
        function('int ggml_vk_unary_mul_op_index('),
        function('static bool ggml_vk_can_fuse_unary_mul('),
        function('static const std::initializer_list<ggml_op> & ggml_vk_topk_moe_norm_pattern('),
        'static void vulkan_order(ggml_cgraph * graph, ggml_backend_graph_optimize_params * params) {',
        order[order.index('    auto const &is_empty = '):],
    ]))
    includes = [tmp, SRC / 'include', SRC / 'src', SRC / 'ggml/include', GGML,
                GGML / 'ggml-vulkan', GGML / 'ggml-metal', BUILD / 'ggml/src/ggml-vulkan',
                ROOT / 'deps/prefix/include']
    subprocess.run(['clang++', '-std=c++17', '-O1', *[f'-I{p}' for p in includes], run.LAB / 'order.cpp',
                    GGML / 'ggml-metal/ggml-metal-common.cpp', f'-L{BUILD}/bin', f'-Wl,-rpath,{BUILD}/bin',
                    '-lllama', '-lggml', '-lggml-base', '-o', tmp / 'order'], check=True)


def compare(tmp, model):
    ctx = perop.contexts(model)[1]
    with (RES / f'{model}.log').open('w') as log:
        out = subprocess.run([tmp / 'order', BUILD / 'bin/libggml-cpu-armv8.2_2.so', run.MODELS[model], str(ctx)],
                             check=True, stdout=subprocess.PIPE, stderr=log, text=True).stdout
    *reports, table = out.split('\n', 3)
    rows = list(csv.DictReader(table.splitlines(), delimiter='\t'))
    expected = collections.Counter()
    for line in (perop.OPS / f'{model}.ops').read_text().splitlines():
        spec, _, _, n = perop.parse(line)
        expected[spec.split()[0]] += n
    actual = collections.Counter(r['op_id'] for r in rows if r['view'] == '0')
    if actual != expected:
        raise ValueError(f'{model}: differences from perop export: extra {actual - expected}, missing {expected - actual}')
    result = dict(context=ctx)
    for report in reports:
        name, *counts = report.split()
        ids = [int(r[name]) for r in rows]
        if sorted(ids) != list(range(len(rows))):
            raise ValueError(f'{name}: not a permutation')
        result[name] = dict((key, int(n)) for key, n in (v.split('=') for v in counts))
        print(model, report)
    with gzip.open(RES / f'{model}.tsv.gz', 'wt') as f:
        f.write(table)
    return result


if __name__ == '__main__':
    run.RES = RES
    RES.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        tmp = pathlib.Path(folder)
        build(tmp)
        run.save('order', {m: compare(tmp, m) for m in ('small', 'qwen4')})
