#!/usr/bin/env python3
"""A made-up computer for tests and for looking at the page: three folders, 60 days of records.

As a program it answers as nestbox does: link it as `nestbox` in a folder of its own, put that folder first on
PATH. `fake.py transcripts <folder>` writes transcripts to go with it. Its answers have the forms of forms.json: a field
that is not named or asked for is not given, and one that the form does not have is an error, as with Nestbox.
"""
import hashlib
import json
import os
import random
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.realpath(__file__))
MIN, HOUR, DAY = 60, 3600, 86400
NOW = int(os.environ.get('FAKE_NOW') or time.time())
VERSION = '0.5.0'
SCHEMA = os.environ.get('FAKE_SCHEMA')  # a number that every answer has in place of its own
UPDATE = os.environ.get('FAKE_UPDATE') or ''  # canary, idle, rollback, waiting, held, check_failed, new, unchecked or off
EXTENSIONS = os.environ.get('FAKE_EXTENSIONS') or 'some'  # or none
REPORT = os.environ.get('FAKE_REPORT') != 'off'  # whether the extension nas is given the report
LOGIN = os.environ.get('FAKE_LOGIN') or 'mine'  # or other, the account of one session, or none
OWNERS = {'mine': '11111111-1111-4111-8111-111111111111', 'other': '22222222-2222-4222-8222-222222222222'}
ACCOUNTS = {name: hashlib.sha256(owner.encode()).hexdigest()[:8] for name, owner in OWNERS.items()}
with open(os.path.join(HERE, 'forms.json')) as f:
    FORMS = json.load(f)


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def usage():
    reset, out = NOW + 2 * DAY + 5 * HOUR, []
    for t in range(NOW - 60 * DAY, NOW + 1, 10 * MIN):
        week = ((t - reset) % (7 * DAY)) / (7 * DAY)
        five = ((t - reset) % (5 * HOUR)) / (5 * HOUR)
        out.append({'read_at': iso(t), 'login': 'default', 'account': ACCOUNTS['mine'], 'state': 'ok', 'quotas': [
            {'kind': 'session', 'percent': min(100, int(five * (130 if t // DAY % 3 else 60))), 'resets_at': iso(int(t + (1 - five) * 5 * HOUR))},
            {'kind': 'weekly_all', 'percent': int(week * 88), 'resets_at': iso(int(t + (1 - week) * 7 * DAY))}]})
    return {'rows': out[::-1], 'recording': {'on': True, 'interval': '10m'}}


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
        out += [{'folder': name, 'state': s, 'reason': r, 'since': iso(t), 'until': iso(marks[k + 1][0]) if k + 1 < len(marks) else None}
                for k, (t, s, r) in enumerate(marks)]
    return {'rows': sorted(out, key=lambda s: s['since'], reverse=True), 'recording': {'on': True}}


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
    # Before 0.5.0 the operations of an update had other names.
    for d, a, b, op in ((20, '0.4.0', '0.4.1', 'selfupdate.warden'), (.3, '0.4.1', '0.5.0', 'nestbox.warden')):
        out.append((int(NOW - d * DAY), 'info', 'versions', op, 'a new nestbox version runs as the warden', '', {'from': a, 'to': b}))
    for d, v, op, state in ((21, '2.1.340', 'claudever.version', 'active'), (12, '2.1.349', 'claudever.version', 'active'), (2, '2.1.353', 'claude.version', 'in_use')):
        out.append((int(NOW - d * DAY), 'info', 'versions', op, 'Claude Code version state', '', {'version': v, 'state': state}))
    return [{'v': 1, 't': iso(t), 'lvl': lvl, 'comp': c, 'op': op, 'msg': m, **({'folder': f} if f else {}), **x} for t, lvl, c, op, m, f, x in sorted(out, key=lambda r: r[0])]


SESSIONS = [(f'{i:08d}-aaaa-bbbb-cccc-000000000000', name, title) for i, (name, title) in enumerate(
    [('website', 'Homepage redesign'), ('notes', 'Weekly report'), ('entry', 'What is online?'), ('website', '<img src=x onerror="document.title=1"> & a very long title that goes on and on until it does not fit in the row any more')]
    + [(NAMES[i % 3], f'Work item {i}') for i in range(40)])]
OTHERS = 5  # the session of the other account


def owner(i):
    return 'other' if i == OTHERS else 'mine'


def message(i, state, age, text, writer='website/1', **more):
    title = {'website/1': 'Homepage redesign', 'notes/1': 'Weekly report', 'entry/2': 'What is online?'}.get(writer)
    return {'id': f'msg-{i}', 'kind': 'message', 'state': state, 'created_at': iso(NOW - age), 'from': f'home-server/{writer}' if '/' in writer else writer, 'from_title': title,
            'to': 'home-server/website', 'title': None, 'excerpt': ' '.join(text.split())[:60] + ('...' if len(text) > 60 else ''), 'text': text, 'looked': [], 'replies': [], **more}


MESSAGES = [
    message(0, 'unclaimed', 2 * HOUR, 'The preview is ready. Someone has to choose between the two header photos before I go on.',
            unclaimed={'reason': 'put_off', 'session': 'home-server/website/3', 'since': iso(NOW - HOUR)}, session='home-server/website/3', title='Header photos'),
    message(1, 'unread', 5 * HOUR, "The report needs last week's visitor numbers.\nPlease send the total and the three most read pages.", 'notes/1',
            session='home-server/website/1', next={'action': 'scheduled', 'at': iso(NOW + HOUR)}),
    message(2, 'answered', 3 * DAY, 'Is the <b>contact form</b> live?', 'entry/2', session='home-server/website/1', looked=[{'session': 'home-server/website/3', 'at': iso(NOW - 3 * DAY + 5 * MIN)}],
            replies=[{'id': 'msg-3', 'from': 'home-server/website/1', 'created_at': iso(NOW - 3 * DAY + HOUR), 'excerpt': 'Yes, since Monday.'}]),
    message(4, 'failed', DAY, 'The backup is done.', 'notes/1', to='extension:nas', why='nas.local did not answer'),
    message(5, 'failed', 4 * DAY, '', 'nestbox', kind='state', to='extension:nas', why='nas.local did not answer')]


def command(name, kind, brief, args=(), columns=None, disabled=None):
    return {'name': name, 'kind': kind, 'brief': brief, 'disabled': disabled, 'flags': [],
            'args': [{'name': a, 'brief': a, 'type': 'text', 'choices': [], 'optional': False, 'many': False} for a in args],
            'output': {'format': 'json', 'columns': [{'field': f, 'head': f.upper(), 'as': a} for f, a in columns]} if columns else None}


def extensions():
    """Three extensions: one that works, one with a query that fails and a background service, one whose manifest cannot be read."""
    if EXTENSIONS == 'none':
        return {'rows': []}
    home = os.path.expanduser('~')
    return {'rows': [
        {'name': 'notes', 'version': '1.0.0', 'state': 'ok', 'description': 'keep short notes', 'source': f'{home}/git/notes', 'in_place': True,
         'choices': {'settings': {'dir': f'{home}/notes', 'editor': None}, 'sessions': {'add': {'all': True}, 'drop': {'all': False, 'folders': ['notes', 'website']}, 'empty': {'all': False, 'folders': []}}},
         'commands': [command('list', 'query', 'list notes', columns=[('name', 'text'), ('size', 'bytes'), ('modified', 'time')]),
                      command('show', 'query', 'show a note', args=['name']),
                      command('add', 'action', 'add a note', args=['text']), command('drop', 'action', 'drop a note', args=['name']), command('empty', 'action', 'drop every note')]},
        {'name': 'nas', 'version': '0.4.1', 'state': 'ok', 'description': 'space and last backup on the NAS',
         'source': 'https://example.com/nestbox-nas', 'in_place': False,
         'choices': {'settings': {'host': 'nas.local', 'port': 5000, 'password': {'set': True}}, 'report': {'on': REPORT, 'every': '1h'}},
         'service': {'state': 'running', 'since': iso(NOW - DAY), 'restarts': 0}, 'health': {'state': 'ok', 'message': 'connected to nas.local', 'at': iso(NOW - HOUR)},
         'page': {'url': 'http://nas.local:5000/'}, 'messages': {'send': 'when a disk is nearly full'}, 'report': {'last_at': iso(NOW - HOUR)},
         'commands': [command('space', 'query', 'free space per share', columns=[('share', 'text'), ('free', 'bytes'), ('took', 'seconds')]),
                      command('last', 'query', 'when each share was last backed up'),
                      command('watch', 'query', 'follow the backup', disabled='needs Nestbox 0.6.0')]},
        {'name': 'weather', 'state': 'problem', 'reason': 'nestbox-extension.json is not valid JSON: line 12',
         'source': f'{home}/git/weather', 'in_place': True, 'commands': []}]}


def version():
    checked = {'mode': 'auto', 'last_check_at': iso(NOW - 5 * HOUR), 'outcome': 'up_to_date'}
    nestbox = {**checked, 'version': VERSION, 'updated_by': 'nestbox', 'folders_on_other_version': [], 'last_switch': {'from': '0.4.1', 'to': VERSION, 'at': iso(int(NOW - .3 * DAY)), 'outcome': 'done', 'notes': []}}
    claude = {**checked, 'version': '2.1.353', 'state': 'ok', 'channel': 'latest', 'missing': []}
    switch = {'to': '2.1.354', 'since': iso(NOW - 5 * MIN), 'folders': []}
    if UPDATE in ('canary', 'rollback'):
        claude.update(outcome='switching', available='2.1.354', switch={**switch, 'stage': UPDATE, 'ends_at': iso(NOW + 5 * MIN) if UPDATE == 'canary' else None})
    if UPDATE == 'idle':
        claude.update(outcome='switching', available='2.1.354', switch={**switch, 'stage': 'rollout', 'waiting_for': 'idle', 'folders': ['notes', 'website']})
    if UPDATE == 'waiting':
        nestbox.update(outcome='waiting', reason='conversion', available='0.6.0')
    if UPDATE == 'held':
        claude.update(outcome='held', reason='no_hook_signal', available='2.1.354')
    if UPDATE == 'check_failed':
        claude.update(outcome='check_failed', reason='check_failed', check_failed_since=iso(NOW - 2 * DAY))
    if UPDATE == 'new':
        nestbox.update(outcome='new_version', available='0.6.0')
    if UPDATE == 'unchecked':
        nestbox.update(outcome='not_checked', last_check_at=None), claude.update(outcome='not_checked', last_check_at=None)
    if UPDATE == 'off':
        nestbox.update(mode='off')
    return {'version': VERSION, 'words': [], 'nestbox': nestbox, 'claude_code': claude}


def login():
    valid = {'state': 'valid', 'account': ACCOUNTS.get(LOGIN), 'email': 'you@example.com', 'expires': {'earlier': iso(NOW + 5 * DAY), 'later': iso(NOW + 8 * DAY)}}
    return {'rows': [valid if LOGIN != 'none' else {'state': 'invalid', 'expires': {}}]}


EVENTS = [
    {'id': 'evt-9', 'code': 'login_invalid', 'kind': 'action', 'folder': 'notes', 'what': 'The login of notes is no longer valid.', 'todo': 'Log in again: nestbox login renew', 'state': 'open', 'created_at': iso(NOW - 40 * MIN)},
    *({'id': f'evt-{n}', 'code': 'disk_low', 'kind': 'action', 'what': 'Free disk 9.8% (limit 10%).', 'todo': 'Free some space.', 'state': state, 'created_at': iso(NOW - 9 * HOUR), 'closed_at': iso(NOW - 8 * HOUR), **by}
      for n, state, by in ((7, 'closed', {}), (6, 'acknowledged', {'marked_by': 'home-server/entry/2'}))),
    {'id': 'evt-8', 'code': 'folder_recovered', 'kind': 'record', 'folder': 'website', 'what': 'website is online again.', 'state': 'record', 'created_at': iso(NOW - 8 * HOUR)}]


def settings():
    rows = [('host_name', None, 'home-server', 'default'), ('update.restart', None, 'idle', 'host'), ('plugin.by_hand', None, 'on', 'user'), ('autostart', None, 'on', None),
            ('update.check_interval', '-v', '1d', 'default'), ('usage.retention', '-v', '90d', 'default'), ('blacklist.flags', '-v', [], 'default'),
            ('defaults.deliver', None, [{'from': 'extension:nas', 'way': 'next_turn'}], 'host'), ('defaults.spawn', '-v', None, 'default')]
    return {'nestbox': [{'key': k, 'value': v, 'level': level} for k, only, v, level in rows if not only or '--verbose' in sys.argv],
            'folders': [{'folder': n, 'messaging': 'host'} for n in NAMES], 'no_effect': [], 'warnings': []}


def folder_settings(folder):
    mode = {'key': 'entry.permission_mode', 'levels': ['entry'], 'value': 'plan'} if folder == 'entry' else {'key': 'permissions.defaultMode', 'levels': ['user'], 'value': 'acceptEdits'}
    unread = {'value': None, 'not_read': ['value']}
    return {'folder': folder, 'claude_code': {'claude_version': '2.1.353', 'path': '', 'rows': [
        mode, {'key': 'sandbox.enabled', **({'levels': ['managed'], **unread} if folder == 'notes' else {'levels': [], 'value': False})},
        {'key': 'model', 'levels': ['shared'], **(unread if folder == 'notes' else {'value': 'opus'})},
        {'key': 'permissions.deny', 'levels': ['service'], 'count': 3}]}}


ANSWERS = {
    'time': lambda: {'now': iso(NOW), 'time_zone': 'UTC'},
    'status': lambda: {
        'summary': 'needs_action', 'nestbox': {'version': VERSION}, 'claude_code': {'state': 'ok', 'version': '2.1.353'}, 'inbox': {'unclaimed': 1, 'failed': 2, 'unread': 2},
        'folders': [{'folder': n, 'state': 'needs_action' if n == 'notes' else 'online', 'reason': 'login_invalid' if n == 'notes' else None, 'claude_version': '2.1.353',
                     'pending_version': '2.1.354' if UPDATE == 'idle' and n != 'entry' else None, 'last_restart': {'at': iso(NOW - 8 * HOUR), 'reason': 'exited'}, 'logs_mb': 3,
                     **({'not_read': ['memory_mb']} if n == 'notes' else {'memory_mb': 290})} for n in NAMES]},
    'login': login, 'version': version, 'usage history': usage, 'folders states': states, 'logs': logs,
    'folders history': lambda: {'rows': [{'day': time.strftime('%Y-%m-%d', time.localtime(NOW)), 'folder': n, 'restarts': 2, 'unplanned_restarts': int(n == 'website'), 'offline_seconds': 3620 if n == 'website' else 0,
                                          'unobserved_seconds': 0, 'versions': ['2.1.349', '2.1.353']} for n in NAMES], 'recording': {'on': True}},
    'folders': lambda: {'rows': [{'folder': n, 'path': f'{os.path.expanduser("~")}/{n}', 'enabled': True, 'expires': {'at': iso(NOW + 9 * DAY), 'action': 'disable'} if n == 'notes' else None} for n in NAMES]},
    'sessions': lambda: {'of_other_accounts': 1, 'rows': [{'id': s, 'title': t, 'folder': n, 'address': f'home-server/{n}/{i}', 'kind': 'service', 'state': 'active' if i < 3 else 'ended', 'started_at': iso(NOW - i * HOUR)}
                                                          for i, (s, n, t) in enumerate(SESSIONS) if LOGIN == 'none' or owner(i) == LOGIN]},
    'events': lambda: {'rows': EVENTS},
    'changes': lambda: {'rows': [
        {'id': 'chg-1', 'kind': 'setting', 'state': 'pending', 'what': 'folder.permission_mode: acceptEdits -> plan', 'folder': 'website', 'asked_by': 'home-server/entry/2', 'created_at': iso(NOW - HOUR), 'expires_at': iso(NOW + 23 * HOUR)},
        {'id': 'chg-0', 'kind': 'setting', 'state': 'applied', 'what': 'update.restart: now -> idle', 'asked_by': 'terminal', 'confirmed_by': 'terminal', 'created_at': iso(NOW - 2 * DAY), 'applied_at': iso(NOW - 2 * DAY)}]},
    'inbox': lambda: {'rows': [{k: v for k, v in m.items() if k not in ('text', 'replies', 'why')} for m in MESSAGES]},
    'extensions': extensions,
    'backup': lambda: {'destination': '/backup', 'last': {'at': iso(NOW - 6 * HOUR), 'result': 'failed', 'what': 'The disk is full.'}},
    'settings': settings,
    'settings keys': lambda: {'rows': [{'key': 'update.restart', 'scope': 'host', 'what': 'When a folder restarts for an update: `now` or `idle`.'}, {'key': 'usage.retention', 'scope': 'host', 'what': 'How long readings are kept.'}]},
}
# What the extensions' own queries answer, whose form is theirs.
OWN = {
    'notes list': {'schema': 1, 'rows': [{'name': 'venue', 'size': 42, 'modified': iso(NOW - 2 * HOUR)}, {'name': 'groceries', 'size': 1229, 'modified': None}]},
    'nas space': {'schema': 1, 'rows': [{'share': 'backup', 'free': 1979120929996, 'took': 1.4}, {'share': 'media', 'free': 687194767360, 'took': None}]},
    'nas last': {'error': {'code': 'extension_failed', 'message': 'nas.local did not answer', 'exit': 3}},
}
ALWAYS = ('schema', 'host', 'total', 'truncated')  # these and every not_read are given whatever --fields names


def laid(name, value, verbose, chosen):
    """The answer in its form: what the made-up one leaves out is null, empty or 0, and only the fields asked for are given."""
    form = FORMS[name]['fields']

    def children(at):
        return [p for p in form if p.startswith(at + '.' if at else '') and '.' not in p[len(at) + 1 if at else 0:]]

    def given(path, whole, inside):
        if chosen is None or whole:
            return not form[path].get('verbose') or verbose or inside
        return path in chosen or any(c.startswith(path + '.') for c in chosen) or path.endswith('not_read') or path in ALWAYS

    def an_object(o, at, whole, inside):
        unknown = [k for k in o if (at + '.' if at else '') + k not in form]
        assert not unknown, f'{name}: {at} has no {unknown}'
        out = {}
        for path in children(at):
            if given(path, whole, inside):
                key = path.rsplit('.', 1)[-1]
                out[key] = a_value(o.get(key), path, whole or bool(chosen) and path in chosen, inside or form[path].get('verbose'))
        if 'not_read' in out:
            out['not_read'] = [k for k in out['not_read'] or [] if k in out]
        return out

    def a_value(v, path, whole, inside):
        about, inner = form[path], children(path)
        if about.get('free') or not inner:
            return ([] if about.get('list') and not about.get('null') else None) if v is None else v
        if isinstance(v, list) or about.get('list'):
            return None if v is None and about.get('null') else [an_object(x, path, whole, inside) for x in v or []]
        return None if v is None and about.get('null') else an_object(v or {}, path, whole, inside)

    return an_object(value, '', False, False)


def said(words):
    """What nestbox prints for these words."""
    chosen, plain, words = None, [], list(words)
    verbose = '--verbose' in words
    folder = words[words.index('--folder') + 1] if '--folder' in words else None
    while words:
        w = words.pop(0)
        if w == '--fields':
            chosen = words.pop(0).split(',')
        elif w in ('--limit', '--folder'):
            words.pop(0)
        elif not w.startswith('--'):
            plain.append(w)
    name = ' '.join(plain)
    if name in OWN:
        return OWN[name]
    if name.startswith('inbox read '):
        name, value = 'inbox read', next(m for m in MESSAGES if m['id'] == plain[2])
    elif folder:
        value = folder_settings(folder)
    elif name in ANSWERS:
        value = ANSWERS[name]()
    else:
        return {'error': {'code': 'bad_arguments', 'message': f'fake: {name}?', 'exit': 2}}
    if name == 'logs':
        return value
    form, paths = FORMS[name]['fields'], []
    for field in chosen or []:
        paths.append('rows.' + field if 'rows.' + field in form else field)
        if paths[-1] not in form:
            return {'error': {'code': 'bad_arguments', 'message': f'--fields: the answer has no "{field}"', 'exit': 2}}
    rows = value.get('rows')
    value = {'schema': int(SCHEMA or FORMS[name]['schema']), 'host': 'home-server', **({'total': len(rows), 'truncated': False} if 'total' in form else {}), **value}
    return laid(name, value, verbose, paths if chosen else None)


def transcripts(folder):
    rnd = random.Random(2)
    for i, (sid, name, title) in enumerate(SESSIONS):
        home = os.path.join(folder, 'projects', '-demo-' + name)
        os.makedirs(home, exist_ok=True)
        start, context = NOW - (i % 4 * 5 * HOUR + HOUR if i < 8 else int(rnd.random() * 29 * DAY)) - HOUR, 20_000
        with open(os.path.join(home, sid + '.jsonl'), 'w') as f:
            f.write(json.dumps({'type': 'ai-title', 'sessionId': sid, 'aiTitle': title}) + '\n')
            if i != 7:  # one that does not say whose it is
                f.write(json.dumps({'type': 'session-owner', 'sessionId': sid, 'organizationUuid': OWNERS[owner(i)], 'accountUuid': OWNERS[owner(i)]}) + '\n')
            for k in range(20 + i * 3):
                made = rnd.randrange(1000, 9000)
                line = {'type': 'assistant', 'sessionId': sid, 'timestamp': iso(start + k * 40), 'cwd': f'{os.path.expanduser("~")}/{name}', 'message': {
                    'id': f'{sid}-{k}', 'model': 'claude-opus-5-5', 'usage': {'input_tokens': 2, 'output_tokens': 400, 'cache_read_input_tokens': context, 'cache_creation_input_tokens': made,
                                                                             'cache_creation': {'ephemeral_1h_input_tokens': made}}}}
                f.write((json.dumps(line) + '\n') * 2)  # one line for each block of a reply, as Claude Code writes them
                context += made


if __name__ == '__main__':
    if sys.argv[1:2] == ['transcripts']:
        transcripts(sys.argv[2])
    else:
        got = said(w for w in sys.argv[1:] if w != '--json')
        if isinstance(got, list):
            print('\n'.join(json.dumps(r) for r in got))
        else:
            print(json.dumps(got))
            if 'error' in got:
                sys.exit(got['error'].get('exit', 1))
