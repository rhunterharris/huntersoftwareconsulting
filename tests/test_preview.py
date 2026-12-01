from functools import partial
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from scripts.preview import PreviewHandler


INDEX = b'<h1>Home</h1>'
NOT_FOUND = b'<h1>Custom missing page</h1>'


class PreviewHandlerTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / 'index.html').write_bytes(INDEX)
        (root / '404.html').write_bytes(NOT_FOUND)
        handler = partial(PreviewHandler, directory=str(root))
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        self.addCleanup(server.server_close)
        self.address = server.server_address

        # The listener is already bound. Each test sends one request.
        server.timeout = 3
        thread = Thread(target=server.handle_request, daemon=True)
        thread.start()
        self.addCleanup(self.join_listener, thread)

    def join_listener(self, thread):
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive(), 'preview listener did not exit')

    def get(self, path):
        connection = HTTPConnection(*self.address, timeout=3)
        self.addCleanup(connection.close)
        connection.request('GET', path)
        with connection.getresponse() as response:
            return response.status, response.getheader('Cache-Control'), response.read()

    def test_get_home(self):
        self.assertEqual(self.get('/'), (200, 'no-store', INDEX))

    def test_get_custom_404(self):
        self.assertEqual(self.get('/missing/'), (404, 'no-store', NOT_FOUND))

    def test_head_custom_404(self):
        # Read the raw response because HTTPConnection hides any body on HEAD.
        with socket.create_connection(self.address, timeout=3) as connection:
            connection.sendall(b'HEAD /missing/ HTTP/1.0\r\nHost: localhost\r\n\r\n')
            with connection.makefile('rb') as response:
                headers, separator, body = response.read().partition(b'\r\n\r\n')

        self.assertEqual(separator, b'\r\n\r\n')
        status, *header_lines = headers.splitlines()
        self.assertEqual(status.split()[1], b'404')
        self.assertIn(b'Cache-Control: no-store', header_lines)
        self.assertIn(f'Content-Length: {len(NOT_FOUND)}'.encode('ascii'), header_lines)
        self.assertEqual(body, b'')
