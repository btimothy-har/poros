"""Stands in for every host outside, the model's too. It prints the login that it was shown.

On the model's port it answers only to the model host's name, as the real one does.
"""

import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Host(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        print(f"{self.path} {self.headers.get('Authorization')}", flush=True)
        host = self.headers.get("Host")
        known = self.server.server_port != 443 or host == "api.anthropic.com"
        said = b"INVENTED" if known else f"refused the Host {host}".encode()
        self.send_response(200 if known else 403)
        self.send_header("Content-Length", str(len(said)))
        self.end_headers()
        self.wfile.write(said)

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
