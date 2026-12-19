"""Serve the curated knowledge browser on localhost, without app dependencies."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import webbrowser


HERE = Path(__file__).resolve().parent
FILES = {
    "/": ("browse.html", "text/html; charset=utf-8"),
    "/browse.css": ("browse.css", "text/css; charset=utf-8"),
    "/browse.js": ("browse.js", "text/javascript; charset=utf-8"),
    "/feature_articles.json": ("feature_articles.json", "application/json; charset=utf-8"),
    "/mission_images.json": ("mission_images.json", "application/json; charset=utf-8"),
    "/lroc_footprint_images.json": ("lroc_footprint_images.json", "application/json; charset=utf-8"),
    "/lroc_nac_images.json": ("lroc_nac_images.json", "application/json; charset=utf-8"),
    "/catalogue.json": ("catalogue.json", "application/json; charset=utf-8"),
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._serve(False)

    def do_HEAD(self):
        self._serve(True)

    def _serve(self, head_only):
        item = FILES.get(urlsplit(self.path).path)
        if item is None:
            self.send_error(404)
            return
        filename, content_type = item
        try:
            body = (HERE / filename).read_bytes()
        except OSError:
            self.send_error(500)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src https:; base-uri 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        if not head_only:
            self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser(description="Browse LunarAtlas's curated feature knowledge")
    parser.add_argument("--port", type=int, default=0, help="local port (default: choose an available port)")
    parser.add_argument("--no-open", action="store_true", help="print the address without opening a browser")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Knowledge browser: {url}\nPress Ctrl-C to stop.", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
