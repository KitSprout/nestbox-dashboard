"""Asks nestbox, through the JSON of its queries, and puts its answers in the form the page uses."""
import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

MIN, HOUR, DAY = 60_000, 3_600_000, 86_400_000
HOME = os.path.expanduser('~')

QUERIES = {
    'time': ['time'],
    'status': ['status'],
    'login': ['login'],
    'update': ['update'],
    'usage': ['usage', 'history', '--limit', '0'],
    'states': ['folders', 'states', '--limit', '0'],
    'days': ['folders', 'history', '--limit', '0'],
    'folders': ['folders'],
    'sessions': ['sessions', '--all', '--limit', '0'],
    'events': ['events', '--all', '--limit', '0'],
    'changes': ['changes', '--all', '--limit', '0'],
    'inbox': ['inbox', '--all', '--limit', '0'],
    'backup': ['backup'],
    'settings': ['settings'],
    'keys': ['settings', 'keys'],
    'logs': ['logs', '--limit', '0'],
    'extensions': ['extensions'],
}


def program():
    """The nestbox command, also where PATH lacks ~/.local/bin."""
    return shutil.which('nestbox') or os.path.join(HOME, '.local', 'bin', 'nestbox')


def ask(*words, timeout=30):
    """One query's answer, or {'error': ...}. Answers with one object a line become a list."""
    try:
        run = subprocess.run([program(), *words, '--json'], capture_output=True, text=True, errors='replace',
                             timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {'error': {'message': f'nestbox could not be run: {e}'}}
    text = run.stdout.replace(HOME + '/', '~/')
    try:
        return json.loads(text) if text.strip() else []
    except ValueError:
        pass
    rows = []
    for line in text.splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows if rows else {'error': {'message': (run.stderr or text).strip()[:300]}}


def ask_all():
    with ThreadPoolExecutor(8) as pool:
        waiting = {name: pool.submit(ask, *words) for name, words in QUERIES.items()}
        raw = {name: w.result() for name, w in waiting.items()}
    if isinstance(raw['logs'], dict) and 'error' not in raw['logs']:
        raw['logs'] = [raw['logs']]  # a log of one record
    return raw


def known(o):
    """An object without the values nestbox could not read; it writes those as unknown."""
    if isinstance(o, dict):
        return {k: None if v == 'unknown' and k not in ('state', 'summary') else known(v) for k, v in o.items()}
    return [known(v) for v in o] if isinstance(o, list) else o


def rows(raw, query, key=None):
    """The rows of an answer; none when the query failed."""
    answer = raw.get(query)
    if isinstance(answer, dict):
        return [] if 'error' in answer else answer.get(key) or []
    return answer or []


def whole(raw, query):
    """An answer that is one object; empty when the query failed."""
    answer = raw.get(query)
    return answer if isinstance(answer, dict) and 'error' not in answer else {}


TIME = re.compile(r'(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)$')


def ms(text):
    """An RFC 3339 time in milliseconds; None when there is none."""
    m = TIME.match(text or '')
    if not m:
        return None
    y, mo, d, h, mi, s, part, zone = m.groups()
    t = int(datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), tzinfo=timezone.utc).timestamp()) * 1000
    if part:
        t += int((part + '00')[:3])
    if zone != 'Z':
        shift = (int(zone[1:3]) * 60 + int(zone[4:6])) * MIN
        t += -shift if zone[0] == '+' else shift
    return t


OFF = ('down', 'missing', 'needs_action')  # the states in which a folder cannot be reached

UNITS = {'ms': 1, 's': 1000, 'm': MIN, 'h': HOUR, 'd': DAY}


def duration(text):
    """A duration such as 10m, 2160h or 1h30m in milliseconds; None when it is not one."""
    if not re.fullmatch(r'(\d+(ms|[smhd]))+', text or ''):
        return None
    return sum(int(n) * UNITS[u] for n, u in re.findall(r'(\d+)(ms|[smhd])', text))


def value(text):
    """A setting's value as a person writes it: no quotes, whole days as days."""
    try:
        v = json.loads(text)
    except (TypeError, ValueError):
        return str(text).strip('[]"') or 'not set'
    if v == '':
        return 'not set'
    if v == []:
        return 'none'
    if isinstance(v, bool):
        return 'on' if v else 'off'
    if isinstance(v, list):
        return ', '.join(x if isinstance(x, str) else json.dumps(x) for x in v)
    if isinstance(v, str) and (duration(v) or 0) >= DAY and duration(v) % DAY == 0:
        return f'{duration(v) // DAY}d'
    return str(v)


def records(raw):
    """Log records, events and changes in one list: time, kind, level, folder, message, fields."""
    out = []
    for r in rows(raw, 'logs'):
        x = {k: v for k, v in r.items() if k not in ('v', 't', 'lvl', 'msg', 'folder')}
        out.append([ms(r.get('t')), 'log', r.get('lvl', 'info'), r.get('folder', ''), r.get('msg', ''), x])
    for e in rows(raw, 'events', 'events'):
        x = {k: e[k] for k in ('id', 'code', 'kind', 'state', 'todo', 'ended_at', 'marked_by') if e.get(k)}
        level = 'warn' if e.get('kind') == 'action' else 'info'
        out.append([ms(e.get('started_at')), 'event', level, e.get('folder', ''), e.get('what', ''), x])
    for c in rows(raw, 'changes', 'changes'):
        keys = ('id', 'kind', 'state', 'reason', 'target', 'source', 'asked_by', 'confirmed_by', 'decided_at', 'applied_at')
        x = {k: c[k] for k in keys if c.get(k)}
        level = 'warn' if c.get('state') == 'failed' else 'info'
        out.append([ms(c.get('created_at')), 'change', level, c.get('folder', ''), c.get('what', ''), x])
    return sorted((r for r in out if r[0]), key=lambda r: r[0])


def updates(recs):
    """When a new version came into use: time, program, version, the version before it if known."""
    out, claude = [], None
    for t, kind, _, _, _, x in recs:
        if kind != 'log':
            continue
        if x.get('op') == 'selfupdate.warden':
            out.append([t, 'Nestbox', x.get('to'), x.get('from')])
        elif x.get('op') == 'claudever.version' and x.get('state') == 'active' and x.get('version') != claude:
            out.append([t, 'Claude Code', x.get('version'), claude])
            claude = x.get('version')
    return out


def gaps(recs, tried, interval):
    """Where nothing was recorded although usage is read all the time, at the times tried, also in vain:
    the computer slept or was off."""
    if not tried:
        return []
    start, most = min(tried), max(25 * MIN, interval * 5 // 2)
    seen = sorted({t for t in tried + [r[0] for r in recs] if t >= start})
    return [[a, b] for a, b in zip(seen, seen[1:]) if b - a > most]


def stretches(raw, recs, asleep, now):
    """Each folder's states as [state, from, until, reason]: nestbox's own record of them, and from the log
    what was before that record began."""
    out = {}
    for s in reversed(rows(raw, 'states', 'states')):
        out.setdefault(s['folder'], []).append([s['state'], ms(s['from']), ms(s['until']) or now, s.get('reason')])
    begun = {f: s[0][1] for f, s in out.items()}
    early = {}
    for t, kind, _, folder, _, x in recs:
        if kind != 'log':
            continue
        if x.get('op') == 'status.change' and x.get('scope') == 'folder' and t < begun.get(folder, now):
            mine, state = early.setdefault(folder, []), x.get('state')
            if state == 'unknown':
                # A new warden does not know the state yet; the service went on, unless all was stopped.
                if mine and mine[-1][0] != 'unobserved':
                    continue
                state = 'starting'
            if not mine or mine[-1][0] != state:
                mine.append([state, t, None, None])
        elif x.get('op') == 'keeper.stop':
            for f, mine in early.items():
                if t < begun.get(f, now) and mine[-1][0] != 'unobserved':
                    mine.append(['unobserved', t, None, None])
    for f, mine in early.items():
        end = begun.get(f, now)
        for s, following in zip(mine, mine[1:] + [[None, end]]):
            s[2] = following[1]
        out[f] = mine + out.get(f, [])
    return {f: cut(s, asleep) for f, s in out.items()}


def cut(stretch_list, asleep):
    """The stretches with the times nothing was recorded taken out of them. Offline stays: nestbox saw that."""
    out = []
    for state, a, b, reason in stretch_list:
        if state != 'unobserved' and state not in OFF:
            for g, h in asleep:
                if g < b and h > a:
                    if g > a:
                        out.append([state, a, g, reason])
                    out.append(['unobserved', max(a, g), min(b, h), None])
                    a = min(b, h)
        if b > a:
            out.append([state, a, b, reason])
    return out


def restarts(recs, states):
    """When each folder's service started again; the first start of all is none."""
    out = {}
    for f, mine in states.items():
        starts = [s[1] for s in mine if s[0] == 'starting']
        starts += [t for t, kind, _, folder, _, x in recs if kind == 'log' and folder == f and x.get('op') == 'service.start']
        kept = []
        for t in sorted(starts):
            if not kept or t - kept[-1] > 1000:
                kept.append(t)
        out[f] = kept[1:] if kept and kept[0] - mine[0][1] < MIN else kept
    return out


def outages(states, since, now):
    """Each time a folder was offline: from when, until it was online again, and after how long without records."""
    out = []
    for folder, mine in states.items():
        i = 0
        while i < len(mine):
            if mine[i][0] not in OFF:
                i += 1
                continue
            first, before = mine[i], mine[max(i - 4, 0):i]
            while i < len(mine) and mine[i][0] in OFF + ('starting',):
                i += 1
            until = mine[i - 1][2]
            if until > since:
                slept = [s for s in before if s[0] == 'unobserved' and first[1] - s[2] < 5 * MIN]
                out.append({'folder': folder, 'from': first[1], 'until': None if until >= now else until,
                            'reason': first[3], 'after': slept[-1][2] - slept[-1][1] if slept else 0})
    return sorted(out, key=lambda o: o['from'])


def usage_readings(raw):
    """The readings of the login used last: [time, 5-hour %, weekly %], oldest first, and when each limit resets."""
    good = [r for r in rows(raw, 'usage', 'records') if r.get('state') == 'ok']
    if not good:
        return [], {}, []
    out, resets, weeks = [], {}, []
    for r in reversed(good):
        if r.get('login') != good[0].get('login'):
            continue
        q = {x['kind']: x for x in r.get('quotas', []) if not x.get('scope')}
        t, five, week = ms(r['read_at']), q.get('session', {}), q.get('weekly_all', {})
        out.append([t, five.get('percent'), week.get('percent')])
        resets = {'five': ms(five.get('resets_at')), 'week': ms(week.get('resets_at'))}
        weeks.append([ms(five.get('resets_at')), ms(week.get('resets_at'))])
    return out, resets, weeks


def forecast(usage, resets, now):
    """Whether the weekly limit lasts until its reset, from the pace of at most the last three days."""
    reset = resets.get('week')
    mine = [u for u in usage if u[2] is not None]
    if not mine:
        return None
    last, _, used = mine[-1]
    if not reset:  # just emptied: it begins anew with the next use
        return {'state': 'new', 'last': last, 'used': used}
    start = reset - 7 * DAY
    out = {'reset': reset, 'start': start, 'last': last, 'used': used}
    if reset <= now:
        return {**out, 'state': 'stale'}
    days_left = (reset - now) / DAY
    out['daily'] = (100 - used) / days_left
    if used >= 100:
        return {**out, 'state': 'full'}
    here = [[t, p] for t, _, p in mine if t >= start]
    for i in range(len(here) - 1, 0, -1):
        if here[i][1] < here[i - 1][1] - 3:  # emptied before its time
            start, here = here[i][0], here[i:]
            break
    recent = [u for u in here if u[0] >= last - 3 * DAY]
    if recent and recent[0][0] - start < 12 * HOUR or last - recent[0][0] < 12 * HOUR:
        recent = [[start, 0]] + recent  # the limit was empty when it began
    span = last - recent[0][0]
    if span < 12 * HOUR:
        return {**out, 'state': 'early'}
    pace = max(0, used - recent[0][1]) / span
    out.update(span=span, pace=pace * DAY)
    day = [u for u in here if u[0] >= last - DAY]
    if last - day[0][0] >= 12 * HOUR:
        out.update(day=used - day[0][1], day_span=last - day[0][0])
    full = last + (100 - used) / pace if pace else None
    if full and full < reset:
        return {**out, 'state': 'short', 'full': max(full, now)}
    return {**out, 'state': 'lasts', 'left': 100 - used - pace * (reset - last)}


def full_times(usage, reset_times, since, now):
    """When the 5-hour limit was used up: [from, until], until is None while it is."""
    out, start, reset = [], None, None
    for (t, five, _), (five_reset, _) in zip(usage, reset_times):
        if five is None:
            continue
        if start and (five < 100 or reset and t >= reset):
            out.append([start, min(t, reset or t)])
            start = None
        if five >= 100 and not start:
            start, reset = t, five_reset
    if start:
        out.append([start, reset if reset and reset <= now else None])
    return [f for f in out if f[1] is None or f[1] > since]


def settings(raw):
    """Every setting of the host: key, value, description, changed from the default, when it was last set."""
    about = {k['name']: k for k in rows(raw, 'keys', 'keys')}
    when = {}
    for c in reversed(rows(raw, 'changes', 'changes')):
        if c.get('kind') == 'setting' and c.get('state') == 'applied':
            when[c.get('what', '').split(':')[0]] = ms(c.get('applied_at'))
    return [{'key': s['key'], 'value': value(s['value']), 'set': bool(s.get('set')), 'at': when.get(s['key']),
             'about': about.get(s['key'], {}).get('description', '').replace('`', '')}
            for s in rows(raw, 'settings', 'nestbox') if s.get('scope') == 'host']


def folder_settings(names):
    """The main Claude Code settings in effect in each folder, with where each comes from."""
    out = {}
    for name in names:
        answer = ask('settings', '--folder', name)
        if isinstance(answer, dict) and 'error' not in answer:
            out[name] = {r['key']: [r['value'], (r.get('levels') or [''])[-1]] for r in answer.get('rows', [])}
    return out
