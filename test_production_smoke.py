from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest

from production_smoke import check_deployment


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            body = b"<!doctype html><html><body>X10</body></html>"
            content_type = "text/html"
        elif self.path == "/v1/web/data-quality":
            body = json.dumps({"data": {"status": "OK", "artifact_integrity": {"snapshot_matches": True}}}).encode()
            content_type = "application/json"
        elif self.path == "/v1/open/health":
            body = json.dumps({"data": {"status": "ok", "mode": "PURE_X10_EOD_ANALYTICS"}}).encode()
            content_type = "application/json"
        else:
            body = json.dumps({"data": {"server": "ready"}}).encode()
            content_type = "application/json"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        return


class ProductionSmokeTests(unittest.TestCase):
    def test_all_required_routes_pass(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = check_deployment(f"http://127.0.0.1:{server.server_port}", timeout=2)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["passed"], result["total"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)

    def test_rejects_non_http_urls(self):
        with self.assertRaisesRegex(ValueError, "HTTP"):
            check_deployment("file:///etc/passwd")


if __name__ == "__main__":
    unittest.main()
