#!/usr/bin/env python3
"""The program of the extension `dashboard`: shows the page until Ctrl+C, or serves it in the background.

Nestbox starts it with the command's options, and with its data folder in NESTBOX_EXT_DATA. Without that folder, as
when it is started by hand, the daily totals are not kept. `background` is the extension's background service: Nestbox
starts it, starts it again and ends it, and the folder has the port that `open` finds it at.
"""
import argparse
import http.client
import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dashboard import server  # noqa: E402

PORT = 8420
MORE = 20  # ports tried after a taken one
READ_EVERY = float(os.environ.get('DASHBOARD_READ_EVERY') or 6 * 3600)  # seconds between two readings of the transcripts in the background, though nobody looks
CLAUDE = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude')
KEPT = os.environ.get('NESTBOX_EXT_DATA')


def port(text):
    if not text.isdigit() or not 0 < int(text) < 65536:
        raise argparse.ArgumentTypeError(f'{text} is not a port, a number from 1 to 65535')
    return int(text)


def answers(number):
    """Whether a program has the port already; macOS would let a second one listen beside it."""
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(('127.0.0.1', number)) == 0


def listening(address, asked):
    """The page's server on the port asked for or, without one, on the first free one from PORT on."""
    for number in [asked] if asked else range(PORT, PORT + MORE):
        if answers(number):
            continue
        try:
            return server.Server((address, number), server.Handler)
        except PermissionError:
            sys.exit(f'dashboard: this computer does not let you use port {number}; choose one from 1024 on')
        except OSError:  # taken by a program that does not answer
            continue
    if asked:
        sys.exit(f'dashboard: port {asked} is used by another program; without --port the next free one is taken')
    sys.exit(f'dashboard: the ports {PORT} to {PORT + MORE - 1} are all used; choose another with --port')


def network_address():
    """This computer's address in its network, None without one; nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('192.0.2.1', 9))
            return s.getsockname()[0]
        except OSError:
            return None


def browser():
    """The program that opens an address in this computer's browser; None where nobody would see it, as over SSH."""
    if os.environ.get('SSH_CONNECTION'):
        return None
    if sys.platform == 'darwin':
        return shutil.which('open')
    if 'microsoft' in platform.release().lower():  # WSL: the browser of Windows
        return shutil.which('wslview') or shutil.which('explorer.exe')
    if os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
        return shutil.which('xdg-open')
    return None


def show(address):
    program = browser()
    if program:
        try:  # in a session of its own, so that Ctrl+C here does not end the browser too
            subprocess.Popen([program, address], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            pass  # the address is printed


def background_port():
    """The port of the page in the background; None when there is none. The file stays when its program was ended, so the page is
    asked whether it is the one that wrote it: another user's or another computer's can be at that port."""
    try:
        with open(os.path.join(KEPT or os.devnull, 'background.json')) as f:
            kept = json.load(f)
        number, mark = int(kept['port']), kept['id']
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{number}/api/about', timeout=2) as a:
            return number if json.load(a).get('id') == mark else None
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, AttributeError):
        return None


def open_page(a):
    running = None if a.port or a.lan else background_port()
    if running:
        here = f'http://localhost:{running}'
        print(f'The page is at {here}')
        print('It runs in the background.', flush=True)
        return show(here)
    page = listening('0.0.0.0' if a.lan else '127.0.0.1', a.port)
    here = f'http://localhost:{page.server_port}'
    print(f'The page is at {here}')
    if a.lan:
        address = network_address()
        print(f'From the home network: http://{address}:{page.server_port}' if address else 'This computer has no network now.')
    print('Ctrl+C ends it.', flush=True)
    show(here)
    server.run(page, CLAUDE, KEPT)


def serve(_):
    """Serves the page until Nestbox ends it, and reads the transcripts also while nobody looks: Claude Code deletes them."""
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # how Nestbox stops it: at once, not after the queries under way
    page, mark = listening('127.0.0.1', None), uuid.uuid4().hex
    if KEPT:
        path = os.path.join(KEPT, 'background.json')
        with open(path + '.new', 'w') as f:
            json.dump({'port': page.server_port, 'id': mark}, f)
        os.replace(path + '.new', path)
    print(f'The page is at http://localhost:{page.server_port}', flush=True)

    def read_again():
        while True:
            time.sleep(READ_EVERY)
            try:
                server.Handler.transcripts.refresh()
            except Exception:  # such as a full disk; the next time may go well
                traceback.print_exc()
    threading.Thread(target=read_again, daemon=True).start()
    server.run(page, CLAUDE, KEPT, mark)


def main():
    signal.signal(signal.SIGINT, signal.default_int_handler)  # a script's background job starts with Ctrl+C ignored
    p = argparse.ArgumentParser(prog='dashboard', description='A page with the usage, sessions, messages and records of Nestbox on this computer.')
    commands = p.add_subparsers(dest='command', metavar='<command>', required=True)
    c = commands.add_parser('open', help='show the page until Ctrl+C', description='Show the page until Ctrl+C, or the one in the background when it runs.')
    c.add_argument('--port', type=port, metavar='<port>', help=f'the port; without it {PORT} or the next free one')
    c.add_argument('--lan', action='store_true', help='let the home network open it; there is no password')
    c.set_defaults(act=open_page)
    commands.add_parser('background', help='serve the page in the background, as Nestbox starts it').set_defaults(act=serve)
    a = p.parse_args()
    try:
        a.act(a)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
