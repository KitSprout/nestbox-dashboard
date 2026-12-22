"""The Extensions tab: the installed extensions from `nestbox extensions --json`, and the answers of their queries.

The page runs only queries that need nothing typed, and only those nestbox lists as runnable: nothing the browser
sends goes to an extension but the names of an extension and a command that the list holds.
"""
import time

from . import nestbox as nb

WAIT = 150  # seconds; nestbox ends a query after two minutes unless the extension gives it longer


def usage(ext, c):
    """The command as it is typed, its arguments and options named."""
    words = ['nestbox', ext, c['name']]
    for a in c.get('args') or []:
        name = f"<{a['name']}>" + ('...' if a.get('many') else '')
        words.append(f'[{name}]' if a.get('optional') else name)
    words += [f"[--{f['name']}]" for f in c.get('flags') or []]
    return ' '.join(words)


def runs(e, c):
    """Whether the page runs this command: a query of a working extension that needs nothing typed."""
    return (e.get('state') == 'ok' and c.get('kind') == 'query' and not c.get('disabled')
            and all(a.get('optional') for a in c.get('args') or []))


def who(c):
    """Who may run the command, in words."""
    if c.get('disabled'):
        return f"not run by this Nestbox: {c['disabled']}"
    if c.get('kind') == 'query':
        return 'anyone; it only reads'
    if c.get('kind') != 'action':
        return 'only you, in a terminal'
    s = c.get('sessions') or {}
    service = ('service sessions of every folder' if s.get('all')
               else 'service sessions of ' + ', '.join(s['folders']) if s.get('folders') else '')
    if service and s.get('by_hand'):
        return service + ' and sessions you open'
    if service:
        return service + '; not sessions you open'
    return 'sessions you open; no service session' if s.get('by_hand') else 'no session; only you, in a terminal'


def listing(raw):
    """What the tab shows: {'state': 'ok', 'list': [...]} or {'state': 'error', 'message': ...}."""
    answer = raw.get('extensions')
    if isinstance(answer, dict) and 'error' in answer or not isinstance(answer, dict):
        message = answer['error'].get('message') if isinstance(answer, dict) and 'error' in answer else 'no answer'
        return {'state': 'error', 'message': message or 'no answer'}
    out = []
    for e in answer.get('extensions') or []:
        out.append({
            'name': e.get('name', ''), 'version': e.get('version', ''), 'state': e.get('state', ''), 'reason': e.get('reason', ''),
            'description': e.get('description', ''), 'source': e.get('source', ''), 'in_place': bool(e.get('in_place')),
            'settings': [{'key': s.get('key', ''), 'value': s.get('value'), 'secret': s.get('value') is None and 'set' in s,
                          'set': bool(s.get('set'))} for s in e.get('settings') or []],
            'commands': [{'name': c.get('name', ''), 'kind': c.get('kind', ''), 'brief': c.get('brief', ''), 'usage': usage(e.get('name', ''), c),
                          'runs': runs(e, c), 'disabled': c.get('disabled', ''), 'who': who(c), 'columns': (c.get('output') or {}).get('columns') or []}
                         for c in e.get('commands') or []],
        })
    return {'state': 'ok', 'list': out}


def query(name, command):
    """One query's answer for the page: {'rows'} or {'text'}, or {'error'}; with when it was read and how long it took."""
    found = nb.ask('extensions')
    ext = next((e for e in found.get('extensions') or [] if e.get('name') == name), None) if isinstance(found, dict) else None
    c = next((c for c in (ext or {}).get('commands') or [] if c.get('name') == command), None)
    if not ext or not c or not runs(ext, c):
        return None  # not one the page runs
    start = time.time()
    answer = nb.ask(name, *command.split(), timeout=WAIT)
    out = {'at': int(start * 1000), 'took': int((time.time() - start) * 1000)}
    if isinstance(answer, dict) and 'error' in answer:
        message = answer['error'].get('message') or 'it failed'
        if 'timed out' in message:
            message = f'no answer within {WAIT} seconds'
        return {**out, 'error': message}
    if isinstance(answer, dict) and 'rows' in answer:
        return {**out, 'rows': answer['rows'] or []}
    if isinstance(answer, dict) and 'text' in answer:
        return {**out, 'text': answer['text'] or ''}
    return {**out, 'error': 'the answer could not be read'}
