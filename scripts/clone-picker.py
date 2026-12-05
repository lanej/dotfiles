#!/usr/bin/env python3
"""Select repositories by identity and purpose, and clone the accepted identities."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from preview_style import pack_fields, painter, safe

GH_FIELDS = 'fullName,description,language,defaultBranch,pushedAt,visibility,isArchived,isFork,isDisabled'
PREVIEW = '"$HOME/.files/bin/dotfiles-preview" repository'
SEARCH = 'python3 "$HOME/.files/scripts/clone-picker.py" list github -- {q}'


def output(args):
    return subprocess.check_output(args, text=True, errors='replace')


def valid_name(provider, name):
    if not isinstance(name, str):
        return False
    if provider == 'phab':
        return re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', name) is not None
    return (re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*/[A-Za-z0-9._-]+', name) is not None
            and name.rsplit('/', 1)[1] not in ('.', '..'))


def repositories(provider, query):
    if provider == 'github':
        if not query.strip():
            return
        args = ['gh', 'search', 'repos', '--limit', '100', '--json', GH_FIELDS, '--', query]
        for item in json.loads(output(args)):
            yield dict(name=item['fullName'], description=item.get('description'),
                       language=item.get('language'), branch=item.get('defaultBranch'),
                       visibility=item.get('visibility'), pushed=(item.get('pushedAt') or '')[:10],
                       archived=item.get('isArchived'), fork=item.get('isFork'), disabled=item.get('isDisabled'))
    else:
        for line in output(['phab', 'repository', 'search', '--output', 'jsonl']).splitlines():
            if not line.strip():
                continue
            fields = json.loads(line).get('fields') or {}
            description = fields.get('description')
            if isinstance(description, dict):
                description = description.get('raw')
            yield dict(name=fields.get('shortName'), title=fields.get('name'), description=description,
                       status=fields.get('status'), branch=fields.get('defaultBranch'),
                       callsign=fields.get('callsign'), vcs=fields.get('vcs'))


def candidates(provider, query):
    items = [item for item in repositories(provider, query) if valid_name(provider, item['name'])]
    column = 'language' if provider == 'github' else 'status'
    widths = [min(limit, max([len(label)] + [len(item.get(key) or '') for item in items]))
              for key, label, limit in [('name', 'REPOSITORY', 36), (column, column.upper(), 14)]]

    def display(name, value, description):
        return f'{name:<{widths[0]}}  {value:<{widths[1]}}  {description}'.rstrip()

    rows = [display('REPOSITORY', column.upper(), 'DESCRIPTION')]
    for item in items:
        description = item.get('description') or item.get('title') or ''
        row = display(item['name'], safe(item.get(column) or '—'), safe(' '.join(description.split())))
        rows.append('\t'.join((row, item['name'], json.dumps(item, separators=(',', ':')))))
    return '\n'.join(rows) + '\n'


def readme(provider, name):
    if provider == 'github':
        return output(['gh', 'api', '-H', 'Accept: application/vnd.github.raw+json', f'repos/{name}/readme'])
    for file in ('README.md', 'readme.md'):
        result = subprocess.run(['phab', 'file', 'get', '-r', name, file], capture_output=True,
                                text=True, errors='replace')
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout
    return ''


def preview(provider, item, show_readme):
    name = item['name']
    if not valid_name(provider, name):
        raise ValueError('invalid repository identifier')
    paint = painter()
    heading = paint(name, 'heading', bold=True)
    title = item.get('title')
    if title and title != name:
        heading += '  ' + paint(' '.join(title.split()), 'text.muted')
    if show_readme:
        print(pack_fields(heading, paint('README', 'text.muted')), flush=True)
        try:
            body = readme(provider, name)
        except subprocess.CalledProcessError:
            body = ''
        if body:
            source = '\n'.join(safe(line) for line in body.split('\n'))
            subprocess.run([str(Path(__file__).resolve().parents[1] / 'bin/dotfiles-preview'),
                            'source', '--language', 'markdown'], input=source, text=True, check=True)
        else:
            print(paint('README unavailable.', 'text.muted'))
        return

    target = Path.home() / 'src' / name.rsplit('/', 1)[-1]
    destination = paint('Clone to ', 'text.muted') + paint('~/src/' + target.name)
    if os.path.lexists(target):
        destination += paint('  (already exists)', 'status.warning')
    flags = []
    for key in ('archived', 'disabled', 'fork'):
        if item.get(key):
            flags.append(paint(key.capitalize(), 'text.muted' if key == 'fork' else 'status.warning'))
    print(pack_fields(heading, destination, *flags))
    description = item.get('description')
    if description and description not in (name, title):
        print(paint(' '.join(description.split())))
    fields = [('Branch', 'branch'), ('Language', 'language'), ('Last push', 'pushed'),
              ('Visibility', 'visibility'), ('Status', 'status'), ('VCS', 'vcs'), ('Callsign', 'callsign')]
    facts = [paint(label + ' ', 'text.muted') + paint(item[key])
             for label, key in fields if item.get(key)]
    if facts:
        print(pack_fields(*facts))


def pick(provider, window, query):
    label = 'GitHub' if provider == 'github' else 'Phabricator'
    listing = candidates(provider, query)
    # Keep room for six results on an empty GitHub search. Adaptive height freezes at startup.
    height = '13' if provider == 'github' and listing.count('\n') < 7 else '~85%'
    command = ['dotfiles-fzf', '--fit-preview=metadata', '--reverse', '--multi', '--height', height,
               '--delimiter=\t', '--with-nth=1', '--header-lines=1', '--prompt', f'Clone {label} repositories > ',
               '--preview-window', window, '--preview', f'{PREVIEW} {provider} -- {{3}}',
               '--bind', f'alt-r:preview({PREVIEW} {provider} --readme -- {{3}})']
    if provider == 'github':
        reload_action = f'reload({SEARCH})+clear-query'
        # The transform emits a fresh fzf action. Expand its query at reload time.
        emit_reload = "printf '%s' '" + reload_action.replace('{q}', r'\{q}') + "'"
        command += ['--bind', 'ctrl-r:' + reload_action,
                    '--bind', 'enter:transform:if [ "$FZF_MATCH_COUNT" = 0 ] && [ "$FZF_SELECT_COUNT" = 0 ] '
                    f'&& [ -n {{q}} ]; then {emit_reload}; else printf accept; fi']
    selected = subprocess.run(command, input=listing, stdout=subprocess.PIPE, text=True)
    if selected.returncode:
        return selected.returncode
    status = 0
    for row in selected.stdout.splitlines():
        _, name, _ = row.split('\t', 2)
        if not valid_name(provider, name):
            raise ValueError('invalid repository identifier')
        target = str(Path.home() / 'src' / name.rsplit('/', 1)[-1])
        if provider == 'github':
            args = ['gh', 'repo', 'clone', name, target]
        else:
            try:
                uri = output(['phab', 'repository', 'uri', name]).strip()
            except subprocess.CalledProcessError as error:
                status = error.returncode
                continue
            args = ['git', 'clone', '--', uri, target]
        result = subprocess.run(args)
        if result.returncode:
            status = result.returncode
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for kind in ('pick', 'list', 'preview'):
        sub = commands.add_parser(kind)
        sub.add_argument('provider', choices=('github', 'phab'))
        if kind == 'preview':
            sub.add_argument('--readme', action='store_true')
            sub.add_argument('record')
        else:
            if kind == 'pick':
                sub.add_argument('window')
            sub.add_argument('query', nargs='?', default='')
    args = parser.parse_args()
    if args.command == 'list':
        sys.stdout.write(candidates(args.provider, args.query))
    elif args.command == 'preview':
        preview(args.provider, json.loads(args.record), args.readme)
    else:
        return pick(args.provider, args.window, args.query)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except (OSError, ValueError) as error:
        sys.exit(str(error))
