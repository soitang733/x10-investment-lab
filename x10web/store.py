"""Durable browser identities, watchlists, market events and deduplicated alerts."""
from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time
from zoneinfo import ZoneInfo

VN = ZoneInfo("Asia/Ho_Chi_Minh")


def timestamp(value: str | None = None) -> str:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00")) if value else datetime.now(VN)
    if dt.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return dt.astimezone(VN).isoformat(timespec="microseconds")


def symbol(value: str) -> str:
    value = str(value).strip().upper()
    if not re.fullmatch(r"[A-Z0-9-]{1,24}", value):
        raise ValueError("invalid symbol")
    return value


_SNAPSHOT_GROUPS = {
    "price_as_of": {"price", "reference", "change_pct", "volume", "last_qty", "total_value", "advancing", "declining", "unchanged"},
    "book_as_of": {"bids", "asks"},
    "foreign_as_of": {"foreign_buy_value", "foreign_sell_value", "foreign_room_total", "foreign_room_remaining"},
    "candle_as_of": {"session_ohlcv"},
    "market_as_of": {"ceiling", "floor", "reference"},
    "put_as_of": {"put_price", "put_quantity", "put_total_quantity", "put_total_value"},
    "odd_as_of": {"odd_price", "odd_quantity"},
}
_CHANNEL_CLOCKS = tuple(_SNAPSHOT_GROUPS)
_SNAPSHOT_META = ("session", "exchange", "price_unit", "quantity_unit")


class Store:
    def __init__(self, path: Path, *, source: str = "SSI"):
        if source not in {"SSI", "DEMO"}:
            raise ValueError("Only SSI or isolated DEMO stores are supported")
        self.source = source
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript('''
            CREATE TABLE IF NOT EXISTS web_users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS web_sessions(token TEXT PRIMARY KEY,user_id INTEGER NOT NULL,csrf TEXT NOT NULL,expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS watchlist(user_id INTEGER,ticker TEXT,PRIMARY KEY(user_id,ticker));
            CREATE TABLE IF NOT EXISTS market_events(id INTEGER PRIMARY KEY,event_key TEXT UNIQUE NOT NULL,source TEXT NOT NULL,kind TEXT NOT NULL,symbol TEXT NOT NULL,as_of TEXT NOT NULL,received_at TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS market_event_latest ON market_events(kind,symbol,as_of DESC,id DESC);
            CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,event_key TEXT NOT NULL,ticker TEXT NOT NULL,kind TEXT NOT NULL,severity TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,created_at TEXT NOT NULL,read_at TEXT,UNIQUE(user_id,event_key));
            CREATE TABLE IF NOT EXISTS alert_rules(user_id INTEGER,ticker TEXT,kind TEXT,threshold REAL,PRIMARY KEY(user_id,ticker,kind));
            CREATE TABLE IF NOT EXISTS market_snapshots(source TEXT,kind TEXT,symbol TEXT,as_of TEXT,payload TEXT,PRIMARY KEY(source,kind,symbol));
            CREATE TABLE IF NOT EXISTS pretrade_tickets(token TEXT PRIMARY KEY,user_id INTEGER,ticker TEXT,side TEXT,max_quantity INTEGER,expires REAL);
            CREATE TABLE IF NOT EXISTS web_preferences(user_id INTEGER PRIMARY KEY,daily_digest INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS news_cache(cache_key TEXT PRIMARY KEY,scope TEXT NOT NULL,fetched_at TEXT NOT NULL,expires_at REAL NOT NULL,payload TEXT NOT NULL);
            ''')
            columns = {row[1] for row in db.execute("PRAGMA table_info(pretrade_tickets)")}
            if "capital" not in columns:
                db.execute("ALTER TABLE pretrade_tickets ADD COLUMN capital REAL")
            user_cols = {row[1] for row in db.execute("PRAGMA table_info(web_users)")}
            for col_name, col_def in (
                ("email", "TEXT"),
                ("display_name", "TEXT"),
                ("avatar_url", "TEXT"),
                ("auth_provider", "TEXT NOT NULL DEFAULT 'local'"),
                ("google_sub", "TEXT"),
                ("supabase_sub", "TEXT"),
                ("created_at", "TEXT"),
            ):
                if col_name not in user_cols:
                    db.execute(f"ALTER TABLE web_users ADD COLUMN {col_name} {col_def}")
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_web_users_google_sub "
                "ON web_users(google_sub) WHERE google_sub IS NOT NULL"
            )
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_web_users_supabase_sub "
                "ON web_users(supabase_sub) WHERE supabase_sub IS NOT NULL"
            )

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=NORMAL")
        db.execute("PRAGMA temp_store=MEMORY")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def password_hash(password: str, salt: str | None = None) -> str:
        salt = salt or secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000).hex()
        return f"pbkdf2_sha256$600000${salt}${digest}"

    def register(self, username: str, password: str) -> None:
        username = username.strip().lower()
        if not re.fullmatch(r"[a-z0-9_.-]{3,40}", username) or not 12 <= len(password) <= 256:
            raise ValueError("Tên đăng nhập 3–40 ký tự; mật khẩu 12–256 ký tự")
        with self.db() as db:
            try:
                db.execute(
                    "INSERT INTO web_users(username,password,display_name,auth_provider,created_at) VALUES(?,?,?,?,?)",
                    (username, self.password_hash(password), username, "local", timestamp()),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Không thể tạo tài khoản với tên này") from exc

    def _issue_session(self, db: sqlite3.Connection, row: sqlite3.Row) -> tuple[str, dict]:
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        expires = time.time() + 86400
        db.execute("DELETE FROM web_sessions WHERE expires<?", (time.time(),))
        db.execute("INSERT INTO web_sessions VALUES(?,?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), row["id"], csrf, expires))
        return token, {
            "user_id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"] or row["username"],
            "email": row["email"] or "",
            "avatar_url": row["avatar_url"] or "",
            "auth_provider": row["auth_provider"] or "local",
            "csrf": csrf,
            "expires": expires,
        }

    def login(self, username: str, password: str) -> tuple[str, dict]:
        if len(password) > 256:
            raise PermissionError("Thông tin đăng nhập không hợp lệ")
        with self.db() as db:
            row = db.execute("SELECT * FROM web_users WHERE username=?", (username.strip().lower(),)).fetchone()
            # Perform password work for missing users; never store plaintext.
            encoded = row["password"] if row else self.password_hash("missing-user-dummy-password", "0"*32)
            candidate = self.password_hash(password, encoded.split("$")[2])
            if row is None or not hmac.compare_digest(candidate, encoded):
                raise PermissionError("Thông tin đăng nhập không hợp lệ")
            return self._issue_session(db, row)

    def login_google(self, google_sub: str, email: str, display_name: str = "", avatar_url: str = "") -> tuple[str, dict]:
        sub_val = str(google_sub or "").strip()
        email_val = str(email or "").strip().lower()
        name_val = str(display_name or "").strip()[:60]
        pic_val = str(avatar_url or "").strip()[:500]
        if not sub_val or not email_val:
            raise ValueError("Thiếu thông tin định danh Google")
        if pic_val and not pic_val.startswith("https://"):
            pic_val = ""
        with self.db() as db:
            row = db.execute("SELECT * FROM web_users WHERE google_sub=?", (sub_val,)).fetchone()
            if row is None:
                local_part = re.sub(r"[^a-z0-9_.-]+", "", email_val.split("@")[0].lower())
                base_name = local_part[:24] if len(local_part) >= 3 else f"g_{secrets.token_hex(3)}"
                candidate = base_name
                if db.execute("SELECT 1 FROM web_users WHERE username=?", (candidate,)).fetchone():
                    candidate = f"{base_name[:20]}_{secrets.token_hex(3)}"
                random_pw = self.password_hash(secrets.token_urlsafe(32))
                db.execute(
                    "INSERT INTO web_users(username,password,email,display_name,avatar_url,auth_provider,google_sub,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (candidate, random_pw, email_val, name_val or candidate, pic_val, "google", sub_val, timestamp()),
                )
                row = db.execute("SELECT * FROM web_users WHERE google_sub=?", (sub_val,)).fetchone()
            else:
                db.execute(
                    "UPDATE web_users SET email=?, display_name=COALESCE(NULLIF(?, ''), display_name), avatar_url=? WHERE id=?",
                    (email_val, name_val, pic_val or row["avatar_url"], row["id"]),
                )
                row = db.execute("SELECT * FROM web_users WHERE id=?", (row["id"],)).fetchone()
            return self._issue_session(db, row)

    def supabase_identity(self, sub: str, email: str, display_name: str = "", avatar_url: str = "", expires: float | None = None) -> dict:
        """Map a verified Supabase UUID to the existing per-user Azure stores."""
        sub_val = str(sub or "").strip()
        email_val = str(email or "").strip().lower()
        name_val = str(display_name or "").strip()[:60]
        pic_val = str(avatar_url or "").strip()[:500]
        if not sub_val:
            raise ValueError("Thiếu định danh Supabase")
        if pic_val and not pic_val.startswith("https://"):
            pic_val = ""
        with self.db() as db:
            row = db.execute("SELECT * FROM web_users WHERE supabase_sub=?", (sub_val,)).fetchone()
            if row is None and email_val:
                # Preserve data from the previous Google login implementation.
                row = db.execute(
                    "SELECT * FROM web_users WHERE lower(email)=? AND auth_provider='google'",
                    (email_val,),
                ).fetchone()
            if row is None:
                local_part = re.sub(r"[^a-z0-9_.-]+", "", email_val.split("@")[0])
                base_name = local_part[:24] if len(local_part) >= 3 else f"s_{secrets.token_hex(3)}"
                candidate = base_name
                if db.execute("SELECT 1 FROM web_users WHERE username=?", (candidate,)).fetchone():
                    candidate = f"{base_name[:20]}_{secrets.token_hex(3)}"
                db.execute(
                    "INSERT INTO web_users(username,password,email,display_name,avatar_url,auth_provider,supabase_sub,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (candidate, self.password_hash(secrets.token_urlsafe(32)), email_val, name_val or candidate,
                     pic_val, "supabase", sub_val, timestamp()),
                )
                row = db.execute("SELECT * FROM web_users WHERE supabase_sub=?", (sub_val,)).fetchone()
            else:
                next_email = email_val or row["email"] or ""
                next_name = name_val or row["display_name"] or row["username"]
                next_avatar = pic_val or row["avatar_url"] or ""
                if (
                    row["supabase_sub"] != sub_val
                    or (row["email"] or "") != next_email
                    or (row["display_name"] or "") != next_name
                    or (row["avatar_url"] or "") != next_avatar
                    or (row["auth_provider"] or "") != "supabase"
                ):
                    db.execute(
                        "UPDATE web_users SET supabase_sub=?,email=?,display_name=?,avatar_url=?,auth_provider='supabase' WHERE id=?",
                        (sub_val, next_email, next_name, next_avatar, row["id"]),
                    )
                    row = db.execute("SELECT * FROM web_users WHERE id=?", (row["id"],)).fetchone()
            return {
                "user_id": row["id"],
                "supabase_sub": sub_val,
                "username": row["username"],
                "display_name": row["display_name"] or row["username"],
                "email": row["email"] or "",
                "avatar_url": row["avatar_url"] or "",
                "auth_provider": "supabase",
                "csrf": "",
                "expires": float(expires or (time.time() + 300)),
            }

    def session(self, token: str) -> dict | None:
        if not token or len(token) > 128:
            return None
        with self.db() as db:
            row = db.execute(
                "SELECT s.user_id,s.csrf,s.expires,u.username,u.display_name,u.email,u.avatar_url,u.auth_provider "
                "FROM web_sessions s JOIN web_users u ON u.id=s.user_id WHERE token=? AND expires>?",
                (hashlib.sha256(token.encode()).hexdigest(), time.time()),
            ).fetchone()
            if not row:
                return None
            out = dict(row)
            out["display_name"] = out.get("display_name") or out["username"]
            out["email"] = out.get("email") or ""
            out["avatar_url"] = out.get("avatar_url") or ""
            out["auth_provider"] = out.get("auth_provider") or "local"
            return out

    def logout(self, token: str) -> None:
        with self.db() as db:
            db.execute("DELETE FROM web_sessions WHERE token=?", (hashlib.sha256(token.encode()).hexdigest(),))

    def logout_all(self, user_id: int) -> int:
        with self.db() as db:
            return db.execute("DELETE FROM web_sessions WHERE user_id=?", (int(user_id),)).rowcount

    def update_profile(self, user_id: int, display_name: str) -> dict:
        clean = str(display_name or "").strip()
        if not 1 <= len(clean) <= 60:
            raise ValueError("Tên hiển thị phải từ 1–60 ký tự")
        with self.db() as db:
            db.execute("UPDATE web_users SET display_name=? WHERE id=?", (clean, int(user_id)))
            row = db.execute("SELECT id,username,display_name,email,avatar_url,auth_provider,created_at FROM web_users WHERE id=?", (int(user_id),)).fetchone()
            return dict(row) if row else {}

    def change_password(self, user_id: int, current_password: str, new_password: str) -> None:
        if not 12 <= len(new_password) <= 256:
            raise ValueError("Mật khẩu mới phải từ 12–256 ký tự")
        with self.db() as db:
            row = db.execute("SELECT * FROM web_users WHERE id=?", (int(user_id),)).fetchone()
            if row is None:
                raise PermissionError("Không tìm thấy tài khoản")
            if (row["auth_provider"] or "local") != "local":
                raise ValueError("Tài khoản đăng nhập qua Google không đổi mật khẩu tại đây")
            encoded = row["password"]
            candidate = self.password_hash(current_password, encoded.split("$")[2])
            if not hmac.compare_digest(candidate, encoded):
                raise PermissionError("Mật khẩu hiện tại không đúng")
            db.execute("UPDATE web_users SET password=? WHERE id=?", (self.password_hash(new_password), int(user_id)))

    def account_summary(self, user_id: int) -> dict:
        uid = int(user_id)
        with self.db() as db:
            u = db.execute(
                "SELECT id,username,display_name,email,avatar_url,auth_provider,created_at FROM web_users WHERE id=?",
                (uid,),
            ).fetchone()
            if u is None:
                raise PermissionError("Không tìm thấy tài khoản")
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            watch_cnt = db.execute("SELECT COUNT(*) FROM watchlist WHERE user_id=?", (uid,)).fetchone()[0]
            rule_cnt = db.execute("SELECT COUNT(*) FROM alert_rules WHERE user_id=?", (uid,)).fetchone()[0]
            unread_cnt = db.execute("SELECT COUNT(*) FROM alerts WHERE user_id=? AND read_at IS NULL", (uid,)).fetchone()[0]
            sess_cnt = db.execute("SELECT COUNT(*) FROM web_sessions WHERE user_id=? AND expires>?", (uid, time.time())).fetchone()[0]
            pref_row = db.execute("SELECT daily_digest FROM web_preferences WHERE user_id=?", (uid,)).fetchone()
            keys_cnt = db.execute("SELECT COUNT(*) FROM api_keys WHERE owner_user_id=? AND revoked_at IS NULL", (uid,)).fetchone()[0] if "api_keys" in tables else 0
            ai_cnt = db.execute("SELECT COUNT(*) FROM research_history WHERE user_id=?", (uid,)).fetchone()[0] if "research_history" in tables else 0
            return {
                "user_id": u["id"],
                "username": u["username"],
                "display_name": u["display_name"] or u["username"],
                "email": u["email"] or "",
                "avatar_url": u["avatar_url"] or "",
                "auth_provider": u["auth_provider"] or "local",
                "created_at": u["created_at"] or "",
                "watchlist_count": watch_cnt,
                "alert_rules_count": rule_cnt,
                "unread_alerts": unread_cnt,
                "active_sessions": sess_cnt,
                "api_keys_count": keys_cnt,
                "research_history_count": ai_cnt,
                "daily_digest": bool(pref_row["daily_digest"]) if pref_row else False,
            }

    def watch(self, user_id: int, ticker: str, enabled: bool) -> None:
        ticker = symbol(ticker)
        with self.db() as db:
            if enabled:
                db.execute("INSERT OR IGNORE INTO watchlist VALUES(?,?)", (user_id, ticker))
            else:
                db.execute("DELETE FROM watchlist WHERE user_id=? AND ticker=?", (user_id, ticker))

    def watchlist(self, user_id: int) -> list[str]:
        with self.db() as db:
            return [r[0] for r in db.execute("SELECT ticker FROM watchlist WHERE user_id=? ORDER BY ticker", (user_id,))]

    def _prepare_event(self, source: str, kind: str, ticker: str, as_of: str, payload: dict) -> tuple[str, str, str, str, str, str, dict]:
        if source != self.source or kind not in {"quote", "index"}:
            raise ValueError("unsupported source or event kind")
        ticker, as_of = symbol(ticker), timestamp(as_of)
        if any(k in payload for k in {"id", "source", "as_of", "ticker", "symbol", "received_at", "kind"}):
            raise ValueError("payload cannot override event metadata")
        if (datetime.fromisoformat(as_of) - datetime.now(VN)).total_seconds() > 5:
            raise ValueError("future market timestamp")
        payload = dict(payload)
        for field in _CHANNEL_CLOCKS:
            if field in payload:
                normalized = timestamp(payload[field])
                if normalized != as_of:
                    raise ValueError("channel timestamp must match event timestamp")
                payload[field] = normalized
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False)
        if len(text) > 65536:
            raise ValueError("oversized market event")
        key = hashlib.sha256(f"{source}:{kind}:{ticker}:{as_of}:{text}".encode()).hexdigest()
        return key, source, kind, ticker, as_of, text, payload

    def _write_events(self, db: sqlite3.Connection, prepared_events: list[tuple[str, str, str, str, str, str, dict]]) -> list[tuple[int, bool]]:
        snapshots_cache: dict[tuple[str, str, str], tuple[str, dict]] = {}
        dirty_snapshots: set[tuple[str, str, str]] = set()
        results: list[tuple[int, bool]] = []
        received_at = timestamp()
        for key, source, kind, ticker, as_of, text, payload in prepared_events:
            cursor = db.execute(
                "INSERT OR IGNORE INTO market_events(event_key,source,kind,symbol,as_of,received_at,payload) VALUES(?,?,?,?,?,?,?)",
                (key, source, kind, ticker, as_of, received_at, text),
            )
            inserted = cursor.rowcount == 1
            event_id = db.execute("SELECT id FROM market_events WHERE event_key=?", (key,)).fetchone()[0]
            results.append((event_id, inserted))
            if not inserted:
                continue
            snap_key = (source, kind, ticker)
            if snap_key not in snapshots_cache:
                previous = db.execute(
                    "SELECT as_of,payload FROM market_snapshots WHERE source=? AND kind=? AND symbol=?",
                    snap_key,
                ).fetchone()
                snapshots_cache[snap_key] = (previous["as_of"], json.loads(previous["payload"])) if previous else ("", {})
            old_time, merged = snapshots_cache[snap_key]
            # A new session never carries old depth/price/room forward.
            if as_of[:10] >= old_time[:10]:
                if as_of[:10] > old_time[:10]:
                    merged = {}
                for clock, fields in _SNAPSHOT_GROUPS.items():
                    if clock in payload and payload[clock] >= merged.get(clock, ""):
                        for field in fields | {clock}:
                            if field in payload:
                                merged[field] = payload[field]
                for field in _SNAPSHOT_META:
                    if field in payload and (as_of >= old_time or field not in merged):
                        merged[field] = payload[field]
                snapshots_cache[snap_key] = (max(old_time, as_of), merged)
                dirty_snapshots.add(snap_key)
        for snap_key in dirty_snapshots:
            snap_as_of, merged = snapshots_cache[snap_key]
            db.execute(
                "INSERT INTO market_snapshots VALUES(?,?,?,?,?) ON CONFLICT(source,kind,symbol) DO UPDATE SET as_of=excluded.as_of,payload=excluded.payload",
                (*snap_key, snap_as_of, json.dumps(merged, ensure_ascii=False, allow_nan=False)),
            )
        return results

    def ingest(self, source: str, kind: str, ticker: str, as_of: str, payload: dict) -> tuple[int, bool]:
        prepared = self._prepare_event(source, kind, ticker, as_of, payload)
        with self.db() as db:
            return self._write_events(db, [prepared])[0]

    def ingest_batch(self, events: list[tuple[str, str, str, str, dict]]) -> list[tuple[int, bool]]:
        """Validate and commit multiple market events in one SQLite transaction."""
        if not events:
            return []
        prepared = [self._prepare_event(*event) for event in events]
        with self.db() as db:
            return self._write_events(db, prepared)

    def latest(self, kind: str, ticker: str | None = None) -> list[dict]:
        with self.db() as db:
            where = "source=? AND kind=?" + (" AND symbol=?" if ticker else "")
            args = (self.source, kind, symbol(ticker)) if ticker else (self.source, kind)
            rows = db.execute(f"SELECT * FROM market_snapshots WHERE {where} ORDER BY symbol", args).fetchall()
            return [{**json.loads(r["payload"]), "source": r["source"], "as_of": r["as_of"], "ticker": r["symbol"]} for r in rows]

    def history(self, kind: str, ticker: str, limit: int = 200) -> list[dict]:
        with self.db() as db:
            rows = db.execute("SELECT * FROM market_events WHERE source=? AND kind=? AND symbol=? ORDER BY as_of DESC,id DESC LIMIT ?", (self.source, kind, symbol(ticker), min(2000, max(1, limit)))).fetchall()
            return [{**json.loads(r["payload"]), "source": r["source"], "as_of": r["as_of"], "ticker": r["symbol"]} for r in reversed(rows)]

    def price_history(self, kind: str, ticker: str, limit: int = 2000) -> list[dict]:
        """Return recent matched-price events (filtering out quote/depth noise) in chronological order."""
        with self.db() as db:
            rows = db.execute(
                "SELECT * FROM market_events WHERE source=? AND kind=? AND symbol=? AND payload LIKE '%\"price_as_of\"%' ORDER BY as_of DESC,id DESC LIMIT ?",
                (self.source, kind, symbol(ticker), min(4000, max(1, limit))),
            ).fetchall()
            return [{**json.loads(r["payload"]), "source": r["source"], "as_of": r["as_of"], "ticker": r["symbol"]} for r in reversed(rows)]

    def evidence_summary(self) -> dict:
        """Return public multi-session collection and snapshot coverage metrics."""
        with self.db() as db:
            ev_meta = db.execute(
                "SELECT COUNT(*) total, COUNT(DISTINCT substr(as_of,1,10)) days, MIN(as_of) first_as_of, MAX(as_of) last_as_of "
                "FROM market_events WHERE source=?",
                (self.source,),
            ).fetchone()
            daily_rows = [
                {"date": r["d"], "events": int(r["c"]), "symbols": int(r["syms"])}
                for r in db.execute(
                    "SELECT substr(as_of,1,10) d, COUNT(*) c, COUNT(DISTINCT symbol) syms "
                    "FROM market_events WHERE source=? GROUP BY d ORDER BY d DESC LIMIT 15",
                    (self.source,),
                ).fetchall()
            ]
            by_kind = {
                r["kind"]: int(r["c"])
                for r in db.execute(
                    "SELECT kind, COUNT(*) c FROM market_events WHERE source=? GROUP BY kind",
                    (self.source,),
                ).fetchall()
            }
            snaps = db.execute(
                "SELECT kind, symbol, payload FROM market_snapshots WHERE source=?",
                (self.source,),
            ).fetchall()
        book_count = 0
        foreign_count = 0
        der_count = 0
        quote_count = 0
        for row in snaps:
            payload = json.loads(row["payload"] or "{}")
            if row["kind"] == "quote":
                quote_count += 1
                if payload.get("exchange") == "DER":
                    der_count += 1
                if payload.get("bids") and payload.get("asks"):
                    book_count += 1
                if payload.get("foreign_buy_value") is not None or payload.get("foreign_sell_value") is not None:
                    foreign_count += 1
        return {
            "source": self.source,
            "collector_status": getattr(self, "collector_status", "NOT_STARTED"),
            "total_events": int(ev_meta["total"] or 0),
            "distinct_days": int(ev_meta["days"] or 0),
            "first_as_of": ev_meta["first_as_of"],
            "last_as_of": ev_meta["last_as_of"],
            "events_by_kind": by_kind,
            "daily_sessions": daily_rows,
            "snapshot_quotes": quote_count,
            "orderbook_3_level_symbols": book_count,
            "foreign_flow_symbols": foreign_count,
            "derivative_contracts": der_count,
        }

    def alert(self, user_id: int, key: str, ticker: str, kind: str, severity: str, title: str, body: str) -> bool:
        if severity not in {"info", "warning", "critical"}:
            raise ValueError("invalid severity")
        with self.db() as db:
            return db.execute("INSERT OR IGNORE INTO alerts(user_id,event_key,ticker,kind,severity,title,body,created_at) VALUES(?,?,?,?,?,?,?,?)", (user_id, key, symbol(ticker), kind, severity, title, body, timestamp())).rowcount == 1

    def notifications(self, user_id: int, *, after: int = 0, ticker: str = "", kind: str = "") -> dict:
        with self.db() as db:
            rows = db.execute("SELECT * FROM alerts WHERE user_id=? AND id>? AND (?='' OR ticker=?) AND (?='' OR kind=?) ORDER BY id DESC LIMIT 200", (user_id, after, ticker, ticker, kind, kind)).fetchall()
            unread = db.execute("SELECT COUNT(*) FROM alerts WHERE user_id=? AND read_at IS NULL", (user_id,)).fetchone()[0]
            return {"items": [dict(r) for r in rows], "unread": unread}

    def mark(self, user_id: int, alert_id: int, read: bool) -> bool:
        with self.db() as db:
            return db.execute("UPDATE alerts SET read_at=? WHERE user_id=? AND id=?", (timestamp() if read else None, user_id, alert_id)).rowcount == 1

    def mark_all_read(self, user_id: int) -> int:
        with self.db() as db:
            return db.execute("UPDATE alerts SET read_at=? WHERE user_id=? AND read_at IS NULL", (timestamp(), user_id)).rowcount

    def rules(self, user_id: int) -> list[dict]:
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT ticker, kind, threshold FROM alert_rules WHERE user_id=? ORDER BY ticker, kind", (user_id,))]

    def delete_rule(self, user_id: int, ticker: str, kind: str) -> bool:
        with self.db() as db:
            return db.execute("DELETE FROM alert_rules WHERE user_id=? AND ticker=? AND kind=?", (user_id, symbol(ticker), kind)).rowcount > 0

    def get_news_cache(self, cache_key: str) -> dict | None:
        with self.db() as db:
            row = db.execute(
                "SELECT fetched_at, expires_at, payload FROM news_cache WHERE cache_key=? AND expires_at>?",
                (str(cache_key), time.time()),
            ).fetchone()
            if not row:
                return None
            data = json.loads(row["payload"])
            data["cached"] = True
            data.setdefault("fetched_at", row["fetched_at"])
            return data

    def set_news_cache(self, cache_key: str, scope: str, payload: dict, ttl_seconds: int = 900) -> None:
        now_iso = timestamp()
        expires_at = time.time() + max(60, int(ttl_seconds))
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        with self.db() as db:
            db.execute(
                "INSERT INTO news_cache(cache_key, scope, fetched_at, expires_at, payload) VALUES(?,?,?,?,?) "
                "ON CONFLICT(cache_key) DO UPDATE SET scope=excluded.scope, fetched_at=excluded.fetched_at, expires_at=excluded.expires_at, payload=excluded.payload",
                (str(cache_key), str(scope), now_iso, expires_at, encoded),
            )
