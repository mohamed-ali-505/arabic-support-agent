"""A stand-in for Slack, Telegram or email. Prints and saves every notification it receives.

python automation/mock_endpoint.py [port]
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

received = []


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        received.append(body)
        print(json.dumps(body, ensure_ascii=False), flush=True)
        self._reply({"ok": True})

    def do_GET(self):
        self._reply(received)

    def _reply(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode())

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 9000), Handler).serve_forever()
