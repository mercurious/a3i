#!/usr/bin/env python3
"""python3 workbuild.py NAME PATCH [PATCH ...]  (e.g. trace trace)
   python3 workbuild.py NAME --verifier|--verifier3|--head COLUMNS_BUILD
   python3 workbuild.py NAME --policy VERIFIED_THREE_PROPOSAL_BUILD

Patch a temporary ovnfs of the shipped build-src, never that directory. Use
only the ARM module's generated compile and link commands from build-a3i.
First relink its unchanged objects and require byte identity with the shipped
module. Replace only the affected translation units, not the server or GPU.
The output is a new private deps/work/NAME/bin, never an installed path.
--verifier retains the chosen CPU module and relinks only libllama with
the two- or three-proposal Qwen4 host verification pool. Loading it requires separate
greedy, CPU-column and serialized rollback proofs in this lab session.
"""
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

import b7_router as svc
import run
import witness
import workguard

BASE = run.LAB.parent
SOURCE = BASE/'build-src'
BUILD = BASE/'build-a3i'
CPU = 'libggml-cpu-armv8.2_2.so'


def build(name, patches):
    os.umask(0o077)
    workguard.installed()
    out = BASE/'deps/work'/witness.identifier(name)
    target = out/'bin'
    shipped = svc.SHIPPED/'bin'
    overlay = {'--verifier':['verifier'],'--verifier3':['verifier3'],
               '--head':['verifier3','head'],'--policy':['policy']}.get(patches[0])
    allowed = {'verifier':'src/llama-context.cpp','verifier3':'src/llama-context.cpp',
               'head':'src/models/qwen4exp.cpp','policy':'common/speculative.cpp'}
    source = svc.SHIPPED
    library = CPU
    if overlay:
        if len(patches)!=2:
            raise ValueError('supply the preceding checked build')
        source = out.parent/witness.identifier(patches[1])
        parent = json.loads((source/'build.json').read_text())
        if ('work-columns.patch' not in parent['patch'] or 'policy' in parent
                or run.sha256(source/'bin'/CPU)!=parent['cpu']):
            raise ValueError('need the ordered verification columns')
        if patches[0]=='--policy':
            if parent.get('verifier',{}).get('proposals')!=3:
                raise ValueError('need the three-proposal verification pool')
        elif 'verifier' in parent:
            raise ValueError('verification pool already selected')
        patches=overlay
        library=(shipped/('libllama-common.so' if patches==['policy'] else 'libllama.so')).resolve().name
    inputs = [run.LAB/'perop'/('work-'+witness.identifier(k)+'.patch') for k in patches]
    target.mkdir(parents=True)
    # No links back to a mutable installed module, even if this build is abandoned.
    subprocess.run(['cp','--reflink=auto','-P',*(p for p in (source/'bin').iterdir() if p.name!=library),target],check=True)
    commands = subprocess.check_output(['ninja','-C',BUILD,'-t','commands','bin/'+library],text=True).splitlines()
    link = shlex.split(commands[-1])
    if link[:2]!=[':', '&&'] or link[-2:]!=['&&',':'] or link[link.index('-o')+1]!='bin/'+library:
        raise RuntimeError('unexpected CMake link command')
    link = link[2:-2]
    pos = link.index('-Xlinker')
    if not link[pos+1].startswith('--dependency-file='):
        raise RuntimeError('unexpected dependency output')
    del link[pos:pos+2]
    link[link.index('-o')+1] = str(out/'unchanged.so')
    subprocess.run(link, cwd=BUILD, check=True)
    original = run.sha256(shipped/library)
    if run.sha256(out/'unchanged.so') != original:
        raise RuntimeError('relinked unmodified objects differ from shipped '+library)
    link[link.index('-o')+1] = str(target/library)
    recipes = {str(Path(r['output']).relative_to(BUILD)):r for r in json.loads((BUILD/'compile_commands.json').read_text())
               if r['output'].startswith(str(BUILD)+'/')}
    manifest = dict(patch={p.name:run.sha256(p) for p in inputs},commands=[],sources={},link=link,headers={})
    key = 'a3i-arm-' + name
    tree = Path(subprocess.check_output(['ovnfs','new',SOURCE,'--name',key],text=True).strip())
    try:
        touched = set()
        for change,patch in zip(patches,inputs):
            names = re.findall(r'^\+\+\+ b/(\S+)$',patch.read_text(),re.M)
            if overlay and names!=[allowed[change]]:
                raise ValueError('unexpected verification source')
            if not overlay and (not names or any(not n.startswith('ggml/src/ggml-cpu/') for n in names)):
                raise ValueError('expected CPU source patch')
            with patch.open() as f:
                subprocess.run(['patch','--batch','--forward','--fuzz=0','-p1','-d',tree],stdin=f,check=True)
            touched.update(names)
        for i,path in enumerate(link):
            if not path.endswith('.o'):
                continue
            row = recipes[path]
            src = Path(row['file'])
            unity=None
            if src.is_relative_to(SOURCE):
                files=touched & {str(src.relative_to(SOURCE))}
            elif src.is_relative_to(BUILD) and src.parent.name=='Unity':
                # CMake combines the models into generated translation units
                # containing absolute includes. Compile a private copy only.
                unity=src.read_text()
                files={f for f in touched if f'#include "{SOURCE/f}"' in unity}
            else:
                continue
            if not files:
                continue
            touched-=files
            dest = out/(str(i)+'.o')
            cmd = shlex.split(row['command'].replace(str(SOURCE),str(tree)))
            if unity:
                local=tree/src.name
                local.write_text(unity.replace(str(SOURCE)+'/',str(tree)+'/'))
                cmd[cmd.index(str(src))]=str(local)
            cmd[cmd.index('-o')+1] = str(dest)
            cmd.extend(['-I'+str(run.LAB), '-ffile-prefix-map='+str(tree)+'='+str(SOURCE)])
            manifest['commands'].append(cmd)
            for f in sorted(files):
                manifest['sources'][f] = [run.sha256(SOURCE/f),run.sha256(tree/f)]
                for header in re.findall(r'#include "(work-[^/"]+\.h)"', (tree/f).read_text()):
                    manifest['headers'][header] = run.sha256(run.LAB/header)
            subprocess.run(cmd, cwd=BUILD, check=True)
            link[i] = str(dest)
        if touched or not manifest['commands']:
            raise RuntimeError(f'expected translation units in the {library} link: {touched}')
        subprocess.run(link, cwd=BUILD, check=True)
    finally:
        subprocess.run(['ovnfs','rm',key],check=True)
    digest=run.sha256(target/library)
    if digest == original:
        raise RuntimeError(library+' unchanged')
    if overlay:
        manifest.update(shipped=original,library=library,sha256=digest)
        if patches==['policy']:
            manifest.update(predecessor=source.name)
            manifest=dict(parent,policy=manifest)
        else:
            manifest.update(cpu_build=source.name,proposals=3 if 'verifier3' in patches else 2)
            manifest=dict(parent,verifier=manifest)
    else:
        manifest.update(cpu=digest,shipped_cpu=original)
    workguard.save(out/'build.json',manifest)
    print(name,library,original,'->',digest)


if __name__=='__main__':
    if len(sys.argv)<3:
        sys.exit(__doc__)
    build(sys.argv[1],sys.argv[2:])
