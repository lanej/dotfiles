#!/usr/bin/env python3
"""Exercise process shortcuts without signaling or inspecting host processes."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = r'''
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
with open(os.environ['CALLS'], 'a') as stream:
    stream.write(json.dumps([name, *sys.argv[1:]]) + '\n')
if name == 'ps':
    if '-p' in sys.argv:
        if os.environ.get('PROCESS_GONE'): sys.exit(1)
        print('41001 1 fixture S 0.3 1.2 00:42 python -m worker')
    else:
        print('USER PID %CPU %MEM VSZ RSS TTY STAT START TIME COMMAND')
        print(os.environ['ROWS'])
elif name == 'fzf':
    sys.stdin.read()
    if os.environ.get('CANCEL'): sys.exit(130)
    if not os.environ.get('EMPTY'): print(os.environ['ROWS'])
elif name == 'pstree':
    print('python(41001)---worker(41002)')
elif name == 'lsof':
    print('COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME')
    print('python 41001 fixture 3r REG 8,1 42 123 /tmp/worker.log')
'''


class ProcessShortcuts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='process-shortcuts-')
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
        self.home = self.work / 'home with spaces'
        self.home.mkdir()
        (self.home / '.files').symlink_to(ROOT)
        self.tools = self.work / 'tools'
        self.tools.mkdir()
        for command in ('ps', 'fzf', 'pstree', 'lsof', 'kill'):
            executable = self.tools / command
            executable.write_text(f'#!{sys.executable}\n' + FIXTURE)
            executable.chmod(0o755)
        self.calls = self.work / 'calls.jsonl'
        self.sentinel = self.work / 'command-was-evaluated'
        rows = (
            'fixture 41001 0.3 1.2 100 42 ? S 12:00 0:01 '
            'python -m worker $(touch "$SENTINEL"); touch "$SENTINEL"\n'
            'fixture 41002 0.0 0.1 100 42 ? S 12:00 0:00 worker --name "two words"'
        )
        self.env = {
            **os.environ, 'HOME': str(self.home), 'CALLS': str(self.calls),
            'PATH': os.pathsep.join((str(self.tools), str(ROOT / 'bin'), os.environ['PATH'])),
            'DOTFILES_THEME_DIR': str(ROOT / 'design-system/generated'),
            'TEST_TOOLS': str(self.tools), 'ROWS': rows, 'SENTINEL': str(self.sentinel),
            'TERM': 'xterm-256color', 'FZF_DEFAULT_OPTS': '',
        }
        self.env.pop('NO_COLOR', None)

    def recorded(self, *names):
        rows = [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []
        return [row for row in rows if not names or row[0] in names]

    def shortcut(self, shell, name, *args, **environment):
        self.calls.unlink(missing_ok=True)
        script = '''
source "$1/sh/alias"
shift
fzf_preview_window() { printf '%s\\n' 'down:40%:border-top:wrap'; }
kill() { "$TEST_TOOLS/kill" "$@"; }
"$@"
'''
        return subprocess.run(
            [shell, '-f', '-c', script, 'fixture', str(ROOT), name, *args],
            env={**self.env, **environment}, text=True, capture_output=True,
        )

    def test_selected_pids_and_signals_reach_actions_in_both_shells(self):
        for shell in ('bash', 'zsh'):
            for signal in ('KILL', 'TERM'):
                with self.subTest(shell=shell, signal=signal):
                    args = () if signal == 'KILL' else (signal,)
                    result = self.shortcut(shell, 'fkill', *args)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(self.recorded('kill'), [
                        ['kill', '-s', signal, '--', '41001'],
                        ['kill', '-s', signal, '--', '41002'],
                    ])
                    self.assertFalse(self.sentinel.exists())
            with self.subTest(shell=shell, shortcut='flsof'):
                result = self.shortcut(shell, 'flsof')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.recorded('lsof'), [['lsof', '-p', '41001,41002']])
            with self.subTest(shell=shell, shortcut='fpstree'):
                result = self.shortcut(shell, 'fpstree')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.recorded('pstree'), [['pstree', '41001'], ['pstree', '41002']])

    def test_cancellation_and_empty_selection_never_dispatch_actions(self):
        for shell in ('bash', 'zsh'):
            for shortcut in ('fkill', 'flsof', 'fpstree', 'fps'):
                for environment, status in (({'CANCEL': '1'}, 130), ({'EMPTY': '1'}, 0)):
                    with self.subTest(shell=shell, shortcut=shortcut, environment=environment):
                        result = self.shortcut(shell, shortcut, **environment)
                        self.assertEqual(result.returncode, status, result.stderr)
                        self.assertEqual(self.recorded('kill', 'lsof', 'pstree'), [])

    def test_selector_uses_generated_theme_and_preview_pid_field(self):
        expected_theme = (ROOT / 'design-system/generated/fzf.txt').read_text().strip()
        for shell in ('bash', 'zsh'):
            for shortcut in ('fkill', 'flsof', 'fpstree', 'fps'):
                with self.subTest(shell=shell, shortcut=shortcut):
                    result = self.shortcut(shell, shortcut)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    arguments = self.recorded('fzf')[0][1:]
                    self.assertIn(expected_theme, arguments)
                    previews = [arg.partition('=')[2] for arg in arguments if arg.startswith('--preview=')]
                    if '--preview' in arguments:
                        previews.append(arguments[arguments.index('--preview') + 1])
                    self.assertEqual(len(previews), 1)
                    self.assertIn('{2}', previews[0])
                    self.assertNotIn('{}', previews[0])
                    self.assertFalse(self.sentinel.exists())
                    if shortcut == 'fps':
                        self.assertEqual(result.stdout.rstrip('\n'), self.env['ROWS'])
                        self.assertEqual(self.recorded('kill', 'lsof', 'pstree'), [])

    def preview(self, mode, **environment):
        return subprocess.run(
            [str(ROOT / 'bin/fzf-process-preview'), mode, '41001'],
            env={**self.env, 'FZF_PREVIEW_LINES': '30', **environment},
            text=True, capture_output=True,
        )

    def test_previews_show_process_context_and_generated_colors(self):
        roles = json.loads((ROOT / 'design-system/generated/colors.json').read_text())['roles']
        rgb = ';'.join(str(int(roles['heading'][index:index + 2], 16)) for index in (1, 3, 5))
        for mode, detail in (('tree', 'worker(41002)'), ('files', '/tmp/worker.log')):
            with self.subTest(mode=mode):
                result = self.preview(mode)
                self.assertEqual(result.returncode, 0, result.stderr)
                plain = re.sub(r'\x1b\[[0-9;]*m', '', result.stdout)
                self.assertIn('41001', plain)
                self.assertIn('python -m worker', plain)
                self.assertIn(detail, plain)
                self.assertIn(f'38;2;{rgb}', result.stdout)
                uncolored = self.preview(mode, NO_COLOR='1')
                self.assertEqual(uncolored.returncode, 0, uncolored.stderr)
                self.assertNotIn('\x1b', uncolored.stdout)

    def test_exited_process_is_explained_without_tree_or_file_query(self):
        result = self.preview('tree', PROCESS_GONE='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('41001', result.stdout)
        self.assertRegex(result.stdout.lower(), r'(exited|no longer|unavailable)')
        self.assertEqual(self.recorded('pstree', 'lsof'), [])


if __name__ == '__main__':
    for shell in ('bash', 'zsh'):
        if not shutil.which(shell):
            raise SystemExit(f'Process shortcut checks require {shell}')
    unittest.main()
