#!/usr/bin/env python3
"""Exercise the selectors and shared previewer with controlled process and path data."""

import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
ROLES = json.loads((ROOT / 'design-system/generated/colors.json').read_text())['roles']
FIXTURE = r'''
import json, os, sys
from pathlib import Path

name = Path(sys.argv[0]).name
with open(os.environ['CALLS'], 'a') as stream:
    stream.write(json.dumps([name, *sys.argv[1:]]) + '\n')
if name == 'ps':
    if 'pid=,ppid=,comm=' in sys.argv:
        print('41001 1', os.environ.get('PROCESS_EXE', 'python'))
        print(os.environ.get('CHILDREN', ''))
    elif '-p' in sys.argv:
        if os.environ.get('PROCESS_GONE'): sys.exit(1)
        if 'pid=,comm=' in sys.argv:
            binaries = {'41001': os.environ.get('PROCESS_EXE', 'python'), '12': 'node'}
            for pid in sys.argv[sys.argv.index('-p') + 1].split(','):
                if binaries.get(str(int(pid))): print(pid, binaries[str(int(pid))])
        else:
            print('41001 1 fixture S 0.3 1.2 00:42', os.environ.get('PROCESS_ARGS', 'python -m worker'))
    else:
        print('USER PID %CPU %MEM VSZ RSS TTY STAT START TIME COMMAND')
        print(os.environ['ROWS'])
elif name == 'fzf':
    candidates = sys.stdin.read().splitlines()
    if 'CANDIDATES' in os.environ:
        Path(os.environ['CANDIDATES']).write_text('\n'.join(candidates))
    if os.environ.get('CANCEL'): sys.exit(130)
    if not os.environ.get('EMPTY'):
        for row in candidates[1:]: print(row)
elif name in ('lumis', 'eza'):
    if name == 'lumis' and sys.argv[1:3] == ['languages', 'show']: sys.exit(0)
    if name == 'eza':
        content = '\n'.join(sorted(os.listdir('.'))) + '\n'
    else:
        content = Path(sys.argv[-1]).read_text() if '--' in sys.argv else sys.stdin.read()
    if name == 'lumis' or '--color=always' in sys.argv:
        content = '\x1b[34m' + content + '\x1b[0m'
    sys.stdout.write(content)
elif name == 'pstree':
    print(os.environ.get('TREE', 'python(41001)---worker(41002)'))
elif name == 'lsof':
    if os.environ.get('LSOF_ERROR'):
        print('lsof: permission denied', file=sys.stderr)
        if not os.environ.get('LSOF_PARTIAL'): sys.exit(1)
    if not os.environ.get('LSOF_EMPTY'):
        records = [
            ('p41001',), ('fcwd', 'tDIR', 'n/tmp/project dir'),
            ('f3', 'ar', 'tREG', 'n/tmp/worker log.txt'),
            ('f4', 'au', 'tIPv4', 'PTCP', 'n127.0.0.1:8432', 'TST=LISTEN'),
        ]
        if 'LSOF_NAME' in os.environ:
            records.append(('f10', 'ar', 'tREG', 'n' + os.environ['LSOF_NAME']))
        for record in records:
            sys.stdout.buffer.write(('\0'.join(record) + '\0\n').encode())
    if os.environ.get('LSOF_ERROR'): sys.exit(1)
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
        for command in ('ps', 'fzf', 'pstree', 'lsof', 'kill', 'eza', 'lumis'):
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

    def test_cat_selects_the_viewer_per_invocation(self):
        sample = self.work / 'two words.py'
        sample.write_text('print(42)\n')
        # Avoid a pager waiting for input on a small test terminal.
        pager = self.tools / 'less'
        pager.write_text('#!/bin/sh\nexec cat\n')
        pager.chmod(0o755)
        (self.home / '.alias').symlink_to(ROOT / 'sh/alias')
        (self.home / '.zshrc').write_text('source "$HOME/.alias"\n')
        script = """
cat "$1" || exit 1
cat "$1" | command cat > pipe
cat "$1" > redirect
cat --color=always "$1" > flags 2>/dev/null && exit 2
cat "$1" "$1" > both
"""
        for shell, options in (('bash', ['--noprofile', '--rcfile', str(ROOT / 'bash/bashrc')]),
                               ('zsh', ['-d'])):
            with self.subTest(shell=shell):
                master, slave = pty.openpty()
                try:
                    result = subprocess.run([shell, *options, '-ic', script, 'test', str(sample)],
                                            cwd=self.work, env={**self.env, 'ZDOTDIR': str(self.home)},
                                            stdin=slave, stdout=slave,
                                            stderr=subprocess.PIPE, timeout=10)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(select.select([master], [], [], 1)[0], 'No terminal output')
                    self.assertIn(b'\x1b[34mprint(42)', os.read(master, 1024))
                finally:
                    os.close(slave)
                    os.close(master)
                for output in ('pipe', 'redirect'):
                    self.assertEqual((self.work / output).read_bytes(), sample.read_bytes())
                self.assertEqual((self.work / 'both').read_bytes(), sample.read_bytes() * 2)

    def test_cat_completes_filenames_in_zsh(self):
        sample = self.work / 'unique-completion-file.txt'
        sample.write_text('completed cat argument\n')
        (self.home / '.alias').symlink_to(ROOT / 'sh/alias')
        (self.home / '.zshrc').write_text(
            'autoload -Uz compinit\ncompinit -i -D\n'
            'source "$HOME/.alias"\n'
            'stty rows 24 cols 80\n'
            'bindkey "^I" expand-or-complete\n'
            'prompt_count=0\n'
            'precmd() { PROMPT="completion-ready-$((++prompt_count))> "; }\n'
        )
        # Give ZLE a controlling terminal, not just terminal file descriptors.
        pid, master = pty.fork()
        if pid == 0:
            os.chdir(self.work)
            os.execvpe('zsh', ['zsh', '-di'], {**self.env, 'ZDOTDIR': str(self.home)})

        def await_prompt(number):
            output = b''
            deadline = time.monotonic() + 10
            while f'completion-ready-{number}> '.encode() not in output:
                remaining = deadline - time.monotonic()
                self.assertTrue(remaining > 0 and select.select([master], [], [], remaining)[0],
                                output)
                chunk = os.read(master, 4096)
                self.assertTrue(chunk, output)
                output += chunk

        try:
            await_prompt(1)
            os.write(master, b'cat unique-completion-fi\t > completed\n')
            await_prompt(2)
            self.assertEqual((self.work / 'completed').read_bytes(), sample.read_bytes())
        finally:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)
            os.close(master)

    def test_cat_streams_to_a_terminal_before_eof(self):
        for shell in ('bash', 'zsh'):
            for invocation in ('cat -n', 'cat -- -'):
                with self.subTest(shell=shell, invocation=invocation):
                    master, slave = pty.openpty()
                    self.addCleanup(os.close, master)
                    self.addCleanup(os.close, slave)
                    script = f'source "$HOME/.files/sh/interactive/viewer.sh"\n{invocation}'
                    with subprocess.Popen([shell, '-fic', script], env=self.env, cwd=self.work,
                                          stdin=subprocess.PIPE, stdout=slave,
                                          stderr=subprocess.PIPE) as process:
                        try:
                            process.stdin.write(b'tick\n')
                            process.stdin.flush()
                            self.assertTrue(select.select([master], [], [], 3)[0],
                                            'cat waited for EOF')
                            expected = b'1\ttick' if invocation == 'cat -n' else b'tick'
                            self.assertIn(expected, os.read(master, 1024))
                        finally:
                            process.stdin.close()
                            process.wait(timeout=5)
                        self.assertEqual(process.returncode, 0, process.stderr.read())
                    self.assertFalse(self.recorded('lumis'))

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

    def test_candidate_columns_align_and_fps_returns_the_original_rows(self):
        rows = (
            'root 1 0.0 0.1 100 42 ? S 12:00 0:01 worker --queue low\n'
            'builduser 542537 0.3 1.2 100 42 ? S 12:00 0:01 worker --queue\thigh priority'
        )
        captured = self.work / 'candidates'
        result = self.shortcut('zsh', 'fps', ROWS=rows, CANDIDATES=str(captured))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.rstrip('\n'), rows)
        header, first, second = (self.styled_text(line)[0].split('\t', 1)[0] for line in captured.read_text().splitlines())
        self.assertIn('PID', header)
        self.assertEqual(first.index('worker'), header.index('COMMAND'))
        self.assertEqual(second.index('worker'), header.index('COMMAND'))
        self.assertEqual(first.index('root'), second.index('builduser'))
        self.assertIn('high priority', second)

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
                    self.calls.unlink(missing_ok=True)  # Isolate preview calls from confirmed actions.
                    expanded = previews[0].replace('{2}', '41001')
                    preview = subprocess.run([shell, '-f', '-c', expanded], env=self.env,
                                             text=True, capture_output=True)
                    self.assertEqual(preview.returncode, 0, preview.stderr)
                    plain, _ = self.styled_text(preview.stdout)
                    if shortcut == 'fkill':
                        self.assertEqual(plain, 'python -m worker\n')
                        self.assertEqual(self.recorded('pstree', 'lsof'), [])
                        continue
                    heading = {'flsof': 'Open files', 'fps': 'CPU'}.get(shortcut, 'Process tree')
                    self.assertIn(heading, plain)
                    if shortcut == 'fps':
                        self.assertEqual(self.recorded('pstree', 'lsof'), [])

    def preview(self, *args, program=ROOT / 'bin/dotfiles-preview', stdin=None, **environment):
        return subprocess.run(
            [str(program), *args], cwd=self.work, input=stdin,
            env={**self.env, 'FZF_PREVIEW_LINES': '30', **environment},
            text=True, capture_output=True,
        )

    def process_preview(self, mode, **environment):
        return self.preview('process', '--view', mode, '41001', **environment)

    def styled_text(self, output):
        # Read foreground at each displayed character, independently of how spans are grouped.
        text, inks = [], []
        foreground = ROLES['text']
        for part in re.split(r'(\x1b\[[0-9;]*m)', output):
            if part.startswith('\x1b'):
                rgb = re.search(r'(?:\[|;)38;2;(\d+);(\d+);(\d+)', part)
                if rgb:
                    foreground = '#' + ''.join(f'{int(channel):02X}' for channel in rgb.groups())
                elif part in ('\x1b[0m', '\x1b[m', '\x1b[39m'):
                    foreground = ROLES['text']
            else:
                text.append(part)
                inks.extend([foreground] * len(part))
        return ''.join(text), inks

    def assert_inks(self, output, expectations):
        plain, inks = self.styled_text(output)
        for context, token, role in expectations:
            self.assertIn(context, plain)
            start = plain.index(context) + context.index(token)
            self.assertEqual(set(inks[start:start + len(token)]), {ROLES[role]}, token)
        return plain

    def test_command_layout_uses_visible_width_and_only_selected_descendants(self):
        env = dict(CHILDREN='12 41001 /bin/node\n13 12 worker\n14 41001 監視\n15 1 unrelated')
        for columns in (80, 30):
            env['FZF_PREVIEW_COLUMNS'] = str(columns)
            result = self.process_preview('command', **env)
            plain = self.styled_text(result.stdout)[0]
            self.assertEqual(plain, self.process_preview('command', NO_COLOR='1', **env).stdout)
            self.assertNotIn('unrelated', plain)
            self.assertNotIn('41001', plain)
            self.assertIn('├─ node 12', plain)
            self.assertIn('│  └─ worker 13', plain)
            self.assertIn('└─ 監視 14', plain)
            if columns == 80:
                self.assertIn('│  Descendants', plain.splitlines()[0])
            else:
                self.assertTrue(plain.startswith('python -m worker\n\nDescendants\n'))

    def test_remote_script_and_selected_row(self):
        line = """ssh -T host bash -c 'set -eu; if test -f "$lock"; then echo "ok; ready"; fi'"""
        rows = 'root 42 0 0 0 0 ? S 12:00 0:01 ' + line
        captured = self.work / 'candidates'
        result = self.shortcut('bash', 'fps', ROWS=rows, CANDIDATES=str(captured))
        self.assertEqual(result.stdout.rstrip(), rows)
        self.assertIn('--no-hscroll', self.recorded('fzf')[0])
        self.assertIn('--ansi', self.recorded('fzf')[0])
        display = captured.read_text().splitlines()[1].split('\t')[0]
        self.assert_inks(display, [('ssh -T', 'ssh', 'syntax.function'), ('ssh -T', '-T', 'syntax.constant')])
        env = dict(PROCESS_ARGS=line, PROCESS_EXE='ssh')
        command = self.process_preview('command', **env)
        plain = self.styled_text(command.stdout)[0]
        self.assertTrue(plain.startswith("ssh -T host bash -c '\n"))
        self.assertNotIn('41001', plain)
        self.assertIn('then\n    echo "ok; ready";\n  fi', plain)
        self.assertEqual(self.recorded('pstree'), [])
        for tree in ('ssh(41001)', '-+- 41001 fixture ' + line):
            env = dict(PROCESS_ARGS=line, PROCESS_EXE='ssh', TREE=tree)
            preview = self.process_preview('tree', **env)
            plain = self.assert_inks(preview.stdout, [('if test', 'if', 'syntax.keyword'),
                                                     ('echo "ok; ready"', '"ok; ready"', 'syntax.string')])
            self.assertEqual(plain.count('set -eu;'), 1)
            self.assertIn('then\n    echo "ok; ready";\n  fi', plain)
            self.assertEqual(plain, self.process_preview('tree', NO_COLOR='1', **env).stdout)

    def test_previews_put_the_task_first_and_preserve_plain_text(self):
        linux = 'python(41001)---worker(41002)'
        bsd = ' |--- 00012 agent node --inspect app.js'
        for view, fixture, first_detail, expectations in (
            ('tree', {}, linux, [(linux, '41002', 'syntax.number'), (linux, '---', 'border')]),
            ('tree', {'TREE': bsd}, bsd, [(bsd, '00012', 'syntax.number'),
                                         (bsd, 'node', 'syntax.function'), (bsd, '--inspect', 'text')]),
            ('files', {}, '127.0.0.1:8432', [('/tmp/worker log.txt', '/tmp/worker log.txt', 'text'),
                                             ('127.0.0.1:8432', '127.0.0.1:8432', 'text')]),
            ('summary', {}, 'CPU', [('0.3%', '0.3%', 'syntax.number'),
                                     ('1.2%', '1.2%', 'syntax.number')]),
        ):
            with self.subTest(view=view, fixture=fixture):
                self.calls.unlink(missing_ok=True)
                result = self.process_preview(view, **fixture)
                self.assertEqual(result.returncode, 0, result.stderr)
                plain = self.assert_inks(result.stdout, expectations + [
                    ('PID 41001', '41001', 'syntax.number'),
                    ('python -m worker', 'python', 'syntax.function'),
                    ('python -m worker', '-m worker', 'text'),
                ])
                lines = plain.splitlines()
                self.assertIn('PID 41001', lines[0])
                self.assertIn('fixture', lines[0])
                self.assertLess(plain.index(first_detail), plain.index('python -m worker'))
                if view == 'files':
                    self.assertIn('127.0.0.1:8432', lines[2])
                    self.assertIn('LISTEN', lines[2])
                    self.assertIn('3r', next(row for row in lines if '/tmp/worker log.txt' in row))
                    self.assertLess(plain.index('127.0.0.1:8432'), plain.index('/tmp/worker log.txt'))
                    self.assertEqual(plain.count('41001'), 1)
                if view == 'summary':
                    for label in ('Parent', 'State', 'Elapsed'):
                        self.assertIn(label, plain)
                    self.assertEqual(self.recorded('lsof', 'pstree'), [])
                uncolored = self.process_preview(view, NO_COLOR='1', **fixture)
                self.assertEqual(uncolored.returncode, 0, uncolored.stderr)
                self.assertEqual(uncolored.stdout, plain)
                self.assertNotIn('\x1b', plain)

    def test_tree_shows_the_full_invocation_once_for_both_pstree_formats(self):
        invocation = 'python -m worker'
        for root in ('-+- 41001 fixture ' + invocation, 'python(41001)---worker(41002)'):
            with self.subTest(root=root):
                preview = self.process_preview('tree', TREE=root, NO_COLOR='1')
                self.assertEqual(preview.returncode, 0, preview.stderr)
                self.assertIn(root, preview.stdout)
                self.assertEqual(preview.stdout.count(invocation), 1)

    def test_open_file_warnings_keep_partial_results_and_explain_missing_data(self):
        preview = self.process_preview('files', NO_COLOR='1', LSOF_ERROR='1', LSOF_PARTIAL='1')
        self.assertIn('/tmp/worker log.txt', preview.stdout)
        self.assertIn('permission denied', preview.stdout.lower())
        self.assertIn('Open files (partial)', preview.stdout.splitlines()[0])
        failed = self.process_preview('files', NO_COLOR='1', LSOF_ERROR='1')
        self.assertIn('permission denied', failed.stdout.lower())
        self.assertNotIn('/tmp/worker log.txt', failed.stdout)
        empty = self.process_preview('files', NO_COLOR='1', LSOF_EMPTY='1')
        self.assertRegex(empty.stdout, r'(?i)no (?:visible |open )*files')

    def test_long_resource_wraps_without_displacing_fd_or_injecting_a_row(self):
        name = '/tmp/' + 'another-long-directory/' * 3 + 'new\r\nrow\tfile.txt'
        result = self.process_preview('files', LSOF_NAME=name, FZF_PREVIEW_COLUMNS='42', NO_COLOR='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        labels = next(line for line in lines if 'RESOURCE' in line)
        fd_column = labels.index('FD')
        i = next(i for i, line in enumerate(lines) if line.startswith('/tmp/another-long'))
        self.assertEqual(lines[i].index('10r'), fd_column)
        self.assertEqual(lines[i].index('REG'), labels.index('TYPE'))
        self.assertLessEqual(len(lines[i]), 42)
        expected = name.replace('\r', r'\r').replace('\n', r'\n').replace('\t', r'\t')
        target = lines[i][:fd_column].rstrip()
        for continuation in lines[i + 1:]:
            if len(target) >= len(expected):
                break
            target += continuation
        self.assertEqual(target, expected)

    def test_executable_color_requires_matching_metadata(self):
        executable = '/Applications/Visual Studio Code.app/Contents/MacOS/Electron'
        invocation = executable + ' --project project with spaces'
        for metadata, role in ((executable, 'syntax.function'), ('/usr/bin/other', 'text'), ('', 'text')):
            with self.subTest(metadata=metadata):
                result = self.process_preview('files', PROCESS_EXE=metadata, PROCESS_ARGS=invocation)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assert_inks(result.stdout, [(invocation, executable, role),
                                                 (invocation, '--project project with spaces', 'text')])

    @unittest.skipUnless(sys.platform == 'darwin' or Path('/proc/self/cmdline').is_file(),
                         'requires macOS or Linux procfs')
    def test_native_executable_path_with_spaces_and_its_argument(self):
        native = self.work / 'native'
        native.mkdir()
        (native / 'ps').symlink_to(shutil.which('ps'))
        executable = self.home.resolve() / 'Worker With App Runtime'
        # macOS can kill a relocated copy of the system Bash before it starts.
        shutil.copy(shutil.which('bash'), executable)
        args = ['--noprofile', '--norc', '-c', 'echo ready && read -r reply']
        # Use shell builtins so ps observes this exact executable until stdin closes.
        with subprocess.Popen([str(executable), *args], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as worker:
            try:
                ready = worker.stdout.readline()
                self.assertEqual(ready, 'ready\n', f'Bash fixture startup: {ready!r} (status {worker.poll()})')
                result = self.preview('process', '--view', 'files', str(worker.pid),
                                      PATH=str(native) + os.pathsep + self.env['PATH'])
            finally:
                worker.stdin.close()
        self.assertEqual(result.returncode, 0, result.stderr)
        arguments = ' '.join(args)
        invocation = f'{executable} {arguments}'
        self.assert_inks(result.stdout, [(invocation, str(executable), 'syntax.function'),
                                         (invocation, arguments, 'text')])

    def test_path_and_source_previews_share_color_policy(self):
        file = self.work / "-worker's source.zsh"
        file.write_text('print fixture\n' * 200 + 'print last\n')
        directory = self.work / '-project with spaces'
        directory.mkdir()
        (directory / 'worker.zsh').touch()
        for name, args, content, stdin in (
            ('file', ('path', '--', file.name), 'print fixture', None),
            ('directory', ('path', '--', directory.name), 'worker.zsh', None),
            ('source file', ('source', '--', file.name), 'print last', None),
            ('shell history', ('source', '--language', 'zsh'), 'print $HOME', 'print $HOME\n'),
        ):
            with self.subTest(name=name):
                colorful = self.preview(*args, stdin=stdin, NO_COLOR='')
                plain = self.preview(*args, stdin=stdin, NO_COLOR='1')
                self.assertEqual(colorful.returncode, 0, colorful.stderr)
                self.assertEqual(plain.returncode, 0, plain.stderr)
                self.assertIn(content, plain.stdout)
                self.assertIn('\x1b[', colorful.stdout)
                self.assertNotIn('\x1b', plain.stdout)
                if name == 'file':
                    self.assertNotIn('print last', plain.stdout)
                    self.assertNotIn('print last', colorful.stdout)
                if name == 'shell history':
                    self.assertEqual(plain.stdout, stdin)

    def test_binary_selection_shows_type_and_large_text_previews_are_bounded(self):
        image = self.work / 'tiny image.gif'
        image.write_bytes(b'GIF89a\x01\x00\x01\x00\x80\x00\x00')
        link = self.work / 'linked image'
        link.symlink_to(image)
        for mode in ('selection', 'path', 'source'):
            result = self.preview(mode, '--', link.name, NO_COLOR='1')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), 'Binary file  image/gif')
        self.assertEqual(self.recorded('bat', 'lumis'), [])
        log = self.work / 'single line.txt'
        first = 'x' * (64 * 1024 - 1)
        log.write_text(first + '界' + 'y' * (64 * 1024) + 'end')
        result = self.preview('selection', '--', log.name, NO_COLOR='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, first)
        full = self.preview('source', '--', log.name, NO_COLOR='1')
        self.assertEqual(full.returncode, 0, full.stderr)
        self.assertEqual(full.stdout, log.read_text())

    def test_installed_legacy_previewers_match_shared_command(self):
        installed = self.home / '.local/bin'
        installed.mkdir(parents=True)
        for name in ('dotfiles-preview', 'dotfiles-view', 'fzf-path-preview', 'fzf-process-preview'):
            (installed / name).symlink_to(self.home / '.files/bin' / name)
        path = str(installed) + os.pathsep + self.env['PATH']
        file = self.work / 'sample.zsh'
        file.write_text('print sample\n')
        for legacy, old, new, content in (
            ('fzf-path-preview', (file.name,), ('path', '--', file.name), 'print sample'),
            ('fzf-process-preview', ('tree', '41001'), ('process', '--view', 'tree', '41001'), 'Process tree'),
        ):
            with self.subTest(legacy=legacy):
                expected = self.preview(*new, program='dotfiles-preview', PATH=path)
                actual = self.preview(*old, program=legacy, PATH=path)
                self.assertEqual(expected.returncode, 0, expected.stderr)
                self.assertEqual(actual.returncode, 0, actual.stderr)
                self.assertIn(content, expected.stdout)
                self.assertEqual(actual.stdout, expected.stdout)

        # Pulling the checkout updates the old links before make shell adds the new one.
        (installed / 'dotfiles-preview').unlink()
        upgraded = self.preview('tree', '41001', program='fzf-process-preview', PATH=path)
        self.assertEqual(upgraded.returncode, 0, upgraded.stderr)
        self.assertIn('Process tree', upgraded.stdout)

    def test_exited_process_is_explained_without_tree_or_file_query(self):
        result = self.process_preview('tree', PROCESS_GONE='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('41001', result.stdout)
        self.assertRegex(result.stdout.lower(), r'(exited|no longer|unavailable)')
        self.assertEqual(self.recorded('pstree', 'lsof'), [])


if __name__ == '__main__':
    for shell in ('bash', 'zsh'):
        if not shutil.which(shell):
            raise SystemExit(f'Process shortcut checks require {shell}')
    unittest.main()
