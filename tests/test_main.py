"""Tests of the program as Nestbox starts it, with a made-up computer and a browser that writes down what it is given."""
import json
import os
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
with open(os.path.join(ROOT, 'nestbox-extension.json')) as f:
    MANIFEST = json.load(f)
OPEN = MANIFEST['commands'][0]
BROWSERS = ('xdg-open', 'open', 'wslview', 'explorer.exe')


def get(address):
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(address, timeout=30) as a:
        return a.read()


def soon(test, seconds=15):
    end = time.time() + seconds
    while not test():
        if time.time() > end:
            return False
        time.sleep(.05)
    return True


class Open(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home, self.data = os.path.join(tmp.name, 'home'), os.path.join(tmp.name, 'data')
        self.bin, self.opened = os.path.join(tmp.name, 'bin'), os.path.join(tmp.name, 'opened')
        for folder in (self.home, self.data, self.bin):
            os.mkdir(folder)
        os.symlink(os.path.join(HERE, 'fake.py'), os.path.join(self.bin, 'nestbox'))
        for name in BROWSERS:
            path = os.path.join(self.bin, name)
            with open(path, 'w') as f:
                f.write(f'#!/bin/sh\necho "$@" >> "{self.opened}.new" && mv "{self.opened}.new" "{self.opened}"\n')
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        subprocess.run([sys.executable, os.path.join(HERE, 'fake.py'), 'transcripts', os.path.join(self.home, '.claude')], check=True)

    def start(self, *more, words=OPEN['run'], over_ssh=True, ignoring=(), **env):
        """The program, started with the manifest's words; over SSH, so that no browser runs beside the test."""
        if over_ssh:
            env['SSH_CONNECTION'] = '192.0.2.7 50000 192.0.2.8 22'
        clean = {k: v for k, v in os.environ.items() if not k.startswith(('NESTBOX_', 'SSH_', 'CLAUDE'))}
        run = [sys.executable if w == 'python3' else w.replace('./', ROOT + '/') for w in words]
        p = subprocess.Popen([*run, *more], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True, preexec_fn=lambda: [signal.signal(s, signal.SIG_IGN) for s in ignoring], env={
            **clean, 'HOME': self.home, 'PATH': self.bin + os.pathsep + os.environ['PATH'], 'DISPLAY': ':0', 'NESTBOX_EXT_DATA': self.data, **env})
        self.addCleanup(self.end, p)
        return p

    def end(self, p):
        if p.poll() is None:
            p.kill()
        p.wait()
        p.stdout.close()
        p.stderr.close()

    def shown(self, p):
        """What it prints until it says how to end it."""
        out = []
        for line in p.stdout:
            out.append(line)
            if 'Ctrl+C' in line:
                return ''.join(out)
        self.fail('it ended: ' + p.stderr.read())

    def refused(self, *words, code):
        p = self.start(*words)
        error = p.communicate(timeout=15)[1]
        self.assertEqual(p.returncode, code, error)
        return error

    def port_of(self, text):
        return int(re.search(r'http://localhost:(\d+)', text)[1])

    def test_it_shows_the_page_until_ctrl_c(self):
        p = self.start(over_ssh=False)
        address = f'http://localhost:{self.port_of(self.shown(p))}'
        self.assertIn(b'Nestbox dashboard', get(address + '/'))
        self.assertEqual(json.loads(get(address + '/api/data'))['host'], 'home-server')
        self.assertTrue(soon(lambda: os.path.exists(self.opened)))
        with open(self.opened) as f:
            self.assertEqual(f.read().strip(), address)
        os.killpg(p.pid, signal.SIGINT)
        self.assertEqual(p.communicate(timeout=15)[1], '')
        self.assertEqual(p.returncode, 0)

    def test_ctrl_c_ends_it_too_when_it_was_started_with_ctrl_c_ignored(self):
        p = self.start(ignoring=[signal.SIGINT])  # as a script's background job is
        self.shown(p)
        os.killpg(p.pid, signal.SIGINT)
        p.communicate(timeout=5)
        self.assertEqual(p.returncode, 0)

    def test_over_ssh_no_browser_is_opened(self):
        p = self.start()
        get(f'http://localhost:{self.port_of(self.shown(p))}/')
        self.assertFalse(soon(lambda: os.path.exists(self.opened), 1))

    def test_without_a_port_a_taken_one_means_the_next(self):
        ports = [self.port_of(self.shown(self.start())) for _ in range(2)]
        self.assertNotEqual(*ports)
        self.assertTrue(all(8420 <= port < 8440 for port in ports), ports)

    def test_a_port_that_was_asked_for_and_is_taken_is_an_error(self):
        with socket.create_server(('127.0.0.1', 0)) as s:
            port = s.getsockname()[1]
            self.assertIn(f'port {port} is used by another program', self.refused('--port', str(port), code=1))
        self.assertEqual(self.port_of(self.shown(self.start('--port', str(port)))), port)

    def test_a_value_that_is_no_port_is_refused(self):
        for value in '0', '65536', 'x', '80.5':
            self.assertIn('--port', self.refused('--port', value, code=2))

    def test_only_with_lan_the_network_reaches_it(self):
        text = self.shown(self.start())
        self.assertNotIn('network', text)
        lan = self.shown(self.start('--lan'))
        found = re.search(r'network: (http://(\S+):(\d+))', lan)
        if not found:
            self.skipTest('this computer has no network')
        self.assertIn(b'Nestbox dashboard', get(found[1]))
        with self.assertRaises(OSError):
            get(f'http://{found[2]}:{self.port_of(text)}')

    def test_the_totals_are_kept_though_nobody_looks(self):
        self.shown(self.start())
        self.assertTrue(soon(lambda: os.path.exists(os.path.join(self.data, 'daily-totals.json'))))

    def background(self, **env):
        """The background service, as Nestbox starts it, and the address it writes."""
        p = self.start(words=MANIFEST['service']['run'], **env)
        line = p.stdout.readline()
        self.assertRegex(line, r'^The page is at http://localhost:\d+$')
        return p, line.split()[-1]

    def test_open_shows_the_page_in_the_background_and_ends(self):
        p, address = self.background()
        with open(os.path.join(self.data, 'background.json')) as f:
            self.assertEqual(json.loads(get(address + '/api/about')), {'version': MANIFEST['version'], 'id': json.load(f)['id']})
        opened = self.start(over_ssh=False)
        self.assertEqual(opened.communicate(timeout=15), (f'The page is at {address}\nIt runs in the background.\n', ''))
        self.assertEqual(opened.returncode, 0)
        self.assertTrue(soon(lambda: os.path.exists(self.opened)))
        with open(self.opened) as f:
            self.assertEqual(f.read().strip(), address)
        self.assertIsNone(p.poll())  # it runs on

    def test_with_a_port_or_the_network_open_shows_a_page_of_its_own(self):
        _, address = self.background()
        for words in ('--port', '8477'), ('--lan',):
            text = self.shown(self.start(*words))
            self.assertIn('Ctrl+C ends it.', text)
            self.assertNotEqual(f'http://localhost:{self.port_of(text)}', address)

    def test_once_the_background_is_stopped_open_shows_a_page_until_ctrl_c(self):
        p, address = self.background()
        p.terminate()
        p.wait(timeout=15)
        self.assertTrue(os.path.exists(os.path.join(self.data, 'background.json')))  # what it left says nothing
        self.assertIn('Ctrl+C ends it.', self.shown(self.start()))
        self.assertIsNone(json.loads(get(address + '/api/about'))['id'])  # a page until Ctrl+C has the port now

    def test_the_background_of_another_data_folder_is_not_this_one(self):
        _, address = self.background()
        with open(os.path.join(self.data, 'background.json'), 'w') as f:
            json.dump({'port': int(address.rsplit(':')[-1]), 'id': 'what an earlier run left'}, f)
        self.assertIn('Ctrl+C ends it.', self.shown(self.start()))

    def test_a_program_at_the_port_that_is_no_page_is_not_the_background(self):
        with socket.create_server(('127.0.0.1', 0)) as s:
            def answer():
                with s.accept()[0] as c:
                    c.recv(1000)
                    c.sendall(b'SSH-2.0-x\r\n')
            threading.Thread(target=answer, daemon=True).start()
            with open(os.path.join(self.data, 'background.json'), 'w') as f:
                json.dump({'port': s.getsockname()[1], 'id': 'x'}, f)
            self.assertIn('Ctrl+C ends it.', self.shown(self.start()))

    def test_a_stop_ends_the_background_while_it_asks(self):
        with open(os.path.join(self.bin, 'slow'), 'w') as f:
            f.write('#!/bin/sh\nsleep 20\n')
        os.chmod(f.name, 0o755)
        os.remove(os.path.join(self.bin, 'nestbox'))
        os.rename(f.name, os.path.join(self.bin, 'nestbox'))
        p, address = self.background()
        self.addCleanup(lambda: soon(lambda: not self.group(p, signal.SIGKILL), 5))
        with socket.create_connection(('127.0.0.1', int(address.rsplit(':')[-1]))) as c:
            c.sendall(b'GET /api/data HTTP/1.1\r\nHost: localhost\r\n\r\n')
            time.sleep(1)
            p.send_signal(signal.SIGINT)  # as Nestbox stops a service
            p.wait(timeout=3)

    def group(self, p, number):
        try:
            os.killpg(p.pid, number)
            return True
        except (ProcessLookupError, PermissionError):
            return False

    def test_a_reading_that_fails_is_not_the_last(self):
        p, _ = self.background(DASHBOARD_READ_EVERY='.2')
        kept = os.path.join(self.data, 'daily-totals.json')
        self.assertTrue(soon(lambda: os.path.exists(kept)))
        os.chmod(self.data, 0o500)
        self.addCleanup(os.chmod, self.data, 0o700)
        for name in os.listdir(os.path.join(self.home, '.claude', 'projects')):
            break
        with open(os.path.join(self.home, '.claude', 'projects', name, 'new.jsonl'), 'w') as f:
            f.write(json.dumps({'type': 'assistant', 'sessionId': 'new', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'message': {'id': 'n', 'model': 'x', 'usage': {'output_tokens': 1}}}) + '\n')
        self.assertIn('Traceback', p.stderr.readline())
        os.chmod(self.data, 0o700)

        def told():
            with open(kept) as f:
                return any('new' in day for day in json.load(f)['days'].values())
        self.assertTrue(soon(told))

    def test_a_record_that_cannot_be_read_counts_as_no_background(self):
        for text in '', '[]', '{"port": "x", "id": "y"}', '{"port": 1, "id": "y"}':
            with open(os.path.join(self.data, 'background.json'), 'w') as f:
                f.write(text)
            self.assertIn('Ctrl+C ends it.', self.shown(self.start()))

    def test_the_totals_are_kept_in_the_background_too(self):
        self.background()
        self.assertTrue(soon(lambda: os.path.exists(os.path.join(self.data, 'daily-totals.json'))))

    def test_without_nestbox_it_runs_and_keeps_nothing(self):
        before = sorted(os.listdir(self.home))
        p = self.start(NESTBOX_EXT_DATA='')
        self.assertTrue(json.loads(get(f'http://localhost:{self.port_of(self.shown(p))}/api/data'))['range']['sessions'])
        self.assertEqual((sorted(os.listdir(self.home)), os.listdir(self.data)), (before, []))


class Documents(unittest.TestCase):
    def test_the_document_has_what_the_manifest_declares(self):
        with open(os.path.join(ROOT, MANIFEST['docs'])) as f:
            before, *commands = f.read().split('\n### `nestbox dashboard ')
        self.assertTrue(before.startswith('# dashboard\n'))
        self.assertEqual(len(commands), len(MANIFEST['commands']))
        for shown, c in zip(commands, MANIFEST['commands']):
            self.assertRegex(shown, rf"^{c['name']}[ `]")
            self.assertIn(f"\nKind: {c['kind']}.\n", shown)
            self.assertEqual(re.findall(r'^\| `--([a-z-]+)[^`]*` \|', shown, re.M), [f['name'] for f in c['flags']])

    def test_the_project_file_and_the_lock_have_the_manifests_version(self):
        for name in 'pyproject.toml', 'uv.lock':
            with open(os.path.join(ROOT, name)) as f:
                self.assertIn(f'\nversion = "{MANIFEST["version"]}"\n', f.read(), name)

    def test_the_readmes_have_the_same_parts(self):
        parts = []
        for name in 'README.md', 'README.zh-TW.md':
            with open(os.path.join(ROOT, name), encoding='utf-8') as f:
                text = f.read()
            parts.append((len(re.findall('^#+ ', text, re.M)), re.findall(r'^\$ .*$', text, re.M)))
        self.assertEqual(*parts)


if __name__ == '__main__':
    unittest.main()
