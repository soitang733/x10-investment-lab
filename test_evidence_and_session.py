"""Tests for guest /v1/web/session, /v1/web/evidence, and submission secret scanning."""
from contextlib import closing
from http.server import ThreadingHTTPServer
import http.client
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

import package_submission
from web_platform import Handler, Store, timestamp


def _create_mini_eod_dbs(eod_path: Path, sig_path: Path) -> None:
    with closing(sqlite3.connect(eod_path)) as db, db:
        db.executescript(
            """
            CREATE TABLE companies(ticker TEXT PRIMARY KEY, company_name TEXT, exchange TEXT);
            CREATE TABLE benchmark_daily(ticker TEXT, date TEXT, close REAL, analysis_ready INTEGER);
            CREATE TABLE price_daily(ticker TEXT, date TEXT, return_1d REAL, volume REAL, trading_value REAL, analysis_ready INTEGER);
            INSERT INTO companies VALUES('FPT','FPT Corp','HOSE'),('ACB','ACB Bank','HOSE'),('SLS','Son La Sugar','HNX');
            """
        )
        for i in range(1, 23):
            d = f"2026-11-{i:02d}"
            db.execute("INSERT INTO benchmark_daily VALUES('VNINDEX',?,?,1)", (d, 1600.0 + i))
            for tk, base_v in (("FPT", 1e6), ("ACB", 2e6)):
                ret = 0.002 * ((i % 5) - 2) if i < 22 else 0.095
                vol = base_v * (1.0 + 0.05 * (i % 4)) if i < 22 else base_v * 5.0
                db.execute("INSERT INTO price_daily VALUES(?,?,?,?,?,1)", (tk, d, ret, vol, 5e10))

    with closing(sqlite3.connect(sig_path)) as db, db:
        db.executescript(
            """
            CREATE TABLE signals_latest(
                ticker TEXT PRIMARY KEY, signal_date TEXT, fa_status TEXT, ta_status TEXT,
                final_action TEXT, avg_trading_value_20d REAL
            );
            INSERT INTO signals_latest VALUES
                ('FPT','2026-11-22','READY','READY','WATCH',5e10),
                ('ACB','2026-11-22','INSUFFICIENT_DATA','READY','WATCH',4e10),
                ('SLS','2026-11-22','INSUFFICIENT_DATA','MISSING_TA','DATA_REVIEW',1e9);
            """
        )


class EvidenceAndSessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.store = Store(root / "store.sqlite", source="SSI")
        self.eod_db = root / "stocks_analysis.sqlite"
        self.sig_db = root / "signals.sqlite"
        _create_mini_eod_dbs(self.eod_db, self.sig_db)

        for day in ("2026-11-24T10:00:00+07:00", "2026-11-25T10:00:00+07:00", "2026-11-26T10:00:00+07:00"):
            self.store.ingest(
                "SSI",
                "quote",
                "FPT",
                day,
                {
                    "price": 120000,
                    "price_as_of": day,
                    "bids": [{"price": 119900, "quantity": 1000}],
                    "asks": [{"price": 120000, "quantity": 1200}],
                    "book_as_of": day,
                    "foreign_buy_value": 1e9,
                    "foreign_sell_value": 5e8,
                    "foreign_as_of": day,
                },
            )

        self.store.register("tester", "very-safe-password-123")
        token, user = self.store.login("tester", "very-safe-password-123")
        self.token = token
        self.user = user

        test_cls = type(
            "EvidenceHandler",
            (Handler,),
            {
                "store": self.store,
                "database_path": self.eod_db,
                "signals_database_path": self.sig_db,
                "analysis_dir": root,
                "ws_port": 8871,
                "ws_public_url": None,
                "research_adapter": None,
                "backtest_report_path": root / "missing.json",
                "log_message": lambda *a: None,
            },
        )
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), test_cls)
        self.addCleanup(self.srv.server_close)
        self.port = self.srv.server_port
        test_cls.origins = [f"http://127.0.0.1:{self.port}"]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.shutdown)

    def _get(self, path: str, cookie: str | None = None):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Cookie": cookie} if cookie else {}
        con.request("GET", path, headers=headers)
        res = con.getresponse()
        body = json.loads(res.read().decode("utf-8"))
        con.close()
        return res.status, body

    def test_guest_session_returns_200_and_authenticated_session(self):
        st_me, _ = self._get("/v1/web/me")
        self.assertEqual(st_me, 401)

        st_guest, data_guest = self._get("/v1/web/session")
        self.assertEqual(st_guest, 200)
        self.assertFalse(data_guest["data"]["authenticated"])
        self.assertIsNone(data_guest["data"]["user"])

        st_auth, data_auth = self._get("/v1/web/session", cookie=f"x10_session={self.token}")
        self.assertEqual(st_auth, 200)
        self.assertTrue(data_auth["data"]["authenticated"])
        self.assertEqual(data_auth["data"]["user"]["username"], "tester")

    def test_evidence_endpoint_returns_multisession_and_sensitivity(self):
        st, body = self._get("/v1/web/evidence")
        self.assertEqual(st, 200)
        ev = body["data"]
        self.assertTrue(ev["checked_at"].endswith("+07:00"))
        self.assertEqual(ev["timezone"], "Asia/Ho_Chi_Minh (UTC+7)")
        self.assertTrue(ev["safety"]["paper_only"])
        self.assertFalse(ev["safety"]["real_order_execution"])
        self.assertTrue(ev["safety"]["open_api_pure_eod"])

        eod = ev["eod_warehouse"]
        self.assertEqual(eod["total_tickers"], 3)
        self.assertEqual(eod["benchmark_sessions"], 22)
        self.assertEqual(eod["fa_ready"], 1)
        self.assertEqual(eod["ta_ready"], 2)
        self.assertEqual(eod["data_review_count"], 1)

        intra = ev["intraday_evidence"]
        self.assertEqual(intra["distinct_days"], 3)
        self.assertEqual(intra["orderbook_3_level_symbols"], 1)
        self.assertEqual(intra["foreign_flow_symbols"], 1)

        sens = ev["zscore_sensitivity"]
        self.assertEqual(sens["sample_tickers"], 2)
        self.assertEqual([lv["threshold"] for lv in sens["levels"]], [2.0, 2.5, 3.0])
        self.assertEqual(sens["levels"][-1]["any_triggers"], 2)
        self.assertGreaterEqual(len(ev["threshold_rationale"]), 5)

    def test_submission_scanner_catches_gocspx_and_is_clean(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
            tf.write("secret=" + "GOCSPX-" + "fakeExampleSecretToken12345")
            tmp_path = Path(tf.name)
        try:
            hits = package_submission.scan_for_secrets([tmp_path])
            self.assertTrue(hits)
        finally:
            tmp_path.unlink(missing_ok=True)
        files = package_submission.collect_files()
        self.assertEqual(package_submission.scan_for_secrets(files), [])


if __name__ == "__main__":
    unittest.main()
