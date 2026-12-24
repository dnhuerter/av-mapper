import http.client
import socket
import sys
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pages


class PagesTest(unittest.TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("timeline.html", "map.html", "archive_index.json"):
            (self.cache / name).write_text(f"<!DOCTYPE html>{name}", encoding="utf-8")
        (self.cache / "downloads").mkdir()

    def serve(self, server) -> int:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port

    def status(self, port: int, path: str, host: str = "localhost", method: str = "GET") -> int:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        self.addCleanup(connection.close)
        connection.request(method, path, headers={"Host": f"{host}:{port}"})
        return connection.getresponse().status

    def test_only_the_two_pages_for_this_mac(self):
        with mock.patch.object(pages.Handler, "log_message"):
            port = self.serve(pages.server(0, self.cache))
            for path in ("/timeline.html", "/map.html"):
                self.assertEqual(self.status(port, path), 200)
            for path in ("/", "/archive_index.json", "/downloads/", "/map.html/../archive_index.json", "/%2e/archive_index.json"):
                for method in ("GET", "HEAD"):
                    self.assertEqual(self.status(port, path, method=method), 404, path)
            self.assertEqual(self.status(port, "/timeline.html", host="example.com"), 404)  # a website aimed at this Mac

    def test_link_takes_only_our_server_with_this_page(self):
        page = self.cache / "timeline.html"
        with mock.patch.object(SimpleHTTPRequestHandler, "log_message"), mock.patch.object(pages.subprocess, "Popen") as start:
            ours = self.serve(pages.server(0, self.cache))
            self.assertEqual(pages.link(page, ours), f"http://localhost:{ours}/timeline.html")
            start.assert_not_called()

            # the server avmapper used before: same page, but the whole folder open
            old = self.serve(ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(self.cache))))
            self.assertNotEqual(pages.link(page, old), f"http://localhost:{old}/timeline.html")

            other = self.cache / "downloads" / "timeline.html"  # a test drive has its own timeline
            other.write_text("<!DOCTYPE html>other", encoding="utf-8")
            self.assertNotEqual(pages.link(other, ours), f"http://localhost:{ours}/timeline.html")

    def test_link_skips_a_port_that_speaks_no_http_or_stays_silent(self):
        for greeting in (b"SSH-2.0-other\r\n", b""):
            with self.subTest(greeting=greeting), socket.create_server(("127.0.0.1", 0)) as other, \
                    mock.patch.object(pages.subprocess, "Popen"):
                port, held = other.getsockname()[1], []

                def answer():
                    held.append(other.accept()[0])  # stays open, so the silent one times out
                    held[0].sendall(greeting)

                thread = threading.Thread(target=answer, daemon=True)
                thread.start()
                url = pages.link(self.cache / "timeline.html", port)
                thread.join(5)
                held[0].close()
                self.assertTrue(url)
                self.assertNotEqual(url, f"http://localhost:{port}/timeline.html")


if __name__ == "__main__":
    unittest.main()
