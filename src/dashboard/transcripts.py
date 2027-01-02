"""What each session used, estimated from Claude Code's transcripts.

Claude Code deletes transcripts after 30 days by default, so the totals of each day are kept in a file of
this program, when it has a data folder. The form of the transcripts is not documented: what cannot be read is left out.
"""
import hashlib
import json
import os
import re
import threading
import time

from .nestbox import DAY, HOUR, MIN, ms

# Dollars for a million input tokens, and what reading the cache costs of that; the first match counts.
# https://platform.claude.com/docs/en/about-claude/pricing, 2026-12-22. Only the ratios matter here.
PRICES = [
    ('fable-5-2', 8, .025), ('mythos-5-2', 8, .025), ('fable-5-1', 10, .025), ('mythos-5-1', 10, .025),
    ('fable', 10, .1), ('mythos', 10, .1), ('opus-5-6', 4, .05), ('opus-5-5', 4, .05), ('opus-4-1', 15, .1), ('opus', 5, .1),
    ('sonnet-5-6', 2, .05), ('sonnet-5-5', 2, .05), ('sonnet-5', 2, .1), ('sonnet', 3, .1), ('haiku-5-5', .1, .1), ('haiku', 1, .1),
]
OTHER = (4, .05)
LONG = 200_000  # a context from which /clear pays
PAUSE = 10 * MIN  # a session without a call for this long counts as not active
KEPT = 400  # days
ADDRESS = re.compile(r"This session's address in nestbox is (\S+)\.(?:\s|$)")  # what Nestbox tells a session at its start
WORDS = 40  # characters of a first message that stand for a title


def cost(model, usage):
    """One call's cost, the part of it for reading context again, and the part of that beyond LONG."""
    price, read_rate = next(((p, r) for name, p, r in PRICES if name in (model or '')), OTHER)
    fresh, made, read = (usage.get(k) or 0 for k in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
    if 'haiku-5-5' in (model or '') and fresh + made + read > 100_000:
        price *= 5
    hour = min(made, (usage.get('cache_creation') or {}).get('ephemeral_1h_input_tokens') or 0)
    again = price * read_rate * read
    total = price * (fresh + 2 * hour + 1.25 * (made - hour) + 5 * (usage.get('output_tokens') or 0)) + again
    return total, again, again * max(0, read - LONG) / read if read else 0, fresh + made + read


def first_words(o):
    """The first words of what the user typed; nothing for a line Claude Code wrote itself."""
    if o.get('isMeta') or o.get('isSidechain') or o.get('isCompactSummary'):
        return ''
    said = (o.get('message') or {}).get('content')
    if isinstance(said, list):
        said = ' '.join(b.get('text') or '' for b in said if isinstance(b, dict) and b.get('type') == 'text')
    said = ' '.join(said.split()) if isinstance(said, str) else ''
    if said.startswith('<command-message>'):  # a skill or a command of the user's
        said = ' '.join(re.findall(r'<command-(?:name|args)>(.*?)</command-', said))
    if said.startswith(('<', '[Request interrupted')):  # a command, a notice or another session's message
        return ''
    said = re.sub(r'(?<![\w/.:~-])[~/][!-~]*/(?=[!-~])', '…/', said, flags=re.ASCII)  # of a path, its last part
    if len(said) <= WORDS:
        return said
    at = said[:WORDS + 1].rfind(' ')
    return said[:at if at >= WORDS // 2 else WORDS] + '…'


def midnight(t):
    """The start of a time's day in this computer's zone."""
    d = time.localtime(t / 1000)
    return int(time.mktime((d.tm_year, d.tm_mon, d.tm_mday, 0, 0, 0, 0, 0, -1))) * 1000


def day_name(t):
    return time.strftime('%Y-%m-%d', time.localtime(t / 1000))


def summed(calls):
    """Calls of one session (time, total, again, beyond, context) as one total."""
    calls = sorted(calls)
    blocks = []
    for c in calls:
        if blocks and c[0] - blocks[-1][1] <= PAUSE:
            blocks[-1][1] = c[0]
        else:
            blocks.append([c[0], c[0]])
    return {'calls': len(calls), 'cost': sum(c[1] for c in calls), 'again': sum(c[2] for c in calls),
            'beyond': sum(c[3] for c in calls), 'context': max(c[4] for c in calls), 'blocks': blocks}


def joined(totals):
    """Totals of one session on several days, in order, as one."""
    blocks = []
    for b in sorted(b for t in totals for b in t['blocks']):
        if blocks and b[0] - blocks[-1][1] <= PAUSE:
            blocks[-1] = [blocks[-1][0], max(blocks[-1][1], b[1])]
        else:
            blocks.append(b)
    return {**{k: sum(t[k] for t in totals) for k in ('calls', 'cost', 'again', 'beyond')},
            'context': max(t['context'] for t in totals), 'blocks': blocks}


class Transcripts:
    def __init__(self, claude, data):
        self.root = os.path.join(claude, 'projects')
        self.file = os.path.join(data, 'daily-totals.json') if data else None
        self.lock = threading.Lock()
        self.read_to = {}  # file: the byte read up to
        self.calls = {}  # message id: (session, (time, total, again, beyond, context))
        self.about = {}  # session: its title or first words, folder, address, Remote Control id and whose it is
        self.days = {}  # day: {session: total}
        self.since = 0
        self.saved = None
        self.old, self.kept = False, set()  # whether the file is from before 1.2.1, and its sessions
        try:
            with open(self.file or os.devnull) as f:
                kept = json.load(f)
            self.days, self.about = kept['days'], kept['sessions']
            self.old, self.kept = kept.get('schema', 1) < 3, set(self.about)
            self.since = min(midnight(time.time() * 1000 - DAY), midnight(kept['at']))
        except (OSError, ValueError, KeyError):
            pass

    def refresh(self, now=None):
        """Reads what was added to the transcripts, and saves the totals of the days it touches."""
        now = now or int(time.time() * 1000)
        with self.lock:
            found = []
            for folder, _, names in os.walk(self.root):
                for path in (os.path.join(folder, n) for n in names if n.endswith('.jsonl')):
                    try:
                        found.append((os.path.getmtime(path), path))
                    except OSError:
                        pass
            for _, path in sorted(found):  # the oldest first, so that a copy comes after its original
                try:
                    self.read(path)
                except OSError:
                    pass
            self.total(now)

    def read(self, path):
        info = os.stat(path)
        at = self.read_to.get(path, 0)
        if info.st_size == at or not at and info.st_mtime * 1000 < self.since and not self.unread(path):
            return
        with open(path, 'rb') as f:
            f.seek(at if at <= info.st_size else 0)
            at = f.tell()
            for line in f:
                if not line.endswith(b'\n'):
                    break  # still being written
                at += len(line)
                if any(word in line for word in (b'"usage"', b'-title"', b'"bridge-session"', b'"user"', b'address in nestbox is', b'"session-owner"')):
                    self.take(line)
        self.read_to[path] = at

    def unread(self, path):
        """Whether the kept totals are from before addresses and accounts were read, and this transcript is of one of their sessions."""
        return self.old and os.path.basename(path)[:-len('.jsonl')] in self.kept

    def take(self, line):
        try:
            o = json.loads(line)
            kind, session = o.get('type'), o.get('sessionId')
        except (ValueError, AttributeError):
            return
        if not isinstance(session, str):
            return
        if kind in ('ai-title', 'custom-title'):
            title = o.get('customTitle') or o.get('aiTitle')
            me = self.about.setdefault(session, {})
            if title and (kind == 'custom-title' or not me.get('named')):
                me.update(title=title, **({'named': True} if kind == 'custom-title' else {}))
        elif kind == 'bridge-session':
            self.about.setdefault(session, {})['remote'] = o.get('bridgeSessionId')
        elif kind == 'session-owner':  # the account it was begun under; as a hash, which names nobody
            for name in ('organization', 'account'):
                it = o.get(name + 'Uuid')
                if isinstance(it, str) and it.strip():
                    self.about.setdefault(session, {})[name] = hashlib.sha256(it.strip().encode()).hexdigest()
        elif kind == 'attachment':
            told = o.get('attachment') or {}
            if told.get('type') == 'hook_additional_context':
                for found in (ADDRESS.match(c) for c in told.get('content') or [] if isinstance(c, str)):
                    if found:
                        self.about.setdefault(session, {})['address'] = found[1]
        elif kind == 'user':
            if not self.about.get(session, {}).get('first'):
                words = first_words(o)
                if words:
                    self.about.setdefault(session, {})['first'] = words
        elif kind == 'assistant':
            m, t = o.get('message') or {}, ms(o.get('timestamp'))
            if not t or t < self.since or not isinstance(m.get('usage'), dict) or m.get('model') == '<synthetic>':
                return
            if self.calls.get(m.get('id'), (session,))[0] != session:
                return  # a session that went on from a copy of another has its calls too
            total, again, beyond, context = cost(m.get('model'), m['usage'])
            self.calls[m.get('id')] = (session, (t, total, again, beyond, context))
            if o.get('cwd') and not o.get('isSidechain'):
                self.about.setdefault(session, {}).setdefault('path', o['cwd'])

    def total(self, now):
        fresh = {}
        for session, call in self.calls.values():
            fresh.setdefault(day_name(call[0]), {}).setdefault(session, []).append(call)
        for day, sessions in fresh.items():
            kept = self.days.setdefault(day, {})
            for session, calls in sessions.items():
                # A transcript deleted by hand does not take back what was counted.
                if len(calls) >= kept.get(session, {}).get('calls', 0):
                    kept[session] = summed(calls)
        for day in [d for d in self.days if d < day_name(now - KEPT * DAY)]:
            del self.days[day]
        used = {s for day in self.days.values() for s in day}
        about = {s: {k: v for k, v in a.items() if k != 'first' or not a.get('title')} for s, a in self.about.items() if s in used}
        state = {'schema': 3, 'days': self.days, 'sessions': about}
        text = json.dumps(state, ensure_ascii=False, sort_keys=True)
        yesterday = midnight(now - DAY)
        if text != self.saved or self.since < yesterday:
            if self.file:
                os.makedirs(os.path.dirname(self.file), exist_ok=True)
                new = f'{self.file}.{os.getpid()}'  # a page opened beside the one in the background writes it too
                with open(new, 'w') as f:
                    f.write(json.dumps({**state, 'at': now}, ensure_ascii=False))
                os.replace(new, self.file)
            self.saved = text
            self.since = max(self.since, yesterday)
            self.calls = {i: c for i, c in self.calls.items() if c[1][0] >= self.since}

    def owners(self):
        """The sessions whose transcripts say whose they are: the names Nestbox can have for each, and the organization."""
        with self.lock:
            return [((s, a.get('remote'), a.get('address')), a['organization']) for s, a in self.about.items() if a.get('organization')]

    def sessions(self, days, now):
        """Each session's total in the last 24 hours, or on the last so many days."""
        with self.lock:
            mine = {}
            if days == 1:
                for session, call in self.calls.values():
                    if call[0] > now - DAY:
                        mine.setdefault(session, []).append(call)
                totals = {s: summed(c) for s, c in mine.items()}
            else:
                first = day_name(midnight(now) - (days - 1) * DAY + 2 * HOUR)
                for day in sorted(d for d in self.days if d >= first):
                    for session, t in self.days[day].items():
                        mine.setdefault(session, []).append(t)
                totals = {s: joined(t) for s, t in mine.items()}
            return [{'id': s, **self.about.get(s, {}), **t} for s, t in totals.items()]
