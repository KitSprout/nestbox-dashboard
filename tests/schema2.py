"""The answers of fake.py as Nestbox 0.5.0 gives them (schema 2); fake.py itself has them as earlier versions do.

It follows the form and not the page: a field the default answer lacks is left out here too, unless --verbose or
--fields asks for it, and one it has is there even when it says nothing.
"""
import json
import re

# Each list: its name in schema 1, the fields of a row, and those --verbose adds; `new<old` is a field with another name.
LISTS = {
    'login': ('logins', 'state expires read_at<observed_at account_changed account', 'source'),
    'usage history': ('records', 'login state reason read_at figures_at<cached quotas', 'id trigger reused reuse_reason source plan answer'),
    'folders': ('folders', 'folder<short path enabled<state expires subscribe', ''),
    'folders states': ('states', 'folder state reason since<from until', ''),
    'folders history': ('days', 'folder day restarts unplanned_restarts offline_seconds unobserved_seconds versions', ''),
    'sessions': ('sessions', 'id address title folder kind state activity last_signal_at started_at ended_at turns model context', ''),
    'events': ('events', 'id code kind folder what todo needs_user state created_at<started_at updated_at closed_at<ended_at marked_by', 'brief'),
    'changes': ('changes', 'id kind target state reason what folder asked_by confirmed_by created_at decided_at applied_at expires_at old new',
                'statement<description revert_of reverted_by'),
    'inbox': ('messages', 'id kind created_at reply_to labels expires_at state state_changed_at claimed_by from from_title to text text_truncated next',
              'source target body source_msg_id handling ended claimed_at read_by target_removed history replies'),
    'settings keys': ('keys', 'key<name default scope effect confirm<confirmation what<description', 'reserved'),
    'extensions': ('extensions', 'name version state reason description source in_place settings commands messages report', 'docs'),
}
HOST = 'summary nestbox_version claude_code keeper logins unread_messages long_claimed_messages late_reports zone pending_changes'
FOLDER = ('folder<short state reason limited claude_version<version pending_version other_nestbox_version needs_restart pending_action '
          'settings_rolled_back last_restart expires memory_mb logs_mb sessions')
CHECKS = 'channel mode last_check_at last_outcome last_success_at check_warning'


def pick(o, fields):
    pairs = [(f.split('<') * 2)[:2] for f in fields.split()]
    return {new: o.get(old) for new, old in pairs}


def none(o):
    """An empty text is null, and a value that could not be read is null and named in not_read."""
    if isinstance(o, list):
        return [none(x) for x in o]
    if not isinstance(o, dict):
        return None if o == '' else o
    unread = [k for k, v in o.items() if v == 'unknown' and k not in ('state', 'summary')]
    return {**{k: None if k in unread else none(v) for k, v in o.items()}, **({'not_read': unread} if unread else {})}


def person(name, address=None):
    """Who asked, confirmed or marked: an address, or a word such as terminal."""
    return address or re.sub(r' \(pid \d+\)$', '', name or '')


def value(text):
    """A setting's value as JSON, from the text of a settings file."""
    return json.loads(re.sub(r'(\w+) = ', r'"\1": ', text)) if text else None


def row(query, o):
    if query == 'folders':
        return {**o, 'state': o['state'] == 'enabled'}
    if query == 'events':
        return {**o, 'state': {'resolved': 'closed', '': 'record'}.get(o['state'], o['state']), 'marked_by': person(o.get('marked_by'), o.get('marked_by_address'))}
    if query == 'changes':
        return {**o, 'asked_by': person(o['asked_by'], o.get('source')), 'confirmed_by': person(o.get('confirmed_by'), o.get('confirmed_by_address'))}
    if query == 'inbox':
        names = o.get('session_addresses') or {}
        steps = [{'at': h['at'], 'action': h['what'], 'by': names.get(h.get('by'), h.get('by')), 'state': h.get('state'), 'note': h.get('note')} for h in o.get('history') or []]
        return {**o, 'history': steps, 'text_truncated': o['text'] != o['body']}
    if query == 'extensions':
        return {**o, 'settings': [{'key': s['key'], 'value': s['value'], 'set': s.get('set')} for s in o['settings']],
                'commands': [{k: v for k, v in c.items() if k != 'help'} for c in o['commands']]}
    return o


def settings(o):
    out = {'folder': None, 'nestbox': [], 'no_effect': [], 'folders': o.get('folders', []), 'claude_code': None}
    out['nestbox'] = [{'key': s['key'], 'value': value(s['value']), 'level': s['scope'] if s['set'] else 'default'} for s in o.get('nestbox', [])]
    if 'rows' in o:
        rows = []
        for r in o['rows']:
            count = re.match(r'(\d+) \w+$', r['value'])
            try:
                said = json.loads(r['value'])
            except ValueError:
                said = r['value']
            rows.append({'key': r['key'], 'value': None if count else said, 'count': int(count[1]) if count else None, 'levels': r['levels']})
        out.update(folder=o['folder'], claude_code={'claude_version': '2.1.353', 'path': '', 'rows': rows, 'other_keys': 0, 'warnings': [], 'denied_tools': [], 'notes': [], 'restart': None})
    return out


def whole(query, o):
    """An answer that is no list."""
    if query == 'inbox read':
        return pick(row('inbox', o), LISTS['inbox'][1] + ' ' + LISTS['inbox'][2])
    if query == 'settings':
        return settings(o)
    if query == 'update':
        return {'claude_code': pick(o['claude'], 'version<in_use ' + CHECKS), 'nestbox': pick(o['nestbox'], 'version switching_to switching_done_at other_version_in ' + CHECKS)}
    if query == 'backup':
        last = o.get('last')
        return {**pick(o, 'destination schedule keep_count keep_age running next_at'), 'last': last and pick(last, 'at trigger destination run_dir files copied copied_bytes<bytes result what<message')}
    if query == 'status':
        return {'host': o['host']['name'], 'observed_at': o['host'].get('observed_at'), **pick(o['host'], HOST), 'not_read': [],
                'folders': [{'not_read': [], **none(pick(f, FOLDER))} for f in o['folders']], 'events': []}
    raise KeyError(query)


def answer(query, o, verbose, fields):
    """What `nestbox <query> --json` says, from the same answer in schema 1."""
    if query not in LISTS:
        return none({'schema': 2, 'host': 'home-server', **whole(query, o)})
    old, default, more = LISTS[query]
    names = [f.split('<')[0] for f in (default + ' ' + more).split()]
    for f in fields or []:
        if f not in names:
            return {'error': {'code': 'bad_arguments', 'message': f'there is no field {f}; the fields are {", ".join(names)}', 'exit': 2}}
    rows = [pick(row(query, r), default + (' ' + more if verbose or fields else '')) for r in o[old]]
    if fields:
        rows = [{f: r[f] for f in fields} for r in rows]
    rest = {k: v for k, v in o.items() if k not in (old, 'schema')}
    return none({'schema': 2, 'host': 'home-server', **rest, 'rows': rows})
