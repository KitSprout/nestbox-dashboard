"""The page's data: nestbox's answers and the transcripts' totals, put together."""
import json
import os
import time

from . import extensions as ext
from . import nestbox as nb
from .nestbox import DAY, HOME, ms, rows, whole
from .transcripts import joined

RANGES = (1, 7, 30, 90)
# What the page shows of a folder's status, of each program's updates and of the last backup.
LIVE = ('state', 'reason', 'claude_version', 'pending_version', 'last_restart', 'memory_mb', 'logs_mb')
UPDATE = ('version', 'pending_version', 'rollout', 'mode', 'switching_to', 'last_check_at', 'last_success_at', 'last_outcome')
BACKUP = ('at', 'result', 'what')
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'nestbox-extension.json'), encoding='utf-8') as f:
    VERSION = json.load(f)['version']  # of the program that runs, read once: an update while it runs does not change it


def short(path):
    return '~' + path[len(HOME):] if path == HOME or path.startswith(HOME + '/') else path


def sessions(transcripts, known, days, now):
    """The sessions of a range, the largest share first. /clear starts a new transcript in the same session of Nestbox: they are its parts."""
    mine = transcripts.sessions(days, now)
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
    return {'days': days, 'records': in_range(nb.records(raw), days, now),
            'sessions': sessions(transcripts, rows(raw, 'sessions'), days, now), 'failed': nb.failed(raw)}


def messages(raw):
    titles = {s['id']: s.get('title') for s in rows(raw, 'sessions')}
    out = []
    for m in rows(raw, 'inbox'):
        if m.get('kind') == 'event':
            continue  # shown as what needs the user
        source, target = m.get('source') or {}, m.get('target') or {}
        address = source.get('address') or m.get('from') or ''
        out.append({'id': m['id'], 'state': m['state'], 't': ms(m['created_at']), 'title': titles.get(source.get('id')) or address or 'nestbox',
                    'from': address, 'to': target.get('address') or m.get('to') or '', 'text': m.get('body') or ''})
    return out


def message(name):
    """One message's steps, or {'error': why they cannot be read}."""
    m = nb.query('message', name)
    if nb.error(m):
        return {'error': nb.error(m)}
    return {'steps': [{'t': ms(h.get('at')), 'what': h.get('action') or '', 'by': h.get('by') or '', 'note': h.get('note') or ''} for h in m.get('history') or []]}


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
    update, backup = whole(raw, 'update'), whole(raw, 'backup')
    check = next((s['value'] for s in host_settings if s['key'] == 'update.check_interval'), '')
    changes = rows(raw, 'changes')
    today = sessions(transcripts, rows(raw, 'sessions'), 1, now)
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
        'update': {**{p: chosen(update[p], UPDATE) for p in ('nestbox', 'claude_code') if update.get(p)},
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
                       for e in rows(raw, 'events') if e.get('needs_user') and e.get('state') == 'open'],
            'unread': (status.get('unread_messages') or {}).get('count') or 0,
            'backup': {**chosen(backup, ('destination',)), 'last': chosen(backup.get('last') or {}, BACKUP) or None},
        },
        'range': {'days': 1, 'records': in_range(recs, 1, now), 'sessions': today, 'failed': failed},
    }


def nb_day(now):
    return time.strftime('%Y-%m-%d', time.localtime(now / 1000))


def offset(now):
    return time.localtime(now / 1000).tm_gmtoff * 1000
