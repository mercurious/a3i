#!/usr/bin/env python3
"""python3 workbuild.py NAME PATCH [PATCH ...]  (e.g. trace trace)

Patch a temporary ovnfs of the shipped build-src, never that directory. Use
only the ARM module's generated compile and link commands from build-a3i.
First relink its unchanged objects and require byte identity with the shipped
module. Replace only the affected translation units, not the server or GPU.
The output is a new private deps/work/NAME/bin, never an installed path.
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
    target.mkdir(parents=True)
    shipped = svc.SHIPPED/'bin'
    inputs = [run.LAB/'perop'/('work-'+witness.identifier(k)+'.patch') for k in patches]
    # No links back to a mutable installed module, even if this build is abandoned.
    subprocess.run(['cp','--reflink=auto','-P',*(p for p in shipped.iterdir() if p.name!=CPU),target],check=True)
    commands = subprocess.check_output(['ninja','-C',BUILD,'-t','commands','bin/'+CPU],text=True).splitlines()
    link = shlex.split(commands[-1])
    if link[:2]!=[':', '&&'] or link[-2:]!=['&&',':'] or link[link.index('-o')+1]!='bin/'+CPU:
        raise RuntimeError('unexpected CMake link command')
    link = link[2:-2]
    pos = link.index('-Xlinker')
    if not link[pos+1].startswith('--dependency-file='):
        raise RuntimeError('unexpected dependency output')
    del link[pos:pos+2]
    link[link.index('-o')+1] = str(out/'unchanged.so')
    subprocess.run(link, cwd=BUILD, check=True)
    original = run.sha256(shipped/CPU)
    if run.sha256(out/'unchanged.so') != original:
        raise RuntimeError('relinked unmodified objects differ from the installed ARM backend')
    link[link.index('-o')+1] = str(target/CPU)
    recipes = {str(Path(r['output']).relative_to(BUILD)):r for r in json.loads((BUILD/'compile_commands.json').read_text())
               if r['output'].startswith(str(BUILD)+'/')}
    manifest = dict(shipped_cpu=original, patch={p.name:run.sha256(p) for p in inputs},
                    commands=[], sources={}, link=link, headers={})
    key = 'a3i-arm-' + name
    tree = Path(subprocess.check_output(['ovnfs','new',SOURCE,'--name',key],text=True).strip())
    try:
        touched = set()
        for patch in inputs:
            names = re.findall(r'^\+\+\+ b/(ggml/src/ggml-cpu/\S+)$',patch.read_text(),re.M)
            if not names:
                raise ValueError('expected CPU source patch')
            with patch.open() as f:
                subprocess.run(['patch','--batch','--forward','--fuzz=0','-p1','-d',tree],stdin=f,check=True)
            touched.update(names)
        for i,path in enumerate(link):
            if not path.endswith('.o'):
                continue
            row = recipes[path]
            src = Path(row['file']).relative_to(SOURCE)
            if str(src) not in touched:
                continue
            touched.remove(str(src))
            dest = out/(str(i)+'.o')
            cmd = shlex.split(row['command'].replace(str(SOURCE),str(tree)))
            cmd[cmd.index('-o')+1] = str(dest)
            cmd.extend(['-I'+str(run.LAB), '-ffile-prefix-map='+str(tree)+'='+str(SOURCE)])
            manifest['commands'].append(cmd)
            manifest['sources'][str(src)] = [run.sha256(SOURCE/src), run.sha256(tree/src)]
            for header in re.findall(r'#include "(work-[^/"]+\.h)"', (tree/src).read_text()):
                manifest['headers'][header] = run.sha256(run.LAB/header)
            subprocess.run(cmd, cwd=BUILD, check=True)
            link[i] = str(dest)
        if touched or not manifest['commands']:
            raise RuntimeError(f'expected translation units in the ARM link: {touched}')
        subprocess.run(link, cwd=BUILD, check=True)
    finally:
        subprocess.run(['ovnfs','rm',key],check=True)
    manifest['cpu'] = run.sha256(target/CPU)
    if manifest['cpu'] == original:
        raise RuntimeError('CPU module unchanged')
    workguard.save(out/'build.json',manifest)
    print(name, original, '->', manifest['cpu'])


if __name__=='__main__':
    if len(sys.argv)<3:
        sys.exit(__doc__)
    build(sys.argv[1],sys.argv[2:])
