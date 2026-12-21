"""Pricing dependency stub (fault 7). Returns a price, or HTTP 503 while /tmp/fail exists.
Its own logs are not shipped: LogSentinel sees only what the shop logs about it."""

import json
import os
import random
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FLAG = "/tmp/fail"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if os.path.exists(FLAG):
            body, code = b'{"error": "upstream unavailable"}', 503
        else:
            body, code = json.dumps({"price": round(random.uniform(1, 99), 2)}).encode(), 200
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # quiet
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
