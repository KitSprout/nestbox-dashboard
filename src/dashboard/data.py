"""The page's data: nestbox's answers and the transcripts' totals, put together."""
import os
import time

from . import extensions as ext
from . import nestbox as nb
from .nestbox import DAY, HOME, ms, rows, whole
from .transcripts import joined

RANGES = (1, 7, 30, 90)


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


def in_range(recs, days, now):
    return [r for r in recs if r[0] > now - days * DAY]


def a_range(transcripts, days):
    """What the Timeline, Sessions and Records tabs show of more days than one."""
    now = int(time.time() * 1000)
    raw = {q: nb.ask(*nb.QUERIES[q]) for q in ('logs', 'events', 'changes', 'sessions')}
    transcripts.refresh(now)
    return {'days': days, 'records': in_range(nb.records(raw), days, now),
            'sessions': sessions(transcripts, rows(raw, 'sessions', 'sessions'), days, now)}


def messages(raw):
    titles = {s['id']: s.get('title') for s in rows(raw, 'sessions', 'sessions')}
    out = []
    for m in rows(raw, 'inbox', 'messages'):
        if m.get('kind') == 'event':
            continue  # shown as what needs the user
        source, target = m.get('source') or {}, m.get('target') or {}
        address = source.get('address') or m.get('from') or ''
        out.append({'id': m['id'], 'state': m['state'], 't': ms(m['created_at']), 'title': titles.get(source.get('id')) or address or 'nestbox',
                    'from': address, 'to': target.get('address') or m.get('to') or '', 'text': m.get('body') or m.get('text') or ''})
    return out


def message(name):
    """One message's steps, with the sessions in them by address."""
    m = nb.ask('inbox', 'read', name)
    if isinstance(m, dict) and 'messages' in m:
        m = (m['messages'] or [{}])[0]
    if not isinstance(m, dict) or 'error' in m:
        return {'steps': []}
    names = m.get('session_addresses') or {}
    return {'steps': [{'t': ms(h.get('at')), 'what': h.get('what', ''), 'by': names.get(h.get('by'), h.get('by') or ''), 'note': h.get('note') or ''}
                      for h in m.get('history') or []]}


def everything(transcripts):
    now = int(time.time() * 1000)
    raw = nb.ask_all()
    transcripts.refresh(now)
    recs = nb.records(raw)
    usage, resets, reset_times = nb.usage_readings(raw)
    recording = whole(raw, 'usage').get('recording') or {}
    tried = [t for t in (ms(r.get('read_at')) for r in rows(raw, 'usage', 'records')) if t]
    asleep = nb.gaps(recs, tried, nb.duration(recording.get('interval')) or 0) if recording.get('on') else []
    states = nb.stretches(raw, recs, asleep, now)
    status, clock = nb.known(whole(raw, 'status')), whole(raw, 'time')
    host = status.get('host') or {}
    listed = rows(raw, 'folders', 'folders')
    names = [f['short'] for f in listed]
    live = {f['short']: f for f in status.get('folders') or []}
    of_day, versions = {}, []
    for d in rows(raw, 'days', 'days'):
        if d['day'] == nb_day(now):
            of_day.setdefault(d['folder'], d)
        versions += [v for v in reversed(d.get('versions') or []) if v not in versions]
    chosen = nb.folder_settings(names)
    defaults = {f['folder']: f for f in rows(raw, 'settings', 'folders')}
    host_settings = nb.settings(raw)
    logins = [ms((x.get('expires') or {}).get('earlier')) for x in rows(raw, 'login', 'logins') if x.get('state') == 'valid']
    update = whole(raw, 'update')
    check = next((s['value'] for s in host_settings if s['key'] == 'update.check_interval'), '')
    changes = rows(raw, 'changes', 'changes')
    paths = [f['path'] for f in listed]
    today = sessions(transcripts, rows(raw, 'sessions', 'sessions'), 1, now)
    outside = [s['path'] for s in today if s['path'] and not any(s['path'] == p or s['path'].startswith(p + '/') for p in paths)]
    return {
        'now': now,
        'offset': offset(now),
        'host': host.get('name') or clock.get('host') or os.uname().nodename,
        'summary': host.get('summary'),
        'errors': sorted({a['error'].get('message') or 'no answer' for a in raw.values() if isinstance(a, dict) and 'error' in a}),
        'failed': [q for q, a in raw.items() if isinstance(a, dict) and 'error' in a],
        'watched': (whole(raw, 'states').get('recording') or {}).get('on', False),
        'login': {'until': min((t for t in logins if t), default=None),
                  'state': next((x.get('state') for x in rows(raw, 'login', 'logins')), None)},
        'update': {**update, 'every': nb.duration(check), 'before': versions[1] if len(versions) > 1 else None},
        'updates': nb.updates(recs),
        'usage': usage,
        'resets': resets,
        'forecast': nb.forecast(usage, resets, now),
        'full': nb.full_times(usage, reset_times, now - DAY, now),
        'outages': nb.outages({f: s for f, s in states.items() if f in names}, now - DAY, now),
        'states': {f: states.get(f, []) for f in names},
        'restarts': nb.restarts(recs, {f: states[f] for f in names if f in states}),
        'marks': [r for r in recs if r[1] != 'log'],
        'folders': [{'name': f['short'], 'path': f['path'], 'listed': f['state'], 'expires': f.get('expires'), 'live': live.get(f['short']) or {},
                     'day': of_day.get(f['short']), 'settings': chosen.get(f['short'], {}), 'messaging': defaults.get(f['short'], {}).get('messaging')}
                    for f in listed],
        'settings': host_settings,
        'inbox': messages(raw),
        'extensions': ext.listing(raw),
        'need': {
            'changes': [{'id': c['id'], 'what': c.get('what', ''), 'by': c.get('asked_by', ''), 'until': ms(c.get('expires_at'))}
                        for c in changes if c.get('state') == 'pending'],
            'events': [{'id': e['id'], 'code': e['code'], 'folder': e.get('folder', ''), 'what': e.get('what', ''), 'todo': e.get('todo', '')}
                       for e in rows(raw, 'events', 'events') if e.get('needs_user') and e.get('state') == 'open'],
            'unread': (host.get('unread_messages') or {}).get('count') or 0,
            'backup': whole(raw, 'backup'),
            'outside': sorted(set(outside)), 'outside_count': len(outside), 'session_count': sum(1 for s in today if s['calls']),
        },
        'range': {'days': 1, 'records': in_range(recs, 1, now), 'sessions': today},
    }


def nb_day(now):
    return time.strftime('%Y-%m-%d', time.localtime(now / 1000))


def offset(now):
    return time.localtime(now / 1000).tm_gmtoff * 1000
