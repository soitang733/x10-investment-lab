"""Unit & HTTP tests for strictly SSI-only Foreign Flow Intelligence (#foreign)."""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import re
import tempfile
import threading
import unittest

from web_platform import Handler, WebHTTPServer
from x10web import foreign_intel
from x10web.demo import seed_demo
from x10web.store import Store


class ForeignIntelUnitTests(unittest.TestCase):
    def test_strict_ssi_only_host_guard(self):
        src = Path(foreign_intel.__file__).read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"vietcap|entrade|vietstock", src, re.IGNORECASE))
        with self.assertRaises(ValueError):
            foreign_intel._ssi_get("https://evil.example.com/stock/FPT")
        with self.assertRaises(ValueError):
            foreign_intel._ssi_get("http://iboard-api.ssi.com.vn/statistics/company/ssmi/stock-info")

    def test_analyze_stock_foreign_regimes_streak_and_room(self):
        # 1. Domestic absorption divergence: foreign sells 20 sessions, price gains +8%, deal-heavy >30%
        rows_absorb = [
            {
                "tradingDate": f"{(i % 28) + 1:02d}/10/2026",
                "date": f"2026-10-{i + 1:02d}",
                "close": str(50_000 + i * 200),
                "totalMatchVal": "200000000000",
                "totalDealVal": "0",
                "foreignBuyValTotal": "10000000000",
                "foreignSellValTotal": "35000000000",
                "foreignBuyVolTotal": "200000",
                "foreignSellVolTotal": "700000",
                "foreignBuyVolMatched": "100000",
                "foreignBuyVolDeal": "100000",
                "foreignCurrentRoom": str(10_000_000 - i * 100_000),
            }
            for i in range(20)
        ]
        own = {"foreignerPercentage": "0.2468", "foreignerVolume": "465441601", "statePercentage": "0.0563", "otherPercentage": "0.6969"}
        meta = {"ticker": "FPT", "company_name": "CTCP FPT", "exchange": "HOSE", "sector": "CNTT", "shares_outstanding": 1_885_727_648.0}
        res_absorb = foreign_intel.analyze_stock_foreign_series(rows_absorb, own, meta)
        self.assertEqual(res_absorb["divergence_20d"]["code"], "DOMESTIC_ABSORB")
        self.assertEqual(res_absorb["streak"]["direction"], "SELL")
        self.assertEqual(res_absorb["streak"]["days"], 20)
        self.assertTrue(res_absorb["deal_analysis"]["is_deal_heavy"])
        self.assertLess(res_absorb["ownership_room"]["room_remaining_pct"], 0.01)

        # 2. Foreign accumulation on dip: foreign buys 5 consecutive days while 20d price drops -10%
        rows_accum = [
            {
                "date": f"2026-10-{i + 1:02d}",
                "close": 60_000 - i * 320,
                "total_value": 100e9,
                "buy_value": 25e9 if i >= 15 else 15e9,
                "sell_value": 5e9,
                "buy_vol": 400_000,
                "sell_vol": 100_000,
                "room_remaining": 5_000_000 - i * 200_000,
            }
            for i in range(20)
        ]
        res_accum = foreign_intel.analyze_stock_foreign_series(rows_accum, {}, meta)
        self.assertEqual(res_accum["divergence_20d"]["code"], "FOREIGN_ACCUM_DIP")
        self.assertEqual(res_accum["streak"]["direction"], "BUY")
        self.assertIsNotNone(res_accum["ownership_room"]["days_to_fill_room"])


class ForeignIntelHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.handler = type("ForeignTestHandler", (Handler,), {})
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

    def test_foreign_market_and_stock_endpoints_work_without_login(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/v1/web/foreign-market")
        r1 = conn.getresponse()
        b1 = json.loads(r1.read())
        self.assertEqual(r1.status, 200)
        self.assertIn("summary", b1["data"])
        self.assertIn("presets", b1["data"])

        conn.request("GET", "/v1/web/foreign-intel?ticker=FPT")
        r2 = conn.getresponse()
        b2 = json.loads(r2.read())
        conn.close()
        self.assertEqual(r2.status, 200)
        self.assertEqual(b2["data"]["ticker"], "FPT")
        self.assertIn("divergence_20d", b2["data"])
        self.assertIn("ownership_room", b2["data"])


if __name__ == "__main__":
    unittest.main()
