#!/usr/bin/env python3
"""The live map server: takes memory snapshots from the helper and shows the castle in a browser.

    python live/server.py                  # wait for live/helper.py to send snapshots
    python live/server.py --file CASTLE    # show a saved game instead

Then open http://<this machine>:8765/ .  Set the environment variable WOLF_TOKEN to make the
server accept snapshots only from a helper started with the same --token.
"""
import argparse
import hmac
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from castlemap import Castle          # noqa: E402
from live import layout               # noqa: E402
from live.journal import changes      # noqa: E402

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')
STATIC = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/index.html': ('index.html', 'text/html; charset=utf-8'),
    '/map.js': ('map.js', 'text/javascript; charset=utf-8'),
    '/style.css': ('style.css', 'text/css; charset=utf-8'),
}
PING_SECONDS = 15


class Hub:
    """The latest decoded castle, and a way for event streams to wait for the next one."""

    def __init__(self, journal=None):
        self.journal = journal        # called with one line for each change in a live game
        self.changed = threading.Condition()
        self.seq, self.source, self.decoded, self.received = 0, 'none', {}, None

    def publish(self, castle_bytes, source):
        decoded = Castle(castle_bytes).to_dict()
        with self.changed:
            if self.journal and source == 'live':
                stamp = time.strftime('%Y-%m-%d %H:%M:%S ')
                for line in changes(self.decoded, decoded):
                    self.journal(stamp + line)
            self.seq += 1
            self.source, self.decoded, self.received = source, decoded, time.monotonic()
            self.changed.notify_all()

    def snapshot(self):
        """(seq, JSON text) of the current state."""
        with self.changed:
            live = self.source == 'live'
            state = dict(self.decoded, seq=self.seq, source=self.source,
                         age=round(time.monotonic() - self.received, 2) if live else None)
            return self.seq, json.dumps(state, separators=(',', ':'))

    def wait_after(self, seq, timeout):
        """Block until there is a state newer than `seq`; False on timeout."""
        with self.changed:
            return self.changed.wait_for(lambda: self.seq > seq, timeout)


class Handler(BaseHTTPRequestHandler):
    server_version = 'wolfenhelper-live'

    def log_message(self, fmt, *args):
        if not (len(args) > 1 and str(args[1]).startswith('2')):     # only log failures
            super().log_message(fmt, *args)

    def reply(self, status, body=b'', ctype='text/plain; charset=utf-8'):
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split('?', 1)[0]
        if path == '/api/state':
            self.reply(200, self.server.hub.snapshot()[1].encode(), 'application/json')
        elif path == '/api/events':
            self.events()
        elif path in STATIC:
            name, ctype = STATIC[path]
            try:
                with open(os.path.join(STATIC_DIR, name), 'rb') as f:
                    self.reply(200, f.read(), ctype)
            except OSError:
                self.reply(404, b'not found\n')
        else:
            self.reply(404, b'not found\n')

    def events(self):
        hub = self.server.hub
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Accel-Buffering', 'no')
        self.end_headers()
        sent = 0
        try:
            while True:
                seq, text = hub.snapshot()
                if seq > sent:
                    self.wfile.write(b'data: ' + text.encode() + b'\n\n')
                    sent = seq
                elif not hub.wait_after(sent, PING_SECONDS):
                    self.wfile.write(b': ping\n\n')
                self.wfile.flush()
        except OSError:
            pass                      # the browser went away

    def do_POST(self):
        self.close_connection = True
        if self.path.split('?', 1)[0] != '/api/snapshot':
            return self.reply(404, b'not found\n')
        token = self.server.token
        if token and not hmac.compare_digest(self.headers.get('X-Wolf-Token', '').encode(),
                                             token.encode()):
            return self.reply(403, b'wrong or missing X-Wolf-Token\n')
        if self.server.castle_file:
            return self.reply(409, b'this server is showing a saved game (--file)\n')
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError:
            length = -1
        if length != layout.SPAN_LEN:
            return self.reply(400, b'a snapshot must be exactly %d bytes\n' % layout.SPAN_LEN)
        span = self.rfile.read(length)
        if not layout.valid_span(span):
            return self.reply(400, b'that is not Castle Wolfenstein memory\n')
        self.server.hub.publish(layout.virtual_castle(span), 'live')
        self.reply(204)


class Server(ThreadingHTTPServer):
    daemon_threads = True


def make_server(bind='0.0.0.0', port=8765, token=None, castle_file=None, journal=None):
    server = Server((bind, port), Handler)
    server.hub, server.token, server.castle_file = Hub(journal), token or None, castle_file
    if castle_file:
        with open(castle_file, 'rb') as f:
            server.hub.publish(f.read(), 'file')
    return server


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--bind', default='0.0.0.0', help='address to listen on (default: all)')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--file', help='show this CASTLE save instead of waiting for the helper')
    a = ap.parse_args()
    server = make_server(a.bind, a.port, os.environ.get('WOLF_TOKEN'), a.file,
                         journal=lambda line: print(line, flush=True))
    print('live map on http://%s:%d/  (%s)' % (
        a.bind, a.port, 'showing ' + a.file if a.file else
        'snapshots need the token' if server.token else 'no token set: any helper may post'),
        flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
