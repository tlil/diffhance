"""POSIX integration tests: python3 cli_test.py /path/to/diffhance"""
import os
import pty
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class Diffhance(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name).resolve()
        self.cwd = self.root / 'work'
        self.tmp = self.root / "it's $TMP"
        self.bin = self.root / 'bin'
        for path in (self.cwd, self.tmp, self.bin):
            path.mkdir()
        self.env = dict(HOME=str(self.root), TMPDIR=str(self.tmp), LC_ALL='C',
                        PATH=f'{self.bin}:/usr/bin:/bin', NO_COLOR='1',
                        XDG_CONFIG_HOME=str(self.root / 'user'),
                        XDG_CONFIG_DIRS=f'{self.root}/etc::{self.root}/other',
                        GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null')
        (self.cwd / 'a').write_bytes(b'old\n')
        (self.cwd / 'b').write_bytes(b'new\n')

    def backend(self, name, script):
        path = self.bin / name
        path.write_text('#!/bin/sh\nset -eu\n' + script + '\n')
        path.chmod(0o755)

    def cli(self, *args, code=0, error='', stdout=subprocess.PIPE):
        result = subprocess.run([self.binary, *args], cwd=self.cwd, env=self.env,
                                stdin=subprocess.DEVNULL, stdout=stdout,
                                stderr=subprocess.PIPE, encoding='utf-8', timeout=10)
        self.assertEqual(result.returncode, code, result)
        if error:
            self.assertTrue(result.stderr.startswith(error), result)
        else:
            self.assertEqual(result.stderr, '', result)
        if '--print' not in args:
            self.assertEqual(list(self.tmp.iterdir()), [], result)
        return result.stdout

    def test_options(self):
        self.assertIn('diffhance [flags] git', self.cli('-h'))
        for args, message in [(('--bogus',), 'unknown flag "--bogus"'),
                              (('--pre-left',), 'flag --pre-left requires a value'),
                              (('-c', 'missing'), 'read config "missing"'),
                              (('a',), 'expected exactly 2 positional args'),
                              (('--git', 'a'), '--git expects at least 7'),
                              (('a', 'missing'), 'preprocess right:')]:
            with self.subTest(args=args):
                self.assertEqual(self.cli(*args, code=2, error='diffhance: ' + message), '')
        (self.cwd / 'git').write_bytes(b'old\n')
        (self.cwd / '-b').write_bytes(b'old\n')
        self.cli('--', 'git', '-b')
        self.cli('--pre-errors', 'git', 'a', 'a')

    def test_config_and_globs(self):
        if sys.platform == 'darwin':
            dirs = [self.root / 'Library/Application Support', self.root / '.config',
                    Path('/Library/Application Support')]
        else:
            dirs = [self.root / name for name in ('user', 'etc', 'other')]
        paths = [path / 'diffhance/rules' for path in dirs]
        paths[0].mkdir(parents=True)  # Not readable as a config file.
        self.assertEqual(self.cli('--print-config-dirs').splitlines(), list(map(str, paths)))
        self.assertEqual(self.cli('--version'), 'dev\n')
        self.cli('--print-rules', code=2, error='diffhance: read config ')
        paths[0].rmdir()
        paths[0].write_text('?[0-9].txt:tr d e\n')
        (self.cwd / 'rules').write_bytes(b'  # comment\r\n\n *.txt:tr b c  \r\n')
        flags = [r'-r\*1.*:tr a b', '-crules', '--rule=[^z]*.txt:tr c d']
        self.assertEqual(self.cli('--print-rules', *flags).splitlines(),
                         [r'\*1.*:tr a b', '*.txt:tr b c', '[^z]*.txt:tr c d', '?[0-9].txt:tr d e'])
        (self.cwd / 'src').mkdir()
        (self.cwd / 'src/*1.txt').write_bytes(b'a')
        (self.cwd / 'b').write_bytes(b'b')
        # Plain mode uses the left basename for both sides, even with different extensions.
        out = self.cli(*flags, '-rbroken', '-r[:false', '-rsrc/*:false', '--pre-errors=stderr',
                       '-dcat', 'src/*1.txt', 'b')
        self.assertEqual(out, 'ee')

    def test_rule_failure_reuses_last_success(self):
        cmd = 'printf partial; printf oops >&2; exit 7'
        report = ('diffhance: ignored rule preprocessor failure\n'
                  f'command: "{cmd}"\nexit code: 7\nstderr:\noops\n')
        args = ['-r*:tr o O', '-r', '*:' + cmd, '--rule=*:tr O X', '--pre-right=cat', '-dcat', 'a', 'b']
        self.assertEqual(self.cli(*args), 'Xld\nnew\n')
        self.assertEqual(self.cli('--pre-errors=stderr', *args, error=report), 'Xld\nnew\n')
        log = self.cwd / 'error log'
        log.write_text('obsolete' * 30)
        self.cli('--pre-errors', log, *args)
        self.assertEqual(log.read_text(), report)
        self.cli('--pre-errors', 'missing/log', 'a', 'b', code=2,
                 error='diffhance: open preprocessor error log')

    def test_explicit_overrides_and_failure(self):
        out = self.cli('-r*:false', '--pre=tr a-z A-Z', '--pre-left', 'cat', 'a', 'b', '-dcat')
        self.assertEqual(out, 'old\nNEW\n')
        self.cli('-pcat', '--pre-right=echo bad >&2; exit 5', 'a', 'b', code=2,
                 error='bad\ndiffhance: preprocess right: running "echo bad >&2; exit 5": exit status 5')

    def test_print_keeps_binary_files_and_normalizes_paths(self):
        (self.cwd / 'src').mkdir()
        source = self.cwd / 'src/file'
        data = b'\x00\xff' * 17000
        source.write_bytes(data)
        output = self.cli('--print', '-dfalse', '-r*:cat', source, 'b')
        left, right = map(Path, output.rstrip('\n').split('\t'))
        stage, = self.tmp.iterdir()
        self.assertEqual((left, right), (stage / 'l/src/file', stage / 'r/src/file'))
        self.assertEqual((left.read_bytes(), right.read_bytes()), (data, b'new\n'))
        self.assertEqual({p for p in stage.rglob('*') if p.is_file()}, {left, right})

    def test_large_filter_and_early_exit(self):
        data = bytes(range(256)) * 4096
        (self.cwd / 'a').write_bytes(data)
        (self.cwd / 'b').write_bytes(data[:20])
        self.cli('--pre-left=head -c 20', 'a', 'b')
        self.cli('-r*:cat', '-r*:cat', '-r*:false', '--pre-right=cat', 'a', 'a')
        self.backend('hunk', 'exit 0')
        (self.cwd / 'b').write_bytes(data[:-1] + b'x')
        self.cli('-dhunk', 'a', 'b', code=1)

    def test_failed_rules_discard_partial_output(self):
        cmd = '-r*:echo corrupt; exit 3'
        self.assertEqual(self.cli(cmd, '-dcat', 'a', 'b'), 'old\nnew\n')
        output = self.cli('--print', '-r*:tr o O', cmd, '-r*:tr l L', 'a', 'b')
        left, right = map(Path, output.strip().split('\t'))
        self.assertEqual(left.read_bytes(), b'OLd\n')
        self.assertEqual(right.read_bytes(), b'new\n')
        self.assertEqual({p for p in self.tmp.rglob('*') if p.is_file()}, {left, right})

    def test_labels_and_quoting(self):
        name = "don't $(touch injected).txt"
        (self.root / name).write_bytes(b'old\n')
        out = self.cli('../' + name, 'b', code=1)
        self.assertEqual(out.splitlines()[:2], ['--- l/' + name, '+++ r/' + name])
        self.assertEqual(out.splitlines()[-2:], ['-old', '+new'])
        self.assertFalse((self.cwd / 'injected').exists())
        out = self.cli('-d', 'diff -u --label=before --label after', 'a', 'b', code=1)
        self.assertTrue(out.startswith('--- before\n+++ after\n'))
        self.assertEqual(self.cli('a', 'a'), '')

    def test_parallel_filters_overlap_and_report_in_order(self):
        # Neither command can finish before its peer has started. Bound the
        # wait so a sequential regression fails without leaving children alive.
        def handshake(own, peer):
            return (f'echo {own} >&2; touch {own}; i=0; '
                    f'while [ ! -f {peer} ]; do i=$((i+1)); '
                    '[ "$i" -lt 100 ] || exit 3; sleep 0.02; done; cat')

        out = self.cli('--pre-left', handshake('left', 'right'),
                       '--pre-right', handshake('right', 'left'),
                       '-dcat', 'a', 'b', error='left\nright\n')
        self.assertEqual(out, 'old\nnew\n')

    def test_left_failure_wins_and_sequential_skips_right(self):
        flags = ['--pre-left=exit 7', '--pre-right=touch ran; exit 8', 'a', 'b']
        message = 'diffhance: preprocess left: running "exit 7": exit status 7'
        self.cli('--sequential', *flags, code=2, error=message)
        self.assertFalse((self.cwd / 'ran').exists())
        self.cli(*flags, code=2, error=message)
        self.assertTrue((self.cwd / 'ran').exists())

    def test_git_shorthand_forwards_sequential_flag_and_status(self):
        self.backend('git', 'echo "$GIT_EXTERNAL_DIFF"; exit 17')
        out = self.cli('--sequential', '-p', "sed 's/a/b/'", 'git', '--staged', code=17)
        self.assertEqual(shlex.split(out)[1:], ['--git', '--sequential', '-p', "sed 's/a/b/'"])

    def test_rule_logs_are_ordered_by_side(self):
        log = self.cwd / 'errors'
        self.cli('--pre-errors', log, '-r*:cat', '-r*:cat >&2; exit 4',
                 '-r*:cat', 'a', 'b', code=1)
        reports = log.read_text().split('stderr:\n')
        self.assertEqual([part.splitlines()[0] for part in reports[1:]], ['old', 'new'])

    def test_delta(self):
        self.backend('delta', 'printf "args: %s\\n" "$*"; cat; exit "${STATUS:-0}"')
        args = ['--diff=delta --plain', 'a', 'b']
        out = self.cli(*args, code=1)
        self.assertTrue(out.startswith('args: --plain\n--- l/a\n+++ r/a\n'))
        self.assertTrue(out.endswith('-old\n+new\n'))
        self.env['STATUS'] = '9'
        self.cli(*args, code=9)

    def test_hunk(self):
        self.backend('hunk', '''
while [ "$1" != -- ]; do echo "$1"; shift; done
shift
[ "$#" = 3 ]
cat "$1" "$2"
printf '%s\\n' "$3"
exit "${STATUS:-0}"''')
        out = self.cli('-dhunk', './a', 'b', code=1)
        self.assertEqual(out, 'difftool\nold\nnew\n./a\n')
        out = self.cli('-d', 'hunk difftool --option --', '--pre-right=cat a', 'a', 'b')
        self.assertEqual(out, 'difftool\n--option\nold\nold\na\n')
        self.env['STATUS'] = '1'
        self.cli('-dhunk', 'a', 'b', code=2)

    def test_git_rename_and_exit_codes(self):
        args = ['--git', 'src/old.txt', '/dev/null', '0', '0', 'b', '1', '100644', 'dst/new.md', 'R']
        out = self.cli('-r*.md:tr a-z A-Z', *args)
        self.assertTrue(out.startswith('--- l/src/old.txt\n+++ r/dst/new.md\n'))
        self.assertTrue(out.endswith('+NEW\n'))
        self.cli('-d', "sh -c 'exit 13'", *args, code=13)

    def test_real_git(self):
        name = "a file's $name.txt"
        path = self.cwd / name
        path.write_bytes(b'old\n')
        for args in [('init', '-q'), ('add', name, 'a')]:
            subprocess.run(['git', *args], cwd=self.cwd, env=self.env, check=True)
        path.write_bytes(b'new\n')
        (self.cwd / 'a').write_bytes(b'unrelated\n')
        out = self.cli('-r', "*.txt:sed 's/^/x:/'", 'git', '--', name)
        self.assertEqual(out.splitlines()[:2], ['--- l/' + name, '+++ r/' + name])
        self.assertEqual(out.splitlines()[-2:], ['-x:old', '+x:new'])
        self.cli('git', '--quiet', code=1)
        self.backend('git', 'echo "$1" >first-arg; exec /usr/bin/git "$@"')
        self.backend('hunk', 'cat "$3" "$4"')
        self.assertEqual(self.cli('-dhunk', 'git', '--', name), 'old\nnew\n')
        self.assertEqual((self.cwd / 'first-arg').read_text(), '--no-pager\n')

    def test_color_on_terminal(self):
        self.backend('diff', 'printf "%s\\n" "$@" >flags')
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        flags = self.cwd / 'flags'
        self.cli('a', 'b', stdout=slave)
        self.assertNotIn('--color=always', flags.read_text())
        del self.env['NO_COLOR']
        self.cli('a', 'b', stdout=slave)
        self.assertIn('--color=always', flags.read_text())
        self.cli('--no-color', 'a', 'b', stdout=slave)
        self.assertNotIn('--color=always', flags.read_text())


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    Diffhance.binary = Path(sys.argv.pop(1)).resolve(strict=True)
    unittest.main()
