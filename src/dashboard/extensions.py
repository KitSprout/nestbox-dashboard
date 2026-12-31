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


def runs(c):
    """Whether the page runs this command: a query that needs nothing typed. Nestbox refuses one of an extension that cannot be used."""
    return c.get('kind') == 'query' and not c.get('disabled') and all(a.get('optional') for a in c.get('args') or [])


def who(c, allowed):
    """Who may run the command, in words; allowed is what the user chose for each action."""
    if c.get('disabled'):
        return f"not run by this Nestbox: {c['disabled']}"
    if c.get('kind') == 'query':
        return 'anyone; it only reads'
    if c.get('kind') != 'action':
        return 'only you, in a terminal'
    chosen = (allowed or {}).get(c.get('name')) or {}
    if chosen.get('all'):
        return 'sessions of every folder'
    return 'sessions of ' + ', '.join(chosen['folders']) if chosen.get('folders') else 'no session; only you, in a terminal'


def setting(key, value):
    secret = isinstance(value, dict)  # of a secret only whether it is set is told
    return {'key': key, 'value': None if secret else value, 'secret': secret, 'set': secret and bool(value.get('set'))}


def listing(raw):
    """What the tab shows: {'state': 'ok', 'list': [...]} or {'state': 'error', 'message': ...}."""
    message = nb.error(raw['extensions'])
    if message:
        return {'state': 'error', 'message': message}
    out = []
    for e in nb.rows(raw, 'extensions'):
        name, choices, health, report = e.get('name') or '', e.get('choices') or {}, e.get('health'), e.get('report')
        out.append({
            'name': name, 'version': e.get('version') or '', 'state': e.get('state') or '', 'reason': e.get('reason') or '',
            'description': e.get('description') or '', 'source': e.get('source') or '', 'in_place': bool(e.get('in_place')),
            'settings': [setting(k, v) for k, v in (choices.get('settings') or {}).items()],
            'service': e.get('service'), 'health': health and {**health, 'at': nb.ms(health.get('at'))}, 'page': (e.get('page') or {}).get('url'),
            'sends': (e.get('messages') or {}).get('send'), 'report': report and {**report, 'last_at': nb.ms(report.get('last_at')), 'on': (choices.get('report') or {}).get('on')},
            'commands': [{'name': c.get('name') or '', 'kind': c.get('kind') or '', 'brief': c.get('brief') or '', 'usage': usage(name, c),
                          'runs': runs(c), 'disabled': c.get('disabled') or '', 'who': who(c, choices.get('sessions')), 'columns': (c.get('output') or {}).get('columns') or []}
                         for c in e.get('commands') or []],
        })
    return {'state': 'ok', 'list': out}


def query(name, command):
    """One query's answer for the page: {'rows'} or {'text'}, or {'error'}; with when it was read and how long it took."""
    ext = next((e for e in nb.rows({'extensions': nb.query('extensions')}, 'extensions') if e.get('name') == name), None)
    c = next((c for c in (ext or {}).get('commands') or [] if c.get('name') == command), None)
    if not c or not runs(c):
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
