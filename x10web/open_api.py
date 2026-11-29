"""X10 Pure Quantitative Open Developer API: key auth, rate limiting, compute engines, OpenAPI & docs.

100% self-contained on X10 local SQLite EOD & quantitative engines. Never calls live SSI endpoints
or redistributes third-party real-time market feeds.
"""
from __future__ import annotations

from collections import deque
from contextlib import closing
import csv
from datetime import datetime
import hashlib
import html
import json
import math
from pathlib import Path
import secrets
import sqlite3
from statistics import median
import threading
import time
from typing import Any

from app_security import AuthenticationError, RateLimitExceeded
from x10web.analytics import anomalies, anomaly_evidence, portfolio_risk
from x10web.discovery import discover
from x10web.store import VN, symbol

API_VERSION = "1.0.0"
VALID_SCOPES = (
    "read:market",
    "read:signals",
    "read:liquidity",
    "read:analytics",
    "read:strategy",
    "read:news",
    "export:pdf",
)
SANDBOX_KEY_ID = "sandbox-academic-v1"
SANDBOX_KEY = "x10_demo_academic_readonly"
SANDBOX_SCOPES = ("read:market", "read:signals", "read:liquidity", "read:analytics", "read:strategy", "read:news")

SOURCE_ATTRIBUTION = (
    "Kết quả phân tích định lượng nội bộ từ X10 Investment Lab (EOD Research Engine). "
    "Không tái phân phối dữ liệu trực tuyến (real-time feed) của SSI hay bên thứ ba."
)
ACADEMIC_DISCLAIMER = (
    "API phục vụ mục đích học thuật, nghiên cứu và tích hợp hệ thống; "
    "không phải khuyến nghị mua, bán hoặc nắm giữ cổ phiếu."
)

_RATE_LOCK = threading.Lock()
_RATE_WINDOWS: dict[str, deque[float]] = {}
_SCHEMA_LOCK = threading.Lock()
_SCHEMA_DONE: set[str] = set()


def _num(val: Any) -> float | None:
    if val is None or isinstance(val, bool) or val == "":
        return None
    try:
        out = float(val)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def _table_cols(conn: sqlite3.Connection, table: str) -> set[str]:
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    if not exists:
        return set()
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _pick_signal_table(conn: sqlite3.Connection) -> str | None:
    for tbl in ("signals_latest", "signals"):
        if _table_cols(conn, tbl):
            return tbl
    return None


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(str(raw_key).encode("utf-8")).hexdigest()


def ensure_tables(store: Any) -> None:
    """Create api_keys & api_audit_logs tables and seed the built-in Academic Sandbox Key."""
    store_key = str(getattr(store, "path", id(store)))
    with _SCHEMA_LOCK:
        if store_key in _SCHEMA_DONE:
            with store.db() as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='api_keys'").fetchone():
                    return
        with store.db() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS api_keys(
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    key_prefix TEXT NOT NULL,
                    key_hash TEXT UNIQUE NOT NULL,
                    scopes TEXT NOT NULL,
                    rate_limit_per_min INTEGER NOT NULL DEFAULT 60,
                    owner_user_id INTEGER,
                    is_sandbox INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    last_used_at TEXT,
                    total_requests INTEGER NOT NULL DEFAULT 0,
                    revoked_at TEXT
                );
                CREATE TABLE IF NOT EXISTS api_audit_logs(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key_id TEXT NOT NULL,
                    method TEXT NOT NULL,
                    path TEXT NOT NULL,
                    status_code INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_api_audit_created ON api_audit_logs(id DESC);
                """
            )
            now_iso = datetime.now(VN).isoformat(timespec="seconds")
            db.execute(
                """
                INSERT OR IGNORE INTO api_keys(
                    id, name, key_prefix, key_hash, scopes, rate_limit_per_min,
                    owner_user_id, is_sandbox, created_at, total_requests
                ) VALUES(?,?,?,?,?,?,?,?,?,0)
                """,
                (
                    SANDBOX_KEY_ID,
                    "Academic Sandbox Key (Read-Only Demo)",
                    SANDBOX_KEY[:14] + "...",
                    hash_key(SANDBOX_KEY),
                    ",".join(SANDBOX_SCOPES),
                    30,
                    None,
                    1,
                    now_iso,
                ),
            )
            # Ensure sandbox key scopes stay aligned with current catalog
            db.execute(
                "UPDATE api_keys SET scopes=? WHERE id=? AND is_sandbox=1",
                (",".join(SANDBOX_SCOPES), SANDBOX_KEY_ID),
            )
        _SCHEMA_DONE.add(store_key)


def _normalize_scopes(raw_scopes: Any) -> list[str]:
    if isinstance(raw_scopes, str):
        items = [s.strip() for s in raw_scopes.split(",") if s.strip()]
    elif isinstance(raw_scopes, list):
        items = [str(s).strip() for s in raw_scopes if str(s).strip()]
    else:
        items = []
    valid = [s for s in dict.fromkeys(items) if s in VALID_SCOPES]
    if not valid:
        raise ValueError(f"Scopes không hợp lệ. Chọn ít nhất 1 trong: {', '.join(VALID_SCOPES)}")
    return valid


def create_key(
    store: Any,
    *,
    name: str,
    scopes: list[str] | str,
    rate_limit_per_min: int = 60,
    owner_user_id: int | None = None,
) -> dict[str, Any]:
    ensure_tables(store)
    clean_name = " ".join(str(name or "").split()).strip()
    if len(clean_name) < 2 or len(clean_name) > 60:
        raise ValueError("Tên API Key phải từ 2 đến 60 ký tự")
    clean_scopes = _normalize_scopes(scopes)
    try:
        rpm = int(rate_limit_per_min)
    except (TypeError, ValueError) as exc:
        raise ValueError("Giới hạn tốc độ không hợp lệ") from exc
    rpm = max(10, min(300, rpm))

    key_id = f"k_{secrets.token_hex(6)}"
    raw_key = f"x10_live_{secrets.token_hex(16)}"
    prefix = raw_key[:14] + "..."
    now_iso = datetime.now(VN).isoformat(timespec="seconds")

    with store.db() as db:
        db.execute(
            """
            INSERT INTO api_keys(
                id, name, key_prefix, key_hash, scopes, rate_limit_per_min,
                owner_user_id, is_sandbox, created_at, total_requests
            ) VALUES(?,?,?,?,?,?,?,?,?,0)
            """,
            (
                key_id,
                clean_name,
                prefix,
                hash_key(raw_key),
                ",".join(clean_scopes),
                rpm,
                owner_user_id,
                0,
                now_iso,
            ),
        )
    return {
        "id": key_id,
        "name": clean_name,
        "raw_key": raw_key,
        "key_prefix": prefix,
        "scopes": clean_scopes,
        "rate_limit_per_min": rpm,
        "is_sandbox": False,
        "created_at": now_iso,
    }


def list_keys(store: Any, *, owner_user_id: int | None = None) -> list[dict[str, Any]]:
    ensure_tables(store)
    with store.db() as db:
        if owner_user_id is None:
            rows = db.execute(
                """
                SELECT id, name, key_prefix, scopes, rate_limit_per_min, owner_user_id,
                       is_sandbox, created_at, last_used_at, total_requests, revoked_at
                FROM api_keys
                WHERE is_sandbox = 1
                ORDER BY created_at DESC
                """
            ).fetchall()
        else:
            rows = db.execute(
                """
                SELECT id, name, key_prefix, scopes, rate_limit_per_min, owner_user_id,
                       is_sandbox, created_at, last_used_at, total_requests, revoked_at
                FROM api_keys
                WHERE is_sandbox = 1 OR owner_user_id = ?
                ORDER BY is_sandbox DESC, created_at DESC
                """,
                (owner_user_id,),
            ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "key_prefix": r["key_prefix"],
            "scopes": [s for s in str(r["scopes"]).split(",") if s],
            "rate_limit_per_min": int(r["rate_limit_per_min"]),
            "is_sandbox": bool(r["is_sandbox"]),
            "created_at": r["created_at"],
            "last_used_at": r["last_used_at"],
            "total_requests": int(r["total_requests"] or 0),
            "revoked_at": r["revoked_at"],
            "active": r["revoked_at"] is None,
        }
        for r in rows
    ]


def revoke_key(store: Any, key_id: str, *, owner_user_id: int | None = None) -> bool:
    ensure_tables(store)
    clean_id = str(key_id or "").strip()
    if not clean_id or clean_id == SANDBOX_KEY_ID:
        raise ValueError("Không thể thu hồi Academic Sandbox Key mặc định")
    now_iso = datetime.now(VN).isoformat(timespec="seconds")
    with store.db() as db:
        if owner_user_id is None:
            cur = db.execute(
                "UPDATE api_keys SET revoked_at=? WHERE id=? AND is_sandbox=0 AND revoked_at IS NULL",
                (now_iso, clean_id),
            )
        else:
            cur = db.execute(
                "UPDATE api_keys SET revoked_at=? WHERE id=? AND owner_user_id=? AND is_sandbox=0 AND revoked_at IS NULL",
                (now_iso, clean_id, owner_user_id),
            )
    return cur.rowcount > 0


def list_audit_logs(store: Any, *, limit: int = 40) -> list[dict[str, Any]]:
    ensure_tables(store)
    lim = max(1, min(100, int(limit)))
    with store.db() as db:
        rows = db.execute(
            """
            SELECT l.id, l.key_id, COALESCE(k.name, l.key_id) AS key_name,
                   COALESCE(k.key_prefix, '') AS key_prefix,
                   l.method, l.path, l.status_code, l.latency_ms, l.created_at
            FROM api_audit_logs l
            LEFT JOIN api_keys k ON l.key_id = k.id
            ORDER BY l.id DESC
            LIMIT ?
            """,
            (lim,),
        ).fetchall()
    return [dict(r) for r in rows]


def authenticate_and_limit(
    store: Any,
    raw_key: str,
    *,
    required_scope: str | None = None,
) -> tuple[dict[str, Any], dict[str, int]]:
    """Verify API key via SHA-256 hash, enforce scope, and apply 60s sliding-window rate limit."""
    ensure_tables(store)
    token = str(raw_key or "").strip()
    if not token:
        raise AuthenticationError("Thiếu API Key (truyền qua header X-API-Key hoặc Authorization: Bearer <key>)")

    digest = hash_key(token)
    with store.db() as db:
        row = db.execute(
            """
            SELECT id, name, key_prefix, scopes, rate_limit_per_min, is_sandbox, revoked_at
            FROM api_keys
            WHERE key_hash = ?
            """,
            (digest,),
        ).fetchone()

    if not row or row["revoked_at"] is not None:
        raise AuthenticationError("API Key không hợp lệ hoặc đã bị thu hồi")

    scopes = [s for s in str(row["scopes"]).split(",") if s]
    if required_scope and required_scope not in scopes:
        raise PermissionError(f"API Key thiếu quyền '{required_scope}'")

    rpm = max(1, int(row["rate_limit_per_min"] or 60))
    now_mono = time.monotonic()
    now_wall = int(time.time())
    bucket_key = f"{id(store)}:{row['id']}"

    with _RATE_LOCK:
        dq = _RATE_WINDOWS.setdefault(bucket_key, deque())
        while dq and (now_mono - dq[0]) >= 60.0:
            dq.popleft()
        if len(dq) >= rpm:
            retry_after = max(1, int(math.ceil(60.0 - (now_mono - dq[0])))) if dq else 60
            raise RateLimitExceeded(retry_after)
        dq.append(now_mono)
        remaining = max(0, rpm - len(dq))
        reset_at = now_wall + (max(1, int(60.0 - (now_mono - dq[0]))) if dq else 60)

    key_meta = {
        "id": row["id"],
        "name": row["name"],
        "key_prefix": row["key_prefix"],
        "scopes": scopes,
        "rate_limit_per_min": rpm,
        "is_sandbox": bool(row["is_sandbox"]),
    }
    rate_info = {
        "limit": rpm,
        "remaining": remaining,
        "reset": reset_at,
        "window_seconds": 60,
    }
    return key_meta, rate_info


def record_usage(store: Any, key_id: str, method: str, path: str, status_code: int, latency_ms: float) -> None:
    ensure_tables(store)
    now_iso = datetime.now(VN).isoformat(timespec="seconds")
    with store.db() as db:
        db.execute(
            "UPDATE api_keys SET total_requests = total_requests + 1, last_used_at = ? WHERE id = ?",
            (now_iso, key_id),
        )
        db.execute(
            "INSERT INTO api_audit_logs(key_id, method, path, status_code, latency_ms, created_at) VALUES(?,?,?,?,?,?)",
            (key_id, method, path[:240], int(status_code), round(float(latency_ms), 2), now_iso),
        )
        db.execute(
            "DELETE FROM api_audit_logs WHERE id NOT IN (SELECT id FROM api_audit_logs ORDER BY id DESC LIMIT 400)"
        )


def wrap_response(endpoint: str, data: Any, *, rate_info: dict[str, int] | None = None) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "api_version": API_VERSION,
        "endpoint": endpoint,
        "generated_at": datetime.now(VN).isoformat(timespec="seconds"),
        "source_attribution": SOURCE_ATTRIBUTION,
        "disclaimer": ACADEMIC_DISCLAIMER,
    }
    if rate_info is not None:
        meta["rate_limit"] = rate_info
    return {"meta": meta, "data": data}


# ---------------------------------------------------------------------------
# Pure-X10 Compute Engines (local SQLite & CSVs only — ZERO external SSI calls)
# ---------------------------------------------------------------------------

def compute_chart_with_ma(
    analysis_db: Path,
    ticker: str,
    *,
    start: str = "1900-01-01",
    end: str = "2999-12-31",
    limit: int = 120,
) -> dict[str, Any]:
    sym = symbol(ticker)
    lim = max(1, min(1000, int(limit)))
    if not analysis_db.exists():
        return {"ticker": sym, "count": 0, "bars": []}
    with closing(sqlite3.connect(f"file:{analysis_db.as_posix()}?mode=ro", uri=True)) as ro:
        ro.row_factory = sqlite3.Row
        px_cols = _table_cols(ro, "price_daily")
        if not px_cols:
            return {"ticker": sym, "count": 0, "bars": []}
        adj_col = "adjusted_close" if "adjusted_close" in px_cols else "close AS adjusted_close"
        ao_col = "adjusted_open" if "adjusted_open" in px_cols else "open AS adjusted_open"
        ah_col = "adjusted_high" if "adjusted_high" in px_cols else "high AS adjusted_high"
        al_col = "adjusted_low" if "adjusted_low" in px_cols else "low AS adjusted_low"
        tv_col = "trading_value" if "trading_value" in px_cols else "(close * volume) AS trading_value"
        r1d_col = "return_1d" if "return_1d" in px_cols else "NULL AS return_1d"
        ready_sql = "AND analysis_ready = 1" if "analysis_ready" in px_cols else ""
        rows = ro.execute(
            f"""
            SELECT substr(date, 1, 10) AS date,
                   {ao_col}, {ah_col}, {al_col}, {adj_col},
                   close AS raw_close, volume, {tv_col}, {r1d_col}
            FROM price_daily
            WHERE ticker = ? {ready_sql} AND substr(date, 1, 10) <= ?
            ORDER BY date ASC
            """,
            (sym, end[:10]),
        ).fetchall()

    bars: list[dict[str, Any]] = []
    closes: list[float] = []
    for r in rows:
        ac = _num(r["adjusted_close"])
        closes.append(ac if ac is not None else float("nan"))
        n = len(closes)
        ma20 = round(sum(closes[-20:]) / 20.0, 2) if n >= 20 and all(math.isfinite(x) for x in closes[-20:]) else None
        ma50 = round(sum(closes[-50:]) / 50.0, 2) if n >= 50 and all(math.isfinite(x) for x in closes[-50:]) else None
        ma200 = round(sum(closes[-200:]) / 200.0, 2) if n >= 200 and all(math.isfinite(x) for x in closes[-200:]) else None
        if r["date"] >= start[:10]:
            bars.append({
                "date": r["date"],
                "open": _num(r["adjusted_open"]),
                "high": _num(r["adjusted_high"]),
                "low": _num(r["adjusted_low"]),
                "close": ac,
                "raw_close": _num(r["raw_close"]),
                "volume": _num(r["volume"]),
                "trading_value": _num(r["trading_value"]),
                "return_1d": _num(r["return_1d"]),
                "ma20": ma20,
                "ma50": ma50,
                "ma200": ma200,
            })
    bars = bars[-lim:]
    return {"ticker": sym, "count": len(bars), "bars": bars}


def compute_screener(
    analysis_db: Path,
    signals_db: Path,
    *,
    exchange: str = "",
    sector: str = "",
    action: str = "",
    fa_status: str = "",
    q: str = "",
    min_score: float | None = None,
    min_adv20: float | None = None,
    sort_by: str = "unified_score",
    order: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    disc = discover(analysis_db, signals_db)
    items = list(disc.get("items") or [])

    if exchange:
        ex_u = exchange.strip().upper()
        items = [r for r in items if str(r.get("exchange") or "").upper() == ex_u]
    if sector:
        sec_l = sector.strip().lower()
        items = [r for r in items if sec_l in str(r.get("sector") or "").lower()]
    if action:
        act_u = action.strip().upper()
        items = [r for r in items if str(r.get("final_action") or "").upper() == act_u]
    if fa_status:
        fs_u = fa_status.strip().upper()
        items = [r for r in items if str(r.get("fa_status") or "").upper() == fs_u]
    if q:
        ql = q.strip().lower()
        items = [
            r for r in items
            if ql in str(r.get("ticker") or "").lower() or ql in str(r.get("company_name") or "").lower()
        ]
    if min_score is not None:
        items = [r for r in items if (_num(r.get("unified_score")) or -1.0) >= min_score]
    if min_adv20 is not None:
        items = [r for r in items if (_num(r.get("avg_trading_value_20d")) or 0.0) >= min_adv20]

    allowed_sorts = {
        "unified_score", "fa_score", "ta_score", "pe", "pb", "roe",
        "roa", "market_cap", "trading_value", "avg_trading_value_20d", "r_6m",
    }
    sort_key = sort_by if sort_by in allowed_sorts else "unified_score"
    reverse = str(order).lower() != "asc"

    def _sort_val(row: dict[str, Any]) -> tuple[int, float]:
        val = _num(row.get(sort_key))
        if val is None:
            return (1, 0.0)
        return (0, -val if reverse else val)

    items.sort(key=_sort_val)
    total = len(items)
    lim = max(1, min(200, int(limit)))
    off = max(0, int(offset))
    return {
        "as_of": disc.get("as_of"),
        "total": total,
        "limit": lim,
        "offset": off,
        "items": items[off: off + lim],
    }


def compute_market_overview(
    analysis_db: Path,
    signals_db: Path,
    market_summary_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    disc = discover(analysis_db, signals_db)
    items = disc.get("items") or []
    action_counts: dict[str, int] = {}
    for it in items:
        act = str(it.get("final_action") or "UNKNOWN")
        action_counts[act] = action_counts.get(act, 0) + 1

    sec_buckets: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        sec = str(it.get("sector") or "Chưa phân ngành")
        sec_buckets.setdefault(sec, []).append(it)

    sectors_out: list[dict[str, Any]] = []
    for sec, rows in sec_buckets.items():
        pes = [_num(r.get("pe")) for r in rows if (_num(r.get("pe")) or 0) > 0 and (_num(r.get("pe")) or 999) <= 200]
        pbs = [_num(r.get("pb")) for r in rows if (_num(r.get("pb")) or 0) > 0 and (_num(r.get("pb")) or 999) <= 50]
        roes = [_num(r.get("roe")) for r in rows if _num(r.get("roe")) is not None]
        scores = [_num(r.get("unified_score")) for r in rows if _num(r.get("unified_score")) is not None]
        advs = [_num(r.get("avg_trading_value_20d")) or 0.0 for r in rows]
        top_row = max(rows, key=lambda r: _num(r.get("unified_score")) or -1.0)
        sectors_out.append({
            "sector": sec,
            "count": len(rows),
            "median_pe": round(float(median(pes)), 2) if pes else None,
            "median_pb": round(float(median(pbs)), 2) if pbs else None,
            "median_roe": round(float(median(roes)), 4) if roes else None,
            "avg_unified_score": round(sum(scores) / len(scores), 2) if scores else None,
            "total_adv20_value": round(sum(advs), 0),
            "top_ticker": top_row.get("ticker"),
            "top_unified_score": _num(top_row.get("unified_score")),
        })
    sectors_out.sort(key=lambda s: s["total_adv20_value"], reverse=True)

    return {
        "as_of": disc.get("as_of"),
        "benchmark": market_summary_payload or {},
        "universe_count": len(items),
        "action_breakdown": action_counts,
        "breadth": disc.get("breadth") or {},
        "sectors": sectors_out,
    }


def compute_compare(
    analysis_db: Path,
    signals_db: Path,
    tickers_raw: list[Any],
    *,
    sessions: int = 120,
) -> dict[str, Any]:
    if not isinstance(tickers_raw, list):
        raise ValueError("Trường 'tickers' phải là một danh sách (mảng) mã cổ phiếu")
    cleaned: list[str] = []
    for raw in tickers_raw:
        sym = symbol(str(raw))
        if sym not in cleaned:
            cleaned.append(sym)
    if len(cleaned) < 2 or len(cleaned) > 6:
        raise ValueError("Cần từ 2 đến 6 mã cổ phiếu khác nhau để so sánh")

    sess_lim = max(10, min(500, int(sessions)))
    series_map: dict[str, dict[str, float]] = {}
    metrics_rows: dict[str, dict[str, Any]] = {}

    if analysis_db.exists():
        with closing(sqlite3.connect(f"file:{analysis_db.as_posix()}?mode=ro", uri=True)) as ro:
            ro.row_factory = sqlite3.Row
            px_cols = _table_cols(ro, "price_daily")
            adj_col = "adjusted_close" if "adjusted_close" in px_cols else "close AS adjusted_close"
            ready_sql = "AND analysis_ready = 1" if "analysis_ready" in px_cols else ""
            for tk in cleaned:
                if px_cols:
                    rows = ro.execute(
                        f"SELECT substr(date,1,10) AS date, {adj_col} FROM price_daily WHERE ticker=? {ready_sql} ORDER BY date DESC LIMIT 400",
                        (tk,),
                    ).fetchall()
                    series_map[tk] = {
                        r["date"]: float(r["adjusted_close"])
                        for r in rows
                        if _num(r["adjusted_close"]) and _num(r["adjusted_close"]) > 0
                    }
                c_row = ro.execute("SELECT * FROM companies WHERE ticker=?", (tk,)).fetchone() if _table_cols(ro, "companies") else None
                s_row = ro.execute("SELECT * FROM financial_snapshot WHERE ticker=? ORDER BY as_of_utc DESC LIMIT 1", (tk,)).fetchone() if _table_cols(ro, "financial_snapshot") else None
                cd = dict(c_row) if c_row else {}
                sd = dict(s_row) if s_row else {}
                metrics_rows[tk] = {
                    "ticker": tk,
                    "company_name": cd.get("company_name") or tk,
                    "exchange": cd.get("exchange"),
                    "sector": cd.get("sector"),
                    "pe": _num(sd.get("pe")),
                    "pb": _num(sd.get("pb")),
                    "roe": _num(sd.get("roe_ttm")),
                    "roa": _num(sd.get("roa_ttm")),
                    "market_cap": _num(sd.get("market_cap")) or _num(cd.get("market_cap")),
                }

    if signals_db.exists():
        with closing(sqlite3.connect(f"file:{signals_db.as_posix()}?mode=ro", uri=True)) as sro:
            sro.row_factory = sqlite3.Row
            sig_tbl = _pick_signal_table(sro)
            if sig_tbl:
                for tk in cleaned:
                    r = sro.execute(f"SELECT * FROM {sig_tbl} WHERE ticker=?", (tk,)).fetchone()
                    if r:
                        d = dict(r)
                        metrics_rows.setdefault(tk, {"ticker": tk}).update({
                            "company_name": d.get("company_name") or metrics_rows.get(tk, {}).get("company_name") or tk,
                            "exchange": d.get("exchange") or metrics_rows.get(tk, {}).get("exchange"),
                            "sector": d.get("sector") or metrics_rows.get(tk, {}).get("sector"),
                            "close": _num(d.get("close")),
                            "unified_score": _num(d.get("unified_score")),
                            "fa_score": _num(d.get("fa_score")),
                            "ta_score": _num(d.get("ta_score")),
                            "final_action": d.get("final_action"),
                            "adv20_value": _num(d.get("avg_trading_value_20d")),
                        })

    # Align common trading dates
    date_sets = [set(series_map.get(tk, {}).keys()) for tk in cleaned]
    common_dates = sorted(set.intersection(*date_sets))[-sess_lim:] if all(date_sets) else []

    returns_map: dict[str, list[float]] = {tk: [] for tk in cleaned}
    normalized_series: list[dict[str, Any]] = []
    for idx, day in enumerate(common_dates):
        pt: dict[str, Any] = {"date": day}
        for tk in cleaned:
            px = series_map[tk][day]
            base = series_map[tk][common_dates[0]]
            pt[tk] = round((px / base) * 100.0, 2) if base > 0 else None
            if idx > 0:
                prev_px = series_map[tk][common_dates[idx - 1]]
                returns_map[tk].append(px / prev_px - 1.0)
        normalized_series.append(pt)

    summary: list[dict[str, Any]] = []
    for tk in cleaned:
        rets = returns_map[tk]
        total_ret = None
        max_dd = None
        ann_vol = None
        if len(common_dates) >= 2:
            total_ret = round(series_map[tk][common_dates[-1]] / series_map[tk][common_dates[0]] - 1.0, 4)
            peak = 0.0
            worst_dd = 0.0
            for d in common_dates:
                v = series_map[tk][d]
                peak = max(peak, v)
                if peak > 0:
                    worst_dd = min(worst_dd, v / peak - 1.0)
            max_dd = round(worst_dd, 4)
        if len(rets) >= 5:
            mean_r = sum(rets) / len(rets)
            var_r = sum((x - mean_r) ** 2 for x in rets) / max(1, len(rets) - 1)
            ann_vol = round(math.sqrt(var_r) * math.sqrt(252.0), 4)
        summary.append({
            **metrics_rows.get(tk, {"ticker": tk}),
            "aligned_return": total_ret,
            "max_drawdown": max_dd,
            "annualized_volatility": ann_vol,
        })

    # Pairwise Pearson correlation matrix
    corr: dict[str, dict[str, float | None]] = {}
    for a in cleaned:
        corr[a] = {}
        ra = returns_map[a]
        for b in cleaned:
            rb = returns_map[b]
            if len(ra) < 5 or len(ra) != len(rb):
                corr[a][b] = None
                continue
            ma = sum(ra) / len(ra)
            mb = sum(rb) / len(rb)
            va = sum((x - ma) ** 2 for x in ra)
            vb = sum((y - mb) ** 2 for y in rb)
            if va <= 0 or vb <= 0:
                corr[a][b] = None
            else:
                cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
                corr[a][b] = round(cov / math.sqrt(va * vb), 4)

    return {
        "tickers": cleaned,
        "aligned_sessions": len(common_dates),
        "start_date": common_dates[0] if common_dates else None,
        "end_date": common_dates[-1] if common_dates else None,
        "summary": summary,
        "correlation": corr,
        "normalized_series": normalized_series,
    }


def compute_stateless_portfolio_risk(
    analysis_db: Path,
    signals_db: Path,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Run X10 historical VaR / CVaR / Stress-Test / Liquidity risk on an arbitrary external portfolio."""
    if not isinstance(payload, dict):
        raise ValueError("Body JSON không hợp lệ")
    cash = float(_num(payload.get("cash", 0)) or 0.0)
    if cash < 0:
        raise ValueError("Tiền mặt (cash) phải >= 0")

    raw_positions = payload.get("positions") or []
    if not isinstance(raw_positions, list):
        raise ValueError("Trường 'positions' phải là danh sách [{ticker, quantity}]")
    if len(raw_positions) > 30:
        raise ValueError("Tối đa 30 mã trong một lần tính rủi ro danh mục")

    aggregated: dict[str, float] = {}
    for row in raw_positions:
        if not isinstance(row, dict):
            raise ValueError("Mỗi phần tử trong 'positions' phải có ticker và quantity")
        tk = symbol(str(row.get("ticker", "")))
        qty = _num(row.get("quantity"))
        if qty is None or qty <= 0:
            raise ValueError(f"Khối lượng cho {tk} phải > 0")
        aggregated[tk] = aggregated.get(tk, 0.0) + float(qty)

    confidence = _num(payload.get("confidence", 0.95))
    if confidence is None or not (0.5 < confidence < 1.0):
        confidence = 0.95

    raw_shocks = payload.get("shocks")
    shocks: dict[str, float] | None = None
    if raw_shocks is not None:
        if not isinstance(raw_shocks, dict):
            raise ValueError("Trường 'shocks' phải là object {ticker: shock_pct}")
        shocks = {}
        for k, v in raw_shocks.items():
            nv = _num(v)
            if nv is not None:
                shocks[symbol(str(k))] = nv

    tickers = sorted(aggregated)
    prices: dict[str, dict[str, float]] = {}
    latest_px: dict[str, float] = {}
    sectors: dict[str, str] = {}
    adv20_map: dict[str, float] = {}
    sessions_cal: list[str] | None = None

    if analysis_db.exists():
        with closing(sqlite3.connect(f"file:{analysis_db.as_posix()}?mode=ro", uri=True)) as ro:
            ro.row_factory = sqlite3.Row
            px_cols = _table_cols(ro, "price_daily")
            adj_col = "adjusted_close" if "adjusted_close" in px_cols else "close AS adjusted_close"
            ready_sql = "AND analysis_ready = 1" if "analysis_ready" in px_cols else ""
            for tk in tickers:
                if px_cols:
                    rows = ro.execute(
                        f"SELECT substr(date,1,10) AS date, {adj_col} FROM price_daily WHERE ticker=? {ready_sql} ORDER BY date DESC LIMIT 260",
                        (tk,),
                    ).fetchall()
                    p_dict = {r["date"]: float(r["adjusted_close"]) for r in reversed(rows) if _num(r["adjusted_close"]) and _num(r["adjusted_close"]) > 0}
                    if p_dict:
                        prices[tk] = p_dict
                        latest_px[tk] = p_dict[sorted(p_dict)[-1]]
                if _table_cols(ro, "companies"):
                    cr = ro.execute("SELECT sector FROM companies WHERE ticker=?", (tk,)).fetchone()
                    if cr and cr["sector"]:
                        sectors[tk] = cr["sector"]
            if _table_cols(ro, "benchmark_daily"):
                b_ready = "WHERE analysis_ready = 1" if "analysis_ready" in _table_cols(ro, "benchmark_daily") else ""
                b_rows = ro.execute(f"SELECT DISTINCT substr(date,1,10) AS d FROM benchmark_daily {b_ready} ORDER BY d DESC LIMIT 260").fetchall()
                if b_rows:
                    sessions_cal = [r["d"] for r in reversed(b_rows)]

    if signals_db.exists():
        with closing(sqlite3.connect(f"file:{signals_db.as_posix()}?mode=ro", uri=True)) as sro:
            sro.row_factory = sqlite3.Row
            sig_tbl = _pick_signal_table(sro)
            if sig_tbl:
                s_cols = _table_cols(sro, sig_tbl)
                for tk in tickers:
                    sr = sro.execute(f"SELECT * FROM {sig_tbl} WHERE ticker=?", (tk,)).fetchone()
                    if sr:
                        sd = dict(sr)
                        if "sector" in s_cols and sd.get("sector") and tk not in sectors:
                            sectors[tk] = sd["sector"]
                        if "avg_trading_value_20d" in s_cols and _num(sd.get("avg_trading_value_20d")):
                            adv20_map[tk] = float(sd["avg_trading_value_20d"])
                        if tk not in latest_px and _num(sd.get("close")):
                            latest_px[tk] = float(sd["close"])

    positions_in: list[dict[str, Any]] = []
    missing_tickers: list[str] = []
    for tk in tickers:
        px = latest_px.get(tk)
        if not px or px <= 0:
            missing_tickers.append(tk)
            continue
        positions_in.append({
            "ticker": tk,
            "quantity": aggregated[tk],
            "price": px,
            "sector": sectors.get(tk) or "Chưa phân ngành",
            "average_daily_value_20d": adv20_map.get(tk),
        })
    if missing_tickers:
        raise ValueError(f"Chưa có giá EOD cho mã: {', '.join(missing_tickers)}")

    # Compute min_observations flexibly when demo DB has <60 days, while defaulting to 60 in production
    min_obs = 60
    if prices:
        min_len = min(len(v) for v in prices.values())
        if min_len < 60:
            min_obs = max(2, min(10, min_len - 1))

    res = portfolio_risk(
        positions_in,
        prices,
        cash,
        confidence=confidence,
        shocks=shocks,
        min_observations=min_obs,
        sessions=sessions_cal,
    )
    res["positions_valued"] = [
        {
            "ticker": p["ticker"],
            "quantity": p["quantity"],
            "price": p["price"],
            "market_value": round(p["quantity"] * p["price"], 2),
            "weight": round(res["weights"].get(p["ticker"], 0.0), 4),
            "sector": p["sector"],
        }
        for p in positions_in
    ]
    return res


def compute_diagnostics_payload(analysis_db: Path, signals_db: Path, root_dir: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"data_quality": [], "sync_runs": [], "signal_counts": {}, "strategy_config": {}}
    if analysis_db.exists():
        with closing(sqlite3.connect(f"file:{analysis_db.as_posix()}?mode=ro", uri=True)) as ro:
            ro.row_factory = sqlite3.Row
            if _table_cols(ro, "data_quality"):
                out["data_quality"] = [dict(r) for r in ro.execute("SELECT * FROM data_quality")]
            if _table_cols(ro, "sync_runs"):
                out["sync_runs"] = [dict(r) for r in ro.execute("SELECT * FROM sync_runs ORDER BY finished_at DESC LIMIT 10")]
            if _table_cols(ro, "dataset_manifest"):
                dm = ro.execute("SELECT * FROM dataset_manifest LIMIT 1").fetchone()
                out["dataset_manifest"] = dict(dm) if dm else None
    if signals_db.exists():
        with closing(sqlite3.connect(f"file:{signals_db.as_posix()}?mode=ro", uri=True)) as sro:
            sro.row_factory = sqlite3.Row
            tbl = _pick_signal_table(sro)
            if tbl:
                cols = _table_cols(sro, tbl)
                if "fa_status" in cols:
                    out["signal_counts"]["fa_status"] = dict(sro.execute(f"SELECT fa_status, COUNT(*) FROM {tbl} GROUP BY fa_status").fetchall())
                if "ta_status" in cols:
                    out["signal_counts"]["ta_status"] = dict(sro.execute(f"SELECT ta_status, COUNT(*) FROM {tbl} GROUP BY ta_status").fetchall())
    cfg_path = root_dir / "strategy_config.json"
    if cfg_path.exists():
        try:
            out["strategy_config"] = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            out["strategy_config"] = {}
    return out


def compute_backtest_payload(
    analysis_dir: Path,
    signals_db: Path,
    *,
    include_equity: bool = False,
    include_trades: bool = False,
) -> dict[str, Any]:
    report_path = analysis_dir / "backtest_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {"status": "UNAVAILABLE"}
    result: dict[str, Any] = {"report": report, "model_positions": [], "model_runs": []}

    if signals_db.exists():
        with closing(sqlite3.connect(f"file:{signals_db.as_posix()}?mode=ro", uri=True)) as sro:
            sro.row_factory = sqlite3.Row
            if _table_cols(sro, "model_positions"):
                result["model_positions"] = [dict(r) for r in sro.execute("SELECT * FROM model_positions")]
            if _table_cols(sro, "model_runs"):
                result["model_runs"] = [dict(r) for r in sro.execute("SELECT * FROM model_runs ORDER BY signal_date DESC LIMIT 10")]

    if include_equity:
        eq_path = analysis_dir / "backtest_equity.csv"
        eq_rows: list[dict[str, Any]] = []
        if eq_path.exists():
            with eq_path.open("r", encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    eq_rows.append({
                        "date": str(row.get("date", ""))[:10],
                        "strategy_equity": _num(row.get("strategy_equity")),
                        "benchmark_equity": _num(row.get("benchmark_equity")),
                        "positions": _num(row.get("positions")),
                        "cash_weight": _num(row.get("cash_weight")),
                    })
        result["equity_curve"] = eq_rows

    if include_trades:
        tr_path = analysis_dir / "backtest_trades.csv"
        tr_rows: list[dict[str, Any]] = []
        if tr_path.exists():
            with tr_path.open("r", encoding="utf-8-sig", newline="") as handle:
                all_tr = [dict(r) for r in csv.DictReader(handle)]
                tr_rows = all_tr[-150:]
        result["recent_trades"] = tr_rows

    return result


# ---------------------------------------------------------------------------
# Endpoint Catalog, OpenAPI 3.0.3 Spec & Standalone Docs
# ---------------------------------------------------------------------------

def endpoint_catalog() -> list[dict[str, Any]]:
    return [
        {"method": "GET", "path": "/v1/open/health", "scope": "public", "group": "Hệ thống", "title": "Trạng thái hệ thống & Sandbox Key", "summary": "Kiểm tra trạng thái kho X10, ngày dữ liệu EOD mới nhất, số lượng mã và Sandbox Key mẫu.", "sample_path": "/v1/open/health"},
        {"method": "GET", "path": "/v1/open/diagnostics", "scope": "read:market", "group": "Hệ thống", "title": "Chất lượng dữ liệu & Cấu hình chiến lược", "summary": "Báo cáo kiểm tra dữ liệu X10, lịch sử đồng bộ và bộ tham số strategy_config.json.", "sample_path": "/v1/open/diagnostics"},
        {"method": "GET", "path": "/v1/open/market/overview", "scope": "read:market", "group": "Thị trường", "title": "Tổng quan VN-Index EOD & 12 Ngành", "summary": "Trạng thái VN-Index vs MA50, thống kê BUY/HOLD/EXIT/WATCH và định giá/điểm TB 12 ngành.", "sample_path": "/v1/open/market/overview"},
        {"method": "GET", "path": "/v1/open/market/benchmark", "scope": "read:market", "group": "Thị trường", "title": "Chuỗi chỉ số chuẩn VN-Index EOD", "summary": "Lịch sử OHLC và lợi suất 1D của chỉ số VN-Index dùng làm benchmark.", "sample_path": "/v1/open/market/benchmark?limit=90"},
        {"method": "GET", "path": "/v1/open/screener", "scope": "read:signals", "group": "Bộ lọc X10", "title": "Bộ lọc & Xếp hạng 1.519 cổ phiếu", "summary": "Lọc cổ phiếu HOSE/HNX/UPCOM theo action, fa_status, min_score, min_adv20, ngành & từ khóa.", "sample_path": "/v1/open/screener?exchange=HOSE&fa_status=READY&limit=20"},
        {"method": "GET", "path": "/v1/open/stocks/{ticker}", "scope": "read:signals", "group": "Cổ phiếu", "title": "Hồ sơ tổng hợp FA / TA & Định giá ngành", "summary": "Thông tin DN, điểm X10 (FA/TA), 5 cổng TA, giải thích tiếng Việt, P/E-P/B-ROE & trung vị ngành.", "sample_path": "/v1/open/stocks/VCB"},
        {"method": "GET", "path": "/v1/open/stocks/{ticker}/chart", "scope": "read:market", "group": "Cổ phiếu", "title": "Biểu đồ giá EOD kèm MA20 / MA50 / MA200", "summary": "Chuỗi nến OHLCV điều chỉnh kèm sẵn đường trung bình động để app ngoài vẽ chart ngay.", "sample_path": "/v1/open/stocks/VCB/chart?limit=90"},
        {"method": "GET", "path": "/v1/open/stocks/{ticker}/financials", "scope": "read:signals", "group": "Cổ phiếu", "title": "Báo cáo tài chính Năm / Quý", "summary": "Dữ liệu BCTC theo năm hoặc quý (hỗ trợ format=long hoặc format=wide).", "sample_path": "/v1/open/stocks/VCB/financials?period=annual&format=wide&limit=8"},
        {"method": "GET", "path": "/v1/open/stocks/{ticker}/actions", "scope": "read:market", "group": "Cổ phiếu", "title": "Lịch sử Cổ tức & Sự kiện quyền", "summary": "Cổ tức tiền mặt, cổ phiếu thưởng, chia tách và quyền mua từ kho EOD X10.", "sample_path": "/v1/open/stocks/VCB/actions?limit=20"},
        {"method": "GET", "path": "/v1/open/stocks/{ticker}/anomalies", "scope": "read:signals", "group": "Cổ phiếu", "title": "Phát hiện bất thường thống kê (Z-score 20P)", "summary": "Z-score 20 phiên trước cho biến động giá, khối lượng và GTGD (|z| >= 3).", "sample_path": "/v1/open/stocks/VCB/anomalies"},
        {"method": "GET", "path": "/v1/open/stocks/{ticker}/liquidity", "scope": "read:liquidity", "group": "Định lượng", "title": "Chấm điểm Thanh khoản & Kế hoạch chia lệnh", "summary": "Hạng A+..D, độ nhạy Amihud, kế hoạch rải lệnh ADV20, ước tính trượt giá & Volume Profile POC (thuần EOD X10).", "sample_path": "/v1/open/stocks/VCB/liquidity?capital=500000000&side=BUY&participation=0.10"},
        {"method": "POST", "path": "/v1/open/compare", "scope": "read:analytics", "group": "Định lượng", "title": "So sánh 2–6 cổ phiếu đồng thời", "summary": "Tính chuỗi hiệu suất căn ngày, Max Drawdown, ma trận tương quan và bảng FA/TA song song.", "sample_path": "/v1/open/compare", "sample_body": {"tickers": ["VCB", "ACB", "TCB"], "sessions": 90}},
        {"method": "POST", "path": "/v1/open/portfolio/risk", "scope": "read:analytics", "group": "Định lượng", "title": "Risk Engine cho danh mục bất kỳ (VaR / Stress)", "summary": "App ngoài gửi danh mục JSON -> X10 trả VaR 95%, CVaR 95%, Volatility, HHI, Stress-Test & số phiên thoát hàng.", "sample_path": "/v1/open/portfolio/risk", "sample_body": {"cash": 200000000, "positions": [{"ticker": "VCB", "quantity": 5000}, {"ticker": "HPG", "quantity": 10000}], "shocks": {"VCB": -0.1, "HPG": -0.1}}},
        {"method": "GET", "path": "/v1/open/backtest", "scope": "read:strategy", "group": "Chiến lược", "title": "Báo cáo Backtest X10 vs VN-Index", "summary": "CAGR, Sharpe, Max Drawdown, đường tăng trưởng tài sản (?include_equity=1) và danh mục mô hình.", "sample_path": "/v1/open/backtest?include_equity=1"},
        {"method": "GET", "path": "/v1/open/news", "scope": "read:news", "group": "Tin tức", "title": "Tin tức tài chính & Phân tích sắc thái", "summary": "Quét và tổng hợp tin tức thị trường hoặc theo mã (?ticker=VCB) kèm nhãn Tích cực / Tiêu cực.", "sample_path": "/v1/open/news?ticker=VCB&limit=10"},
        {"method": "GET", "path": "/v1/open/stocks/{ticker}/report", "scope": "read:signals", "group": "Báo cáo", "title": "Báo cáo nghiên cứu định lượng X10 (Text)", "summary": "Báo cáo phân tích chuẩn X10 dạng văn bản (section=stock|fa|ta) cho bot/AI tích hợp.", "sample_path": "/v1/open/stocks/VCB/report?section=stock"},
        {"method": "GET", "path": "/v1/open/stocks/{ticker}/report.pdf", "scope": "export:pdf", "group": "Báo cáo", "title": "Xuất báo cáo nghiên cứu A4 (PDF)", "summary": "Tạo tự động PDF nghiên cứu 6 trang hoặc 3 trang (thuần EOD X10; cần scope export:pdf).", "sample_path": "/v1/open/stocks/VCB/report.pdf?depth=full"},
    ]


def build_openapi_spec(base_url: str) -> dict[str, Any]:
    clean_base = str(base_url or "http://127.0.0.1:8870").rstrip("/")
    paths: dict[str, Any] = {}
    for ep in endpoint_catalog():
        p_str = ep["path"]
        method = ep["method"].lower()
        params_spec: list[dict[str, Any]] = []
        if "{ticker}" in p_str:
            params_spec.append({
                "name": "ticker",
                "in": "path",
                "required": True,
                "schema": {"type": "string", "example": "VCB"},
                "description": "Mã cổ phiếu (VD: VCB, HPG, VGI)",
            })
        if p_str == "/v1/open/screener":
            params_spec.extend([
                {"name": "exchange", "in": "query", "schema": {"type": "string", "enum": ["HOSE", "HNX", "UPCOM"]}},
                {"name": "action", "in": "query", "schema": {"type": "string", "enum": ["BUY", "HOLD", "EXIT", "WATCH"]}},
                {"name": "fa_status", "in": "query", "schema": {"type": "string", "enum": ["READY", "INSUFFICIENT_DATA"]}},
                {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}},
            ])
        elif p_str.endswith("/chart") or p_str.endswith("/benchmark"):
            params_spec.extend([
                {"name": "start", "in": "query", "schema": {"type": "string", "example": "2025-01-01"}},
                {"name": "end", "in": "query", "schema": {"type": "string", "example": "2026-12-31"}},
                {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 120}},
            ])
        elif p_str.endswith("/liquidity"):
            params_spec.extend([
                {"name": "capital", "in": "query", "schema": {"type": "number", "default": 500000000}},
                {"name": "side", "in": "query", "schema": {"type": "string", "enum": ["BUY", "SELL"], "default": "BUY"}},
                {"name": "participation", "in": "query", "schema": {"type": "number", "default": 0.10}},
            ])

        is_pdf = p_str.endswith(".pdf")
        op: dict[str, Any] = {
            "tags": [ep["group"]],
            "summary": ep["title"],
            "description": f"{ep['summary']} (Scope: `{ep['scope']}`)",
            "parameters": params_spec,
            "responses": {
                "200": {
                    "description": "Thành công",
                    "content": {
                        ("application/pdf" if is_pdf else "application/json"): {
                            "schema": {"type": "string", "format": "binary"} if is_pdf else {"type": "object"}
                        }
                    },
                },
                "401": {"description": "Thiếu hoặc sai API Key"},
                "403": {"description": "API Key không có scope phù hợp"},
                "429": {"description": "Vượt giới hạn tốc độ req/phút"},
            },
        }
        if ep.get("sample_body") is not None:
            op["requestBody"] = {
                "required": True,
                "content": {"application/json": {"schema": {"type": "object"}, "example": ep["sample_body"]}},
            }
        if ep["scope"] != "public":
            op["security"] = [{"ApiKeyAuth": []}, {"BearerAuth": []}]
        paths[p_str] = {method: op}

    return {
        "openapi": "3.0.3",
        "info": {
            "title": "X10 Investment Lab — Pure Quantitative Open API",
            "version": API_VERSION,
            "description": (
                f"{SOURCE_ATTRIBUTION}\n\n{ACADEMIC_DISCLAIMER}\n\n"
                f"Academic Sandbox Key (chỉ đọc, 30 req/phút): `{SANDBOX_KEY}`"
            ),
        },
        "servers": [{"url": clean_base, "description": "Local X10 Open API Server"}],
        "components": {
            "securitySchemes": {
                "ApiKeyAuth": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
                "BearerAuth": {"type": "http", "scheme": "bearer"},
            }
        },
        "paths": paths,
    }


def render_docs_html(base_url: str) -> str:
    clean_base = html.escape(str(base_url or "http://127.0.0.1:8870").rstrip("/"))
    cards: list[str] = []
    for idx, ep in enumerate(endpoint_catalog()):
        badge_cls = "pub" if ep["scope"] == "public" else ("post" if ep["method"] == "POST" else "sec")
        body_json = html.escape(json.dumps(ep["sample_body"], ensure_ascii=False, indent=2)) if ep.get("sample_body") is not None else ""
        body_block = f'<textarea id="body-{idx}" class="body-box" rows="3">{body_json}</textarea>' if body_json else ""
        cards.append(
            f"""
            <article class="card">
              <div class="top">
                <span class="method {badge_cls}">{html.escape(ep['method'])}</span>
                <code>{html.escape(ep['path'])}</code>
                <span class="scope">{html.escape(ep['scope'])}</span>
              </div>
              <h3>{html.escape(ep['title'])}</h3>
              <p>{html.escape(ep['summary'])}</p>
              {body_block}
              <div class="actions">
                <button type="button" onclick="tryEp({idx}, '{html.escape(ep['method'])}', '{html.escape(ep['sample_path'])}')">Chạy thử ngay</button>
                <small><code>{html.escape(ep['sample_path'])}</code></small>
              </div>
            </article>
            """
        )

    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>X10 Pure Quantitative Open API — Tài liệu tích hợp</title>
  <style>
    body {{ font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; margin: 0; background: #f8fafc; color: #0f172a; line-height: 1.5; }}
    .wrap {{ max-width: 1180px; margin: 0 auto; padding: 26px 20px 60px; }}
    .hero {{ background: linear-gradient(135deg, #0f172a, #115e59); color: #fff; border-radius: 16px; padding: 24px 28px; margin-bottom: 18px; }}
    .hero h1 {{ margin: 0 0 8px; font-size: 23px; }}
    .hero p {{ margin: 4px 0; opacity: .92; font-size: 13.5px; }}
    .note {{ background: #ecfeff; border: 1px solid #99f6e4; color: #134e4a; border-radius: 12px; padding: 13px 16px; margin-bottom: 16px; font-size: 13.5px; }}
    .bar {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 18px; background: #fff; padding: 13px 14px; border-radius: 12px; border: 1px solid #e2e8f0; }}
    .bar input {{ flex: 1 1 280px; padding: 8px 12px; border: 1px solid #cbd5e1; border-radius: 8px; font-family: monospace; }}
    button {{ background: #0f766e; color: #fff; border: 0; border-radius: 8px; padding: 7px 13px; font-weight: 600; cursor: pointer; }}
    button.sec {{ background: #e2e8f0; color: #0f172a; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(335px, 1fr)); gap: 14px; }}
    .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 15px; display: flex; flex-direction: column; }}
    .top {{ display: flex; align-items: center; gap: 7px; flex-wrap: wrap; margin-bottom: 6px; }}
    .method {{ background: #0d9488; color: #fff; font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 5px; }}
    .method.post {{ background: #4f46e5; }}
    .method.pub {{ background: #16a34a; }}
    .scope {{ font-size: 11px; padding: 2px 8px; border-radius: 999px; margin-left: auto; background: #e0f2fe; color: #0369a1; }}
    .card h3 {{ margin: 4px 0; font-size: 15px; }}
    .card p {{ margin: 4px 0 10px; font-size: 13px; color: #475569; flex: 1; }}
    .body-box {{ width: 100%; box-sizing: border-box; margin-bottom: 10px; font-family: monospace; font-size: 11.5px; border: 1px solid #cbd5e1; border-radius: 8px; padding: 7px; }}
    .actions {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    pre {{ background: #0f172a; color: #e2e8f0; border-radius: 12px; padding: 16px; overflow: auto; max-height: 440px; font-size: 12.5px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <section class="hero">
      <h1>X10 Investment Lab — Pure Quantitative Open API (v{API_VERSION})</h1>
      <p>{html.escape(SOURCE_ATTRIBUTION)}</p>
      <p><strong>Chú thích:</strong> {html.escape(ACADEMIC_DISCLAIMER)}</p>
      <p style="margin-top:10px">Base URL: <code>{clean_base}</code> · <a href="/api/openapi.json" style="color:#5eead4">Tải OpenAPI 3.0 JSON (Postman)</a> · <a href="/#api" style="color:#5eead4">Mở Cổng quản lý Key ↗</a></p>
    </section>

    <div class="note">
      <strong>Academic Sandbox Key (chỉ đọc, 30 req/phút, không gồm export:pdf):</strong>
      <code>{SANDBOX_KEY}</code> · Truyền qua header <code>X-API-Key</code> hoặc <code>Authorization: Bearer &lt;key&gt;</code>.
    </div>

    <div class="bar">
      <label for="doc-key"><strong>X-API-Key:</strong></label>
      <input id="doc-key" value="{SANDBOX_KEY}">
      <button type="button" class="sec" onclick="navigator.clipboard?.writeText(document.getElementById('doc-key').value)">Copy Key</button>
    </div>

    <div class="grid">{"".join(cards)}</div>

    <h2 style="margin-top:24px">Kết quả chạy thử (<span id="doc-status">Chưa gọi</span>)</h2>
    <pre id="doc-out">Bấm "Chạy thử ngay" ở bất kỳ endpoint nào phía trên để xem phản hồi thực tế.</pre>
  </div>
  <script>
    async function tryEp(idx, method, path) {{
      const key = document.getElementById('doc-key').value.trim();
      const st = document.getElementById('doc-status');
      const out = document.getElementById('doc-out');
      st.textContent = 'Đang gọi ' + method + ' ' + path + '...';
      if (path.includes('report.pdf')) {{
        window.open(path + (path.includes('?') ? '&' : '?') + 'api_key=' + encodeURIComponent(key), '_blank');
        st.textContent = 'Đã mở PDF';
        return;
      }}
      const opts = {{ method, headers: {{ 'X-API-Key': key }} }};
      const box = document.getElementById('body-' + idx);
      if (method === 'POST' && box) {{
        opts.headers['Content-Type'] = 'application/json';
        opts.body = box.value;
      }}
      const t0 = performance.now();
      const resp = await fetch(path, opts);
      const ms = Math.round(performance.now() - t0);
      st.textContent = 'HTTP ' + resp.status + ' · ' + ms + ' ms · Remaining: ' + (resp.headers.get('X-RateLimit-Remaining') ?? '—');
      const txt = await resp.text();
      try {{ out.textContent = JSON.stringify(JSON.parse(txt), null, 2); }} catch {{ out.textContent = txt; }}
    }}
  </script>
</body>
</html>"""
