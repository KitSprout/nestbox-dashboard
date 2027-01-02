#!/usr/bin/env python3
"""Writes tests/forms.json, the forms of Nestbox's answers that the page reads, and copies samples of them to tests/answers/.

    python3 tests/forms.py <a checkout of KitSprout/nestbox>

The fields are those of its docs/json.md; the numbers and the samples are its go/internal/app/testdata/answers/.
"""
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# Each query, with the samples of its answer; the first one has the form's number.
QUERIES = {
    'time': ['time'], 'status': ['status', 'status.verbose'], 'login': ['login', 'login.verbose'], 'version': ['version'],
    'usage history': ['usage-history', 'usage-history.verbose'], 'folders states': ['folders-states'], 'folders history': ['folders-history'],
    'folders': ['folders'], 'sessions': ['sessions', 'sessions.verbose'], 'events': ['events', 'events.verbose'], 'changes': ['changes'],
    'inbox': ['inbox', 'inbox.verbose'], 'inbox read': ['inbox-read', 'inbox-read.verbose'], 'backup': ['backup'],
    'settings': ['settings', 'settings.verbose', 'settings-one'], 'settings keys': [], 'extensions': ['extensions', 'extensions.verbose'],
}
NUMBER = {'settings keys': 3}  # has no sample


def fields(text, name):
    """A query's fields by their paths, as docs/json.md has them: whether each is given only with --verbose, and whether it may be null."""
    part = re.split(r'^## ', text.split(f'\n## `nestbox {name} --json`\n')[1], maxsplit=1, flags=re.M)[0]
    found = re.findall(r'^\| `([^`]+)` \| ([^|]+) \| ([^|]+) \|', part, re.M)
    return {path.replace('[]', ''): {'verbose': given.strip() != 'by default', 'null': 'null' in kind, 'list': kind.startswith('list'), 'free': 'any' in kind or 'object of' in kind}
            for path, kind, given in found}


def main(nestbox):
    with open(os.path.join(nestbox, 'docs', 'json.md'), encoding='utf-8') as f:
        text = f.read()
    samples, forms = os.path.join(nestbox, 'go', 'internal', 'app', 'testdata', 'answers'), {}
    for name, files in QUERIES.items():
        for file in files:
            shutil.copyfile(os.path.join(samples, file + '.json'), os.path.join(HERE, 'answers', file + '.json'))
        number = NUMBER.get(name)
        if files:
            with open(os.path.join(HERE, 'answers', files[0] + '.json'), encoding='utf-8') as f:
                number = json.load(f)['schema']
        forms[name] = {'schema': number, 'fields': fields(text, name)}
    with open(os.path.join(HERE, 'forms.json'), 'w') as f:
        f.write('{\n' + ',\n'.join(
            f' {json.dumps(name)}: {{"schema": {form["schema"]}, "fields": {{\n' + ',\n'.join(f'  {json.dumps(p)}: {json.dumps({k: True for k, v in about.items() if v})}' for p, about in form['fields'].items()) + '\n }}'
            for name, form in forms.items()) + '\n}\n')


if __name__ == '__main__':
    main(sys.argv[1])
