"""Run with: python3 -m unittest discover tests"""
import ast
import glob
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src'))

from dashboard import extensions as ext  # noqa: E402
from dashboard import nestbox as nb  # noqa: E402
from dashboard import server  # noqa: E402
from dashboard.nestbox import DAY, HOUR, MIN  # noqa: E402
from dashboard.transcripts import Transcripts, cost, day_name, midnight  # noqa: E402

NOW = 1_797_690_000_000


def iso(t):
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t / 1000)) + '.%03dZ' % (t % 1000)


class Reading(unittest.TestCase):
    def test_times(self):
        self.assertEqual(nb.ms('2026-12-19T13:40:18.13Z'), nb.ms('2026-12-19T21:40:18.130+08:00'))
        self.assertEqual(nb.ms('2026-12-19T15:51:28.801681542Z') % 1000, 801)
        self.assertIsNone(nb.ms(''))

    def test_values(self):
        for text, want in (('""', 'not set'), ('[]', 'none'), ('"2160h"', '90d'), ('"10m"', '10m'), ('14', '14'), ('true', 'on'), ('"03:30"', '03:30')):
            self.assertEqual(nb.value(text), want)

    def test_old_python(self):
        # macOS brings Python 3.9.
        paths = glob.glob(os.path.join(HERE, '..', 'src', '**', '*.py'), recursive=True)
        self.assertGreater(len(paths), 5)
        for path in paths:
            with open(path) as f:
                ast.parse(f.read(), feature_version=(3, 9))


class Extensions(unittest.TestCase):
    def test_usage_and_who(self):
        c = {'name': 'add', 'kind': 'action', 'args': [{'name': 'text'}, {'name': 'more', 'optional': True, 'many': True}], 'flags': [{'name': 'title'}],
             'sessions': {'all': False, 'folders': ['entry', 'web'], 'by_hand': True}}
        self.assertEqual(ext.usage('notes', c), 'nestbox notes add <text> [<more>...] [--title]')
        self.assertEqual(ext.who(c), 'service sessions of entry, web and sessions you open')
        self.assertEqual(ext.who({**c, 'sessions': None}), 'no session; only you, in a terminal')
        self.assertEqual(ext.who({**c, 'kind': 'query', 'disabled': 'needs Nestbox 0.4.0'}), 'not run by this Nestbox: needs Nestbox 0.4.0')

    def test_only_queries_that_need_nothing_typed_run(self):
        ok = {'state': 'ok'}
        self.assertTrue(ext.runs(ok, {'kind': 'query', 'args': [{'name': 'a', 'optional': True}]}))
        self.assertFalse(ext.runs(ok, {'kind': 'query', 'args': [{'name': 'a'}]}))
        self.assertFalse(ext.runs(ok, {'kind': 'action'}))
        self.assertFalse(ext.runs(ok, {'kind': 'query', 'disabled': 'needs more'}))
        self.assertFalse(ext.runs({'state': 'problem'}, {'kind': 'query'}))

    def test_listing(self):
        self.assertEqual(ext.listing({'extensions': {'error': {'message': 'broken'}}}), {'state': 'error', 'message': 'broken'})
        self.assertEqual(ext.listing({'extensions': []}), {'state': 'error', 'message': 'no answer'})
        self.assertEqual(ext.listing({'extensions': {'schema': 1, 'extensions': []}}), {'state': 'ok', 'list': []})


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
        raw = {'states': {'states': [{'folder': 'a', 'state': 'online', 'from': iso(begun), 'until': None}]}}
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


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        fake = os.path.join(HERE, 'fake.py')
        os.symlink(fake, os.path.join(cls.dir.name, 'nestbox'))
        subprocess.run([sys.executable, fake, 'transcripts', cls.dir.name], check=True)
        cls.path, os.environ['PATH'] = os.environ['PATH'], cls.dir.name + os.pathsep + os.environ['PATH']
        server.Handler.transcripts = Transcripts(cls.dir.name, os.path.join(cls.dir.name, 'kept'))
        server.Handler.files = server.files()
        cls.http = server.Server(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        os.environ['PATH'] = cls.path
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
        self.assertEqual(d['inbox'][0]['title'], 'Homepage redesign')
        self.assertEqual([c['id'] for c in d['need']['changes']], ['chg-1'])
        self.assertAlmostEqual(sum(s['share'] for s in d['range']['sessions']), 1)

    def test_range_and_message(self):
        r = self.get('/api/range?days=30')
        self.assertEqual(len(r['sessions']), 44)
        self.assertGreater(len(r['records']), 1000)
        self.assertEqual(self.get('/api/message?id=msg-2')['steps'][1]['by'], 'home-server/notes/1')

    def test_files(self):
        self.assertIn(b'Nestbox dashboard', self.get('/'))
        for path in ('/api/range?days=2', '/../server.py', '/api/message?id=--help'):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.get(path)
            e.exception.close()

    def with_env(self, **values):
        was = {k: os.environ.get(k) for k in values}
        os.environ.update(values)
        try:
            return self.get('/api/data')
        finally:
            for k, v in was.items():
                if v is None:
                    del os.environ[k]
                else:
                    os.environ[k] = v

    def test_extensions(self):
        x = self.get('/api/data')['extensions']
        self.assertEqual(x['state'], 'ok')
        self.assertEqual([(e['name'], e['state']) for e in x['list']], [('notes', 'ok'), ('nas', 'ok'), ('weather', 'problem')])
        notes, nas, weather = x['list']
        self.assertEqual([c['runs'] for c in notes['commands']], [True, False, False])
        self.assertEqual([c['runs'] for c in nas['commands']], [True, True, False])
        self.assertEqual(nas['settings'][1], {'key': 'password', 'value': None, 'secret': True, 'set': True})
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
        d = self.with_env(FAKE_EXTENSIONS='none')
        self.assertEqual(d['extensions'], {'state': 'ok', 'list': []})
        self.assertEqual(d['errors'], [])

    def test_extensions_that_cannot_be_read(self):
        ask = nb.ask
        nb.ask = lambda *words, **k: {'error': {'message': 'it broke'}} if words == ('extensions',) else ask(*words, **k)
        try:
            d = self.get('/api/data')
        finally:
            nb.ask = ask
        self.assertEqual(d['extensions'], {'state': 'error', 'message': 'it broke'})
        self.assertEqual(d['errors'], ['it broke'])
        self.assertEqual(len(d['folders']), 3)
        self.assertEqual(d['forecast']['state'], 'lasts')

    def test_without_nestbox(self):
        ask, nb.ask = nb.ask, lambda *_, **k: {'error': {'message': 'nestbox is not running'}}
        try:
            d = self.get('/api/data')
        finally:
            nb.ask = ask
        self.assertEqual(d['errors'], ['nestbox is not running'])
        self.assertTrue(d['range']['sessions'])


if __name__ == '__main__':
    unittest.main()
