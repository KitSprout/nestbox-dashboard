"""Run with: python3 -m unittest discover tests"""
import ast
import glob
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))

from dashboard import data  # noqa: E402
from dashboard import extensions as ext  # noqa: E402
from dashboard import nestbox as nb  # noqa: E402
from dashboard import server  # noqa: E402
from dashboard.nestbox import DAY, HOUR, MIN  # noqa: E402
from dashboard.transcripts import Transcripts, cost, day_name, first_words, joined, midnight  # noqa: E402

NOW = 1_797_690_000_000


def iso(t):
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t / 1000)) + '.%03dZ' % (t % 1000)


class Reading(unittest.TestCase):
    def test_times(self):
        self.assertEqual(nb.ms('2026-12-19T13:40:18.13Z'), nb.ms('2026-12-19T21:40:18.130+08:00'))
        self.assertEqual(nb.ms('2026-12-19T15:51:28.801681542Z') % 1000, 801)
        self.assertIsNone(nb.ms(''))

    def test_values(self):
        for value, want in ((None, 'not set'), ([], 'none'), ('2160h', '90d'), ('10m', '10m'), (14, '14'), (True, 'on'), ('03:30', '03:30'), ([7, 3], '7, 3'),
                            ([{'from': 'extension:nas'}], '{ from = "extension:nas" }')):
            self.assertEqual(nb.value(value), want)

    def test_old_python(self):
        # macOS brings Python 3.9.
        paths = glob.glob(os.path.join(HERE, '..', 'src', '**', '*.py'), recursive=True)
        self.assertGreater(len(paths), 5)
        for path in paths:
            with open(path) as f:
                ast.parse(f.read(), feature_version=(3, 9))


class Extensions(unittest.TestCase):
    def test_usage_and_who(self):
        c = {'name': 'add', 'kind': 'action', 'args': [{'name': 'text'}, {'name': 'more', 'optional': True, 'many': True}], 'flags': [{'name': 'title'}]}
        self.assertEqual(ext.usage('notes', c), 'nestbox notes add <text> [<more>...] [--title]')
        self.assertEqual(ext.who(c, {'add': {'all': False, 'folders': ['entry', 'web']}}), 'sessions of entry, web')
        self.assertEqual(ext.who(c, {'add': {'all': True}}), 'sessions of every folder')
        for nobody in (None, {}, {'add': {'all': False, 'folders': []}}):
            self.assertEqual(ext.who(c, nobody), 'no session; only you, in a terminal')
        self.assertEqual(ext.who({**c, 'kind': 'query', 'disabled': 'needs Nestbox 0.6.0'}, None), 'not run by this Nestbox: needs Nestbox 0.6.0')

    def test_only_queries_that_need_nothing_typed_run(self):
        self.assertTrue(ext.runs({'kind': 'query', 'args': [{'name': 'a', 'optional': True}]}))
        for c in ({'kind': 'query', 'args': [{'name': 'a'}]}, {'kind': 'action'}, {'kind': None}, {'kind': 'query', 'disabled': 'needs more'}):
            self.assertFalse(ext.runs(c), c)

    def test_listing(self):
        self.assertEqual(ext.listing({'extensions': {'error': {'message': 'broken'}}}), {'state': 'error', 'message': 'broken'})
        self.assertEqual(ext.listing({'extensions': {'schema': 3, 'rows': []}}), {'state': 'ok', 'list': []})


class Forecast(unittest.TestCase):
    reset = NOW + 3 * DAY

    def of(self, *readings, now=NOW):
        return nb.forecast([[NOW - int(h * HOUR), 0, p] for h, p in readings], {'week': self.reset}, now)

    def test_runs_out(self):
        f = self.of((24, 14), (12, 30), (0, 50))
        self.assertEqual(f['state'], 'short')
        self.assertAlmostEqual(f['pace'], 36)
        self.assertAlmostEqual((f['full'] - NOW) / DAY, 50 / 36)
        self.assertEqual(f['day'], 36)

    def test_lasts(self):
        f = self.of((48, 20), (0, 30))
        self.assertEqual(f['state'], 'lasts')
        self.assertAlmostEqual(f['left'], 55)

    def test_other_states(self):
        self.assertEqual(self.of((24, 90), (0, 100))['state'], 'full')
        self.assertEqual(self.of((24, 14), (0, 50), now=self.reset + HOUR)['state'], 'stale')
        self.assertAlmostEqual(self.of((3, 14), (0, 48))['pace'], 12)  # few readings: from the empty limit at its start
        self.assertIsNone(nb.forecast([], {}, NOW))
        self.assertEqual(nb.forecast([[NOW, None, 0]], {'week': None}, NOW)['state'], 'new')
        self.reset = NOW + 7 * DAY - 3 * HOUR
        self.assertEqual(self.of((2, 1), (0, 5))['state'], 'early')

    def test_readings_before_the_reset_do_not_count(self):
        self.reset = NOW + 6 * DAY  # this week is a day old
        f = self.of((30, 95), (20, 2), (0, 20))
        self.assertAlmostEqual(f['pace'], 20)

    def test_emptied_before_its_time(self):
        self.assertAlmostEqual(self.of((40, 60), (25, 70), (24, 0), (0, 12))['pace'], 12)

    def test_full_five_hours(self):
        reset = NOW - 5 * HOUR
        usage = [[NOW - 7 * HOUR, 90, 1], [NOW - 6 * HOUR, 100, 1], [NOW - 4 * HOUR, 2, 1], [NOW, 100, 1]]
        resets = [(reset, 0)] * 2 + [(NOW + HOUR, 0)] * 2
        self.assertEqual(nb.full_times(usage, resets, NOW - DAY, NOW), [[NOW - 6 * HOUR, reset], [NOW, None]])


class States(unittest.TestCase):
    def test_the_log_fills_in_what_was_before_the_record(self):
        def change(t, state, folder='a'):
            return [t, 'log', 'info', folder, '', {'op': 'status.change', 'scope': 'folder', 'state': state}]
        begun = NOW - HOUR
        raw = {'states': {'rows': [{'folder': 'a', 'state': 'online', 'since': iso(begun), 'until': None}]}}
        recs = [change(NOW - 9 * HOUR, 'unknown'), change(NOW - 9 * HOUR + 30, 'online'), change(NOW - 8 * HOUR, 'unknown'), change(NOW - 8 * HOUR + 30, 'online'),
                change(NOW - 7 * HOUR, 'down'), change(NOW - 6 * HOUR, 'online'), [NOW - 5 * HOUR, 'log', 'info', '', '', {'op': 'keeper.stop'}],
                change(NOW - 4 * HOUR, 'unknown'), change(NOW - 4 * HOUR + 30, 'online')]
        got = nb.stretches(raw, recs, [], NOW)['a']
        self.assertEqual([s[0] for s in got], ['starting', 'online', 'down', 'online', 'unobserved', 'starting', 'online', 'online'])
        self.assertEqual(got[-2][2], begun)
        self.assertEqual(nb.restarts([], {'a': got})['a'], [NOW - 4 * HOUR])
        out = nb.outages({'a': got}, NOW - DAY, NOW)
        self.assertEqual([(o['from'], o['until']) for o in out], [(NOW - 7 * HOUR, NOW - 6 * HOUR)])

    def test_sleep_is_cut_out(self):
        self.assertEqual(nb.cut([['online', 0, 100, None]], [[20, 30], [90, 120]]),
                         [['online', 0, 20, None], ['unobserved', 20, 30, None], ['online', 30, 90, None], ['unobserved', 90, 100, None]])
        self.assertEqual(nb.cut([['down', 0, 100, 'x']], [[20, 30]]), [['down', 0, 100, 'x']])
        self.assertEqual(nb.gaps([], [NOW - 3 * HOUR, NOW - HOUR, NOW - 50 * MIN], 10 * MIN), [[NOW - 3 * HOUR, NOW - HOUR]])


    def test_sleep_is_taken_out_only_before_nestbox_s_own_record(self):
        def at(hours):
            return NOW - int(hours * HOUR)
        raw = {'states': {'rows': [{'folder': 'web', 'state': 'online', 'reason': None, 'since': iso(at(10)), 'until': None}]}}
        recs = [[at(20), 'log', 'info', 'web', '', {'op': 'status.change', 'scope': 'folder', 'state': 'online'}]]
        got = nb.stretches(raw, recs, [[at(18), at(17)], [at(5), at(3)]], NOW)
        self.assertEqual([(s[0], (NOW - s[1]) / HOUR, (NOW - s[2]) / HOUR) for s in got['web']], [('online', 20, 18), ('unobserved', 18, 17), ('online', 17, 10), ('online', 10, 0)])

    def test_updates_have_two_names_in_the_log(self):
        recs = [[n, 'log', 'info', '', '', x] for n, x in enumerate((
            {'op': 'selfupdate.warden', 'from': '0.4.0', 'to': '0.4.1'}, {'op': 'claudever.version', 'state': 'active', 'version': '2.1.349'},
            {'op': 'nestbox.warden', 'from': '0.4.1', 'to': '0.5.0'}, {'op': 'claude.version', 'state': 'trial', 'version': '2.1.353'}, {'op': 'claude.version', 'state': 'in_use', 'version': '2.1.353'}))]
        self.assertEqual(nb.updates(recs), [[0, 'Nestbox', '0.4.1', '0.4.0'], [1, 'Claude Code', '2.1.349', None], [2, 'Nestbox', '0.5.0', '0.4.1'], [4, 'Claude Code', '2.1.353', '2.1.349']])


class Totals(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.claude, self.kept = os.path.join(self.dir.name, 'claude'), os.path.join(self.dir.name, 'kept')
        os.makedirs(os.path.join(self.claude, 'projects', 'p'))
        self.file = os.path.join(self.claude, 'projects', 'p', 's.jsonl')
        self.now = int(time.time() * 1000)

    def write(self, *calls, end='\n'):
        with open(self.file, 'a') as f:
            for name, t, out in calls:
                f.write(json.dumps({'type': 'assistant', 'sessionId': 's', 'timestamp': iso(t), 'cwd': '/x', 'message': {
                    'id': name, 'model': 'claude-opus-5-5', 'usage': {'input_tokens': 0, 'output_tokens': out}}}) + end)

    def test_prices(self):
        usage = {'input_tokens': 100, 'output_tokens': 10, 'cache_read_input_tokens': 400_000, 'cache_creation_input_tokens': 30, 'cache_creation': {'ephemeral_1h_input_tokens': 20}}
        total, again, beyond, context = cost('claude-opus-5-5', usage)
        self.assertAlmostEqual(total, 4 * (100 + 2 * 20 + 1.25 * 10 + 50 + .05 * 400_000))
        self.assertAlmostEqual(again, 4 * .05 * 400_000)
        self.assertAlmostEqual(beyond, again / 2)
        self.assertEqual(context, 400_130)

    def test_every_model_has_its_own_price(self):
        read = {'input_tokens': 100, 'cache_read_input_tokens': 1000}
        for model, price, rate in (('claude-fable-5-2', 8, .025), ('claude-opus-5-6', 4, .05), ('claude-opus-5-5', 4, .05), ('claude-opus-5', 5, .1), ('claude-opus-4-8', 5, .1),
                                   ('claude-sonnet-5-6', 2, .05), ('claude-sonnet-5-5', 2, .05), ('claude-sonnet-5', 2, .1), ('claude-sonnet-4-6', 3, .1), ('claude-haiku-5-5', .1, .1)):
            self.assertAlmostEqual(cost(model, read)[0], price * (100 + rate * 1000), msg=model)

    def test_a_reply_counts_once_and_a_line_being_written_later(self):
        t = Transcripts(self.claude, self.kept)
        self.write(('m1', self.now - HOUR, 5), ('m1', self.now - HOUR, 7))
        self.write(('m2', self.now - MIN, 1), end='')
        t.refresh(self.now)
        self.assertEqual([(s['calls'], s['cost']) for s in t.sessions(1, self.now)], [(1, 4 * 5 * 7)])
        with open(self.file, 'a') as f:
            f.write('\n')
        t.refresh(self.now)
        self.assertEqual(t.sessions(1, self.now)[0]['calls'], 2)
        self.assertEqual(t.sessions(1, self.now)[0]['blocks'], [[self.now - HOUR] * 2, [self.now - MIN] * 2])

    def test_a_copied_transcript_counts_once(self):
        self.write(('m1', self.now - HOUR, 5), ('m2', self.now - HOUR, 5))
        Transcripts(self.claude, self.kept).refresh(self.now)
        os.utime(self.file, (self.now / 1000 - 60,) * 2)
        with open(self.file) as f:
            copied = f.read().replace('"sessionId": "s"', '"sessionId": "copy"')
        with open(os.path.join(os.path.dirname(self.file), 'a-copy.jsonl'), 'w') as f:
            f.write(copied + copied.splitlines()[0].replace('"m1"', '"m3"') + '\n')
        t = Transcripts(self.claude, self.kept)
        t.refresh(self.now)
        for days in (1, 7):
            self.assertEqual({s['id']: s['calls'] for s in t.sessions(days, self.now)}, {'s': 2, 'copy': 1})

    def test_totals_stay_when_the_transcript_is_gone(self):
        self.write(('m0', self.now - 100 * DAY, 1), ('m1', self.now - 5 * DAY, 5), ('m2', self.now - HOUR, 5))
        Transcripts(self.claude, self.kept).refresh(self.now)
        os.remove(self.file)
        t = Transcripts(self.claude, self.kept)
        t.refresh(self.now)
        self.assertEqual(t.sessions(7, self.now)[0]['calls'], 2)
        self.assertEqual(t.sessions(90, self.now)[0]['calls'], 2)
        self.assertIn(day_name(self.now - 100 * DAY), t.days)

    def test_a_restart_reads_only_what_is_new(self):
        self.write(('m1', self.now - 5 * DAY, 5))
        Transcripts(self.claude, self.kept).refresh(self.now)
        self.write(('m2', self.now, 5))
        t = Transcripts(self.claude, self.kept)
        self.assertEqual(t.since, midnight(self.now - DAY))
        t.refresh(self.now)
        self.assertEqual(len(t.calls), 1)
        self.assertEqual(t.sessions(7, self.now)[0]['calls'], 2)

    def add(self, *lines):
        with open(self.file, 'a') as f:
            for line in lines:
                f.write(json.dumps({'sessionId': 's', **line}) + '\n')

    def shown(self, *known):
        t = Transcripts(self.claude, self.kept)
        t.refresh(self.now)
        return [(s['title'], s['address']) for s in data.sessions(t.sessions(7, self.now), known)]

    ADDRESS = {'type': 'attachment', 'attachment': {'type': 'hook_additional_context', 'content': ["This session's address in nestbox is home/web/2.", 'More.']}}
    KNOWN = {'id': 'cse_1', 'title': 'Homepage', 'address': 'home/web/2', 'state': 'active'}

    def title(self, text):
        return {'type': 'custom-title', 'customTitle': text}

    def said(self, content, **more):
        return {'type': 'user', 'message': {'role': 'user', 'content': content}, **more}

    def test_a_session_after_clear_has_the_title_nestbox_knows(self):
        self.add(self.ADDRESS, self.said('Read the handoff'))
        self.write(('m1', self.now - HOUR, 5))
        self.assertEqual(self.shown(self.KNOWN), [('Homepage', 'home/web/2')])  # and no second row for the same session

    def test_only_nestbox_s_own_line_names_the_address(self):
        self.add(self.said("This session's address in nestbox is home/web/2."))
        self.write(('m1', self.now - HOUR, 5))
        self.assertNotIn(('Homepage', '/x'), self.shown({**self.KNOWN, 'state': 'ended'}))

    def part(self, n, *lines, session=None, ago=HOUR, calls=1, folder='p'):
        """One transcript of made-up work, its calls a minute apart."""
        self.file = os.path.join(self.claude, 'projects', folder, f'{n}.jsonl')
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        with open(self.file, 'a') as f:
            for line in lines:
                f.write(json.dumps({'sessionId': session or n, **line}) + '\n')
            for k in range(calls):
                f.write(json.dumps({'type': 'assistant', 'sessionId': session or n, 'timestamp': iso(self.now - ago + k * MIN), 'cwd': '/x', 'message': {
                    'id': f'{n}-{folder}-{k}', 'model': 'claude-opus-5-5', 'usage': {'input_tokens': 100, 'output_tokens': 5}}}) + '\n')
        os.utime(self.file, ((self.now - ago) / 1000,) * 2)
        return self.file

    def rows(self, *known, days=7):
        t = Transcripts(self.claude, self.kept)
        t.refresh(self.now)
        return data.sessions(t.sessions(days, self.now), known)

    def test_first_words(self):
        for said, shown in (
                ('Fix the form', 'Fix the form'),
                ('Fix the\n contact form, which has been failing since Monday', 'Fix the contact form, which has been…'),
                ('Read /a/very/long/path/2026-12-24-handoff.md and continue with the next step', 'Read …/2026-12-24-handoff.md and…'),
                ('Read ' + 'x' * 60, 'Read ' + 'x' * 35 + '…'),
                ('讀 /a/b/handoff.md，然後改 ~/c/d.go', '讀 …/handoff.md，然後改 …/d.go'),
                ('改/a/b.go', '改…/b.go'),
                ('See https://example.com/a/b and either/or', 'See https://example.com/a/b and…'),
                ('一' * 41, '一' * 40 + '…'),
                ('<command-message>notes</command-message>\n<command-name>/notes</command-name>\n<command-args>add milk</command-args>', '/notes add milk'),
                ('<command-name>/clear</command-name>\n<command-message>clear</command-message>', ''),
                ('[Request interrupted by user]', '')):
            self.assertEqual(first_words(self.said(said)), shown)
        for mark in ('isMeta', 'isSidechain', 'isCompactSummary'):
            self.assertEqual(first_words(self.said('Hello', **{mark: True})), '')
        self.assertEqual(first_words(self.said([{'type': 'tool_result', 'content': 'x'}])), '')
        self.assertEqual(first_words(self.said([{'type': 'image'}, {'type': 'text', 'text': 'Look'}])), 'Look')

    def test_a_session_without_a_title_shows_its_first_words(self):
        self.add(self.said('<command-name>/clear</command-name>'), self.said('Fix the form'), self.said('Thanks'))
        self.write(('m1', self.now - HOUR, 5))
        self.assertEqual(self.shown(), [('Fix the form', '/x')])

    def test_a_title_goes_before_the_first_words_which_are_not_kept_then(self):
        self.add(self.said('Fix the form'), {'type': 'ai-title', 'aiTitle': 'Contact form'})
        self.write(('m1', self.now - HOUR, 5))
        self.assertEqual(self.shown(), [('Contact form', '/x')])
        with open(os.path.join(self.kept, 'daily-totals.json')) as f:
            self.assertNotIn('Fix the form', f.read())

    def test_the_parts_of_a_session_are_one_row(self):
        self.part('a', self.ADDRESS, self.title('Old name'), ago=5 * HOUR, calls=3)
        self.part('b', self.ADDRESS, self.said('Go on'), ago=3 * HOUR, calls=2)
        self.part('c', self.ADDRESS, ago=HOUR)
        self.part('d', self.said('In a terminal'), ago=2 * HOUR)
        one, other = self.rows(self.KNOWN)
        self.assertEqual((one['title'], one['address'], one['calls'], len(one['blocks'])), ('Homepage', 'home/web/2', 6, 3))
        self.assertEqual([(p['title'], p['calls']) for p in one['parts']], [('Old name', 3), ('Go on', 2), ('Homepage', 1)])
        self.assertAlmostEqual(sum(p['share'] for p in one['parts']), one['share'])
        self.assertAlmostEqual(one['share'] + other['share'], 1)
        self.assertEqual((other['title'], other['parts']), ('In a terminal', []))

    def test_a_renamed_session_has_its_new_name(self):
        self.part('a', self.ADDRESS, self.title('Old name'))
        self.assertEqual([r['title'] for r in self.rows(self.KNOWN)], ['Homepage'])
        self.assertEqual([r['title'] for r in self.rows({**self.KNOWN, 'title': 'Home'})], ['Home'])

    def test_the_parts_stay_together_without_nestbox_s_answer(self):
        self.part('a', self.ADDRESS, self.title('Old name'), ago=5 * HOUR)
        self.part('b', self.ADDRESS, self.title('New name'), ago=3 * HOUR)
        self.part('c', self.ADDRESS, self.said('Go on'))
        self.assertEqual([(r['title'], r['address'], len(r['parts'])) for r in self.rows()], [('New name', 'home/web/2', 3)])

    def test_overlapping_parts(self):
        blocks = [{'calls': 1, 'cost': 1, 'again': 0, 'beyond': 0, 'context': c, 'blocks': b} for c, b in ((5, [[0, 90 * MIN]]), (9, [[10 * MIN, 20 * MIN], [120 * MIN, 130 * MIN]]))]
        whole = joined(blocks)
        self.assertEqual((whole['calls'], whole['context'], whole['blocks']), (2, 9, [[0, 90 * MIN], [120 * MIN, 130 * MIN]]))

    def from_before(self, schema, *without):
        """Makes the kept totals what an earlier version wrote."""
        path = os.path.join(self.kept, 'daily-totals.json')
        with open(path) as f:
            kept = json.load(f)
        kept.update(schema=schema, sessions={s: {k: v for k, v in a.items() if k not in without} for s, a in kept['sessions'].items()})
        with open(path, 'w') as f:
            json.dump(kept, f)

    def owner(self, organization, account):
        return {'type': 'session-owner', 'organizationUuid': organization, 'accountUuid': account}

    def owners(self):
        """What the kept file says of whose each session is, after a start of the program."""
        self.rows()
        with open(os.path.join(self.kept, 'daily-totals.json')) as f:
            text = f.read()
        self.assertNotIn('uuid-', text)  # only hashes
        return {s: (a.get('organization'), a.get('account')) for s, a in json.loads(text)['sessions'].items()}

    def test_whose_a_session_is_stays_when_the_transcript_is_gone(self):
        def hashed(text):
            return hashlib.sha256(text.encode()).hexdigest()
        self.part('a', self.owner('uuid-1', 'uuid-2'), ago=5 * DAY)
        self.part('b', self.owner('uuid-3', None), self.owner(['x'], ' uuid-4 '), ago=5 * DAY)
        self.part('c', ago=5 * DAY)
        want = {'a': (hashed('uuid-1'), hashed('uuid-2')), 'b': (hashed('uuid-3'), hashed('uuid-4')), 'c': (None, None)}
        self.assertEqual(self.owners(), want)
        self.from_before(2, 'organization', 'account')  # what 1.2.0 wrote: the update reads the transcripts again
        days = Transcripts(self.claude, self.kept).days
        self.assertEqual(self.owners(), want)
        self.assertEqual(Transcripts(self.claude, self.kept).days, days)
        shutil.rmtree(os.path.join(self.claude, 'projects'))
        self.assertEqual(self.owners(), want)
        self.assertNotIn('organization', self.rows()[0])  # the page is not told

    def counted(self, *known):
        """What the page counts when Nestbox lists these sessions: the titles, and how many are left out."""
        t = Transcripts(self.claude, self.kept)
        t.refresh(self.now)
        got = data.used(t, {'sessions': {'rows': [{'state': 'ended', **k} for k in known]}}, 7, self.now)
        return sorted(s['title'] for s in got['sessions']), got['others'], got['mixed']

    def test_only_the_account_in_use_counts(self):
        def address(n):
            return {'type': 'attachment', 'attachment': {'type': 'hook_additional_context', 'content': [f"This session's address in nestbox is home/web/{n}."]}}
        self.part('a', self.owner('uuid-1', 'uuid-2'), self.title('Mine'), {'type': 'bridge-session', 'bridgeSessionId': 'cse_a'})
        self.part('b', self.owner('uuid-3', 'uuid-2'), self.title('Theirs'), address(2))
        self.part('c', self.owner('uuid-3', 'uuid-2'), self.title('Theirs after clear'), address(2))
        self.part('d', self.title('Of nobody known'))
        self.part('e', self.owner('uuid-1', 'uuid-2'), self.title('In no listed folder'))
        mine, theirs = {'id': 'cse_a', 'started_at': '2026-12-01T10:00:00Z'}, {'id': 'cse_b', 'address': 'home/web/2', 'started_at': '2026-12-02T10:00:00Z'}
        unknown = {'id': 'd', 'started_at': '2026-12-09T10:00:00Z'}  # Nestbox lists it under every account
        self.assertEqual(self.counted(mine, unknown), (['In no listed folder', 'Mine', 'Of nobody known'], 1, False))
        self.assertEqual(self.counted(theirs, unknown), (['Of nobody known', 'Theirs after clear'], 2, False))
        self.assertEqual(self.counted(mine, theirs)[1], 2)  # one that Nestbox does not know as another account's: the newest tells
        for known in ((), (unknown,)):
            titles, *rest = self.counted(*known)
            self.assertEqual((len(titles), rest), (4, [0, True]))

    def test_a_session_with_transcripts_of_two_accounts_tells_none(self):
        self.part('a', self.owner('uuid-1', None), self.ADDRESS)
        self.part('b', self.owner('uuid-3', None), self.ADDRESS)
        self.part('c', self.owner('uuid-3', None), self.title('Other'))
        self.assertEqual(self.counted({**self.KNOWN, 'started_at': '2026-12-02T10:00:00Z'})[1:], (0, True))
        self.assertEqual(self.counted({**self.KNOWN, 'started_at': '2026-12-02T10:00:00Z'}, {'id': 'c', 'started_at': '2026-12-01T10:00:00Z'})[1], 1)

    def test_an_update_links_the_totals_kept_by_1_1_0(self):
        old = 5 * DAY
        self.part('titled', self.ADDRESS, self.title('Old name'), ago=old, calls=3)
        self.part('two', self.ADDRESS, ago=old - 2 * HOUR, calls=2)
        self.part('agent', self.said('Look', isSidechain=True), session='two', ago=old - 2 * HOUR, folder='a')  # a second file of the session, read first
        gone = self.part('gone', self.ADDRESS, self.said('Deleted since'), ago=old - 4 * HOUR)
        self.rows()
        self.from_before(1, 'address', 'first', 'organization', 'account')
        os.remove(gone)
        for _ in range(2):  # the update, and a later start
            rows = {r['title']: r for r in self.rows(self.KNOWN)}
            self.assertEqual({t: (r['calls'], len(r['parts'])) for t, r in rows.items()}, {'Homepage': (6, 2), 'Untitled session': (1, 0)})
        t = Transcripts(self.claude, self.kept)
        t.refresh(self.now)
        self.assertEqual(t.read_to, {})  # the old transcripts are read again only once


def with_env(act, **values):
    with unittest.mock.patch.dict(os.environ, values):
        return act()


class Page(unittest.TestCase):
    """The page's data from a made-up computer."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        fake = os.path.join(HERE, 'fake.py')
        os.symlink(fake, os.path.join(cls.dir.name, 'nestbox'))
        subprocess.run([sys.executable, fake, 'transcripts', cls.dir.name], check=True)
        cls.env = unittest.mock.patch.dict(os.environ, PATH=cls.dir.name + os.pathsep + os.environ['PATH'])
        cls.env.start()
        server.Handler.transcripts = Transcripts(cls.dir.name, os.path.join(cls.dir.name, 'kept'))
        server.Handler.files = server.files()
        cls.http = server.Server(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.env.stop()
        cls.dir.cleanup()

    def get(self, path):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f'http://127.0.0.1:{self.http.server_address[1]}{path}') as a:
            body = a.read()
            return json.loads(body) if 'json' in a.headers['Content-Type'] else body

    def test_data(self):
        d = self.get('/api/data')
        self.assertEqual(d['errors'], [])
        self.assertEqual([f['name'] for f in d['folders']], ['entry', 'website', 'notes'])
        self.assertEqual([(o['folder'], o['until'] is None) for o in d['outages']], [('website', False), ('notes', True)])
        self.assertEqual(d['forecast']['state'], 'lasts')
        self.assertEqual([(m['state'], m['title'], m['from'], m['to']) for m in d['inbox']][0], ('unclaimed', 'Homepage redesign', 'home-server/website/1', 'home-server/website'))
        self.assertEqual([(m['id'], m['name'], m['text']) for m in d['inbox'] if m['state'] == 'failed'], [('msg-4', '', 'The backup is done.'), ('msg-5', '', 'what became of a message')])
        self.assertEqual([(c['id'], c['by']) for c in d['need']['changes']], [('chg-1', 'home-server/entry/2')])
        with open(os.path.join(os.path.dirname(HERE), 'nestbox-extension.json')) as f:
            self.assertEqual(d['version'], json.load(f)['version'])
        self.assertEqual([(e['id'], e['folder']) for e in d['need']['events']], [('evt-9', 'notes')])
        self.assertEqual({r[5]['id']: r[2] for r in d['range']['records'] if r[1] == 'event'}, {'evt-9': 'warn', 'evt-8': 'info', 'evt-7': 'warn', 'evt-6': 'warn'})
        self.assertAlmostEqual(sum(s['share'] for s in d['range']['sessions']), 1)
        self.assertEqual((d['host'], d['summary'], d['need']['unclaimed'], d['need']['undelivered'], d['login']['state'], d['watched']), ('home-server', 'needs_action', 1, 2, 'valid', True))
        self.assertEqual((d['need']['backup']['destination'], d['need']['backup']['last']['what']), ('/backup', 'The disk is full.'))

    def test_versions(self):
        def of(update):
            return with_env(lambda: self.get('/api/data'), FAKE_UPDATE=update)['update']
        u = of('')
        self.assertEqual([(u[p]['version'], u[p]['outcome'], u[p]['switch']) for p in ('nestbox', 'claude_code')], [('0.5.0', 'up_to_date', None), ('2.1.353', 'up_to_date', None)])
        self.assertEqual([of(stage)['claude_code']['switch']['stage'] for stage in ('canary', 'rollback', 'idle')], ['canary', 'rollback', 'rollout'])
        u = of('waiting')['nestbox']
        self.assertEqual((u['outcome'], u['reason'], u['available']), ('waiting', 'conversion', '0.6.0'))

    def test_versions_without_nestbox_s_answer(self):
        def programs(**nestbox):
            ask = nb.ask
            got = {'schema': 2, 'not_read': ['claude_code'], 'claude_code': None, 'nestbox': {'version': None, 'outcome': None, 'not_read': ['version', 'outcome'], **nestbox}}
            with unittest.mock.patch.object(nb, 'ask', lambda *words, **k: got if words[0] == 'version' else ask(*words, **k)):
                d = self.get('/api/data')
            return [p for p in ('nestbox', 'claude_code') if p in d['update']], 'version' in d['failed']
        self.assertEqual(programs(last_switch={'to': '0.5.0'}, switch=None), ([], True))
        self.assertEqual(programs(switch={'to': '0.6.0', 'stage': 'keeper'}), (['nestbox'], False))

    def test_events_and_changes_in_the_records(self):
        found = {r[5]['id']: r[5] for r in self.get('/api/range?days=7')['records'] if r[1] != 'log'}
        self.assertEqual({n: x.get('state') for n, x in found.items()}, {'chg-0': 'applied', 'chg-1': 'pending', 'evt-6': 'acknowledged', 'evt-7': 'closed', 'evt-8': 'record', 'evt-9': 'open'})
        self.assertEqual(found['evt-6']['marked_by'], 'home-server/entry/2')
        self.assertIn('closed_at', found['evt-7'])
        self.assertEqual((found['chg-0']['asked_by'], found['chg-0']['confirmed_by'], found['chg-1']['asked_by']), ('terminal', 'terminal', 'home-server/entry/2'))

    def test_folders_and_settings(self):
        d = self.get('/api/data')
        entry, website, notes = d['folders']
        self.assertEqual((website['enabled'], website['live']['claude_version'], website['live']['memory_mb'], website['expires']), (True, '2.1.353', 290, None))
        self.assertIsNone(notes['live'].get('memory_mb'))
        self.assertEqual(notes['expires']['action'], 'disable')
        self.assertEqual(website['settings'], {'permissions.defaultMode': ['acceptEdits', 'user'], 'sandbox.enabled': ['off', ''], 'model': ['opus', 'shared'], 'permissions.deny': ['3 rules', 'service']})
        self.assertEqual([notes['settings'][k][0] for k in ('model', 'sandbox.enabled')], ['unknown'] * 2)
        self.assertEqual(entry['settings']['permissions.defaultMode'], ['plan', 'entry'])  # set in nestbox, which goes before Claude Code's own
        self.assertEqual({s['key']: (s['value'], s['set']) for s in d['settings']}, {
            'host_name': ('home-server', False), 'update.restart': ('idle', True), 'plugin.by_hand': ('on', True), 'autostart': ('on', False), 'update.check_interval': ('1d', False),
            'usage.retention': ('90d', False), 'blacklist.flags': ('none', False), 'defaults.deliver': ('{ from = "extension:nas", way = "next_turn" }', True), 'defaults.spawn': ('not set', False)})
        self.assertEqual(d['settings'][1]['about'], 'When a folder restarts for an update: now or idle.')

    def test_range_and_message(self):
        r = self.get('/api/range?days=30')
        self.assertEqual((len(r['sessions']), r['others']), (43, 1))
        self.assertGreater(len(r['records']), 1000)
        r = with_env(lambda: self.get('/api/range?days=30'), FAKE_LOGIN='other')
        self.assertEqual((len(r['sessions']), r['others']), (2, 42))  # its own, and the one that does not say whose it is
        waits, m = self.get('/api/message?id=msg-0'), self.get('/api/message?id=msg-2')
        self.assertEqual((waits['unclaimed'], waits['next'], waits['text'][-8:]), ({'reason': 'put_off', 'session': 'home-server/website/3'}, None, 'I go on.'))
        self.assertEqual((m['state'], m['session'], [x['by'] for x in m['looked']], [(x['by'], x['text']) for x in m['replies']]),
                         ('answered', 'home-server/website/1', ['home-server/website/3'], [('home-server/website/1', 'Yes, since Monday.')]))
        self.assertEqual(self.get('/api/message?id=msg-4')['why'], 'nas.local did not answer')
        m = self.get('/api/message?id=msg-1')
        self.assertEqual((m['next'], m['next_at'] > time.time() * 1000), ('scheduled', True))

    def test_files(self):
        self.assertIn(b'Nestbox dashboard', self.get('/'))
        icons = re.findall(rb'<link rel="(?:icon|apple-touch-icon)" href="([^"]+)"', self.get('/'))
        self.assertEqual(len(icons), 3)
        for name, kind, start in zip(icons, ('image/x-icon', 'image/svg+xml', 'image/png'), (b'\0\0\1\0', b'<svg', b'\x89PNG')):
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{self.http.server_address[1]}/{name.decode()}') as f:
                self.assertEqual((f.headers['Content-Type'], f.read()[:len(start)]), (kind, start))
        for path in ('/api/range?days=2', '/../server.py', '/api/message?id=--help'):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.get(path)
            e.exception.close()

    def test_extensions(self):
        x = self.get('/api/data')['extensions']
        self.assertEqual(x['state'], 'ok')
        self.assertEqual([(e['name'], e['state']) for e in x['list']], [('notes', 'ok'), ('nas', 'ok'), ('weather', 'problem')])
        notes, nas, weather = x['list']
        self.assertEqual([c['runs'] for c in notes['commands']], [True, False, False, False, False])
        self.assertEqual([c['who'] for c in notes['commands'][2:]], ['sessions of every folder', 'sessions of notes, website', 'no session; only you, in a terminal'])
        self.assertEqual((nas['service']['state'], nas['health']['message'], nas['page'], nas['sends'], nas['report']['reason']), ('running', 'connected to nas.local', 'http://nas.local:5000/', 'when a disk is nearly full', None))
        self.assertEqual([c['runs'] for c in nas['commands']], [True, True, False])
        self.assertEqual(nas['settings'], [{'key': 'host', 'value': 'nas.local', 'secret': False, 'set': False}, {'key': 'port', 'value': 5000, 'secret': False, 'set': False}, {'key': 'password', 'value': None, 'secret': True, 'set': True}])
        self.assertEqual([(s['value'], s['secret']) for s in notes['settings']], [('~/notes', False), (None, False)])
        self.assertEqual(notes['source'], '~/git/notes')
        self.assertEqual(weather['commands'], [])

    def test_extension_queries(self):
        a = self.get('/api/extension?name=notes&command=list')
        self.assertEqual([r['name'] for r in a['rows']], ['venue', 'groceries'])
        self.assertIn('took', a)
        self.assertEqual(self.get('/api/extension?name=nas&command=last')['error'], 'nas.local did not answer')
        # Only what the list names as runnable: no arguments, no actions, nothing disabled, no broken extension.
        for path in ('name=notes&command=show', 'name=notes&command=add', 'name=nas&command=watch', 'name=weather&command=list',
                     'name=notes&command=list%20--help', 'name=notes', 'name=..&command=list'):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.get('/api/extension?' + path)
            e.exception.close()

    def test_no_extensions(self):
        d = with_env(lambda: self.get('/api/data'), FAKE_EXTENSIONS='none')
        self.assertEqual(d['extensions'], {'state': 'ok', 'list': []})
        self.assertEqual(d['errors'], [])

    def test_extensions_that_cannot_be_read(self):
        ask = nb.ask
        nb.ask = lambda *words, **k: {'error': {'message': 'it broke'}} if words[0] == 'extensions' else ask(*words, **k)
        try:
            d = self.get('/api/data')
        finally:
            nb.ask = ask
        self.assertEqual(d['extensions'], {'state': 'error', 'message': 'it broke'})
        self.assertEqual((d['errors'], d['failed']), (['it broke'], {'extensions': 'it broke'}))
        self.assertEqual(len(d['folders']), 3)
        self.assertEqual(d['forecast']['state'], 'lasts')

    def test_without_nestbox(self):
        ask, nb.ask = nb.ask, lambda *_, **k: {'error': {'message': 'nestbox is not running'}}
        try:
            d = self.get('/api/data')
        finally:
            nb.ask = ask
        self.assertEqual((d['errors'], d['answers']), (['nestbox is not running'], False))
        self.assertTrue(d['range']['sessions'])


@unittest.skipUnless(shutil.which('node'), 'node runs the script of the page')
class Written(unittest.TestCase):
    """What the page's script writes, run by node with a small stand-in for the browser."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        os.symlink(os.path.join(HERE, 'fake.py'), os.path.join(cls.dir.name, 'nestbox'))
        subprocess.run([sys.executable, os.path.join(HERE, 'fake.py'), 'transcripts', cls.dir.name], check=True)
        cls.env = {'PATH': cls.dir.name + os.pathsep + os.environ['PATH']}

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def shown(self, change=None, **env):
        """The texts by the place they stand at; change alters the data first."""
        def read():
            t = Transcripts(self.dir.name, None)
            answers = {f'api/message?id=msg-{n}': data.message(f'msg-{n}') for n in (0, 1, 2, 4)}
            answers.update({f'api/extension?name={e}&command={c}': ext.query(e, c) for e, c in (('notes', 'list'), ('nas', 'space'), ('nas', 'last'))})
            return data.everything(t), answers
        d, answers = with_env(read, **self.env, **env)
        if change:
            change(d, answers)
        files = []
        for name, value in (('data', d), ('answers', answers)):
            files.append(os.path.join(self.dir.name, name + '.json'))
            with open(files[-1], 'w') as f:
                json.dump(value, f)
        run = subprocess.run(['node', os.path.join(HERE, 'page.js'), os.path.join(HERE, '..', 'src', 'dashboard', 'page', 'app.js'), *files], capture_output=True, text=True, timeout=60)
        self.assertEqual((run.returncode, run.stderr), (0, ''))
        out = json.loads(run.stdout)
        for place, text in out.items():
            self.assertNotRegex(str(text), r'undefined|NaN|\bfalse\b|\[object|null', place)
        return out

    def test_how_the_updates_stand(self):
        for update, heading, note in (
                ('', 'Both programs are up to date', '0.4.1 until'), ('canary', 'Claude Code: a new version is being taken', 'switching to 2.1.354: trying it in one folder first, done about'),
                ('idle', 'Claude Code: a new version is being taken', 'restarting the others, waiting for idle folders: notes, website'),
                ('rollback', 'Claude Code: the earlier version is being put back', 'the earlier version is being put back'), ('waiting', 'Nestbox 0.6.0 waits for you', '0.6.0 needs nestbox update'),
                ('held', 'Claude Code 2.1.354 is held back', "2.1.354 is held back: its sessions do not run Nestbox's plugin"), ('check_failed', 'The last update check of Claude Code failed', 'none has succeeded since'),
                ('new', 'Nestbox 0.6.0 is available', '0.6.0 is available'), ('unchecked', 'Versions', 'Not checked yet.'), ('off', 'Updates of Nestbox are off', 'updates are off')):
            text = self.shown(FAKE_UPDATE=update)['#o4']
            self.assertTrue(text.startswith(heading), (update, text))
            self.assertIn(note, text)

    def test_a_version_in_use_that_is_refused(self):
        def change(d, _):
            d['update']['claude_code'].update(outcome='refused', reason='below_minimum', available=None)
        self.assertTrue(self.shown(change)['#o4'].startswith('Claude Code 2.1.353 was refused'))

    def test_what_became_of_a_message(self):
        got = self.shown()
        self.assertEqual(got['became']['msg-0'], 'Unclaimed: you chose Later. Ask for it in its session. Its session is home-server/website/3.')
        self.assertRegex(got['became']['msg-1'], r'^For home-server/website/1\. It comes in at [-\d: ]+\.$')
        self.assertIn('Answered by home-server/website/1. home-server/website/3 looked at it', got['became']['msg-2'])
        self.assertEqual(got['became']['msg-4'], 'It could not be delivered: nas.local did not answer.')
        self.assertIn('Header photos: The preview is ready.', got['#il'])
        self.assertIn('1 message is unclaimed', got['#need'])
        self.assertIn('2 messages could not be delivered', got['#need'])

        def expires(_, answers):
            answers['api/message?id=msg-1']['next'] = 'expires'
        self.assertRegex(self.shown(expires)['became']['msg-1'], r'It does not come in before it expires at [-\d: ]+\.$')

    def test_sessions_of_another_account(self):
        self.assertIn('1 session of another account is left out until that account is in use again.', self.shown()['#tn'])

        def only_others(d, _):
            d['range'].update(sessions=[], others=7)
        self.assertIn('7 sessions of another account are left out.', self.shown(only_others)['#o2'])

        def mixed(d, _):
            d['range'].update(others=0, mixed=True)
        self.assertIn('The account in use is not known, so the sessions of every account are counted.', self.shown(mixed)['#tn'])

    def test_extensions(self):
        text = self.shown()['#xl']
        for part in ('running', 'connected to nas.local', 'sends when a disk is nearly full', 'given', 'nas.local did not answer', 'venue', 'nestbox extensions check ~/git/weather'):
            self.assertIn(part, text)
        self.assertIn('turned off', self.shown(FAKE_REPORT='off')['#xl'])

        def trouble(d, _):
            d['extensions']['list'][1].update(state='problem', reason='a report was not taken')
        self.assertIn('nas.local did not answer', self.shown(trouble)['#xl'])

    def test_a_day_with_few_readings(self):
        def change(d, _):
            d['forecast'].pop('day')
        self.assertRegex(self.shown(change)['#ld'], r'lasts until its reset +About 12% would be left')

    def test_without_nestbox(self):
        with unittest.mock.patch.object(nb, 'ask', lambda *_, **k: {'error': {'message': 'nestbox is not running'}}):
            self.assertIn('Nestbox does not answer', self.shown()['#ld'])


class Forms(unittest.TestCase):
    """The forms of Nestbox's answers, as its own documents and samples have them (forms.py)."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(HERE, 'forms.json')) as f:
            cls.forms = json.load(f)

    def test_the_queries_name_fields_that_the_forms_have(self):
        for name, words in {**nb.QUERIES, **nb.ABOUT_ONE}.items():
            if name == 'logs':
                continue
            command = ' '.join(itertools.takewhile(lambda w: not w.startswith('-'), words))
            form = self.forms[command]
            self.assertEqual(form['schema'], nb.SCHEMA.get(name, 3), name)
            for field in words[words.index('--fields') + 1].split(',') if '--fields' in words else ():
                self.assertTrue(field in form['fields'] or 'rows.' + field in form['fields'], f'{command}: {field}')

    def test_nestbox_s_own_samples_are_read(self):
        def sample(*words, **_):
            name = '-'.join(w for w in words[:2] if not w.startswith('-'))
            name = {'settings': 'settings-one' if '--folder' in words else 'settings.verbose', 'events': 'events.verbose', 'extensions': 'extensions.verbose'}.get(name, name)
            if name in ('logs', 'settings-keys'):
                return [] if name == 'logs' else {'schema': 3, 'rows': []}
            with open(os.path.join(HERE, 'answers', name + '.json')) as f:
                return json.load(f)
        with tempfile.TemporaryDirectory() as folder, unittest.mock.patch.object(nb, 'ask', sample):
            t = Transcripts(folder, None)
            d, message = data.everything(t), data.message('msg-1')
        self.assertEqual((d['failed'], d['host'], d['summary']), ({}, 'studio', 'online'))
        self.assertEqual((d['update']['nestbox']['outcome'], d['update']['claude_code']['switch']['stage']), ('waiting', 'canary'))
        self.assertEqual((d['need']['unclaimed'], d['need']['undelivered'], [e['id'] for e in d['need']['events']]), (2, 1, ['evt-9']))
        self.assertEqual([m['state'] for m in d['inbox']], ['read', 'unclaimed', 'unread', 'answered'])
        self.assertEqual([(e['name'], e['state'], len(e['settings'])) for e in d['extensions']['list']], [('notes', 'ok', 5), ('relay', 'problem', 0), ('torn', 'problem', 0)])
        self.assertEqual((message['state'], message['replies'][0]['by']), ('answered', 'extension:notes'))


class Answers(unittest.TestCase):
    """What the page is told when an answer is not the whole one."""

    def asked(self, name, answer, *more):
        with unittest.mock.patch.object(nb, 'ask', lambda *_, **k: answer):
            return nb.query(name, *more)

    def test_a_form_nobody_knows_is_an_error(self):
        for name in nb.QUERIES:
            if name == 'logs':  # its lines have no schema
                continue
            message = self.asked(name, {'schema': 9, 'rows': []})['error']['message']
            self.assertIn('schema 9', message)
            self.assertIn('nestbox extensions update dashboard', message)

    def test_the_number_of_each_form(self):
        self.assertEqual(self.asked('time', {'schema': 2, 'host': 'home'}), {'schema': 2, 'host': 'home'})
        self.assertIn('error', self.asked('time', {'schema': 3, 'host': 'home'}))
        self.assertIn('error', self.asked('folders', {'schema': 2, 'rows': []}))
        self.assertEqual(self.asked('logs', {'v': 1, 'msg': 'only one'}), [{'v': 1, 'msg': 'only one'}])

    def test_an_error_stays_as_it_is(self):
        error = {'error': {'code': 'internal', 'message': 'it broke'}}
        self.assertEqual([self.asked(name, error) for name in ('status', 'logs')], [error] * 2)

    def test_a_value_that_could_not_be_read_is_not_none(self):
        got = self.asked('backup', {'schema': 3, 'destination': None, 'last': None, 'not_read': ['destination']})
        self.assertNotIn('destination', got)
        self.assertIsNone(got['last'])
        self.assertIsNone(self.asked('backup', {'schema': 3, 'destination': None})['destination'])
        got = self.asked('folders', {'schema': 3, 'rows': [{'folder': 'a', 'expires': None, 'not_read': ['expires']}]})
        self.assertEqual(got['rows'], [{'folder': 'a'}])

    def test_a_list_that_could_not_be_read_is_an_error(self):
        self.assertIn('error', self.asked('events', {'schema': 3, 'rows': None, 'not_read': ['rows']}))
        self.assertEqual(nb.error(self.asked('events', [])), 'no answer')

    def test_whether_nestbox_answers(self):
        for answer, answers in (({'schema': 3, 'summary': 'online'}, True), ({'schema': 9}, True), ({'error': {'code': 'internal', 'message': 'it broke', 'exit': 1}}, True),
                                ({'error': {'code': 'warden_down', 'message': 'nestbox is not running', 'exit': 4}}, False), ({'error': {'message': 'no such program'}}, False), ([], False)):
            self.assertIs(nb.answers(self.asked('status', answer)), answers, answer)

    def test_a_message_that_cannot_be_read_says_why(self):
        with unittest.mock.patch.object(nb, 'ask', lambda *_, **k: {'error': {'message': 'no such message'}}):
            self.assertEqual(data.message('msg-9'), {'error': 'no such message'})


class PageFromAnUnknownForm(unittest.TestCase):
    def test_every_part_says_that_it_could_not_be_read(self):
        with tempfile.TemporaryDirectory() as folder:
            os.symlink(os.path.join(HERE, 'fake.py'), os.path.join(folder, 'nestbox'))
            t = Transcripts(folder, os.path.join(folder, 'kept'))
            d, r = with_env(lambda: (data.everything(t), data.a_range(t, 7)), PATH=folder + os.pathsep + os.environ['PATH'], FAKE_SCHEMA='9')
        self.assertEqual(len(d['errors']), 1)
        self.assertEqual(set(d['failed']), {'time', 'status', 'login', 'version', 'usage', 'states', 'days', 'folders', 'sessions', 'events', 'changes', 'inbox', 'backup', 'settings', 'keys', 'extensions'})
        self.assertEqual(set(r['failed']), {'events', 'changes', 'sessions'})
        self.assertEqual((d['host'], d['answers'], d['extensions']['state']), (os.uname().nodename, True, 'error'))
        self.assertTrue(r['records'])  # the logs are read all the same


if __name__ == '__main__':
    unittest.main()
