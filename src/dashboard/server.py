"""Serves the page and its data. It only reads; there is nothing to send to it."""
import gzip
import json
import os
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
from urllib.parse import parse_qs, urlsplit

from . import data, extensions
from .transcripts import Transcripts

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'page')
TYPES = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
         '.woff2': 'font/woff2', '.svg': 'image/svg+xml', '.ico': 'image/x-icon', '.png': 'image/png', '.txt': 'text/plain; charset=utf-8'}


def files():
    """The files of the page by the path they are served at."""
    found = {'/' + os.path.relpath(os.path.join(d, n), PAGE).replace(os.sep, '/'): os.path.join(d, n) for d, _, names in os.walk(PAGE) for n in names}
    return {**found, '/': found['/index.html']}


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    timeout = 60  # an idle connection is closed
    transcripts = None
    mark = None  # of the page in the background, by which its program is known
    files = {}

    def do_GET(self):
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == '/api/about':
                return self.answer({'version': data.VERSION, 'id': self.mark})
            if url.path == '/api/data':
                return self.answer(data.everything(self.transcripts))
            if url.path == '/api/range' and query.get('days') in map(str, data.RANGES):
                return self.answer(data.a_range(self.transcripts, int(query['days'])))
            if url.path == '/api/extension':
                answer = extensions.query(query.get('name', ''), query.get('command', ''))
                if answer is not None:
                    return self.answer(answer)
            if url.path == '/api/message' and query.get('id', '').startswith('msg-'):
                return self.answer(data.message(query['id']))
            if url.path in self.files:
                path = self.files[url.path]
                with open(path, 'rb') as f:
                    kind = os.path.splitext(path)[1]
                    return self.send(200, TYPES.get(kind, 'application/octet-stream'), f.read(), 'max-age=604800' if kind == '.woff2' else 'no-cache')
            self.send(404, 'text/plain; charset=utf-8', b'Not found\n')
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:  # the page says what went wrong, the terminal has the rest
            traceback.print_exc()
            self.answer({'error': f'{type(e).__name__}: {e}'}, 500)

    def answer(self, value, code=200):
        self.send(code, 'application/json', json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode(), 'no-store')

    def send(self, code, kind, body, cache='no-store'):
        zipped = len(body) > 1000 and kind != 'font/woff2' and 'gzip' in self.headers.get('Accept-Encoding', '')
        if zipped:
            body = gzip.compress(body, 5)
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', cache)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        if zipped:
            self.send_header('Content-Encoding', 'gzip')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # HTTPServer looks up this computer's name here, which can take long and is not needed.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # a browser that went away is no error
            super().handle_error(request, client_address)


def run(server, claude, kept, mark=None):
    """Serves the page until the program ends. The transcripts are read at once: the totals are kept though nobody looks, and
    the page has them sooner."""
    Handler.transcripts = Transcripts(claude, kept)
    Handler.files, Handler.mark = files(), mark
    threading.Thread(target=Handler.transcripts.refresh, daemon=True).start()
    server.serve_forever()
