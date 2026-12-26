"""Puts what Nestbox before 0.5.0 answers (schema 1) in the form of 0.5.0 (schema 2), as far as the page reads it.

The rest of the program knows schema 2 only. Once the lowest Nestbox it needs is 0.5.0, this file goes, with its
mention in nestbox.query().
"""
import json
import re

# Each list by its name, and the fields that have another name now.
LISTS = {
    'login': ('logins', {}),
    'usage': ('records', {}),
    'states': ('states', {'from': 'since'}),
    'days': ('days', {}),
    'folders': ('folders', {'short': 'folder', 'state': 'enabled'}),
    'sessions': ('sessions', {}),
    'events': ('events', {'started_at': 'created_at', 'ended_at': 'closed_at'}),
    'changes': ('changes', {}),
    'inbox': ('messages', {}),
    'keys': ('keys', {'name': 'key', 'description': 'what'}),
    'extensions': ('extensions', {}),
}


def renamed(o, names):
    return {names.get(k, k): v for k, v in o.items()}


def none(o):
    """An empty text says that there is nothing, which is null now."""
    if isinstance(o, dict):
        return {k: none(v) for k, v in o.items()}
    return [none(v) for v in o] if isinstance(o, list) else None if o == '' else o


def unread(o, *words):
    """Values nestbox could not read were `unknown`; now they are null and named in not_read. `words` are fields in which
    it is a word like others."""
    if isinstance(o, list):
        return [unread(v, *words) for v in o]
    if not isinstance(o, dict):
        return o
    names = [k for k, v in o.items() if v == 'unknown' and k not in words]
    return {**{k: None if k in names else unread(v, *words) for k, v in o.items()}, 'not_read': names}


def session(name):
    """The id in `tool of session <id> in <folder>`; None for another name."""
    found = re.search(r'\bsession (\S+) in ', name or '')
    return found and found[1]


def who(name, address):
    """A session by its address, or its id where none is known; another by its words, such as terminal."""
    return session(name) and (address or session(name)) or re.sub(r' \(pid \d+\)', '', name or '')


def event(e):
    state = {'resolved': 'closed', '': 'record' if e.get('kind') == 'record' else 'unknown'}.get(e.get('state'), e.get('state'))
    return {**e, 'state': state, 'marked_by': who(e.get('marked_by'), e.get('marked_by_address'))}


def change(c):
    source = (c.get('source') or '').split(', reverting ')[0]  # the session's address, or words
    asked = who(c.get('asked_by'), '' if ' ' in source else source) if session(c.get('asked_by')) or not source else source
    return {**c, 'asked_by': asked, 'confirmed_by': who(c.get('confirmed_by'), c.get('confirmed_by_address'))}


ROWS = {
    'folders': lambda f: {**f, 'state': f.get('state') != 'disabled'},
    'events': event,
    'changes': change,
    'login': lambda x: unread(x, 'state'),
}


def status(a):
    host = dict(a.get('host') or {})
    a = {**host, 'host': host.get('name'), 'folders': [renamed(f, {'short': 'folder', 'version': 'claude_version'}) for f in a.get('folders') or []]}
    return unread(a, 'state', 'summary', 'folder', 'title', 'activity')


def value(text):
    """A setting's value, which was the text of a settings file: JSON but for a table, whose text is kept."""
    try:
        return json.loads(text)
    except ValueError:
        return text.strip('[]"')


def settings(a):
    return {**a, 'nestbox': [{'key': s['key'], 'value': value(s['value']), 'level': 'host' if s.get('set') else 'default'}
                             for s in a.get('nestbox') or [] if s.get('scope') == 'host']}


def folder_settings(a):
    rows = []
    for r in a.get('rows') or []:
        count = re.fullmatch(r'(\d+) \w+', r['value'])
        v = None if count else {'true': True, 'false': False}.get(r['value'], r['value'])
        rows.append({'key': r['key'], 'value': v, 'count': int(count[1]) if count else None, 'levels': r.get('levels')})
    return {'claude_code': {'rows': unread(rows)}}


def message(a):
    names = a.get('session_addresses') or {}
    return {**a, 'history': [{**renamed(h, {'what': 'action'}), 'by': names.get(h.get('by'), h.get('by'))} for h in a.get('history') or []]}


WHOLE = {
    'status': status,
    'update': lambda a: {**a, 'claude_code': renamed(a.get('claude') or {}, {'in_use': 'version', 'waiting': 'pending_version'})},
    'backup': lambda a: {'last': None, **a, **({'last': renamed(a['last'], {'message': 'what'})} if a.get('last') else {})},
    'settings': settings,
    'folder settings': folder_settings,
    'message': message,
}


def converted(name, answer):
    """The answer of the query `name` in schema 2; None when there is no schema 1 of it to convert."""
    if name in LISTS:
        key, names = LISTS[name]
        rows = [renamed(ROWS.get(name, dict)(r), names) for r in answer.get(key) or []]
        return none({**{k: v for k, v in answer.items() if k != key}, 'schema': 2, 'rows': rows})
    return none({**WHOLE[name](answer), 'schema': 2}) if name in WHOLE else None
