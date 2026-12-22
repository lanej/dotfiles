#!/usr/bin/env python3
"""Check opt-in installation and configured provider selection through real Git."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--git', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True, help='Studio source checkout for normal source installation')
    args = parser.parse_args()
    version = tomllib.loads((ROOT/'bootstrap/tools.toml').read_text())['tools']['stagehand']['version']
    with tempfile.TemporaryDirectory(prefix='dotfiles-stagehand-') as temporary:
        root = Path(temporary).resolve()
        home = root / "home with 'quotes"
        home.mkdir()
        fixture = root/'dotfiles'
        fixture.mkdir()
        for name in ('Makefile','scripts','config','bootstrap','git','bin','design-system','stagehand'):
            (fixture/name).symlink_to(ROOT/name)
        git = args.git.resolve()
        machine = home/'machine.toml'
        machine.write_text('[tools]\nstagehand = true\n')
        env = {k:v for k,v in os.environ.items() if not k.startswith(('GIT_','XDG_','WORKTREE_','STAGEHAND_','DOTFILES_','STUDIO_'))}
        env.update(HOME=str(home), CODEX_HOME=str(home/'.codex'), PATH=str(git.parent)+os.pathsep+env['PATH'],
                   DOTFILES_CONFIG=str(machine), GIT_CONFIG_GLOBAL=str(home/'.gitconfig'), GIT_CONFIG_NOSYSTEM='1',
                   XDG_CONFIG_HOME=str(home/"custom-config with 'quotes"), XDG_STATE_HOME=str(home/'state[1]'))
        def run(*argv, cwd=fixture, ok=True, extra=None):
            result = subprocess.run([str(a) for a in argv], cwd=cwd, env={**env, **(extra or {})}, text=True, capture_output=True, timeout=90)
            assert (result.returncode==0)==ok, (argv,result.returncode,result.stdout,result.stderr)
            return result
        run(git,'init','-q',fixture)
        install_env = {'STUDIO_COLLECTION_DIR': str(args.source.resolve()),
                       'STAGEHAND_INSTALL_BINARY': str(args.binary.resolve())}
        run('/bin/sh',ROOT/'scripts/install-stagehand',version,extra=install_env)
        installed = home/'.local/bin/stagehand'
        original = installed.read_bytes()
        mismatch = root/'mismatched-source/stagehand'
        (mismatch/'scripts').mkdir(parents=True)
        (mismatch/'VERSION').write_text('0.2.0\n')
        (mismatch/'scripts/build-release.sh').write_text('#!/bin/sh\nexit 99\n')
        installed.rename(root/'temporarily-saved')
        rejected = run('/bin/sh',ROOT/'scripts/install-stagehand',version,ok=False,
                       extra={'STUDIO_COLLECTION_DIR': str(mismatch.parent)})
        assert 'source is required' in rejected.stderr and not installed.exists()
        (root/'temporarily-saved').rename(installed)
        run('/bin/sh',ROOT/'scripts/install-stagehand',version,extra=install_env)
        assert installed.read_bytes() == original
        legacy_hooks = home/'.config/dotfiles/worktree-policy.gitconfig'
        legacy_hooks.parent.mkdir(parents=True)
        external_hooks = root/'external legacy hook configuration'
        external_contents = '[hook "worktree-policy-pre"]\n enabled = true\n'
        external_hooks.write_text(external_contents)
        legacy_hooks.symlink_to(external_hooks)
        run('make','--no-print-directory','configure','SELECTED_TARGETS=git')
        assert legacy_hooks.is_symlink() and external_hooks.read_text() == external_contents
        assert run(git,'config','--get','hook.worktree-policy-pre.enabled').stdout.strip() == 'false'
        assert not (home/'.local/bin/worktree').exists()
        assert not (home/'.local/bin/git-worktree-policy').exists()
        settings = Path(env['XDG_CONFIG_HOME'])/'stagehand/config.json'
        defaults = json.loads(settings.read_text())
        assert defaults['recovery_allowed_github_owners'] == ['easypost-sandbox']
        assert defaults['archive_cleanup']['enabled'] is True
        settings.write_text('{"recovery_allowed_github_owners": []}\n')
        run('make','--no-print-directory','configure','SELECTED_TARGETS=git')
        upgraded = json.loads(settings.read_text())
        assert upgraded['recovery_allowed_github_owners'] == []
        assert upgraded['archive_cleanup']['enabled'] is True
        repo = root/'project'
        run(git,'init','-q','--initial-branch=main',repo)
        run(git,'-c','user.name=Test','-c','user.email=test@example.invalid','-c','commit.gpgsign=false','commit','--allow-empty','-qm','initial',cwd=repo)

        # Only the exact archived owner should lose task protection during a preview.
        owner = '0193a455-1234-7788-9111-123456789abc'
        checkout = root/'codex'
        run(installed, 'create', '--agent', 'codex', '--owner-id', owner, '--path', checkout, cwd=repo)
        database = Path(env['CODEX_HOME'])/'state_5.sqlite'
        database.parent.mkdir()
        run('sqlite3', database, 'CREATE TABLE threads (id TEXT, cwd TEXT, archived INTEGER, archived_at INTEGER, updated_at INTEGER);'
            f"INSERT INTO threads VALUES ('{owner}', '/', 1, 1, 1);")

        def archive_preview():
            result = run(installed, 'prune', '--all', '--accept-recent', '--json', cwd=repo)
            return next(row for row in json.loads(result.stdout)['result']['worktrees'] if row['path'] == str(checkout))

        assert archive_preview()['action'] == 'remove' and checkout.is_dir()
        opt_out = '{"archive_cleanup": {"enabled": false, "grace_period": "7d"}}\n'
        settings.write_text(opt_out)
        run('make','--no-print-directory','configure','SELECTED_TARGETS=git')
        assert settings.read_text() == opt_out
        assert archive_preview()['reason'] == 'active task'
        run(installed, 'finish', checkout, cwd=repo, extra={'WORKTREE_AGENT':'codex', 'WORKTREE_OWNER_ID':owner})

        run(installed,'policy','configure','--global','--max-worktrees','1',cwd=repo)
        run(git,'worktree','add','--no-checkout','-b','first',root/'first',cwd=repo)
        denied = run(git,'worktree','add','--no-checkout','-b','blocked',root/'blocked',cwd=repo,ok=False)
        assert 'refusing add' in denied.stderr and not (root/'blocked').exists()
        run(git,'remote','add','origin','https://github.com/easypost-sandbox/stagehand-fixture.git',cwd=repo)
        settings.write_text('{"recovery_allowed_github_owners": ["easypost-sandbox"]}\n')
        preview = run(home/'.local/bin/stagehand','prune','--json','--wip-push','--accept-recent','--worktree',root/'first',cwd=repo)
        rows = json.loads(preview.stdout)['result']['worktrees']
        assert next(row for row in rows if row['path']==str(root/'first'))['action']=='wip-push'
        legacy_settings = Path(env['XDG_CONFIG_HOME'])/'worktree-manager/config.json'
        legacy_settings.parent.mkdir()
        settings.rename(legacy_settings)
        legacy_settings.write_text('{"archive_cleanup":{"grace_period":"24h"},"recovery_allowed_github_owners":["easypost-sandbox"]}')
        run('make','--no-print-directory','configure','SELECTED_TARGETS=git')
        assert not settings.exists()
        assert json.loads(legacy_settings.read_text())['archive_cleanup'] == {'enabled':True, 'grace_period':'24h'}
        settings.symlink_to(legacy_settings)
        run('make','--no-print-directory','configure','SELECTED_TARGETS=git')
        assert settings.is_symlink()
        settings.unlink()
        legacy_preview = run(installed,'prune','--json','--wip-push','--accept-recent','--worktree',root/'first',cwd=repo)
        assert next(row for row in json.loads(legacy_preview.stdout)['result']['worktrees']
                    if row['path']==str(root/'first'))['action']=='wip-push'
        settings.write_text('{"recovery_allowed_github_owners": []}\n')
        declined = run(home/'.local/bin/stagehand','prune','--json','--wip-push','--accept-recent','--worktree',root/'first',cwd=repo)
        assert 'no approved push remote' in declined.stdout
        installed = home/'.local/bin/stagehand'
        saved = root/'saved-binary'
        installed.rename(saved)
        missing = run(git,'worktree','add','--no-checkout','-b','missing',root/'missing',cwd=repo,ok=False)
        assert 'Stagehand is unavailable' in missing.stderr
        checkout = run(git,'checkout','main',cwd=repo)
        assert 'Stagehand is unavailable' in checkout.stderr
        saved.rename(installed)
        machine.write_text('[tools]\nstagehand = false\n')
        run('make','--no-print-directory','configure','SELECTED_TARGETS=git')
        run(git,'worktree','add','--no-checkout','-b','disabled',root/'disabled',cwd=repo)
        assert settings.read_text()=='{"recovery_allowed_github_owners": []}\n'
        print('Stagehand install, Git hooks, global cap, opt-out and config preservation passed')


if __name__=='__main__':
    main()
