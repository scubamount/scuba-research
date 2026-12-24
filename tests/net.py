"""A small web of made-up sites on this computer. All names lead to one local server, which looks at the name that was asked for."""
import contextlib
import io
import os
import socket
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from scuba_research import cli, web

REAL = socket.getaddrinfo
PRIVATE = {"inside.example": f"{10}.0.0.5", "six.example": "fd00::5", "meta.example": "169.254.169.254", "mapped.example": "::ffff:127.0.0.1"}
HTML = {"Content-Type": "text/html; charset=utf-8"}


def article(title, *paragraphs):
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return 200, HTML, f"<html><head><title>{title}</title></head><body><nav><a href=/>Home</a></nav><main><h1>{title}</h1>{body}</main></body></html>".encode()


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        net = self.server.net
        host = self.headers["Host"]
        net.asked.append((host, self.path, dict(self.headers)))
        page = net.pages.get((host, self.path), (404, {}, b"nothing here"))
        if callable(page):
            return page(self)
        status, headers, body = page
        self.send_response(status)
        for name, value in {"Content-Length": str(len(body)), **headers}.items():
            if value is not None:
                self.send_header(name, value)
        self.end_headers()
        with contextlib.suppress(OSError):
            self.wfile.write(body)

    def log_message(self, *args):
        pass


class NetCase(unittest.TestCase):
    """Runs in an empty folder. No request leaves the computer, and nobody waits a second between two pages."""

    waits = False

    def setUp(self):
        self.pages, self.asked = {}, []
        server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        server.net, server.daemon_threads, self.port = self, True, server.server_address[1]
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def look(host, port, *args, **kwargs):
            if host.endswith(".example"):
                address = PRIVATE.get(host, "127.0.0.1")
                return [(socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, self.port if address == "127.0.0.1" else port))]
            try:
                return REAL(host, port, type=socket.SOCK_STREAM, flags=socket.AI_NUMERICHOST)          # an address and no name
            except OSError:
                raise socket.gaierror("the tests ask no real name") from None
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        patches = [mock.patch.object(web.socket, "getaddrinfo", look), mock.patch.object(web, "OPEN", {"127.0.0.1:80"}),
                   mock.patch.object(web, "TURN", {}), mock.patch.object(web, "PAUSE", {}), mock.patch.object(web, "RULES", {})]
        for patch in patches + ([] if self.waits else [mock.patch.object(web, "wait", lambda *args: None)]):
            patch.start()
            self.addCleanup(patch.stop)

    def run_command(self, *args):
        """Exit code, output, errors."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main([str(arg) for arg in args])
            except SystemExit as end:
                code = end.code
        return code, out.getvalue(), err.getvalue()
