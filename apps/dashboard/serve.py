"""Loopback-only static server for the MIKASA local dashboard with security headers."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DASHBOARD_DIR = Path(__file__).resolve().parent
CSP_HEADER = (
    "default-src 'self'; connect-src 'self' http://127.0.0.1:*; "
    "style-src 'self'; script-src 'self'; object-src 'none'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none';"
)
ALLOWED_FILES = frozenset({"/", "/index.html", "/app.js", "/styles.css"})


class HardenedDashboardHandler(SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Content-Security-Policy", CSP_HEADER)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self) -> None:
        clean_path = self.path.split("?", 1)[0].split("#", 1)[0]
        if clean_path not in ALLOWED_FILES:
            self.send_error(404, "Not Found")
            return
        if clean_path == "/":
            self.path = "/index.html"
        super().do_GET()

    def list_directory(self, path):  # pragma: no cover - blocked by ALLOWED_FILES
        self.send_error(404, "Not Found")
        return None

    def log_message(self, format, *args):  # noqa: A002 - quiet by default
        return


def create_server(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    if host != "127.0.0.1":
        raise ValueError("refusing to bind non-loopback host; only 127.0.0.1 is allowed")
    handler = partial(HardenedDashboardHandler, directory=str(DASHBOARD_DIR))
    return ThreadingHTTPServer((host, port), handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve MIKASA dashboard on 127.0.0.1 only.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8088)
    args = parser.parse_args(argv)
    server = create_server(args.host, args.port)
    print(f"MIKASA dashboard listening on http://127.0.0.1:{server.server_port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
