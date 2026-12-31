"""Stands in for every host outside, the model's too. It prints the login that it was shown."""

import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Host(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        print(f"{self.path} {self.headers.get('Authorization')}", flush=True)
        self.send_response(200)
        self.send_header("Content-Length", "8")
        self.end_headers()
        self.wfile.write(b"INVENTED")

    def do_POST(self) -> None:
        self.do_GET()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Nothing."""


context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain("/hosts/certificate.pem", "/hosts/key.pem")
for port in (443, 8443, 80, 8080):
    server = ThreadingHTTPServer(("", port), Host)
    if port in (443, 8443):
        server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever).start()
