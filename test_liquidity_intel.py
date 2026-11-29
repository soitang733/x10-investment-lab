"""Unit tests for strictly SSI-only Liquidity Intelligence & Execution Planner."""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import re
import tempfile
import threading
import unittest

from web_platform import Handler, WebHTTPServer
from x10web import liquidity_intel
from x10web.demo import seed_demo
from x10web.store import Store


class LiquidityIntelUnitTests(unittest.TestCase):
    def test_strict_ssi_only_host_guard(self):
        src = Path(liquidity_intel.__file__).read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"vietcap|entrade|vietstock", src, re.IGNORECASE))
        with self.assertRaises(ValueError):
            liquidity_intel._ssi_iboard_get("https://example.com/stock/FPT")
        with self.assertRaises(ValueError):
            liquidity_intel._ssi_iboard_get("http://iboard-query.ssi.com.vn/stock/FPT")

    def test_compute_liquidity_score_distinguishes_liquid_vs_thin(self):
        liquid = liquidity_intel.compute_liquidity_score(
            adv20_value=350e9,
            active_sessions_60=60,
            total_sessions_60=60,
            amihud_pct_per_bn=0.04,
            relative_spread=0.001,
            proxy_spread=None,
            turnover_pct=0.6,
            depth_vnd=8e9,
        )
        thin = liquidity_intel.compute_liquidity_score(
            adv20_value=0.3e9,
            active_sessions_60=35,
            total_sessions_60=60,
            amihud_pct_per_bn=8.5,
            relative_spread=0.025,
            proxy_spread=None,
            turnover_pct=0.01,
            depth_vnd=50e6,
        )
        self.assertGreaterEqual(liquid["overall"], 75.0)
        self.assertIn(liquid["grade"], {"A", "A+"})
        self.assertEqual(liquid["risk_flags"], [])

        self.assertLess(thin["overall"], 38.0)
        self.assertEqual(thin["grade"], "D")
        codes = {f["code"] for f in thin["risk_flags"]}
        self.assertTrue({"LOW_ADV", "ILLIQUID_DAYS", "WIDE_SPREAD", "HIGH_IMPACT", "THIN_BOOK"}.issubset(codes))

    def test_compute_execution_plan_buy_and_sell(self):
        book = {
            "midpoint": 50_000.0,
            "relative_spread": 0.002,
            "bids": [
                {"price": 49_900.0, "quantity": 2_000},
                {"price": 49_800.0, "quantity": 3_000},
            ],
            "asks": [
                {"price": 50_000.0, "quantity": 2_000},  # 100M
                {"price": 50_100.0, "quantity": 4_000},  # 200.4M
            ],
        }
        buy_plan = liquidity_intel.compute_execution_plan(
            book=book,
            ref_price=50_000.0,
            adv20_value=20e9,
            adv20_volume=400_000.0,
            daily_vol_20d=0.02,
            capital=200_000_000.0,
            side="BUY",
            participation=0.10,
        )
        ib = buy_plan["instant_book"]
        self.assertEqual(ib["status"], "FULL_IN_BOOK")
        self.assertEqual(ib["target_shares"], 4_000)
        self.assertEqual(ib["filled_shares"], 4_000)
        self.assertGreater(ib["vwap"], 50_000.0)
        self.assertEqual(buy_plan["costs"]["tax_vnd"], 0.0)

        sell_plan = liquidity_intel.compute_execution_plan(
            book=book,
            ref_price=50_000.0,
            adv20_value=20e9,
            adv20_volume=400_000.0,
            daily_vol_20d=0.02,
            capital=500_000_000.0,
            side="SELL",
            participation=0.10,
        )
        self.assertEqual(sell_plan["instant_book"]["status"], "PARTIAL_IN_BOOK")
        self.assertGreater(sell_plan["costs"]["tax_vnd"], 0.0)
        self.assertGreater(sell_plan["adv_plan"]["days_at_10pct"], 0.2)

    def test_compute_volume_profile_poc_and_value_area(self):
        bars = [
            {"open": 45000, "high": 46000, "low": 44000, "close": 45500, "volume": 100_000, "trading_value": 4.5e9},
            {"open": 45500, "high": 46200, "low": 45000, "close": 46000, "volume": 400_000, "trading_value": 18.4e9},
            {"open": 46000, "high": 49000, "low": 47500, "close": 48500, "volume": 50_000, "trading_value": 2.4e9},
        ]
        vp = liquidity_intel.compute_volume_profile(bars, bins=10)
        self.assertEqual(vp["status"], "OK")
        self.assertGreaterEqual(vp["poc_price"], 45000)
        self.assertLessEqual(vp["poc_price"], 46200)
        self.assertLessEqual(vp["val_price"], vp["poc_price"])
        self.assertGreaterEqual(vp["vah_price"], vp["poc_price"])


class LiquidityIntelHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.handler = type("LiqTestHandler", (Handler,), {})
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

    def test_liquidity_intel_endpoint_works_without_login(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/v1/web/liquidity-intel?ticker=FPT&capital=500000000&side=BUY&participation=0.1")
        resp = conn.getresponse()
        body = json.loads(resp.read())
        conn.close()
        self.assertEqual(resp.status, 200)
        data = body["data"]
        self.assertEqual(data["ticker"], "FPT")
        self.assertIn("score", data)
        self.assertIn("execution_plan", data)
        self.assertIn("volume_profile", data)
        self.assertIn("peer_benchmark", data)


if __name__ == "__main__":
    unittest.main()
