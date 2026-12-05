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
    print(os.environ.get('TREE', 'python(41001)---worker(41002)'))
elif name == 'lsof':
    print('COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME')
    print('python  41001 fixture 3r  REG  8,1  42  123 /tmp/worker log.txt')
    print('python  41001 fixture cwd DIR  8,1  42  124 /tmp/project dir')
    print('python  41001 fixture 4u  IPv4 123 0t0 TCP 127.0.0.1:8432 (LISTEN)')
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

    def test_previews_color_fields_without_changing_process_output(self):
        roles = json.loads((ROOT / 'design-system/generated/colors.json').read_text())['roles']
        # Read foreground at each displayed character, independently of how spans are grouped.
        def styled_text(output):
            text, inks = [], []
            foreground = roles['text']
            for part in re.split(r'(\x1b\[[0-9;]*m)', output):
                if part.startswith('\x1b'):
                    rgb = re.search(r'(?:\[|;)38;2;(\d+);(\d+);(\d+)', part)
                    if rgb:
                        foreground = '#' + ''.join(f'{int(channel):02X}' for channel in rgb.groups())
                    elif part in ('\x1b[0m', '\x1b[m', '\x1b[39m'):
                        foreground = roles['text']
                else:
                    text.append(part)
                    inks.extend([foreground] * len(part))
            return ''.join(text), inks

        metrics = [
            ('Process 41001', 'Process', 'heading'),
            ('Process 41001', '41001', 'syntax.number'),
            ('python -m worker', 'python', 'syntax.function'),
            ('python -m worker', '-m worker', 'text'),
            ('Parent 1', 'Parent', 'text.muted'),
            ('Parent 1', '1', 'syntax.number'),
            ('CPU 0.3%', '0.3', 'syntax.number'),
            ('Memory 1.2%', '1.2', 'syntax.number'),
            ('Elapsed 00:42', '00:42', 'syntax.number'),
        ]
        tree = 'python(41001)---worker(41002)'
        linux_tree = 'python---worker-task'
        mac_tree = ' |--- 00012 agent node --inspect app.js'
        regular = 'python  41001 fixture 3r  REG  8,1  42  123 /tmp/worker log.txt'
        directory = 'python  41001 fixture cwd DIR  8,1  42  124 /tmp/project dir'
        socket = 'python  41001 fixture 4u  IPv4 123 0t0 TCP 127.0.0.1:8432 (LISTEN)'
        cases = (
            ('tree', {}, [(tree, 'worker', 'syntax.function'), (tree, '41002', 'syntax.number'),
                          (tree, '---', 'border')]),
            ('tree', {'TREE': linux_tree}, [(linux_tree, 'worker-task', 'syntax.function'),
                                            (linux_tree, '---', 'border')]),
            ('tree', {'TREE': mac_tree}, [(mac_tree, '00012', 'syntax.number'), (mac_tree, '|---', 'border'),
                                          (mac_tree, 'node', 'syntax.function'), (mac_tree, '--inspect', 'text')]),
            ('files', {}, [(regular, 'python', 'syntax.function'), (regular, '41001', 'syntax.number'),
                           (regular, '/tmp/worker log.txt', 'markup.link'),
                           (directory, '/tmp/project dir', 'markup.link'),
                           (socket, '127.0.0.1:8432', 'markup.link')]),
        )
        for mode, fixture, body in cases:
            with self.subTest(mode=mode, fixture=fixture):
                result = self.preview(mode, **fixture)
                self.assertEqual(result.returncode, 0, result.stderr)
                plain, inks = styled_text(result.stdout)
                for context, token, expected in metrics + body:
                    self.assertIn(context, plain)
                    start = plain.index(context) + context.index(token)
                    observed = set(inks[start:start + len(token)])
                    self.assertEqual(observed, {roles[expected]}, token)
                uncolored = self.preview(mode, NO_COLOR='1', **fixture)
                self.assertEqual(uncolored.returncode, 0, uncolored.stderr)
                self.assertEqual(uncolored.stdout, plain)
                self.assertNotIn('\x1b', plain)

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
