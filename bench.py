"""Compare built diffhance executables, including process startup and child work."""
import argparse
import os
import resource
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path


def measure(binary, args, expected, env):
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.perf_counter_ns()
    result = subprocess.run([binary, *args], capture_output=True, env=env)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    if result.returncode != expected or result.stderr:
        raise RuntimeError((result.args, result.returncode, result.stderr))
    return result.stdout, (elapsed, (after.ru_utime - before.ru_utime) * 1000,
                           (after.ru_stime - before.ru_stime) * 1000)


def profile(binaries, runs):
    env = dict(PATH=os.environ['PATH'], HOME=os.getcwd(), TMPDIR=os.getcwd(), NO_COLOR='1',
               XDG_CONFIG_HOME=os.getcwd(), XDG_CONFIG_DIRS=os.getcwd(), LC_ALL='C',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    Path('a').write_bytes(b'hello\n')
    Path('b').write_bytes(b'world\n')
    Path('large').write_bytes(b'0123456789abcde\n' * 65536)
    Path('rules').write_text(''.join(f'*.{i}:cat\n' for i in range(1000)))
    cases = [
        ('startup', ['--version'], 0),
        ('load 1k rules', ['-c', 'rules', '--print-rules'], 0),
        ('stage + shell', ['-d', ':', 'a', 'b'], 0),
        ('small diff', ['a', 'b'], 1),
        ('1k misses + diff', ['-c', 'rules', 'a', 'b'], 1),
        ('pre + diff', ['-p', 'cat', 'a', 'b'], 1),
        ('chain + diff', ['-r', '*:cat', '-r', '*:cat', 'a', 'b'], 1),
        ('stage 2x1 MiB', ['-d', ':', 'large', 'large'], 0),
        ('cat 2x1 MiB', ['-d', ':', '-p', 'cat', 'large', 'large'], 0),
        ('1 MiB equal', ['large', 'large'], 0),
    ]
    if shutil.which('jq'):
        Path('old.json').write_text('{"z":1,"a":true}\n')
        Path('new.json').write_text('{"a":false,"z":1}\n')
        cases.append(('jq + diff', ['-p', 'jq -S .', 'old.json', 'new.json'], 1))
    subprocess.run(['git', 'init', '-q'], env=env, check=True)
    for name in ('one', 'two'):
        Path(name).write_text('before\n')
    subprocess.run(['git', 'add', 'one', 'two'], env=env, check=True)
    for name in ('one', 'two'):
        Path(name).write_text('after\n')
    cases.append(('git (2 files)', ['git', '--', 'one', 'two'], 0))
    print('case                 executable         wall ms    user ms     sys ms (medians)')
    for name, args, code in cases:
        samples = {binary: [] for binary in binaries}
        output = None
        for i in range(runs + 3):
            for binary in binaries[i % len(binaries):] + binaries[:i % len(binaries)]:
                path, flags = binary
                data, times = measure(path, [*flags, *args], code, env)
                if output is not None and output != data:
                    raise RuntimeError(f'output mismatch: {name} {binary}')
                output = data
                if i >= 3:
                    samples[binary].append(times)
        for binary, rows in samples.items():
            path, flags = binary
            label = 'sequential' if flags else path.name
            print(f'{name:20} {label:15}', *(f'{statistics.median(col):10.3f}' for col in zip(*rows)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path, nargs='+')
    parser.add_argument('-n', type=int, default=31)
    parser.add_argument('--sequential', type=Path, help='also run this Blood binary with --sequential')
    options = parser.parse_args()
    paths = [(p.resolve(strict=True), ()) for p in options.binary]
    if options.sequential:
        paths.append((options.sequential.resolve(strict=True), ('--sequential',)))
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        profile(paths, options.n)
