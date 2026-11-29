"""Unit & HTTP tests for Pure-X10 Open Developer API (/v1/open/*, /api/docs, /api/openapi.json)."""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import re
import tempfile
import threading
import unittest

from web_platform import Handler, WebHTTPServer
from x10web import open_api
from x10web.demo import seed_demo
from x10web.store import Store


class OpenApiUnitTests(unittest.TestCase):
    def test_pure_x10_no_ssi_outbound_calls_in_open_api(self):
        src = Path(open_api.__file__).read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"iboard-query|iboard-api|foreign_intel|ssi_catalog|ssi_v3", src, re.IGNORECASE))

    def test_key_lifecycle_hash_and_revoke(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "web.sqlite", source="DEMO")
            open_api.ensure_tables(store)
            keys = open_api.list_keys(store)
            self.assertTrue(any(k["id"] == open_api.SANDBOX_KEY_ID for k in keys))

            created = open_api.create_key(store, name="App Lop K65", scopes=["read:signals", "export:pdf"], rate_limit_per_min=50, owner_user_id=7)
            raw_key = created["raw_key"]
            self.assertTrue(raw_key.startswith("x10_live_"))

            # Plaintext key is never stored in SQLite
            with store.db() as db:
                row = db.execute("SELECT key_hash FROM api_keys WHERE id=?", (created["id"],)).fetchone()
            self.assertNotEqual(row["key_hash"], raw_key)
            self.assertEqual(row["key_hash"], open_api.hash_key(raw_key))

            # Authenticate succeeds with required scope, fails without scope
            meta, rate = open_api.authenticate_and_limit(store, raw_key, required_scope="export:pdf")
            self.assertEqual(meta["name"], "App Lop K65")
            self.assertEqual(rate["limit"], 50)
            with self.assertRaises(PermissionError):
                open_api.authenticate_and_limit(store, raw_key, required_scope="read:liquidity")

            # Revoke stops authentication
            self.assertTrue(open_api.revoke_key(store, created["id"], owner_user_id=7))
            with self.assertRaises(open_api.AuthenticationError):
                open_api.authenticate_and_limit(store, raw_key, required_scope="read:signals")


class OpenApiHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.handler = type("OpenApiTestHandler", (Handler,), {})
        cls.handler.store = Store(cls.root / "web.sqlite", source="DEMO")
        cls.handler.analysis_dir = cls.root
        cls.handler.database_path = cls.root / "stocks_analysis.sqlite"
        cls.handler.signals_database_path = cls.root / "signals.sqlite"
        cls.handler.paper_database_path = cls.root / "unused.sqlite"
        seed_demo(cls.root, cls.handler.store)
        cls.server = WebHTTPServer(("127.0.0.1", 0), cls.handler)
        cls.port = cls.server.server_port
        cls.handler.origins = [f"http://127.0.0.1:{cls.port}"]
        cls.handler.ws_port = 0
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(3)
        cls.temp.cleanup()

    def req(self, method: str, path: str, *, key: str = "", body: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if key:
            headers["X-API-Key"] = key
        raw = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            raw = json.dumps(body).encode("utf-8")
        conn.request(method, path, raw, headers)
        resp = conn.getresponse()
        data = resp.read()
        hdrs = dict(resp.getheaders())
        conn.close()
        if "json" in hdrs.get("Content-Type", ""):
            return resp.status, json.loads(data), hdrs
        return resp.status, data, hdrs

    def test_docs_openapi_and_cors_preflight(self):
        st, spec, hdr = self.req("GET", "/api/openapi.json")
        self.assertEqual(st, 200)
        self.assertEqual(spec["openapi"], "3.0.3")
        self.assertGreaterEqual(len(spec["paths"]), 16)
        self.assertEqual(hdr.get("Access-Control-Allow-Origin"), "*")

        st_doc, html_bytes, _ = self.req("GET", "/api/docs")
        self.assertEqual(st_doc, 200)
        self.assertIn(b"X10 Investment Lab", html_bytes)

        st_opt, _, hdr_opt = self.req("OPTIONS", "/v1/open/screener")
        self.assertEqual(st_opt, 204)
        self.assertEqual(hdr_opt.get("Access-Control-Allow-Origin"), "*")

        # Browser routes must NOT grant CORS preflight
        st_opt_web, _, _ = self.req("OPTIONS", "/v1/web/market")
        self.assertEqual(st_opt_web, 405)

    def test_pure_x10_endpoints_auth_scope_rate_and_attribution(self):
        # 1. Public health
        st, body, _ = self.req("GET", "/v1/open/health")
        self.assertEqual(st, 200)
        self.assertEqual(body["data"]["mode"], "PURE_X10_EOD_ANALYTICS")
        self.assertIn("source_attribution", body["meta"])
        self.assertIn("disclaimer", body["meta"])

        # 2. Missing / bad API key -> 401
        self.assertEqual(self.req("GET", "/v1/open/screener")[0], 401)
        self.assertEqual(self.req("GET", "/v1/open/screener", key="bad_key")[0], 401)

        # 3. Sandbox key lacks export:pdf -> 403
        st_pdf_denied, _, _ = self.req("GET", "/v1/open/stocks/FPT/report.pdf", key=open_api.SANDBOX_KEY)
        self.assertEqual(st_pdf_denied, 403)

        # 4. Core Pure-X10 endpoints pass with Sandbox Key & NEVER expose live SSI
        for ep in (
            "/v1/open/diagnostics",
            "/v1/open/market/overview",
            "/v1/open/market/benchmark?limit=20",
            "/v1/open/screener?limit=10",
            "/v1/open/stocks/FPT",
            "/v1/open/stocks/FPT/chart?limit=30",
            "/v1/open/stocks/FPT/financials?period=annual&limit=10",
            "/v1/open/stocks/FPT/actions",
            "/v1/open/stocks/FPT/anomalies",
            "/v1/open/stocks/FPT/liquidity?capital=200000000",
            "/v1/open/backtest?include_equity=1",
            "/v1/open/stocks/FPT/report?section=stock",
        ):
            st_ep, b_ep, hdr_ep = self.req("GET", ep, key=open_api.SANDBOX_KEY)
            self.assertEqual(st_ep, 200, f"{ep} failed: {b_ep}")
            self.assertIn("source_attribution", b_ep["meta"])
            self.assertIn("disclaimer", b_ep["meta"])
            self.assertIsNotNone(hdr_ep.get("X-RateLimit-Remaining"))
            if ep.endswith("/liquidity"):
                self.assertEqual(b_ep["data"]["book_source"], "X10_EOD")
            if ep == "/v1/open/stocks/FPT":
                self.assertNotIn("live_quote", b_ep["data"])

        # 5. POST /v1/open/compare & POST /v1/open/portfolio/risk
        st_cmp, b_cmp, _ = self.req(
            "POST",
            "/v1/open/compare",
            key=open_api.SANDBOX_KEY,
            body={"tickers": ["FPT", "VCB"], "sessions": 40},
        )
        self.assertEqual(st_cmp, 200, b_cmp)
        self.assertEqual(b_cmp["data"]["tickers"], ["FPT", "VCB"])
        self.assertIn("correlation", b_cmp["data"])

        st_rsk, b_rsk, _ = self.req(
            "POST",
            "/v1/open/portfolio/risk",
            key=open_api.SANDBOX_KEY,
            body={"cash": 100_000_000, "positions": [{"ticker": "FPT", "quantity": 1000}], "shocks": {"FPT": -0.1}},
        )
        self.assertEqual(st_rsk, 200, b_rsk)
        self.assertEqual(b_rsk["data"]["status"], "OK")
        self.assertIsNotNone(b_rsk["data"]["stress"])

        # 6. Sliding-window rate limit triggers HTTP 429
        custom = open_api.create_key(self.handler.store, name="Tight Key", scopes=["read:signals"], rate_limit_per_min=10)
        statuses = [self.req("GET", "/v1/open/screener?limit=5", key=custom["raw_key"])[0] for _ in range(11)]
        self.assertEqual(statuses[:10], [200] * 10)
        self.assertEqual(statuses[10], 429)


if __name__ == "__main__":
    unittest.main()
