#!/usr/bin/env python3
"""Run mGBA with fresh settings and verify an emulator-drawn sprite via WindowServer."""
import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('app', type=Path)
parser.add_argument('rom', type=Path, help='cinema/gba/obj/2d-wrap/test.gba')
parser.add_argument('--drivers', nargs='+', choices=['default', 'qt', 'opengl'], default=['default', 'qt', 'opengl'])
parser.add_argument('--out', type=Path, default=Path('pixel-results'))
args = parser.parse_args()
binary = args.app.resolve() / 'Contents/MacOS/mGBA'
out = args.out.resolve()
out.mkdir(parents=True, exist_ok=True)
lib = out / 'window-probe.dylib'
subprocess.run(['xcrun', 'clang', '-arch', 'arm64', '-fobjc-arc', '-fblocks', '-dynamiclib',
                str(Path(__file__).with_name('check-window.m')), '-framework', 'AppKit',
                '-framework', 'CoreGraphics', '-o', str(lib)], check=True)
subprocess.run(['codesign', '--force', '--sign', '-', str(lib)], check=True)
failures = []
for driver in args.drivers:
    for percent in (100, 50):
        name = f'{driver}-{percent}'
        with tempfile.TemporaryDirectory(dir=out) as temp:
            work = Path(temp)
            profile = work / 'cfg/mgba'
            profile.mkdir(parents=True)
            if driver != 'default':
                value = {'qt': 0, 'opengl': 1}[driver]
                (profile/'qt.ini').write_text(f'[General]\ndisplayDriver={value}\n')
            rom = work / 'test.gba'
            shutil.copyfile(args.rom, rom)
            env = dict(os.environ, DYLD_INSERT_LIBRARIES=str(lib), XDG_CONFIG_HOME=str(profile.parent),
                       MGBA_TEST_ALPHA=str(percent/100), MGBA_TEST_PNG=str(out / (name + '.png')))
            try:
                proc = subprocess.run([str(binary), '-C',f'windowOpacity={percent}', '-C',
                                       'pauseOnFocusLost=0', '-C','showOSD=0', str(rom)],
                                      env=env, cwd=work, timeout=25, check=False)
                ok = proc.returncode == 0
            except subprocess.TimeoutExpired:
                ok = False
            print(f'{name}: {"PASS" if ok else "FAIL"}', flush=True)
            if not ok: failures.append(name)
if failures: raise SystemExit(f'Pixel checks failed: {", ".join(failures)}')
