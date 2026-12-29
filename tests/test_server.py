import http.client
import json
import os
import tempfile
import threading
import unittest

from live.layout import SPAN_LEN, span_from_save
from tests.util import make_castle


class ServerCase(unittest.TestCase):
    token = 't'
    castle_file = None

    def setUp(self):
        from live.server import make_server
        self.journal = []
        self.server = make_server('127.0.0.1', 0, token=self.token, castle_file=self.castle_file,
                                  journal=self.journal.append)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        self.addCleanup(conn.close)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp, resp.read()

    def state(self):
        resp, body = self.request('GET', '/api/state')
        self.assertEqual(resp.status, 200)
        self.assertTrue(resp.getheader('Content-Type').startswith('application/json'))
        return json.loads(body)

    def post(self, span, token='t'):
        headers = {'X-Wolf-Token': token} if token is not None else {}
        return self.request('POST', '/api/snapshot', body=span, headers=headers)[0].status


class Snapshots(ServerCase):
    def test_state_before_data(self):
        self.assertEqual(self.state(), {'seq': 0, 'source': 'none', 'age': None})

    def test_snapshot_accepted(self):
        self.assertEqual(self.post(span_from_save(make_castle(room=7))), 204)
        s = self.state()
        self.assertEqual((s['seq'], s['source'], s['player']['room']), (1, 'live', 7))
        self.assertTrue(0 <= s['age'] < 5)
        self.assertEqual(len(s['rooms']), 60)

    def test_changes_are_journalled(self):
        a, b = make_castle(room=7), make_castle(room=7)
        a[0x47], b[0x47] = 10, 6
        self.post(span_from_save(a))
        self.post(span_from_save(a))
        self.post(span_from_save(b))
        self.assertEqual(len(self.journal), 2)
        self.assertIn('start: room 7', self.journal[0])
        self.assertTrue(self.journal[1].endswith('bullets 10 -> 6'), self.journal[1])
        self.assertRegex(self.journal[1], r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ')

    def test_unchanged_snapshot_still_counts(self):
        span = span_from_save(make_castle(room=7))
        self.post(span)
        self.post(span)
        self.assertEqual(self.state()['seq'], 2)

    def check_rejected(self, status, span, token='t'):
        self.post(span_from_save(make_castle(room=7)))
        self.assertEqual(self.post(span, token), status)
        s = self.state()
        self.assertEqual((s['seq'], s['player']['room']), (1, 7))

    def test_wrong_token(self):
        self.check_rejected(403, span_from_save(make_castle(room=9)), token='nope')

    def test_missing_token(self):
        self.check_rejected(403, span_from_save(make_castle(room=9)), token=None)

    def test_short_body(self):
        self.check_rejected(400, span_from_save(make_castle(room=9))[:-1])

    def test_all_zero_span(self):
        self.check_rejected(400, bytes(SPAN_LEN))

    def test_events_stream(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        self.addCleanup(conn.close)
        conn.request('GET', '/api/events')
        resp = conn.getresponse()
        self.assertEqual(resp.status, 200)
        self.assertTrue(resp.getheader('Content-Type').startswith('text/event-stream'))
        self.post(span_from_save(make_castle(room=7)))
        while True:
            line = resp.readline()
            self.assertTrue(line, 'stream ended without data')
            if line.startswith(b'data:'):
                break
        s = json.loads(line[5:])
        self.assertEqual((s['seq'], s['player']['room']), (1, 7))

    def test_events_send_current_state_first(self):
        self.post(span_from_save(make_castle(room=7)))
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        self.addCleanup(conn.close)
        conn.request('GET', '/api/events')
        line = conn.getresponse().readline()
        self.assertEqual(json.loads(line[5:])['seq'], 1)

    def test_static_and_404(self):
        resp, body = self.request('GET', '/')
        self.assertEqual(resp.status, 200)
        self.assertTrue(resp.getheader('Content-Type').startswith('text/html'))
        self.assertIn(b'<', body)
        for path in ('/../server.py', '/nope', '/static/../server.py', '/api/nope'):
            self.assertEqual(self.request('GET', path)[0].status, 404, path)
        self.assertEqual(self.request('POST', '/api/state', body=b'x')[0].status, 404)


class NoToken(ServerCase):
    token = None

    def test_no_token_configured(self):
        self.assertEqual(self.post(span_from_save(make_castle(room=7)), token=None), 204)


class FileMode(ServerCase):
    def setUp(self):
        f = tempfile.NamedTemporaryFile(delete=False)
        f.write(make_castle(room=9))
        f.close()
        self.addCleanup(os.unlink, f.name)
        self.castle_file = f.name
        super().setUp()

    def test_file_mode(self):
        s = self.state()
        self.assertEqual((s['source'], s['player']['room'], s['age']), ('file', 9, None))
        self.assertEqual(self.post(span_from_save(make_castle(room=7))), 409)
        self.assertEqual(self.state()['player']['room'], 9)


if __name__ == '__main__':
    unittest.main()
