"""Pi trung tâm, một cảm biến cho một giỏ. GET chỉ qua loopback."""
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
import time


class Receiver(BaseHTTPRequestHandler):
    def reply(self, status, data=None):
        body = json.dumps(data).encode() if data is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/weight":
            return self.reply(404)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 512:
                return self.reply(413)
            body = self.rfile.read(n)
            expected = hmac.new(self.server.key, body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, self.headers.get("X-Signature","")):
                return self.reply(401)
            msg = json.loads(body)
            g, stamp = msg["grams"], msg["ts_ms"]
            if (type(g) not in (int,float) or not math.isfinite(g)
                    or type(stamp) is not int or type(msg["stable"]) is not bool
                    or type(msg["simulated"]) is not bool):
                return self.reply(400)
            if msg["simulated"] and not self.server.demo:
                return self.reply(403)
            if not -500 <= time.time_ns()//1000000-stamp <= 1500:
                return self.reply(408)
            if self.server.latest and stamp <= self.server.latest["ts_ms"]:
                return self.reply(409)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            return self.reply(400)
        self.server.latest = msg
        self.server.received = time.monotonic()
        self.reply(204)

    def do_GET(self):
        if self.client_address[0] != "127.0.0.1":
            return self.reply(403)
        if self.path != "/weight":
            return self.reply(404)
        msg = self.server.latest
        if msg is None or time.monotonic()-self.server.received > 2 or not (
                -500 <= time.time_ns()//1000000-msg["ts_ms"] <= 2000):
            return self.reply(503, {"status":"stale","stable":False,"grams":None})
        self.reply(200, msg)

    def log_request(self, code="-", size="-"):
        if code not in (200,204):
            super().log_request(code, size)


class Server(HTTPServer):
    def __init__(self, address, key, demo=False):
        self.key, self.demo, self.latest = key, demo, None
        super().__init__(address, Receiver)

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(1)
        return sock, addr


if __name__ == "__main__":
    key = os.environ["SCALE_KEY"].encode()
    if len(key) < 32:
        raise SystemExit("SCALE_KEY quá ngắn")
    with Server((os.getenv("BIND","0.0.0.0"),8011),key,os.getenv("ALLOW_SIM")=="1") as server:
        server.serve_forever()
