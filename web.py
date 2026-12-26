"""Tiny web page so an uptime monitor can keep the free server awake."""
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

_last = time.time()


def beat():
    global _last
    _last = time.time()


class Ping(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.send_response(200 if time.time() - _last < 300 else 503)
        self.end_headers()

    def do_GET(self):
        self.do_HEAD()
        self.wfile.write(b"HerCare")

    def log_message(self, *args):
        pass


def start():
    port = os.getenv("PORT")
    if port:
        server = ThreadingHTTPServer(("0.0.0.0", int(port)), Ping)
        Thread(target=server.serve_forever, daemon=True).start()
