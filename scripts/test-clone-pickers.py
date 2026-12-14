#!/usr/bin/env python3
"""Exercise the repository clone shortcuts without a network or credentials."""

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MOCK = r'''
import json, os, sys
from pathlib import Path
name, args = Path(sys.argv[0]).name, sys.argv[1:]
home = Path.home()
with (home / 'calls').open('a') as log:
    log.write(json.dumps([name, *args]) + '\n')
if name == 'fzf':
    rows = sys.stdin.read().splitlines()
    (home / 'rows').write_text(json.dumps(rows))
    if os.getenv('CANCEL'): sys.exit(130)
    if len(rows) > 1:
        for row in rows[1:]: print(row)
elif name == 'gh' and args[:2] == ['search', 'repos']:
    print(json.dumps([
        {'fullName':'example/worker','language':'Python','visibility':'private','defaultBranch':'main',
         'pushedAt':'2026-12-01T18:20:00Z','description':"Labels\tand queues $(touch INJECTED)\nwith 'quotes'"},
        {'fullName':'example/api','language':'Go','isArchived':True,'description':'API service'}
    ]))
elif name == 'gh' and args[0] == 'api':
    print('# Worker README')
elif name == 'phab' and args[:2] == ['repository', 'search']:
    for repo in ('worker', 'api'):
        print(json.dumps({'fields':{'name':'Carrier ' + repo,'shortName':repo,'status':'active',
              'description':{'raw':'Dispatch labels'},'defaultBranch':'master','vcs':'git','callsign':'WK'}}))
elif name == 'phab' and args[:2] == ['repository', 'uri']:
    if args[2] == os.getenv('FAILED_URI'): sys.exit(22)
    print('ssh://example.test/' + args[2])
elif name == 'phab' and args[:2] == ['file', 'get']:
    print('# Dispatch README')
'''


class ClonePickers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / 'home with spaces'
        self.home.mkdir()
        (self.home / '.files').symlink_to(ROOT)
        tools = self.home / 'bin'
        tools.mkdir()
        for name in ('gh', 'phab', 'git', 'fzf'):
            f = tools / name
            f.write_text(f'#!{sys.executable}\n' + MOCK)
            f.chmod(0o755)
        self.env = {**os.environ, 'HOME': str(self.home), 'DOTFILES_THEME_DIR': str(ROOT / 'design-system/generated'),
                    'PATH': os.pathsep.join([str(tools), str(ROOT / 'bin'), os.environ['PATH']])}
        self.env.pop('NO_COLOR', None)

    def run_command(self, args, **env):
        return subprocess.run(args, cwd=self.home, env={**self.env, **env}, text=True, capture_output=True)

    def shortcut(self, shell, name, *args, **env):
        (self.home / 'calls').unlink(missing_ok=True)
        script = 'source "$HOME/.files/sh/functions"; source "$HOME/.files/sh/alias"; "$@"'
        return self.run_command([shell, '-fc', script, 'fixture', name, *args], **env)

    def calls(self, name):
        return [c[1:] for row in (self.home / 'calls').read_text().splitlines() if (c := json.loads(row))[0] == name]

    def test_github_choices_preview_cached_metadata_and_clone_original_names(self):
        query = '-topic:tmp $(touch INJECTED)'
        (self.home / 'src' / 'worker').mkdir(parents=True)
        for shell in ('bash', 'zsh'):
            with self.subTest(shell=shell):
                result = self.shortcut(shell, 'gh-clone', query)
                self.assertEqual(result.returncode, 0, result.stderr)
                remote = self.calls('gh')
                self.assertEqual(remote[0][-2:], ['--', query])
                self.assertEqual(remote[1:], [['repo', 'clone', 'example/' + name, str(self.home / 'src' / name)]
                                               for name in ('worker', 'api')])
                rows = json.loads((self.home / 'rows').read_text())
                display, key, record = rows[1].split('\t')
                self.assertEqual(key, 'example/worker')
                self.assertIn('Labels and queues', display)
                fzf = self.calls('fzf')[0]
                command = fzf[fzf.index('--preview') + 1].replace('{3}', shlex.quote(record))
                colored = self.run_command([shell, '-fc', command])
                plain = self.run_command([shell, '-fc', command], NO_COLOR='1')
                self.assertEqual(colored.returncode, 0, colored.stderr)
                self.assertEqual(plain.returncode, 0, plain.stderr)
                self.assertIn('\x1b[', colored.stdout)
                self.assertEqual(re.sub(r'\x1b\[[\d;]*m', '', colored.stdout), plain.stdout)
                lines = plain.stdout.splitlines()
                self.assertTrue(lines[0].startswith(key))
                self.assertIn('~/src/worker  (already exists)', lines[0])
                self.assertIn("Labels and queues $(touch INJECTED) with 'quotes'", lines[1])
                self.assertIn('2026-12-01', plain.stdout)
                self.assertEqual(self.calls('gh'), remote)
                self.assertFalse((self.home / 'INJECTED').exists())

    def test_phabricator_preserves_clone_uris_and_readme_is_on_demand(self):
        for shell in ('bash', 'zsh'):
            with self.subTest(shell=shell):
                result = self.shortcut(shell, 'phab-clone')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.calls('git'), [['clone', '--', 'ssh://example.test/' + name,
                                                       str(self.home / 'src' / name)] for name in ('worker', 'api')])
                self.assertEqual(len(self.calls('phab')), 3)
                row = json.loads((self.home / 'rows').read_text())[1]
                args = [str(ROOT / 'bin/dotfiles-preview'), 'repository', 'phab']
                plain = self.run_command([*args, '--', row.split('\t')[2]], NO_COLOR='1')
                self.assertIn('Dispatch labels', plain.stdout)
                self.assertIn('Status active', plain.stdout)
                self.assertEqual(len(self.calls('phab')), 3)
                extra = self.run_command([*args, '--readme', '--', row.split('\t')[2]], NO_COLOR='1')
                self.assertEqual(extra.returncode, 0, extra.stderr)
                self.assertIn('# Dispatch README', extra.stdout.splitlines()[:3])
                self.assertEqual(self.calls('phab')[-1], ['file', 'get', '-r', 'worker', 'README.md'])

    def test_one_failed_uri_does_not_drop_other_selections(self):
        result = self.shortcut('zsh', 'phab-clone', FAILED_URI='worker')
        self.assertEqual(result.returncode, 22)
        self.assertEqual(self.calls('git'), [['clone', '--', 'ssh://example.test/api', str(self.home / 'src/api')]])

    def test_cancel_and_blank_search(self):
        for shell in ('bash', 'zsh'):
            with self.subTest(shell=shell):
                result = self.shortcut(shell, 'gh-clone', CANCEL='1')
                self.assertEqual(result.returncode, 130)
                self.assertEqual(self.calls('gh'), [])
                rows = json.loads((self.home / 'rows').read_text())
                self.assertEqual(len(rows), 1)
                self.assertTrue(rows[0].startswith('REPOSITORY'))
                result = self.shortcut(shell, 'phab-clone', CANCEL='1')
                self.assertEqual(result.returncode, 130)
                self.assertEqual(self.calls('git'), [])
                self.assertEqual(self.calls('phab'), [['repository', 'search', '--output', 'jsonl']])


if __name__ == '__main__':
    unittest.main()
