from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

import web_platform
from x10web.demo import seed_demo
from x10web.store import Store


class TestAccountAndGoogle(unittest.TestCase):
    def test_store_migration_google_login_profile_and_logout_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "web.sqlite"
            # Simulate an older web_users schema before Google columns existed
            with closing(sqlite3.connect(db_path)) as con:
                con.execute("CREATE TABLE web_users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL)")
                con.execute("INSERT INTO web_users(username, password) VALUES ('legacyuser', 'dummy')")
                con.commit()

            store = Store(db_path, source="DEMO")
            t1, s1 = store.login_google("sub-123", "Student@Gmail.Com", "Bao Nguyen", "https://lh3.googleusercontent.com/a/avatar")
            self.assertEqual(s1["auth_provider"], "google")
            self.assertEqual(s1["email"], "student@gmail.com")
            self.assertEqual(s1["display_name"], "Bao Nguyen")

            # Returning login reuses the same user_id
            t2, s2 = store.login_google("sub-123", "Student@Gmail.Com", "Bao Nguyen Updated", "https://lh3.googleusercontent.com/a/avatar2")
            self.assertEqual(s2["user_id"], s1["user_id"])
            self.assertEqual(s2["display_name"], "Bao Nguyen Updated")
            self.assertNotEqual(t1, t2)

            summary = store.account_summary(s1["user_id"])
            self.assertEqual(summary["active_sessions"], 2)
            store.update_profile(s1["user_id"], "Nguyen X10")
            self.assertEqual(store.session(t2)["display_name"], "Nguyen X10")

            # Google user cannot set local password directly without local auth_provider
            with self.assertRaises(ValueError):
                store.change_password(s1["user_id"], "ignored", "NewPassword123!")

            revoked = store.logout_all(s1["user_id"])
            self.assertEqual(revoked, 2)
            self.assertIsNone(store.session(t1))
            self.assertIsNone(store.session(t2))

            # Local user password change works cleanly
            store.register("localuser", "OldPassword123!")
            t_loc, s_loc = store.login("localuser", "OldPassword123!")
            store.change_password(s_loc["user_id"], "OldPassword123!", "NewPassword123!")
            self.assertIsNotNone(store.session(t_loc))
            _, s_relogin = store.login("localuser", "NewPassword123!")
            self.assertEqual(s_relogin["user_id"], s_loc["user_id"])

    def test_http_google_auth_and_profile_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            store = Store(data / "web_platform.sqlite", source="DEMO")
            seed_demo(data, store)
            handler_cls = type("GoogleTestHandler", (web_platform.Handler,), {})
            handler_cls.rate_limiter = web_platform.RateLimiter()
            handler_cls.database_path = data / "stocks_analysis.sqlite"
            handler_cls.signals_database_path = data / "signals.sqlite"
            handler_cls.analysis_dir = data
            handler_cls.paper_database_path = data / "web_paper.sqlite"
            handler_cls.store = store
            handler_cls.origins = ["http://127.0.0.1:0"]

            srv = web_platform.WebHTTPServer(("127.0.0.1", 0), handler_cls)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                with patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "test-client-id.apps.googleusercontent.com"}):
                    conn.request("GET", "/v1/web/auth-config", headers={"Host": "127.0.0.1:0"})
                    r_cfg = conn.getresponse()
                    cfg = json.loads(r_cfg.read().decode("utf-8"))["data"]
                    self.assertTrue(cfg["google_enabled"])
                    self.assertEqual(cfg["google_client_id"], "test-client-id.apps.googleusercontent.com")

                    with patch.object(
                        web_platform,
                        "verify_google_id_token",
                        return_value={"sub": "g-999", "email": "sv@hcmut.edu.vn", "name": "Sinh Vien", "picture": "https://example.com/p.png"},
                    ):
                        conn.request(
                            "POST",
                            "/v1/web/auth/google",
                            body=json.dumps({"credential": "fake-jwt"}),
                            headers={"Host": "127.0.0.1:0", "Origin": "http://127.0.0.1:0", "Content-Type": "application/json"},
                        )
                        r_auth = conn.getresponse()
                        sess = json.loads(r_auth.read().decode("utf-8"))["data"]
                        self.assertEqual(r_auth.status, 200)
                        cookie = r_auth.getheader("Set-Cookie").split(";")[0]

                    conn.request("GET", "/v1/web/profile", headers={"Host": "127.0.0.1:0", "Cookie": cookie})
                    r_prof = conn.getresponse()
                    prof = json.loads(r_prof.read().decode("utf-8"))["data"]
                    self.assertEqual(r_prof.status, 200)
                    self.assertEqual(prof["email"], "sv@hcmut.edu.vn")
                    self.assertEqual(prof["auth_provider"], "google")

                    conn.request(
                        "POST",
                        "/v1/web/profile/update",
                        body=json.dumps({"display_name": "Bao Nguyen X10"}),
                        headers={"Host": "127.0.0.1:0", "Origin": "http://127.0.0.1:0", "Cookie": cookie, "X-CSRF-Token": sess["csrf"], "Content-Type": "application/json"},
                    )
                    r_upd = conn.getresponse()
                    self.assertEqual(r_upd.status, 200)
                    self.assertEqual(json.loads(r_upd.read().decode("utf-8"))["data"]["display_name"], "Bao Nguyen X10")

                    conn.request(
                        "POST",
                        "/v1/web/logout-all",
                        body="{}",
                        headers={"Host": "127.0.0.1:0", "Origin": "http://127.0.0.1:0", "Cookie": cookie, "X-CSRF-Token": sess["csrf"], "Content-Type": "application/json"},
                    )
                    r_out = conn.getresponse()
                    self.assertEqual(r_out.status, 200)
                    self.assertEqual(json.loads(r_out.read().decode("utf-8"))["data"]["revoked_sessions"], 1)
                conn.close()
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
