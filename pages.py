"""The timeline and the project map in the browser, on this Mac only.

Gmail drops file:// links, so the mail links to http://localhost. The server hands out the two pages below and nothing
else: transcripts, voices, state and downloads sit in the same folder.

python3 pages.py <port> <folder>   the server; link() starts it in the background
"""
from __future__ import annotations

import subprocess
import sys
import urllib.error
import urllib.request
from functools import partial
from http.client import HTTPException
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from problems import warn

PAGES = {"/timeline.html", "/map.html"}
HOSTS = {"localhost", "127.0.0.1"}  # any other name is a website that points its own address at this Mac to read along
SERVER = "avmapper-pages"


class Handler(SimpleHTTPRequestHandler):
    def version_string(self) -> str:
        return SERVER

    def send_head(self):  # GET and HEAD both come through here
        if self.path not in PAGES or self.headers.get("Host", "").split(":")[0] not in HOSTS:
            self.send_error(404)
            return None
        return super().send_head()


def server(port: int, folder: Path) -> ThreadingHTTPServer:
    """Bound to 127.0.0.1: nobody else on the network reaches it."""
    return ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(folder)))


def link(page: Path, first_port: int) -> str:
    """The address of this page. Starts the server on first use; it lives until the Mac restarts, the next mail starts
    it again. A port counts only if our server returns exactly this page there, otherwise the next one is tried."""
    for port in range(first_port, first_port + 10):
        url = f"http://localhost:{port}/{page.name}"
        try:
            with urllib.request.urlopen(url.replace("localhost", "127.0.0.1"), timeout=1) as answer:
                if answer.headers.get("Server") == SERVER and answer.read() == page.read_bytes():
                    return url
        except (urllib.error.HTTPError, HTTPException, ConnectionError, TimeoutError):
            continue  # someone else's server on this port
        except urllib.error.URLError:  # no connection: port free
            subprocess.Popen([sys.executable, __file__, str(port), str(page.parent)], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return url
    warn(f"no timeline link in the mail, ports {first_port} to {first_port + 9} are taken")
    return ""


if __name__ == "__main__":
    server(int(sys.argv[1]), Path(sys.argv[2])).serve_forever()
