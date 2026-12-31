"""The page's data: nestbox's answers and the transcripts' totals, put together."""
import json
import os
import time

from . import extensions as ext
from . import nestbox as nb
from .nestbox import DAY, HOME, error, ms, rows, whole
from .transcripts import joined

RANGES = (1, 7, 30, 90)
# What the page shows of a folder's status, of each program's updates and of the last backup.
LIVE = ('state', 'reason', 'claude_version', 'pending_version', 'last_restart', 'memory_mb', 'logs_mb')
UPDATE = ('version', 'switch', 'outcome', 'reason', 'detail', 'available', 'mode', 'last_check_at', 'check_failed_since')
BACKUP = ('at', 'result', 'what')
TOLD = {'event': 'an event of Nestbox', 'state': 'what became of a message'}  # what an extension is told without words of its own
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'nestbox-extension.json'), encoding='utf-8') as f:
    VERSION = json.load(f)['version']  # of the program that runs, read once: an update while it runs does not change it


def short(path):
    return '~' + path[len(HOME):] if path == HOME or path.startswith(HOME + '/') else path


def owner_in_use(known, owners):
    """Whose sessions count: the organization of the account in use, None when it is not known. Nestbox lists the sessions of
    that account and those whose account it does not know, so the newest one it lists whose transcripts name one
    organization tells it."""
    for s in sorted(known, key=lambda s: s.get('started_at') or '', reverse=True):
        found = {owner for names, owner in owners if s['id'] in names or s.get('address') and s['address'] in names}
        if len(found) == 1:
            return found.pop()
    return None


def used(transcripts, raw, days, now):
    """What each session of the account in use used, how many of another account are left out, and whether those of several
    accounts are counted since the one in use is not known. A transcript that does not say whose it is counts."""
    known, found = rows(raw, 'sessions'), transcripts.sessions(days, now)
    of = owner_in_use(known, transcripts.owners())
    others = {s.get('address') or s['id'] for s in found if of and s.get('organization') not in (None, of)}
    mine = [s for s in found if not of or s.get('organization') in (None, of)]
    return {'sessions': sessions(mine, known), 'others': len(others), 'mixed': len({s['organization'] for s in mine if s.get('organization')}) > 1}


def sessions(mine, known):
    """The sessions of these transcripts, the largest share first. /clear starts a new transcript in the same session of Nestbox: they are its parts."""
    whole_cost = sum(s['cost'] for s in mine) or 1
    by = {**{s['address']: s for s in known if s.get('address')}, **{s['id']: s for s in known}}
    groups = {}
    for s in sorted(mine, key=lambda s: s['blocks'][0][0]):
        nest = by.get(s['id']) or by.get(s.get('remote')) or by.get(s.get('address')) or {}
        groups.setdefault(nest.get('id') or s.get('address') or s['id'], (nest, []))[1].append(s)
    out = []
    for nest, parts in groups.values():
        title = nest.get('title') or next((s[k] for k in ('title', 'first') for s in reversed(parts) if s.get(k)), 'Untitled session')
        names = [s.get('title') or s.get('first') or title for s in parts]
        path = short(parts[-1].get('path', ''))
        rows = [{'title': n, **shares(s, whole_cost)} for n, s in zip(names, parts)]
        out.append({'title': title, 'address': nest.get('address') or parts[-1].get('address') or path, 'path': path,
                    **shares(joined(parts), whole_cost), 'parts': rows if rows[1:] else []})
    for s in known:
        if s['id'] not in groups and s.get('state') == 'active':
            out.append({'title': s.get('title') or 'Untitled session', 'address': s.get('address') or s.get('folder', ''),
                        'path': '', 'calls': 0, 'context': 0, 'share': 0, 'again': 0, 'beyond': 0, 'blocks': [], 'parts': []})
    return sorted(out, key=lambda s: (-s['share'], s['title']))


def shares(s, whole_cost):
    return {'calls': s['calls'], 'context': s['context'], 'share': s['cost'] / whole_cost, 'again': s['again'] / whole_cost,
            'beyond': s['beyond'] / whole_cost, 'blocks': s['blocks']}


def chosen(o, names):
    """These fields of an object, without those that could not be read."""
    return {k: o[k] for k in names if k in o}


def in_range(recs, days, now):
    return [r for r in recs if r[0] > now - days * DAY]


def a_range(transcripts, days):
    """What the Timeline, Sessions and Records tabs show of more days than one."""
    now = int(time.time() * 1000)
    raw = nb.query_all(('logs', 'events', 'changes', 'sessions'))
    transcripts.refresh(now)
    return {'days': days, 'records': in_range(nb.records(raw), days, now), **used(transcripts, raw, days, now), 'failed': nb.failed(raw)}


def messages(raw):
    """The messages of the inbox, each with its first words. Of what Nestbox itself tells an extension it lists only what failed."""
    return [{'id': m['id'], 'state': m['state'], 't': ms(m['created_at']), 'title': m.get('from_title') or m.get('from') or 'nestbox', 'from': m.get('from') or '',
             'to': m.get('to') or '', 'name': m.get('title') or '', 'text': m.get('excerpt') or TOLD.get(m.get('kind'), '')} for m in rows(raw, 'inbox')]


def message(name):
    """One message whole, with who has it and what comes next, or {'error': why it cannot be read}."""
    m = nb.query('message', name)
    if nb.error(m):
        return {'error': nb.error(m)}
    after = m.get('next') or {}
    return {**chosen(m, ('state', 'text', 'session', 'unclaimed', 'why', 'remote')), 'next': after.get('action'), 'next_at': ms(after.get('at')),
            'looked': [{'by': x.get('session') or '', 't': ms(x.get('at'))} for x in m.get('looked') or []],
            'replies': [{'by': r.get('from') or '', 't': ms(r.get('created_at')), 'text': r.get('excerpt') or ''} for r in m.get('replies') or []]}


def everything(transcripts):
    now = int(time.time() * 1000)
    raw = nb.query_all()
    transcripts.refresh(now)
    recs = nb.records(raw)
    usage, resets, reset_times = nb.usage_readings(raw)
    recording = whole(raw, 'usage').get('recording') or {}
    tried = [t for t in (ms(r.get('read_at')) for r in rows(raw, 'usage')) if t]
    asleep = nb.gaps(recs, tried, nb.duration(recording.get('interval')) or 0) if recording.get('on') else []
    states = nb.stretches(raw, recs, asleep, now)
    status = whole(raw, 'status')
    listed = rows(raw, 'folders')
    names = [f['folder'] for f in listed]
    live = {f['folder']: f for f in status.get('folders') or []}
    of_day, versions = {}, []
    for d in rows(raw, 'days'):
        if d['day'] == nb_day(now):
            of_day.setdefault(d['folder'], d)
        versions += [v for v in reversed(d.get('versions') or []) if v not in versions]
    in_effect = nb.folder_settings(names)
    defaults = {f['folder']: f for f in whole(raw, 'settings').get('folders') or []}
    host_settings = nb.settings(raw)
    logins = [ms((x.get('expires') or {}).get('earlier')) for x in rows(raw, 'login') if x.get('state') == 'valid']
    backup, inbox = whole(raw, 'backup'), status.get('inbox') or {}
    # Without Nestbox's answer the query still ends well, with the last switch alone.
    programs = {p: v for p, v in whole(raw, 'version').items() if p in ('nestbox', 'claude_code') and v and (v.get('version') or v.get('switch'))}
    if not programs and not error(raw['version']):
        raw['version'] = {'error': {'message': 'Nestbox did not answer in time'}}
    check = next((s['value'] for s in host_settings if s['key'] == 'update.check_interval'), '')
    changes = rows(raw, 'changes')
    failed = nb.failed(raw)
    return {
        'now': now,
        'offset': offset(now),
        'host': status.get('host') or whole(raw, 'time').get('host') or os.uname().nodename,
        'version': VERSION,
        'summary': status.get('summary'),
        'errors': sorted(set(failed.values())),
        'failed': failed,
        'answers': nb.answers(raw['status']),
        'watched': (whole(raw, 'states').get('recording') or {}).get('on', False),
        'login': {'until': min((t for t in logins if t), default=None),
                  'state': next((x.get('state') for x in rows(raw, 'login')), None)},
        'update': {**{p: chosen(v, UPDATE) for p, v in programs.items()},
                   'every': nb.duration(check), 'before': versions[1] if len(versions) > 1 else None},
        'updates': nb.updates(recs),
        'usage': usage,
        'resets': resets,
        'forecast': nb.forecast(usage, resets, now),
        'full': nb.full_times(usage, reset_times, now - DAY, now),
        'outages': nb.outages({f: s for f, s in states.items() if f in names}, now - DAY, now),
        'states': {f: states.get(f, []) for f in names},
        'restarts': nb.restarts(recs, {f: states[f] for f in names if f in states}),
        'marks': [r for r in recs if r[1] != 'log'],
        'folders': [{'name': f['folder'], **chosen(f, ('path', 'enabled', 'expires')), 'live': chosen(live.get(f['folder'], {}), LIVE),
                     'day': of_day.get(f['folder']), 'settings': in_effect[f['folder']], 'messaging': defaults.get(f['folder'], {}).get('messaging')}
                    for f in listed],
        'settings': host_settings,
        'inbox': messages(raw),
        'extensions': ext.listing(raw),
        'need': {
            'changes': [{'id': c['id'], 'what': c.get('what') or '', 'by': c.get('asked_by') or '', 'until': ms(c.get('expires_at'))}
                        for c in changes if c.get('state') == 'pending'],
            'events': [{'id': e['id'], 'code': e['code'], 'folder': e.get('folder') or '', 'what': e.get('what') or '', 'todo': e.get('todo') or ''}
                       for e in rows(raw, 'events') if e.get('state') == 'open'],
            'unclaimed': inbox.get('unclaimed') or 0,
            'undelivered': inbox.get('failed') or 0,
            'backup': {**chosen(backup, ('destination',)), 'last': chosen(backup.get('last') or {}, BACKUP) or None},
        },
        'range': {'days': 1, 'records': in_range(recs, 1, now), **used(transcripts, raw, 1, now), 'failed': failed},
    }


def nb_day(now):
    return time.strftime('%Y-%m-%d', time.localtime(now / 1000))


def offset(now):
    return time.localtime(now / 1000).tm_gmtoff * 1000
