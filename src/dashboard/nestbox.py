"""Asks nestbox, through the JSON of its queries, and puts its answers in the form the page uses.

Each query names the fields it reads. Their meaning is in Nestbox's docs/json.md; tests/forms.json has the forms this
program was written for.
"""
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
    'status': ['status', '--fields', 'summary,inbox.unclaimed,inbox.failed,folders.folder,folders.state,folders.reason,folders.claude_version,'
               'folders.pending_version,folders.last_restart,folders.memory_mb,folders.logs_mb'],
    'login': ['login', '--fields', 'state,expires'],
    'version': ['version', '--fields', 'nestbox,claude_code'],
    'usage': ['usage', 'history', '--limit', '0', '--fields', 'state,read_at,quotas.kind,quotas.scope,quotas.percent,quotas.resets_at,recording'],
    'states': ['folders', 'states', '--limit', '0', '--fields', 'folder,state,reason,since,until,recording'],
    'days': ['folders', 'history', '--limit', '0', '--fields', 'folder,day,restarts,unplanned_restarts,offline_seconds,versions'],
    'folders': ['folders', '--fields', 'folder,path,enabled,expires'],
    'sessions': ['sessions', '--all', '--limit', '0', '--fields', 'id,address,title,folder,state,started_at'],
    'events': ['events', '--all', '--limit', '0', '--fields', 'id,code,kind,folder,what,todo,state,created_at,closed_at,marked_by'],
    'changes': ['changes', '--all', '--limit', '0', '--fields', 'id,kind,target,state,reason,what,folder,asked_by,confirmed_by,created_at,decided_at,applied_at,expires_at'],
    'inbox': ['inbox', '--all', '--limit', '0', '--fields', 'id,kind,state,from,from_title,to,title,excerpt,created_at'],
    'backup': ['backup', '--fields', 'destination,last'],
    'settings': ['settings', '--verbose', '--fields', 'nestbox,folders.folder,folders.messaging'],  # --verbose: also the keys at their default
    'keys': ['settings', 'keys', '--fields', 'key,what'],
    'logs': ['logs', '--limit', '0'],
    'extensions': ['extensions', '--fields', 'name,version,state,reason,description,source,in_place,choices.settings,choices.sessions,choices.report.on,commands,'
                   'service.state,service.reason,health,page,messages.send,report.last_at,report.reason'],
}
ABOUT_ONE = {  # asked with a name
    'folder settings': ['settings', '--fields', 'claude_code.rows', '--folder'],
    'message': ['inbox', 'read', '--fields', 'state,session,unclaimed.reason,unclaimed.session,next,why,remote,looked,text,replies'],
}
SCHEMA = {'time': 2, 'version': 2}  # the number of a query's form that is read; of all others 3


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


def query(name, *more):
    """The answer of one of QUERIES or ABOUT_ONE, or {'error': ...}. A value nestbox could not read is left out; one that is
    None is none. The logs are a list: they have no number of their form."""
    answer = ask(*(QUERIES.get(name) or ABOUT_ONE[name]), *more)
    if error(answer):
        return answer
    if name == 'logs':
        return [answer] if isinstance(answer, dict) else answer  # a log of one record
    if not isinstance(answer, dict):
        return {'error': {'message': 'no answer'}}  # it printed nothing
    schema = answer.get('schema')
    if schema != SCHEMA.get(name, 3):
        return {'error': {'code': 'unknown_form', 'message': f'the answer is in a form this dashboard does not know (schema {schema}); nestbox extensions update dashboard takes a newer one'}}
    if 'rows' in (answer.get('not_read') or []):
        return {'error': {'code': 'not_read', 'message': 'Nestbox could not read them'}}
    return read(answer)


def read(o):
    """An object without the values nestbox could not read, which it names in not_read."""
    if isinstance(o, dict):
        unread = [*(o.get('not_read') or []), 'not_read']
        return {k: read(v) for k, v in o.items() if k not in unread}
    return [read(v) for v in o] if isinstance(o, list) else o


def query_all(names=QUERIES):
    with ThreadPoolExecutor(8) as pool:
        waiting = {name: pool.submit(query, name) for name in names}
        return {name: w.result() for name, w in waiting.items()}


def error(answer):
    """Why a query failed; None when it answered."""
    return answer['error'].get('message') or 'no answer' if isinstance(answer, dict) and 'error' in answer else None


def answers(answer):
    """Whether nestbox answered at all, be it with an error of its own or in a form that is not known: such an error has a
    code. It ends with 4 when nothing runs that could answer."""
    said = answer.get('error') or {'code': 'none'}
    return 'code' in said and said.get('exit') != 4


def failed(raw):
    return {name: error(answer) for name, answer in raw.items() if error(answer)}


def rows(raw, name):
    """The rows of an answer; none when the query failed."""
    answer = raw.get(name)
    return (answer.get('rows') if isinstance(answer, dict) else answer) or []


def whole(raw, name):
    """An answer that is one object; empty when the query failed."""
    return {} if error(raw.get(name)) else raw.get(name) or {}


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


def value(v):
    """A setting's value as a person writes it: no quotes, whole days as days."""
    if v is None or v == '':
        return 'not set'
    if v == []:
        return 'none'
    if isinstance(v, bool):
        return 'on' if v else 'off'
    if isinstance(v, list):
        return ', '.join(x if isinstance(x, str) else table(x) for x in v)
    if isinstance(v, dict):
        return table(v)
    if isinstance(v, str) and (duration(v) or 0) >= DAY and duration(v) % DAY == 0:
        return f'{duration(v) // DAY}d'
    return str(v)


def table(v):
    """A value in a list, a table as a settings file has it: { from = "extension:notes" }."""
    return '{ ' + ', '.join(f'{k} = {table(x)}' for k, x in v.items()) + ' }' if isinstance(v, dict) else json.dumps(v, ensure_ascii=False)


def records(raw):
    """Log records, events and changes in one list: time, kind, level, folder, message, fields."""
    out = []
    for r in rows(raw, 'logs'):
        x = {k: v for k, v in r.items() if k not in ('v', 't', 'lvl', 'msg', 'folder')}
        out.append([ms(r.get('t')), 'log', r.get('lvl', 'info'), r.get('folder', ''), r.get('msg', ''), x])
    for e in rows(raw, 'events'):
        x = {k: e[k] for k in ('id', 'code', 'kind', 'state', 'todo', 'closed_at', 'marked_by') if e.get(k)}
        level = 'warn' if e.get('kind') == 'action' else 'info'
        out.append([ms(e.get('created_at')), 'event', level, e.get('folder') or '', e.get('what') or '', x])
    for c in rows(raw, 'changes'):
        keys = ('id', 'kind', 'state', 'reason', 'target', 'asked_by', 'confirmed_by', 'decided_at', 'applied_at')
        x = {k: c[k] for k in keys if c.get(k)}
        level = 'warn' if c.get('state') == 'failed' else 'info'
        out.append([ms(c.get('created_at')), 'change', level, c.get('folder') or '', c.get('what') or '', x])
    return sorted((r for r in out if r[0]), key=lambda r: r[0])


def updates(recs):
    """When a new version came into use: time, program, version, the version before it if known. Before 0.5.0 Nestbox
    wrote both under other names, which its logs still have for a while."""
    out, claude = [], None
    for t, kind, _, _, _, x in recs:
        if kind != 'log':
            continue
        if x.get('op') in ('nestbox.warden', 'selfupdate.warden') and x.get('to'):
            out.append([t, 'Nestbox', x.get('to'), x.get('from')])
        elif (x.get('op'), x.get('state')) in (('claude.version', 'in_use'), ('claudever.version', 'active')) and x.get('version') != claude:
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
    what was before that record began. The record has the times nobody watched itself; the log does not, so there
    they are taken out."""
    out = {}
    for s in reversed(rows(raw, 'states')):
        out.setdefault(s['folder'], []).append([s['state'], ms(s['since']), ms(s['until']) or now, s.get('reason')])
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
        out[f] = cut(mine, asleep) + out.get(f, [])
    return out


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
    """The readings: [time, 5-hour %, weekly %], oldest first, and when each limit resets. Nestbox gives those of the
    account in use."""
    good = [r for r in rows(raw, 'usage') if r.get('state') == 'ok']
    if not good:
        return [], {}, []
    out, resets, weeks = [], {}, []
    for r in reversed(good):
        q = {x['kind']: x for x in r.get('quotas') or [] if not x.get('scope')}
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
    about = {k['key']: k.get('what') for k in rows(raw, 'keys')}
    when = {}
    for c in reversed(rows(raw, 'changes')):
        if c.get('kind') == 'setting' and c.get('state') == 'applied':
            when[(c.get('what') or '').split(':')[0]] = ms(c.get('applied_at'))
    return [{'key': s['key'], 'value': value(s.get('value')), 'set': s.get('level') not in ('default', None), 'at': when.get(s['key']),
             'about': (about.get(s['key']) or '').replace('`', '')} for s in whole(raw, 'settings').get('nestbox') or []]


MAIN = ('permissions.defaultMode', 'sandbox.enabled', 'model', 'permissions.deny')


def folder_settings(names):
    """The main Claude Code settings in effect in each folder, with where each comes from; or {'error': why not}."""
    out = {}
    for name in names:
        answer = query('folder settings', name)
        if error(answer):
            out[name] = {'error': error(answer)}
            continue
        found = (answer.get('claude_code') or {}).get('rows') or []
        # The start mode set in nestbox is folder.permission_mode or entry.permission_mode, and stands in place of Claude Code's.
        keys = ((MAIN[0] if r['key'].endswith('.permission_mode') else r['key'], r) for r in found)
        out[name] = {key: [in_words(r), (r.get('levels') or [''])[-1]] for key, r in keys if key in MAIN}
    return out


def in_words(row):
    """The value of a Claude Code setting: a list of rules as their number."""
    count, v = row.get('count'), row.get('value', 'unknown')  # left out: it could not be read
    if count is not None:
        return f'{count} rule' + ('' if count == 1 else 's')
    if isinstance(v, bool):
        return 'on' if v else 'off'
    return '' if v is None else str(v)
