#!/usr/bin/env python3
"""Build from a Rattle checkout with an already built compiler."""
import argparse
from pathlib import Path
import subprocess
import platform

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('checkout', type=Path, help='Root of a Rattle checkout (parent of rattle/)')
parser.add_argument('--target', choices=['arm64-macos','x86_64-linux','aarch64-linux'],
                    default='arm64-macos' if platform.system() == 'Darwin' else 'x86_64-linux')
parser.add_argument('-o', type=Path, default=ROOT / 'build' / 'rattleform')
args = parser.parse_args()
home = args.checkout.resolve()
compiler = home / 'build/rattle'
target_flags = ['--target', args.target]
if not compiler.is_file():
    compiler = home / 'rattle/build/rattle'
    if args.target != 'x86_64-linux':
        parser.error('This build layout is only for the x86-64 Linux toolchain')
    target_flags = []
if not compiler.is_file():
    parser.error('build/rattle missing. Build the compiler in your Rattle checkout first.')
output = args.o.resolve()
output.parent.mkdir(exist_ok=True, parents=True)
subprocess.run([
    str(compiler), 'build', *target_flags, '--unproved',
    '-O3', '--whole-program', '--no-fallback', '--threads','4',
    '--crate-name', 'rattleform', '--output', str(output),
    '--library-crates','core,os,access,heap,global,alloc,std',
    'core=library/core/src/lib.rt',
    'os=library/os/src/lib.rt,core',
    'access=library/access/src/lib.rt,core,os',
    'global=library/global/src/lib.rt,core',
    'alloc=library/alloc/src/lib.rt,core,global',
    'heap=library/heap/src/lib.rt,core,os,access,alloc',
    'std=library/std/src/lib.rt,core,os,access,heap,global,alloc',
    f'rattleform={ROOT}/src/main.rt,core,std'
], cwd=home / 'rattle', check=True)
print('Built', output)
