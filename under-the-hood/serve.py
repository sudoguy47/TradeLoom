#!/usr/bin/env python3
"""Zero-dependency local HTTP server for TradeLoom — Under the Hood."""
import functools
import http.server
import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PREFERRED_PORT = int(os.environ.get("PORT", "5175"))
HOST = os.environ.get("HOST", "127.0.0.1")


class ExplorerHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript; charset=utf-8",
        ".mjs": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".svg": "image/svg+xml; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".html": "text/html; charset=utf-8",
    }

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, format, *args):
        return


def find_port(start_port: int, attempts: int = 20) -> int:
    for offset in range(attempts):
        port = start_port + offset
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((HOST, port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"No available port found in range {start_port}-{start_port + attempts - 1}")


def main():
    port = find_port(PREFERRED_PORT)
    handler = functools.partial(ExplorerHandler, directory=str(ROOT))
    httpd = http.server.ThreadingHTTPServer((HOST, port), handler)
    print("\nTradeLoom — Under the Hood (Interactive Architecture Explorer)")
    print(f"Local URL: http://localhost:{port}")
    print("Press Ctrl+C to stop.\n", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(0)


if __name__ == "__main__":
    main()
