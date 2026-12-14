#!/usr/bin/env python3
"""Exercise both 1Password shortcuts without accessing a vault."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = '''
import json, os, subprocess, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ['CALLS'], 'a') as log:
    log.write(json.dumps([Path(sys.argv[0]).name, *args]) + '\\n')
if Path(sys.argv[0]).name == 'op':
    if args[:2] == ['item', 'list']:
        status = int(os.environ.get('LIST_STATUS', '0'))
        if status: sys.exit(status)
        print(os.environ['ITEMS'])
    elif '--format=json' in args:
        password = {'id':'password', 'value':'accepted password'}
        if args[-1] == 'dev-item' and 'EMPTY_FIELD' in os.environ:
            password = json.loads(os.environ['EMPTY_FIELD'])
        print(json.dumps({'fields': [password, {'id':'notesPlain','value':'unrelated field'}]}))
    else:
        print('Accepted ' + args[-1])
else:
    rows = sys.stdin.read().splitlines()
    Path(os.environ['ROWS']).write_text('\\n'.join(rows))
    chosen = rows[2]
    command = args[args.index('--preview') + 1]
    import shlex
    metadata = chosen.split('\\t')[1]
    preview = subprocess.check_output(['/bin/sh', '-c', command.replace('{2}', shlex.quote(metadata))])
    Path(os.environ['PREVIEW']).write_bytes(preview)
    if os.environ.get('CANCEL'): sys.exit(130)
    if os.environ.get('MULTI'): print(rows[1])
    print(chosen)
'''


class OnePasswordPicker(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name) / 'home with spaces'
        home.mkdir()
        (home / '.files').symlink_to(ROOT)
        tools = home / 'bin'
        tools.mkdir()
        for name in ('op', 'fzf'):
            path = tools / name
            path.write_text(f'#!{sys.executable}\n' + FIXTURE)
            path.chmod(0o755)
        item = {'id':'dev-item', 'title':"O'Brien registry", 'category':'LOGIN',
                'vault':{'id':'dev','name':'Development'}, 'tags':['build'], 'updated_at':'2026-10-05',
                'notesPlain':'sensitive note', 'fields':[{'id':'password','value':'unlisted secret'}],
                'urls':[{'href':'https://internal.invalid/?token=private-token'}]}
        self.items = [item, {**item, 'id':'prod-item', 'vault':{'id':'prod','name':'Production'}}]
        self.env = {**os.environ, 'PATH':str(tools) + os.pathsep + os.environ['PATH'],
                    'HOME':str(home), 'NO_COLOR':'1', 'DOTFILES_THEME_DIR':str(ROOT / 'design-system/generated'),
                    'CALLS':str(home/'calls'), 'ROWS':str(home/'rows'), 'PREVIEW':str(home/'preview'),
                    'ITEMS':json.dumps(self.items)}

    def shortcut(self, shell, name, **extra):
        Path(self.env['CALLS']).unlink(missing_ok=True)
        result = subprocess.run([shell, '-fc', 'source "$HOME/.files/sh/functions"; '
                                 'source "$HOME/.files/sh/alias"; "$1"', 'test', name],
                                env={**self.env, **extra}, text=True, capture_output=True, timeout=15)
        calls = [json.loads(row) for row in Path(self.env['CALLS']).read_text().splitlines()]
        return result, [args for binary, *args in calls if binary=='op']

    def test_cancel_after_preview_only_reads_list_metadata(self):
        for shell in ('bash','zsh'):
            for name in ('op_items','op_password'):
                with self.subTest(shell=shell, shortcut=name):
                    result, calls = self.shortcut(shell, name, CANCEL='1')
                    self.assertEqual(result.returncode, 130, result.stderr)
                    self.assertEqual(result.stdout, '')
                    self.assertEqual(calls, [['item','list','--format=json']])
                    rows = Path(self.env['ROWS']).read_text()
                    preview = Path(self.env['PREVIEW']).read_text()
                    for secret in ('unlisted secret','sensitive note','private-token'):
                        self.assertNotIn(secret, rows + preview)
                    self.assertNotIn(chr(27), preview)
                    self.assertIn("O'Brien registry", preview)
                    self.assertIn('Production', preview)
                    self.assertIn('Login', preview)
                    self.assertIn('Development', rows)
                    self.assertIn('Production', rows)

    def test_accept_resolves_each_marked_id_in_its_vault(self):
        for name, expected in [('op_items', 'Accepted dev-item\nAccepted prod-item\n'),
                               ('op_password','accepted password\naccepted password\n')]:
            with self.subTest(shortcut=name):
                result, calls = self.shortcut('zsh', name, MULTI='1')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)
                self.assertEqual([(call[call.index('--vault')+1], call[-1]) for call in calls[1:]],
                                 [('dev','dev-item'),('prod','prod-item')])

    def test_unset_password_field_keeps_remaining_selected_items(self):
        for field in ({'id':'password'}, {'id':'password','value':None}):
            with self.subTest(field=field):
                result, calls = self.shortcut('zsh', 'op_password', MULTI='1', EMPTY_FIELD=json.dumps(field))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, 'accepted password\n')
                self.assertEqual([call[-1] for call in calls[1:]], ['dev-item', 'prod-item'])

    def test_selector_aligns_wide_and_combining_text_by_terminal_cell(self):
        items = [
            {**self.items[0], 'title': '本番用', 'vault': {'id': 'dev', 'name': '北米東'}},
            {**self.items[1], 'title': 'Cafe\u0301', 'vault': {'id': 'prod', 'name': 'EU'}},
        ]
        result, _ = self.shortcut('bash', 'op_items', ITEMS=json.dumps(items), CANCEL='1')
        self.assertEqual(result.returncode, 130, result.stderr)
        rows = Path(self.env['ROWS']).read_text().splitlines()
        self.assertEqual([row.partition('\t')[0] for row in rows], [
            'ITEM    VAULT   CATEGORY',
            '本番用  北米東  Login',
            'Cafe\u0301    EU      Login',
        ])

    def test_preview_packs_metadata_without_separating_labels_and_values(self):
        fields = ("O'Brien registry", 'Vault Production', 'Category Login',
                  'Tags build', 'Updated 2026-10-05', 'Item ID prod-item')
        for width in (32, 80):
            with self.subTest(width=width):
                result, _ = self.shortcut('zsh', 'op_items', FZF_PREVIEW_COLUMNS=str(width), CANCEL='1')
                self.assertEqual(result.returncode, 130, result.stderr)
                lines = Path(self.env['PREVIEW']).read_text().splitlines()
                self.assertTrue(all(len(line) <= width for line in lines))
                self.assertTrue(all(any(field in line for line in lines) for field in fields))
                if width == 80:
                    self.assertEqual(len(lines), 2)

    def test_empty_list_and_list_failure_do_not_read_items(self):
        for extra, status in [({'ITEMS':'[]'},0), ({'LIST_STATUS':'42'},42)]:
            with self.subTest(extra=extra):
                result, calls = self.shortcut('bash', 'op_password', **extra)
                self.assertEqual(result.returncode, status)
                self.assertEqual(result.stdout, '')
                self.assertEqual(calls, [['item','list','--format=json']])


if __name__ == '__main__':
    unittest.main()
