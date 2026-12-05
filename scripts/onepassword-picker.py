#!/usr/bin/env python3
"""Select 1Password items by list metadata; read item fields after acceptance."""

import json
import subprocess
import sys
from pathlib import Path

from preview_style import cell_width, pack_fields, pad_cells, painter, safe


BIN = Path(__file__).resolve().parents[1] / 'bin'


def metadata(item):
    vault = item.get('vault') or {}
    category = (item.get('category') or '').replace('_', ' ').capitalize()
    category = {'Api credential': 'API credential', 'Ssh key': 'SSH key'}.get(category, category)
    return {
        'id': item['id'],
        'title': item.get('title') or '(untitled)',
        'vault': vault.get('name') or vault.get('id') or '—',
        'vault_id': vault.get('id', ''),
        'category': category or '—',
        'tags': item.get('tags') or [],
        'updated': item.get('updated_at') or '',
    }


def preview(item):
    paint = painter()

    def field(label, value):
        return paint(label + ' ', 'text.muted') + paint(value)

    print(pack_fields(paint(item['title'], 'heading', bold=True),
                      field('Vault', item['vault']), field('Category', item['category'])))
    details = []
    if item['tags']:
        details.append(field('Tags', ', '.join(item['tags'])))
    if item['updated']:
        updated = item['updated'].replace('T', ' ', 1)
        if updated.endswith('Z'):
            updated = updated[:-1] + ' UTC'
        details.append(field('Updated', updated))
    details.append(field('Item ID', item['id']))
    print(pack_fields(*details))


def candidates(items):
    rows = [(safe(item['title']), safe(item['vault']), safe(item['category'])) for item in items]
    title_width = min(32, max(4, max(cell_width(title) for title, _, _ in rows)))
    vault_width = min(20, max(5, max(cell_width(vault) for _, vault, _ in rows)))

    def row(title, vault, category):
        return f'{pad_cells(title, title_width)}  {pad_cells(vault, vault_width)}  {category}'

    yield row('ITEM', 'VAULT', 'CATEGORY')
    for values, item in zip(rows, items):
        # JSON escapes field separators. fzf will quote this argument for its shell.
        yield row(*values) + '\t' + json.dumps(item, ensure_ascii=True, separators=(',', ':'))


def pick(mode, window):
    listed = subprocess.run(['op', 'item', 'list', '--format=json'], stdout=subprocess.PIPE)
    if listed.returncode:
        return listed.returncode

    items = [metadata(item) for item in json.loads(listed.stdout)]
    if not items:
        print('No 1Password items available.', file=sys.stderr)
        return 0
    # Resolve selections against the original list and scope each fetch to its vault.
    references = {(item['id'], item['vault_id']) for item in items}
    prompt = 'Show items > ' if mode == 'items' else 'Print passwords > '
    result = subprocess.run(
        [BIN / 'dotfiles-fzf', '--fit-preview=metadata', '--multi', '--reverse', '--height=~85%',
         '--delimiter=\t', '--with-nth=1', '--header-lines=1', '--prompt', prompt,
         '--preview-window', window,
         '--preview', '"$HOME/.files/bin/dotfiles-preview" item -- {2}'],
        input=('\n'.join(candidates(items)) + '\n').encode(), stdout=subprocess.PIPE,
    )
    if result.returncode:
        return result.returncode
    status = 0
    for selected in result.stdout.decode().splitlines():
        _, _, record = selected.partition('\t')
        item = json.loads(record)
        item_id, vault_id = item['id'], item['vault_id']
        if (item_id, vault_id) not in references:
            raise ValueError('selected item is absent from the list')
        command = ['op', 'item', 'get']
        if vault_id:
            command.extend(['--vault', vault_id])
        if mode == 'items':
            read = subprocess.run([*command, '--', item_id])
        else:
            read = subprocess.run([*command, '--format=json', '--', item_id], stdout=subprocess.PIPE)
            if not read.returncode:
                for field in json.loads(read.stdout).get('fields') or []:
                    if field.get('id') == 'password' and field.get('value') is not None:
                        print(field['value'])
        if read.returncode:
            status = read.returncode
    return status


def main():
    if len(sys.argv) == 3 and sys.argv[1] == 'preview':
        preview(json.loads(sys.argv[2]))
        return 0
    if len(sys.argv) == 3 and sys.argv[1] in ('items', 'password'):
        return pick(sys.argv[1], sys.argv[2])
    print('usage: onepassword-picker.py {items,password} WINDOW | preview METADATA', file=sys.stderr)
    return 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f'1Password picker: {error}')
