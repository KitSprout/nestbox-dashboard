#!/usr/bin/env python3
"""A made-up computer for tests and for looking at the page: three folders, 60 days of records.

As a program it answers as nestbox does: link it as `nestbox` in a folder of its own, put that folder first on
PATH. `fake.py transcripts <folder>` writes transcripts to go with it. It answers as versions before 0.5.0 do, with
FAKE_SCHEMA=2 as 0.5.0 does, and with FAKE_SCHEMA=3 in a form that nobody knows yet.
"""
import json
import os
import random
import sys
import time
from datetime import datetime, timezone

import schema2

MIN, HOUR, DAY = 60, 3600, 86400
NOW = int(os.environ.get('FAKE_NOW') or time.time())
VERSION = '0.3.0'
SCHEMA = int(os.environ.get('FAKE_SCHEMA') or 1)
ROLLOUT = os.environ.get('FAKE_ROLLOUT') or ''  # of a new Claude Code: canary, rollout or rollback
EXTENSIONS = os.environ.get('FAKE_EXTENSIONS') or 'some'  # or none
ID = '2a40147e'


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def usage():
    reset, out = NOW + 2 * DAY + 5 * HOUR, []
    for t in range(NOW - 60 * DAY, NOW + 1, 10 * MIN):
        week = ((t - reset) % (7 * DAY)) / (7 * DAY)
        five = ((t - reset) % (5 * HOUR)) / (5 * HOUR)
        out.append({'read_at': iso(t), 'login': ID, 'state': 'ok', 'quotas': [
            {'kind': 'session', 'scope': None, 'percent': min(100, int(five * (130 if t // DAY % 3 else 60))), 'resets_at': iso(int(t + (1 - five) * 5 * HOUR))},
            {'kind': 'weekly_all', 'scope': None, 'percent': int(week * 88), 'resets_at': iso(int(t + (1 - week) * 7 * DAY))}]})
    return {'schema': 1, 'records': out[::-1], 'recording': {'on': True, 'interval': '10m'}}


NAMES = ['entry', 'website', 'notes']


def states():
    out = []
    for i, name in enumerate(NAMES):
        marks = [(NOW - 60 * DAY, 'starting', None), (NOW - 60 * DAY + 30, 'online', None)]
        for d in range(55, 0, -9 - i):
            marks += [(NOW - d * DAY, 'unobserved', None), (NOW - d * DAY + 2 * HOUR, 'starting', None), (NOW - d * DAY + 2 * HOUR + 20, 'online', None)]
        if name == 'website':
            marks += [(NOW - 9 * HOUR, 'down', 'unreachable'), (NOW - 8 * HOUR, 'starting', None), (NOW - 8 * HOUR + 20, 'online', None)]
        if name == 'notes':
            marks += [(NOW - 40 * MIN, 'needs_action', 'login_invalid')]
        marks.sort()
        out += [{'folder': name, 'state': s, 'reason': r, 'from': iso(t), 'until': iso(marks[k + 1][0]) if k + 1 < len(marks) else None}
                for k, (t, s, r) in enumerate(marks)]
    return {'states': sorted(out, key=lambda s: s['from'], reverse=True), 'recording': {'on': True}}


def logs():
    out, rnd = [], random.Random(1)
    for t in range(NOW - 30 * DAY, NOW, 9 * MIN):
        name = rnd.choice(NAMES)
        pick = rnd.random()
        if pick < .5:
            out.append((t, 'info', 'online', 'online.heartbeat', 'the session heartbeats are stale', name, {}))
        elif pick < .97:
            out.append((t, 'info', 'sessions', 'sessions.register', 'a session registered', name, {'address': f'home-server/{name}/{rnd.randrange(9)}', 'cid': f'c{t}'}))
        else:
            out.append((t, 'warn', 'core', 'core.request', 'a request was refused', '', {'code': 'caller', 'cid': f'c{t}'}))
    for d, a, b in ((20, '0.2.0', '0.2.1'), (8, '0.2.1', '0.2.2'), (.3, '0.2.2', '0.2.3')):
        out.append((int(NOW - d * DAY), 'info', 'selfupdate', 'selfupdate.warden', 'a new nestbox version runs as the warden', '', {'from': a, 'to': b}))
    for d, v in ((21, '2.1.340'), (12, '2.1.349'), (2, '2.1.353')):
        out.append((int(NOW - d * DAY), 'info', 'claudever', 'claudever.version', 'Claude Code version state', '', {'version': v, 'state': 'active'}))
    return [{'v': 1, 't': iso(t), 'lvl': lvl, 'comp': c, 'op': op, 'msg': m, **({'folder': f} if f else {}), **x} for t, lvl, c, op, m, f, x in sorted(out, key=lambda r: r[0])]


SESSIONS = [(f'{i:08d}-aaaa-bbbb-cccc-000000000000', name, title) for i, (name, title) in enumerate(
    [('website', 'Homepage redesign'), ('notes', 'Weekly report'), ('entry', 'What is online?'), ('website', '<img src=x onerror="document.title=1"> & a very long title that goes on and on until it does not fit in the row any more')]
    + [(NAMES[i % 3], f'Work item {i}') for i in range(40)])]


def message(i, state, age, text, **more):
    sid, name, _ = SESSIONS[i % 3]
    return {'id': f'msg-{i}', 'kind': 'message', 'state': state, 'created_at': iso(NOW - age), 'source': {'type': 'session', 'id': sid, 'address': f'home-server/{name}/1'},
            'target': {'type': 'folder', 'address': 'home-server/website'}, 'body': text, 'text': text[:60], **more}


MESSAGES = [message(0, 'unread', 2 * HOUR, 'The preview is ready. Someone has to choose between the two header photos before I go on.'),
            message(1, 'in_progress', 5 * HOUR, "The report needs last week's visitor numbers.\nPlease send the total and the three most read pages."),
            message(2, 'done', 3 * DAY, 'Is the <b>contact form</b> live?')]


def command(name, kind, brief, args=(), columns=None, disabled='', sessions=None):
    return {'name': name, 'kind': kind, 'brief': brief, 'help': '', 'disabled': disabled, 'flags': [],
            'args': [{'name': a, 'brief': a, 'type': 'text', 'optional': False, 'many': False} for a in args],
            'output': {'format': 'json', 'columns': [{'field': f, 'head': f.upper(), 'as': a} for f, a in columns]} if columns else None,
            'sessions': sessions}


def extensions():
    """Three extensions: one that works, one with a query that fails, one whose manifest cannot be read."""
    if EXTENSIONS == 'none':
        return {'schema': 1, 'extensions': []}
    home = os.path.expanduser('~')
    return {'schema': 1, 'extensions': [
        {'name': 'notes', 'version': '1.0.0', 'state': 'ok', 'reason': '', 'description': 'keep short notes', 'source': f'{home}/git/notes', 'in_place': True,
         'settings': [{'key': 'dir', 'value': f'{home}/notes'}, {'key': 'editor', 'value': ''}],
         'commands': [command('list', 'query', 'list notes', columns=[('name', 'text'), ('size', 'bytes'), ('modified', 'time')]),
                      command('show', 'query', 'show a note', args=['name']),
                      command('add', 'action', 'add a note', args=['text'], sessions={'all': True, 'folders': [], 'by_hand': False})]},
        {'name': 'nas', 'version': '0.4.1', 'state': 'ok', 'reason': '', 'description': 'space and last backup on the NAS',
         'source': 'https://example.com/nestbox-nas', 'in_place': False,
         'settings': [{'key': 'host', 'value': 'nas.local'}, {'key': 'password', 'value': None, 'set': True}],
         'commands': [command('space', 'query', 'free space per share', columns=[('share', 'text'), ('free', 'bytes'), ('took', 'seconds')]),
                      command('last', 'query', 'when each share was last backed up'),
                      command('watch', 'query', 'follow the backup', disabled='needs Nestbox 0.4.0')]},
        {'name': 'weather', 'version': '', 'state': 'problem', 'reason': 'nestbox-extension.json is not valid JSON: line 12', 'description': '',
         'source': f'{home}/git/weather', 'in_place': True, 'settings': [], 'commands': []}]}


def query(words):
    return ' '.join(w for w in words if not w.startswith('-') and w != '0')


def answer(words):
    q = query(words)
    folder = words[words.index('--folder') + 1] if '--folder' in words else ''
    if q.startswith('inbox read'):
        m = next(m for m in MESSAGES if m['id'] == words[2])
        return {**m, 'session_addresses': {SESSIONS[1][0]: 'home-server/notes/1'}, 'history': [{'at': m['created_at'], 'what': 'sent'},
                {'at': iso(NOW - HOUR), 'what': 'done', 'by': SESSIONS[1][0], 'state': 'done', 'note': 'Yes, since Monday.'}]}
    if q.startswith('settings ') and folder:
        mode = {'key': 'entry.permission_mode', 'levels': ['entry'], 'value': 'plan'} if folder == 'entry' else {'key': 'permissions.defaultMode', 'levels': ['user'], 'value': 'acceptEdits'}
        sandbox = {'levels': ['managed'], 'value': 'unknown'} if folder == 'notes' else {'levels': [], 'value': 'false'}
        return {'folder': folder,
                'rows': [mode, {'key': 'sandbox.enabled', **sandbox},
                         {'key': 'model', 'levels': ['shared'], 'value': 'unknown' if folder == 'notes' else 'opus'},
                         {'key': 'permissions.deny', 'levels': ['service'], 'value': '3 rules'}]}
    return {
        'time': {'host': 'home-server', 'now': iso(NOW)},
        'status': {'host': {'name': 'home-server', 'summary': 'needs_action', 'nestbox_version': VERSION, 'claude_code': {'state': 'ok', 'reason': '', 'version': '2.1.353'},
                            'claude_update': {'waiting': ROLLOUT and '2.1.354', 'rollout': ROLLOUT}, 'unread_messages': {'count': 1}},
                   'folders': [{'short': n, 'state': 'needs_action' if n == 'notes' else 'online', 'reason': 'login_invalid' if n == 'notes' else None, 'version': '2.1.353',
                                'pending_version': None, 'last_restart': {'at': iso(NOW - 8 * HOUR), 'reason': 'exited'}, 'memory_mb': 'unknown' if n == 'notes' else 290, 'logs_mb': 3} for n in NAMES]},
        'login': {'logins': [{'state': 'valid', 'expires': {'earlier': iso(NOW + 5 * DAY), 'later': iso(NOW + 8 * DAY)}}]},
        'update': {'claude': {'in_use': '2.1.353', 'waiting': ROLLOUT and '2.1.354', 'rollout': ROLLOUT, 'mode': 'auto', 'last_check_at': iso(NOW - 5 * HOUR), 'last_success_at': iso(NOW - 5 * HOUR), 'last_outcome': 'up_to_date'},
                   'nestbox': {'version': VERSION, 'mode': 'auto', 'switching_to': '0.3.1', 'last_check_at': iso(NOW - 5 * HOUR), 'last_success_at': iso(NOW - 5 * HOUR), 'last_outcome': 'new'}},
        'usage history': usage, 'folders states': states, 'logs': logs,
        'folders history': {'days': [{'day': time.strftime('%Y-%m-%d', time.localtime(NOW)), 'folder': n, 'restarts': 2, 'unplanned_restarts': int(n == 'website'), 'offline_seconds': 3620 if n == 'website' else 0,
                                      'unobserved_seconds': 0, 'versions': ['2.1.349', '2.1.353']} for n in NAMES]},
        'folders': {'folders': [{'short': n, 'path': f'{os.path.expanduser("~")}/{n}', 'state': 'enabled', 'expires': {'at': iso(NOW + 9 * DAY), 'action': 'disable'} if n == 'notes' else None} for n in NAMES]},
        'sessions': {'sessions': [{'id': s, 'title': t, 'folder': n, 'address': f'home-server/{n}/{i}', 'state': 'active' if i < 3 else 'ended'} for i, (s, n, t) in enumerate(SESSIONS)]},
        'events': {'events': [{'id': 'evt-9', 'code': 'login_invalid', 'kind': 'action', 'folder': 'notes', 'what': 'The login of notes is no longer valid.', 'todo': 'Log in again: nestbox login renew', 'needs_user': True, 'state': 'open', 'started_at': iso(NOW - 40 * MIN)},
                              *({'id': f'evt-{n}', 'code': 'disk_low', 'kind': 'action', 'folder': '', 'what': 'Free disk 9.8% (limit 10%).', 'todo': 'Free some space.', 'needs_user': state == 'resolved',
                                 'state': state, 'started_at': iso(NOW - 9 * HOUR), 'ended_at': iso(NOW - 8 * HOUR), **by} for n, state, by in (
                                      (7, 'resolved', {}), (6, 'acknowledged', {'marked_by': f'session {SESSIONS[2][0]} in entry', 'marked_by_address': 'home-server/entry/2'}))),
                              {'id': 'evt-8', 'code': 'folder_recovered', 'kind': 'record', 'folder': 'website', 'what': 'website is online again.', 'todo': '', 'needs_user': False, 'state': '', 'started_at': iso(NOW - 8 * HOUR)}]},
        'changes': {'changes': [{'id': 'chg-1', 'kind': 'setting', 'state': 'pending', 'what': 'website: permission mode: acceptEdits -> plan', 'asked_by': f'tool of session {SESSIONS[0][0]} in website', 'source': 'home-server/website/0', 'created_at': iso(NOW - HOUR), 'expires_at': iso(NOW + 23 * HOUR)},
                                {'id': 'chg-0', 'kind': 'setting', 'state': 'applied', 'what': 'update.restart: now -> idle', 'asked_by': 'terminal (pid 4711)', 'source': 'terminal', 'confirmed_by': 'terminal (pid 4711)', 'created_at': iso(NOW - 2 * DAY), 'applied_at': iso(NOW - 2 * DAY)}]},
        'inbox': {'messages': MESSAGES},
        'extensions': extensions,
        'notes list': {'schema': 1, 'rows': [{'name': 'venue', 'size': 42, 'modified': iso(NOW - 2 * HOUR)}, {'name': 'groceries', 'size': 1229, 'modified': None}]},
        'nas space': {'schema': 1, 'rows': [{'share': 'backup', 'free': 1979120929996, 'took': 1.4}, {'share': 'media', 'free': 687194767360, 'took': None}]},
        'nas last': {'error': {'code': 'extension_failed', 'message': 'nas.local did not answer', 'exit': 3}},
        'backup': {'destination': '/backup', 'last': {'at': iso(NOW - 6 * HOUR), 'result': 'failed', 'message': 'The disk is full.'}},
        'settings': {'folders': [{'folder': n, 'messaging': 'host'} for n in NAMES],
                     'nestbox': [{'key': 'update.restart', 'scope': 'host', 'set': True, 'value': '"idle"'}, {'key': 'update.check_interval', 'scope': 'host', 'set': False, 'value': '"24h"'},
                                 {'key': 'usage.retention', 'scope': 'host', 'set': False, 'value': '"2160h"'}, {'key': 'blacklist.flags', 'scope': 'host', 'set': False, 'value': '[]'},
                                 {'key': 'defaults.subscribe', 'scope': 'host', 'set': True, 'value': '[{ from = "extension:nas" }]'}, {'key': 'defaults.spawn', 'scope': 'host', 'set': False, 'value': ''}]},
        'settings keys': {'schema': 1, 'keys': [{'name': 'update.restart', 'scope': 'host', 'description': 'When a folder restarts for an update: `now` or `idle`.'}, {'name': 'usage.retention', 'scope': 'host', 'description': 'How long readings are kept.'}]},
    }.get(q) or sys.exit(f'fake: {q}?')


def transcripts(folder):
    rnd = random.Random(2)
    for i, (sid, name, title) in enumerate(SESSIONS):
        home = os.path.join(folder, 'projects', '-demo-' + name)
        os.makedirs(home, exist_ok=True)
        start, context = NOW - (i % 4 * 5 * HOUR + HOUR if i < 8 else int(rnd.random() * 29 * DAY)) - HOUR, 20_000
        with open(os.path.join(home, sid + '.jsonl'), 'w') as f:
            f.write(json.dumps({'type': 'ai-title', 'sessionId': sid, 'aiTitle': title}) + '\n')
            for k in range(20 + i * 3):
                made = rnd.randrange(1000, 9000)
                line = {'type': 'assistant', 'sessionId': sid, 'timestamp': iso(start + k * 40), 'cwd': f'{os.path.expanduser("~")}/{name}', 'message': {
                    'id': f'{sid}-{k}', 'model': 'claude-opus-5-5', 'usage': {'input_tokens': 2, 'output_tokens': 400, 'cache_read_input_tokens': context, 'cache_creation_input_tokens': made,
                                                                             'cache_creation': {'ephemeral_1h_input_tokens': made}}}}
                f.write((json.dumps(line) + '\n') * 2)  # one line for each block of a reply, as Claude Code writes them
                context += made


def said(words):
    """What nestbox prints for these words, in the form of SCHEMA."""
    fields = None
    if '--fields' in words:
        at = words.index('--fields')
        fields, words = words[at + 1].split(','), words[:at] + words[at + 2:]
    if SCHEMA == 1 and '--verbose' in words:
        return {'error': {'code': 'bad_arguments', 'message': 'unknown option --verbose', 'exit': 2}}
    got, q = answer(words), query(words)
    got = got() if callable(got) else got
    if isinstance(got, list) or 'error' in got:
        return got
    got = {'schema': 1, **got}
    name = 'settings' if '--folder' in words else ' '.join(q.split()[:2]) if q.startswith('inbox') else q
    if name in ('time', 'notes list', 'nas space'):  # Nestbox did not change these, and passes on the extensions' own
        return got
    if SCHEMA == 1:
        rows = fields and schema2.LISTS[name][0]
        return {**got, rows: [{f: r[f] for f in fields if f in r} for r in got[rows]]} if rows else got
    return {**schema2.answer(name, got, '--verbose' in words, fields), 'schema': SCHEMA}


if __name__ == '__main__':
    if sys.argv[1:2] == ['transcripts']:
        transcripts(sys.argv[2])
    else:
        got = said(sys.argv[1:])
        if isinstance(got, list):
            print('\n'.join(json.dumps(r) for r in got))
        else:
            print(json.dumps(got))
            if 'error' in got:
                sys.exit(got['error'].get('exit', 1))
