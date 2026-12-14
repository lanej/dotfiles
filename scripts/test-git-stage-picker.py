#!/usr/bin/env python3
"""Run the git sa alias in a real repository, with fzf selections controlled by the fixture."""

import errno
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

FZF = r'''
import json, os, shlex, subprocess, sys
from pathlib import Path
args = sys.argv[1:]
rows = {json.loads(row.split('\t')[0]): row for row in sys.stdin.read().splitlines()}
home = Path.home()
(home / 'rows.json').write_text(json.dumps(rows))
keys = json.loads(os.environ['SELECTION'])
if keys:
    record = rows[keys[0]].split('\t')[0]
    command = args[args.index('--preview') + 1].replace('{1}', shlex.quote(record))
    (home / 'preview').write_bytes(subprocess.check_output(['sh', '-c', command]))
if os.getenv('CANCEL'): sys.exit(130)
for path in keys: print(rows[path])
'''


class GitStagePicker(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / 'test home'
        self.home.mkdir()
        (self.home / '.files').symlink_to(ROOT)
        self.repo = self.home / 'repo'
        self.repo.mkdir()
        fzf = self.home / 'fzf'
        fzf.write_text(f'#!{sys.executable}\n' + FZF)
        fzf.chmod(0o755)
        self.env = {**os.environ, 'HOME': str(self.home), 'GIT_CONFIG_NOSYSTEM': '1',
                    'PATH': os.pathsep.join([str(self.home), str(ROOT / 'bin'), os.environ['PATH']]),
                    'DOTFILES_THEME_DIR': str(ROOT / 'design-system/generated'), 'NO_COLOR': '1'}
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.name', 'Dev')
        self.git('config', 'user.email', 'dev@example.test')
        self.names = ['-name with spaces', 'quote\'\tname\npart', ':(glob)*.txt', 'other.txt', 'stage-only',
                      'removed', 'replaced-by-dir']
        # Some filesystems require valid Unicode names. Exercise raw bytes where supported.
        raw_name = os.fsdecode(b'raw-\xff')
        try:
            (self.repo / raw_name).touch()
        except OSError as error:
            if error.errno not in (errno.EILSEQ, errno.EINVAL):
                raise
        else:
            self.names.append(raw_name)
        for name in self.names:
            (self.repo / name).write_bytes(b'base\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'Initial revision')
        self.git('config', 'include.path', str(ROOT / 'git/gitconfig'))
        for name in self.names:
            (self.repo / name).write_bytes(b'updated ' + os.fsencode(name).replace(b'\n', b'\\n') + b'\n')
        self.git('add', '--', 'stage-only')
        (self.repo / 'removed').unlink()
        (self.repo / 'replaced-by-dir').unlink()
        (self.repo / 'replaced-by-dir').mkdir()
        (self.repo / 'replaced-by-dir' / 'untracked-child').touch()
        (self.repo / 'untracked').touch()

    def git(self, *args):
        return subprocess.check_output(['git', *args], cwd=self.repo, env=self.env)

    def pick(self, selection, **extra):
        return subprocess.run(['git', 'sa'], cwd=self.repo / 'replaced-by-dir',
                              env={**self.env, 'SELECTION': json.dumps(selection), **extra},
                              capture_output=True)

    def test_only_selected_tracked_paths_are_staged_literally(self):
        selected = [name for name in self.names if name not in ('other.txt', 'stage-only')]
        selected.remove(':(glob)*.txt')
        selected.insert(0, ':(glob)*.txt')
        result = self.pick(selected)
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads((self.home / 'rows.json').read_text())
        self.assertEqual(set(rows), set(self.names) - {'stage-only'})
        self.assertIn('Deleted', rows['removed'])
        self.assertIn(r"quote'\tname\npart", rows["quote'\tname\npart"])
        preview = (self.home / 'preview').read_text()
        self.assertTrue(preview.startswith(':(glob)*.txt  L1\n'), preview)
        self.assertIn('+updated :(glob)*.txt', preview)
        self.assertNotIn('other.txt', preview)
        actual = self.git('diff', '--no-renames', '--cached', '--name-only', '-z').split(b'\0')[:-1]
        self.assertEqual(set(map(os.fsdecode, actual)), set(selected) | {'stage-only'})
        self.assertEqual(self.git('diff', '--name-only', '-z'), b'other.txt\0')
        self.assertTrue((self.repo / 'replaced-by-dir' / 'untracked-child').exists())

    def test_cancel_preserves_index_and_worktree(self):
        index = self.git('write-tree')
        before = self.git('diff', '--binary')
        result = self.pick(["quote'\tname\npart"], CANCEL='1')
        self.assertEqual(result.returncode, 130, result.stderr)
        self.assertEqual(self.git('write-tree'), index)
        self.assertEqual(self.git('diff', '--binary'), before)

    def test_empty_list_does_not_open_picker(self):
        self.git('add', '-u')
        result = self.pick([])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b'No unstaged tracked changes.', result.stderr)
        self.assertFalse((self.home / 'rows.json').exists())


if __name__ == '__main__':
    unittest.main()
