import os
import tempfile
import unittest

from live.layout import HEADER_DS, SPAN_LEN, span_from_save, virtual_castle
from tests.util import ROOT, make_castle

A = span_from_save(make_castle(room=3))
B = span_from_save(make_castle(room=4))


class FakeReader:
    def __init__(self, results, problems=(), candidate=None):
        self.results, self.problems, self.candidate = list(results), list(problems), candidate
        self.problem = ''

    def read_span(self):
        if self.problems:
            self.problem = self.problems.pop(0) if len(self.problems) > 1 else self.problems[0]
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


class Harness:
    """Runs helper.run() against a scripted reader with a fake clock."""

    def __init__(self, results, polls, fail_posts=0, error=None, problems=(), candidate=None, **kw):
        from live import helper
        self.now, self.posts, self.logs, self.fail = 0.0, [], [], fail_posts
        self.error, self.attempts = error or OSError('server is down'), 0
        helper.run(FakeReader(results, problems, candidate), self.post, sleep=self.sleep,
                   clock=lambda: self.now, log=self.logs.append, max_polls=polls, **kw)

    def sleep(self, seconds):
        self.now += seconds

    def post(self, span):
        self.attempts += 1
        if self.fail:
            self.fail -= 1
            raise self.error
        self.posts.append((self.now, span))

    @property
    def sent(self):
        return [span for _, span in self.posts]

    def count(self, word):
        return sum(word in line for line in self.logs)


class RunLoop(unittest.TestCase):
    def test_posts_only_on_change(self):
        self.assertEqual(Harness([A, A, A, B], 4).sent, [A, B])

    def test_heartbeat(self):
        h = Harness([A], 30)
        self.assertEqual(h.sent, [A, A])
        self.assertEqual(h.posts[0][0], 0.0)
        self.assertGreaterEqual(h.posts[1][0], 5.0)
        self.assertLess(h.posts[1][0], 5.5)

    def test_waits_for_game(self):
        h = Harness([None, None, None, A], 4)
        self.assertEqual(h.sent, [A])
        self.assertEqual(h.count('waiting'), 1)

    def test_invalid_span_is_ignored(self):
        self.assertEqual(Harness([bytes(SPAN_LEN), A], 2).sent, [A])

    def test_reader_recovers(self):
        h = Harness([A, None, None, B], 4)
        self.assertEqual(h.sent, [A, B])
        self.assertEqual(h.count('waiting'), 0)
        self.assertEqual(h.count('lost'), 1)

    def test_post_failure_retried(self):
        h = Harness([A], 3, fail_posts=1)
        self.assertEqual(h.sent, [A])
        self.assertEqual(h.count('server'), 1)

    def test_logs_where_the_player_is(self):
        h = Harness([A], 1)
        self.assertEqual(h.count('room 3'), 1)

    def test_says_why_it_is_waiting(self):
        h = Harness([None], 6, problems=['no dosbox.exe process is running'] * 3
                    + ['DOSBox is running but the game is not loaded'])
        self.assertEqual(h.count('no dosbox.exe process is running'), 1)
        self.assertEqual(h.count('the game is not loaded'), 1)

    def test_dumps_what_it_found_when_it_is_not_a_castle(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'span')
            h = Harness([None], 3, candidate=b'not a castle', dump=path)
            with open(path, 'rb') as f:
                self.assertEqual(f.read(), b'not a castle')
            self.assertEqual(h.count(path), 1)

    def test_unwritable_dump_does_not_stop_it(self):
        h = Harness([A], 2, dump=os.path.join(tempfile.gettempdir(), 'no-such-dir-wolf', 'span'))
        self.assertEqual(h.sent, [A])
        self.assertEqual(h.count('could not write'), 1)

    def test_garbage_from_the_server_does_not_stop_it(self):
        import http.client
        h = Harness([A], 3, fail_posts=1, error=http.client.BadStatusLine('junk'))
        self.assertEqual(h.sent, [A])

    def test_refusal_names_the_token_and_backs_off(self):
        import urllib.error
        refused = urllib.error.HTTPError('http://x', 403, 'Forbidden', None, None)
        h = Harness([A], 40, fail_posts=99, error=refused)
        self.assertEqual(h.count('--token'), 1)
        self.assertLessEqual(h.attempts, 3)

    def test_dump(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'span')
            Harness([A, B], 2, dump=path)
            with open(path, 'rb') as f:
                self.assertEqual(f.read(), A)


class Readers(unittest.TestCase):
    def test_save_file_reader(self):
        from live.helper import SaveFileReader
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'CASTLE')
            with open(path, 'wb') as f:
                f.write(make_castle(room=3))
            span = SaveFileReader(path).read_span()
            self.assertEqual(virtual_castle(span)[0x40], 3)
            self.assertEqual(span[HEADER_DS + 0x40], 3)
            self.assertIsNone(SaveFileReader(os.path.join(d, 'missing')).read_span())

    @unittest.skipIf(os.name == 'nt', 'this checks the refusal on other systems')
    def test_windows_reader_refuses_elsewhere(self):
        from live.helper import WindowsReader
        with self.assertRaises(RuntimeError):
            WindowsReader()

    def test_no_write_access(self):
        with open(os.path.join(ROOT, 'live', 'helper.py')) as f:
            source = f.read()
        for word in ('WriteProcessMemory', 'VM_WRITE', '0x0020', 'VM_OPERATION', 'ALL_ACCESS'):
            self.assertNotIn(word, source)


class Posting(unittest.TestCase):
    def test_poster_sends_span_and_token(self):
        import threading
        from live.helper import make_poster
        from live.server import make_server
        server = make_server('127.0.0.1', 0, token='t')
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = 'http://127.0.0.1:%d' % server.server_address[1]
        make_poster(url + '/', 't')(A)
        self.assertEqual(server.hub.seq, 1)
        make_poster(url[len('http://'):], 't')(A)      # the address typed without http://
        self.assertEqual(server.hub.seq, 2)
        with self.assertRaises(OSError):
            make_poster(url, 'wrong')(A)
        self.assertEqual(server.hub.seq, 2)


if __name__ == '__main__':
    unittest.main()
