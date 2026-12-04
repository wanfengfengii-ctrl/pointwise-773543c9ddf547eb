import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Lock
from urllib.parse import urlsplit

from tests.http_fixture import LiveServer, Museum, attribute, topics


class RequestGate:
    def __init__(self, method, path, stage, *, drop=False):
        if stage not in ('before', 'after'):
            raise ValueError('stage must be before or after')
        self.match = method, path, stage
        self.drop = drop
        self.reached = Event()
        self.release = Event()
        self._lock = Lock()
        self._used = False

    def intercept(self, method, path, stage):
        if (method, path, stage) != self.match:
            return False
        with self._lock:
            if self._used:
                return False
            self._used = True
        self.reached.set()
        if not self.release.wait(7):
            raise TimeoutError(f'闸点未释放：{self.match}')
        return self.drop


def build_relay(target, *gates):
    endpoint = urlsplit(target)
    if (endpoint.scheme != 'http' or endpoint.hostname != '127.0.0.1'
            or endpoint.port is None):
        raise ValueError('转发目标须为本机回环地址')
    port = endpoint.port

    class Relay(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _intercept(self, stage):
            path = urlsplit(self.path).path
            return any(gate.intercept(self.command, path, stage) for gate in gates)

        def _forward(self):
            self.close_connection = True
            length = int(self.headers.get('Content-Length', '0'))
            body = self.rfile.read(length) if length else None
            headers = {name: self.headers[name] for name in ('Content-Type', 'X-Desk-Key')
                       if name in self.headers}
            if self._intercept('before'):
                return
            try:
                with closing(HTTPConnection('127.0.0.1', port, timeout=8)) as link:
                    link.request(self.command, self.path, body=body, headers=headers)
                    with link.getresponse() as result:
                        status = result.status
                        content_type = result.getheader('Content-Type')
                        data = result.read()
            except (HTTPException, OSError):
                self.send_error(502)
                return
            if self._intercept('after'):
                return
            self.send_response(status)
            if content_type:
                self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = _forward
        do_POST = _forward

    return ThreadingHTTPServer(('127.0.0.1', 0), Relay)


class RelayBaselineTests(unittest.TestCase):
    def test_delayed_reply_preserves_original_choices_and_brief(self):
        museum = Museum(self)
        museum.prepare()
        left_page, right_page = (museum.menu(seat) for seat in ('L', 'R'))
        code, left = museum.choose('L', 'A', left_page)
        self.assertEqual(code, 200)
        code, _ = museum.change(targets={'left': 'A,B,C', 'right': 'X,Z'})
        self.assertEqual(code, 200)
        code, right = museum.choose('R', 'X', right_page)
        self.assertEqual(code, 200)
        left_number, right_number = (attribute(page, 'choice') for page in (left, right))
        gate = RequestGate('GET', '/receipt', 'after')
        relay = LiveServer(build_relay(museum.desks['L'], gate))
        self.addCleanup(relay.close)
        with ThreadPoolExecutor(max_workers=1) as workers:
            reply = workers.submit(museum.request, relay.url, '/receipt',
                                   query={'lesson': 'prisms', 'number': left_number})
            try:
                self.assertTrue(gate.reached.wait(4))
                self.assertFalse(reply.done())
                self.assertEqual(museum.receipt('L', left_number)[0], 200)
            finally:
                gate.release.set()
            code, page = reply.result(timeout=12)
        self.assertEqual(code, 200)
        self.assertEqual(attribute(page, 'choice'), left_number)
        code, brief = museum.seal(left_number, right_number)
        self.assertEqual(code, 200)
        self.assertEqual(topics(brief), ('A', 'X'))
        self.assertEqual(museum.staff('/brief/read', query={'number': attribute(brief, 'brief')}), (200, brief))
