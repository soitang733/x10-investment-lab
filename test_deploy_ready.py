import http.client
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from deploy import daily_eod_job
import web_platform


ROOT = Path(__file__).resolve().parent


class TestDeployReadiness(unittest.TestCase):
    def test_rebuild_backtest_artifacts_uses_published_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            expected = {
                "data_latest_date": "2026-11-27",
                "generated_at_utc": "2026-11-28T04:00:00+00:00",
                "simulation_version": "test-v1",
            }
            with patch("backtest_engine.run", return_value=expected) as run:
                result = daily_eod_job.rebuild_backtest_artifacts(data_dir)

            run.assert_called_once_with(
                data_dir / "stocks_analysis.sqlite",
                data_dir,
                compare_components=False,
            )
            self.assertEqual(result["status"], "OK")
            self.assertEqual(result["data_latest_date"], "2026-11-27")
            self.assertGreaterEqual(result["duration_seconds"], 0)

    def test_publish_pipeline_state_tracks_completed_daily_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            report = {
                "started_at": "2026-11-28T15:18:13+07:00",
                "finished_at": "2026-11-28T15:22:12+07:00",
                "steps": {
                    "build": {
                        "price_tickers": 1505,
                        "price_max_date": "2026-11-27 00:00:00",
                        "price_sources": {"SSI": 100, "DNSE": 200},
                        "signals": {"signal_date": "2026-11-27", "tickers": 1519,
                                    "original_business_functions": True},
                    },
                    "backtest": {"data_latest_date": "2026-11-27", "simulation_version": "next-close-cash-v2"},
                },
            }
            state = daily_eod_job.publish_pipeline_state(data_dir, report)
            persisted = json.loads((data_dir / "pipeline_state.json").read_text(encoding="utf-8"))

            self.assertEqual(state, persisted)
            self.assertEqual(state["status"], "success")
            self.assertEqual(state["active_ingestion_source"], "SSI")
            self.assertEqual(state["latest_market_date"], "2026-11-27")
            self.assertEqual(state["duration_seconds"], 239.0)
            self.assertEqual(state["historical_lineage_sources"], ["DNSE", "SSI"])

    def test_parse_public_origins(self):
        with patch.dict(os.environ, {"X10_PUBLIC_ORIGINS": "https://Demo.Vercel.App/, evil-no-scheme, ftp://bad.example, https://x10-lab.eastasia.cloudapp.azure.com/"}):
            parsed = web_platform._parse_public_origins(["https://Demo.Vercel.App"])
        self.assertEqual(
            parsed,
            ["https://demo.vercel.app", "https://x10-lab.eastasia.cloudapp.azure.com"],
        )

    def test_proxy_https_headers_and_origins(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            from x10web.demo import seed_demo
            from x10web.store import Store

            store = Store(data / "web_platform.sqlite", source="DEMO")
            seed_demo(data, store)
            handler_cls = type("ProxyTestHandler", (web_platform.Handler,), {})
            handler_cls.rate_limiter = web_platform.RateLimiter()
            handler_cls.database_path = data / "stocks_analysis.sqlite"
            handler_cls.signals_database_path = data / "signals.sqlite"
            handler_cls.analysis_dir = data
            handler_cls.paper_database_path = data / "web_paper.sqlite"
            handler_cls.store = store
            handler_cls.ws_port = 8871
            handler_cls.ws_public_url = "wss://x10-lab.eastasia.cloudapp.azure.com/events"
            handler_cls.origins = [
                "http://127.0.0.1:0",
                "https://x10-lab.eastasia.cloudapp.azure.com",
                "https://x10-lab.vercel.app",
            ]

            srv = web_platform.WebHTTPServer(("127.0.0.1", 0), handler_cls)
            port = srv.server_address[1]
            import threading
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                # /api/openapi.json with X-Forwarded-Proto: https + Azure Host
                conn.request(
                    "GET",
                    "/api/openapi.json",
                    headers={"Host": "x10-lab.eastasia.cloudapp.azure.com", "X-Forwarded-Proto": "https"},
                )
                r1 = conn.getresponse()
                spec = json.loads(r1.read().decode("utf-8"))
                self.assertEqual(r1.status, 200)
                self.assertEqual(spec["servers"][0]["url"], "https://x10-lab.eastasia.cloudapp.azure.com")

                # /v1/web/status returns public websocket_url
                conn.request("GET", "/v1/web/status", headers={"Host": "x10-lab.eastasia.cloudapp.azure.com"})
                r2 = conn.getresponse()
                status_body = json.loads(r2.read().decode("utf-8"))["data"]
                self.assertEqual(r2.status, 200)
                self.assertEqual(status_body["websocket_url"], "wss://x10-lab.eastasia.cloudapp.azure.com/events")

                # Cross-origin Vercel -> Azure POST register sets Secure cookie on X-Forwarded-Proto: https
                conn.request(
                    "POST",
                    "/v1/web/register",
                    body=json.dumps({"username": "deploytester", "password": "VeryLongPassword123!"}),
                    headers={
                        "Host": "x10-lab.eastasia.cloudapp.azure.com",
                        "Origin": "https://x10-lab.vercel.app",
                        "X-Forwarded-Proto": "https",
                        "Content-Type": "application/json",
                    },
                )
                r3 = conn.getresponse()
                r3.read()
                self.assertEqual(r3.status, 200)
                cookie_hdr = r3.getheader("Set-Cookie") or ""
                self.assertIn("Secure", cookie_hdr)
                self.assertIn("SameSite=Lax", cookie_hdr)

                # Disallowed host rejected
                conn.request("GET", "/v1/web/status", headers={"Host": "evil.example.com"})
                r4 = conn.getresponse()
                r4.read()
                self.assertEqual(r4.status, 403)
                conn.close()
            finally:
                srv.shutdown()
                srv.server_close()

    def test_prune_web_platform_db_preserves_user_data(self):
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "web_platform.sqlite"
            with closing(sqlite3.connect(db_path)) as con:
                con.execute("CREATE TABLE market_events (id INTEGER PRIMARY KEY, as_of TEXT)")
                con.execute("CREATE TABLE ssi_intraday (ticker TEXT, time TEXT)")
                con.execute("CREATE TABLE web_sessions (token TEXT, expires REAL)")
                con.execute("CREATE TABLE web_users (id INTEGER PRIMARY KEY, username TEXT)")
                con.execute("CREATE TABLE api_keys (id TEXT PRIMARY KEY, name TEXT)")

                old_ts = (datetime.now(daily_eod_job.VN) - timedelta(days=14)).isoformat(timespec="seconds")
                new_ts = (datetime.now(daily_eod_job.VN) - timedelta(hours=2)).isoformat(timespec="seconds")
                con.execute("INSERT INTO market_events (as_of) VALUES (?), (?)", (old_ts, new_ts))
                con.execute("INSERT INTO ssi_intraday (ticker, time) VALUES (?, ?), (?, ?)", ("VCB", old_ts, "VCB", new_ts))
                con.execute("INSERT INTO web_sessions VALUES ('expired', 1.0), ('valid', 9999999999.0)")
                con.execute("INSERT INTO web_users (username) VALUES ('student')")
                con.execute("INSERT INTO api_keys VALUES ('k1', 'Academic')")
                con.commit()

            res = daily_eod_job.prune_web_platform_db(db_path, keep_days=7, vacuum=True)
            self.assertEqual(res["status"], "OK")
            self.assertEqual(res["deleted_rows"]["market_events"], 1)
            self.assertEqual(res["deleted_rows"]["ssi_intraday"], 1)
            self.assertEqual(res["deleted_rows"]["web_sessions"], 1)

            with closing(sqlite3.connect(db_path)) as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM market_events").fetchone()[0], 1)
                self.assertEqual(con.execute("SELECT COUNT(*) FROM ssi_intraday").fetchone()[0], 1)
                self.assertEqual(con.execute("SELECT COUNT(*) FROM web_users").fetchone()[0], 1)
                self.assertEqual(con.execute("SELECT COUNT(*) FROM api_keys").fetchone()[0], 1)

    def test_cross_origin_ws_ticket_single_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            from x10web.demo import seed_demo
            from x10web.store import Store
            from websockets.exceptions import InvalidStatus
            from websockets.sync.client import connect

            store = Store(data / "web_platform.sqlite", source="DEMO")
            seed_demo(data, store)
            handler_cls = type("WsTicketTestHandler", (web_platform.Handler,), {})
            handler_cls.rate_limiter = web_platform.RateLimiter()
            handler_cls.database_path = data / "stocks_analysis.sqlite"
            handler_cls.signals_database_path = data / "signals.sqlite"
            handler_cls.analysis_dir = data
            handler_cls.paper_database_path = data / "web_paper.sqlite"
            handler_cls.store = store
            handler_cls.origins = ["http://127.0.0.1:0", "https://x10-lab.vercel.app"]

            srv = web_platform.WebHTTPServer(("127.0.0.1", 0), handler_cls)
            http_port = srv.server_address[1]
            stopped = __import__("threading").Event()
            ws_srv = web_platform.websocket_server(store, "127.0.0.1", 0, handler_cls.origins, stopped)
            ws_port = ws_srv.socket.getsockname()[1]
            import threading
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", http_port, timeout=5)
                conn.request(
                    "POST",
                    "/v1/web/register",
                    body=json.dumps({"username": "wstester", "password": "VeryLongPassword123!"}),
                    headers={"Origin": "https://x10-lab.vercel.app", "Host": "127.0.0.1:0", "Content-Type": "application/json"},
                )
                reg = conn.getresponse()
                reg_body = json.loads(reg.read().decode("utf-8"))["data"]
                cookie = reg.getheader("Set-Cookie").split(";")[0]

                conn.request(
                    "POST",
                    "/v1/web/ws-ticket",
                    body="{}",
                    headers={
                        "Origin": "https://x10-lab.vercel.app",
                        "Host": "127.0.0.1:0",
                        "Cookie": cookie,
                        "X-CSRF-Token": reg_body["csrf"],
                        "Content-Type": "application/json",
                    },
                )
                tk_resp = conn.getresponse()
                ticket = json.loads(tk_resp.read().decode("utf-8"))["data"]["ticket"]
                self.assertEqual(tk_resp.status, 200)
                conn.close()

                with connect(f"ws://127.0.0.1:{ws_port}/events?ticket={ticket}", origin="https://x10-lab.vercel.app") as ws:
                    snap = json.loads(ws.recv(timeout=5))
                    self.assertEqual(snap["type"], "snapshot")

                with self.assertRaises(InvalidStatus):
                    with connect(f"ws://127.0.0.1:{ws_port}/events?ticket={ticket}", origin="https://x10-lab.vercel.app"):
                        pass

                # Public read-only market stream connects WITHOUT login/cookie/ticket
                with connect(f"ws://127.0.0.1:{ws_port}/events/public", origin="https://x10-lab.vercel.app") as pub_ws:
                    pub_snap = json.loads(pub_ws.recv(timeout=5))
                    self.assertEqual(pub_snap["type"], "snapshot")
                    self.assertIsNone(pub_snap["notifications"])
                    self.assertIn("quotes", pub_snap["market"])

                # Evil origin still blocked even on /events/public
                with self.assertRaises(InvalidStatus):
                    with connect(f"ws://127.0.0.1:{ws_port}/events/public", origin="https://evil.invalid"):
                        pass
            finally:
                stopped.set()
                ws_srv.shutdown()
                srv.shutdown()
                srv.server_close()

    def test_vercel_configs_valid(self):
        cfg = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
        sources = [r["source"] for r in cfg.get("rewrites", [])]
        for expected in ("/v1/:path*", "/api/:path*", "/health", "/"):
            self.assertIn(expected, sources)
        ignore_txt = (ROOT / ".vercelignore").read_text(encoding="utf-8")
        self.assertIn("*", ignore_txt.splitlines())
        self.assertIn("!web/**", ignore_txt.splitlines())


if __name__ == "__main__":
    unittest.main()
