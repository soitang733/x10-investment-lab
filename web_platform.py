"""Standalone local X10 website, reusing the original financial HTTP handlers."""
from __future__ import annotations
import argparse
from contextlib import closing
from datetime import datetime
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
import json
import math
import logging
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent
SSI_RUNTIME = ROOT / ".runtime" / "ssi-v3-python"
if SSI_RUNTIME.is_dir():
    sys.path.insert(0, str(SSI_RUNTIME))
# Never search parent folders for a different project's credentials.
os.environ["PYTHON_DOTENV_DISABLED"] = "1"

from app_security import AuthenticationError, RateLimitExceeded, RateLimiter
from stock_data_api import StockDataHandler
from paper_trading import PaperTradingError, PaperTradingStore
from x10web.analytics import anomalies, anomaly_evidence, basis, basis_anomaly, basis_trend, matched_basis, market_pulse, order_book, portfolio_risk, post_trade_impact, pre_trade
from x10web.store import Store, VN, symbol, timestamp
from x10web.ssi_v3 import classify_derivative, start_ssi, history_rows, request_live_symbol
from x10web.ssi_iboard_poller import start_iboard_poller
from x10web.legacy import ResearchAdapter
from x10web.research import existing_adapter, status as research_status
from x10web.market_status import quote_clock
from x10web import alert_rules, foreign_intel, lineage, liquidity_intel, news_scraper, open_api, pdf_report, report_commentary, research_history, ssi_catalog
from x10web.discovery import discover, chart_data, market_pro_snapshot, trade_tape
from x10web.supabase_auth import SupabaseAuth

LOG = logging.getLogger("x10web")
_EVIDENCE_CACHE: dict[str, tuple[float, tuple, dict]] = {}
_DERIVATIVE_CACHE: dict[str, tuple[float, list[dict]]] = {}


class WebHTTPServer(ThreadingHTTPServer):
    # One view can load several panels concurrently; the stdlib default is only 5.
    request_queue_size = 64


def fresh(row: dict, field: str = "as_of", seconds: int = 30) -> bool:
    try:
        age = (datetime.now(VN) - datetime.fromisoformat(row[field])).total_seconds()
        return -5 <= age <= seconds
    except (KeyError, TypeError, ValueError):
        return False


def cookie_token(headers) -> str:
    cookies = SimpleCookie()
    try:
        cookies.load(headers.get("Cookie", ""))
        return cookies["x10_session"].value if "x10_session" in cookies else ""
    except Exception:
        return ""


def bearer_token(headers) -> str:
    value = str(headers.get("Authorization") or "").strip()
    return value[7:].strip() if value.lower().startswith("bearer ") else ""


class WebPaperStore(PaperTradingStore):
    def __init__(self, *args, market_store: Store, **kwargs):
        self.market_store = market_store
        super().__init__(*args, **kwargs)

    def _market_row(self, ticker, *, before_today=False):
        if self.market_path.exists():
            return super()._market_row(ticker, before_today=before_today)
        rows = history_rows(self.market_store, ticker, 1)
        if not rows:
            raise PaperTradingError("Chưa có giá đóng cửa SSI cho mã này")
        row = rows[-1]
        return {"ticker":ticker, "date":row['date'], "price":row['close'], "raw_close":row['close'],
                "price_source":"SSI_RAW_EOD", "company_name":None, "exchange":None}

    def _holding_sessions(self, entry_date, signal_date):
        return super()._holding_sessions(entry_date, signal_date) if self.market_path.exists() else 0

    def _execution_quote(self, ticker):
        if getattr(self, "approved_execution_quote", None) is not None:
            return dict(self.approved_execution_quote)
        rows = self.market_store.latest("quote", ticker)
        if rows and rows[0]["source"] == "SSI" and fresh(rows[0], "price_as_of") and rows[0].get("price", 0) > 0:
            row = rows[0]
            if row.get("exchange") == "DER":
                raise PaperTradingError("Paper Trading cổ phiếu không nhận hợp đồng phái sinh")
            return {"ticker": ticker, "date": row["price_as_of"][:10], "price": row["price"],
                    "price_source": "SSI_REALTIME", "trade_time": row["price_as_of"],
                    "company_name": None, "exchange": row.get("exchange")}
        quote = self._market_row(ticker)
        quote.update(price=float(quote["raw_close"]), price_source="DEMO_EOD" if self.market_store.source == "DEMO" else "EOD_FALLBACK", trade_time=None)
        return quote

    def checked_order(self, ticker, side, quantity, capital):
        """Keep the original ledger, fees and quote model; enforce the web spend cap."""
        from x10web.analytics import number
        capital = number(capital, "pretrade capital", minimum=.01)
        quote = self._execution_quote(ticker)
        quote["price"] = number(quote["price"], "execution price", minimum=.000001)
        if side == "BUY" and quantity * quote["price"] * (1 + self.fee_rate) > capital + .000001:
            raise PaperTradingError("Giá khớp mô phỏng hiện tại vượt số vốn đã kiểm tra; hãy kiểm tra lại")
        # One request uses one verified quote, rather than checking one and filling another.
        self.approved_execution_quote = quote
        try:
            return super().order(ticker, side, quantity)
        finally:
            self.approved_execution_quote = None


def verify_google_id_token(credential: str, expected_client_id: str) -> dict:
    """Verify a Google Identity Services JWT credential via Google tokeninfo endpoint."""
    import requests
    token_str = str(credential or "").strip()
    if not token_str or not expected_client_id:
        raise PermissionError("Thiếu thông tin xác thực Google")
    try:
        resp = requests.get("https://oauth2.googleapis.com/tokeninfo", params={"id_token": token_str}, timeout=8.0)
    except requests.RequestException as exc:
        raise PermissionError("Không kết nối được máy chủ xác thực Google") from exc
    if resp.status_code != 200:
        raise PermissionError("Token Google không hợp lệ hoặc đã hết hạn")
    data = resp.json() if resp.content else {}
    aud = str(data.get("aud") or "").strip()
    iss = str(data.get("iss") or "").strip()
    email_verified = str(data.get("email_verified") or "").strip().lower() == "true"
    try:
        exp_ts = int(data.get("exp") or 0)
    except (TypeError, ValueError):
        exp_ts = 0
    sub = str(data.get("sub") or "").strip()
    email = str(data.get("email") or "").strip()
    if (
        aud != expected_client_id
        or iss not in {"accounts.google.com", "https://accounts.google.com"}
        or not email_verified
        or exp_ts <= int(time.time())
        or not sub
        or not email
    ):
        raise PermissionError("Token Google không khớp ứng dụng hoặc đã hết hạn")
    return {
        "sub": sub,
        "email": email,
        "name": str(data.get("name") or "").strip(),
        "picture": str(data.get("picture") or "").strip(),
    }


def _parse_public_origins(cli_origins: list[str] | None = None) -> list[str]:
    """Parse HTTPS/HTTP public origins from CLI args and X10_PUBLIC_ORIGINS env var."""
    raw_items: list[str] = list(cli_origins or [])
    env_val = os.getenv("X10_PUBLIC_ORIGINS", "")
    if env_val.strip():
        raw_items.extend(part.strip() for part in env_val.split(","))
    seen: list[str] = []
    for item in raw_items:
        candidate = str(item or "").strip().rstrip("/")
        if not candidate:
            continue
        parsed = urlparse(candidate)
        if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
            normalized = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
            if normalized not in seen:
                seen.append(normalized)
    return seen


class Handler(StockDataHandler):
    # Do not disclose the Python runtime/version in public response headers.
    server_version = "X10"
    sys_version = ""
    store: Store
    origins: list[str]
    ws_port: int
    ws_public_url: str = ""
    rate_limiter = RateLimiter()
    research_adapter = ResearchAdapter()
    supabase_auth = SupabaseAuth()

    def read_json(self):
        if hasattr(self, "web_payload"):
            return self.web_payload
        return super().read_json()

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def send_json(self, payload, status=HTTPStatus.OK, headers=None):
        headers = {"X-Content-Type-Options": "nosniff", **(headers or {})}
        try:
            return super().send_json(payload, status, headers)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # A browser may cancel a request when changing views; no second response.
            self.close_connection = True

    def send_open_json(self, payload, status=HTTPStatus.OK, rate_info=None, extra_headers=None):
        headers = {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "X-API-Key, Authorization, Content-Type",
            "Access-Control-Expose-Headers": "X-RateLimit-Limit, X-RateLimit-Remaining, X-RateLimit-Reset",
            **(extra_headers or {}),
        }
        if rate_info:
            headers.update({
                "X-RateLimit-Limit": str(rate_info["limit"]),
                "X-RateLimit-Remaining": str(rate_info["remaining"]),
                "X-RateLimit-Reset": str(rate_info["reset"]),
            })
        return self.send_json(payload, status, headers)

    def extract_api_key(self, params=None) -> str:
        raw = str(self.headers.get("X-API-Key") or "").strip()
        if raw:
            return raw
        auth = str(self.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        if params:
            return str(self.first(params, "api_key", "") or "").strip()
        return ""

    def _request_scheme(self) -> str:
        proto = str(self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        return "https" if proto == "https" else "http"

    def _session_cookie_header(self, token: str, max_age: int) -> str:
        if self._request_scheme() == "https":
            return f"x10_session={token}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age={max_age}"
        return f"x10_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={max_age}"

    def _allowed_host(self) -> bool:
        host = str(self.headers.get("Host") or "").strip().lower()
        return bool(host) and host in {urlparse(o).netloc.lower() for o in self.origins}

    def _allowed_origin(self) -> bool:
        origin = str(self.headers.get("Origin") or "").strip().rstrip("/").lower()
        return bool(origin) and origin in {o.rstrip("/").lower() for o in self.origins}

    def _is_local_open_host(self) -> bool:
        host = str(self.headers.get("Host") or "").strip().lower()
        if host in {urlparse(o).netloc.lower() for o in self.origins}:
            return True
        return host.split(":")[0] in {"127.0.0.1", "localhost"}

    def do_OPTIONS(self):
        path = urlparse(self.path).path
        if path.startswith("/v1/open/") or path.startswith("/api/"):
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "X-API-Key, Authorization, Content-Type")
            self.send_header("Access-Control-Max-Age", "3600")
            self.end_headers()
            return
        self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
        self.end_headers()

    def _pure_x10_stock_bundle(self, sym: str) -> dict:
        bundle = self.stock_report_bundle(sym, include_news=False)
        # Strip any live SSI quotes/catalog/foreign so Open API PDF remains 100% Pure X10 EOD
        bundle["quote"] = {}
        bundle["ssi"] = {}
        bundle["foreign"] = []
        return bundle

    def _handle_open_get(self, path: str, params: dict) -> bool:
        if path not in {"/api/openapi.json", "/api/docs"} and not path.startswith("/v1/open/"):
            return False
        if not self._is_local_open_host():
            self.send_json({"error": "Invalid local host"}, HTTPStatus.FORBIDDEN)
            return True

        base_url = f"{self._request_scheme()}://{self.headers.get('Host') or urlparse(self.origins[0]).netloc}"
        if path == "/api/openapi.json":
            self.send_open_json(open_api.build_openapi_spec(base_url))
            return True
        if path == "/api/docs":
            body = open_api.render_docs_html(base_url).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return True

        t0 = time.monotonic()
        key_id: str | None = None
        rate_info: dict[str, int] | None = None
        status_out = HTTPStatus.OK
        try:
            if path == "/v1/open/health":
                h = self.health()
                eod = h.get("eod") or {}
                payload = {
                    "status": "ok" if h.get("server") == "ready" else "degraded",
                    "mode": "PURE_X10_EOD_ANALYTICS",
                    "companies": eod.get("companies"),
                    "latest_market_date": eod.get("latest_market_date"),
                    "sandbox_key": open_api.SANDBOX_KEY,
                    "valid_scopes": list(open_api.VALID_SCOPES),
                    "endpoints_count": len(open_api.endpoint_catalog()),
                    "openapi_url": f"{base_url}/api/openapi.json",
                    "docs_url": f"{base_url}/api/docs",
                }
                self.send_open_json(open_api.wrap_response(path, payload))
                return True

            scope_map_exact = {
                "/v1/open/diagnostics": "read:market",
                "/v1/open/market/overview": "read:market",
                "/v1/open/market/benchmark": "read:market",
                "/v1/open/market/report.pdf": "export:pdf",
                "/v1/open/screener": "read:signals",
                "/v1/open/backtest": "read:strategy",
                "/v1/open/news": "read:news",
            }
            ticker_seg: str | None = None
            sub = ""
            if path in scope_map_exact:
                scope_req = scope_map_exact[path]
            elif path.startswith("/v1/open/stocks/"):
                parts = [unquote(p) for p in path[len("/v1/open/stocks/"):].split("/") if p]
                if not parts or len(parts) > 2:
                    self.send_open_json({"error": "Endpoint not found"}, HTTPStatus.NOT_FOUND)
                    return True
                ticker_seg = symbol(parts[0])
                sub = parts[1] if len(parts) == 2 else ""
                stock_scopes = {
                    "": "read:signals",
                    "chart": "read:market",
                    "financials": "read:signals",
                    "actions": "read:market",
                    "anomalies": "read:signals",
                    "liquidity": "read:liquidity",
                    "report": "read:signals",
                    "report.pdf": "export:pdf",
                }
                if sub not in stock_scopes:
                    self.send_open_json({"error": "Endpoint not found"}, HTTPStatus.NOT_FOUND)
                    return True
                scope_req = stock_scopes[sub]
            else:
                self.send_open_json({"error": "Endpoint not found"}, HTTPStatus.NOT_FOUND)
                return True

            key_meta, rate_info = open_api.authenticate_and_limit(
                self.store,
                self.extract_api_key(params),
                required_scope=scope_req,
            )
            key_id = key_meta["id"]

            if path == "/v1/open/diagnostics":
                data = open_api.compute_diagnostics_payload(self.database_path, self.signals_database_path, ROOT)
                self.send_open_json(open_api.wrap_response(path, data, rate_info=rate_info), rate_info=rate_info)
                return True

            if path == "/v1/open/market/overview":
                try:
                    ms = self.market_summary()
                except Exception:
                    ms = None
                data = open_api.compute_market_overview(self.database_path, self.signals_database_path, ms)
                self.send_open_json(open_api.wrap_response(path, data, rate_info=rate_info), rate_info=rate_info)
                return True

            if path == "/v1/open/market/benchmark":
                start = self.first(params, "start", "1900-01-01")[:10]
                end = self.first(params, "end", "2999-12-31")[:10]
                lim = self.limit(params, 120)
                rows = self.rows(
                    "SELECT substr(date,1,10) AS date, open, high, low, close, volume, return_1d "
                    "FROM benchmark_daily WHERE analysis_ready=1 AND substr(date,1,10)>=? AND substr(date,1,10)<=? "
                    "ORDER BY date DESC LIMIT ?",
                    (start, end, lim),
                )
                self.send_open_json(
                    open_api.wrap_response(path, {"ticker": "VNINDEX", "count": len(rows), "items": list(reversed(rows))}, rate_info=rate_info),
                    rate_info=rate_info,
                )
                return True

            if path == "/v1/open/market/report.pdf":
                bundle = self.market_report_bundle(include_news=False)
                bundle["market_pro"] = {}
                markup = pdf_report.render_market_html(bundle, include_news=False)
                pdf_data = pdf_report.html_to_pdf_bytes(markup)
                stamp = datetime.now(VN).strftime("%Y%m%d")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("X-RateLimit-Limit", str(rate_info["limit"]))
                self.send_header("X-RateLimit-Remaining", str(rate_info["remaining"]))
                self.send_header("X-RateLimit-Reset", str(rate_info["reset"]))
                self.send_header("Content-Disposition", f'attachment; filename="X10_ThiTruong_{stamp}.pdf"')
                self.send_header("Content-Length", str(len(pdf_data)))
                self.end_headers()
                self.wfile.write(pdf_data)
                return True

            if path == "/v1/open/screener":
                ms_raw = self.first(params, "min_score", "")
                ma_raw = self.first(params, "min_adv20", "")
                data = open_api.compute_screener(
                    self.database_path,
                    self.signals_database_path,
                    exchange=self.first(params, "exchange", ""),
                    sector=self.first(params, "sector", ""),
                    action=self.first(params, "action", ""),
                    fa_status=self.first(params, "fa_status", ""),
                    q=self.first(params, "q", ""),
                    min_score=float(ms_raw) if ms_raw else None,
                    min_adv20=float(ma_raw) if ma_raw else None,
                    sort_by=self.first(params, "sort_by", "unified_score"),
                    order=self.first(params, "order", "desc"),
                    limit=self.limit(params, 50),
                    offset=int(self.first(params, "offset", "0") or 0),
                )
                self.send_open_json(open_api.wrap_response(path, data, rate_info=rate_info), rate_info=rate_info)
                return True

            if path == "/v1/open/backtest":
                inc_eq = self.first(params, "include_equity", "0").lower() in {"1", "true", "yes"}
                inc_tr = self.first(params, "include_trades", "0").lower() in {"1", "true", "yes"}
                data = open_api.compute_backtest_payload(
                    self.analysis_dir, self.signals_database_path, include_equity=inc_eq, include_trades=inc_tr
                )
                self.send_open_json(open_api.wrap_response(path, data, rate_info=rate_info), rate_info=rate_info)
                return True

            if path == "/v1/open/news":
                raw_tk = self.first(params, "ticker", "").strip()
                tk_arg = symbol(raw_tk) if raw_tk else ""
                comp_name = self._company_name_for(tk_arg) if tk_arg else ""
                lim = min(30, self.limit(params, 12))
                data = news_scraper.get_news(
                    self.store,
                    scope="stock" if tk_arg else "market",
                    ticker=tk_arg,
                    company_name=comp_name,
                    limit=lim,
                )
                self.send_open_json(open_api.wrap_response(path, data, rate_info=rate_info), rate_info=rate_info)
                return True

            # Single-stock pure-X10 endpoints (/v1/open/stocks/{ticker}...)
            assert ticker_seg is not None
            if sub == "":
                comp = self.rows("SELECT * FROM companies WHERE ticker=?", (ticker_seg,))
                snaps = self.rows("SELECT * FROM financial_snapshot WHERE ticker=? ORDER BY as_of_utc DESC LIMIT 1", (ticker_seg,))
                sigs = []
                if self.signals_database_path.exists():
                    for tbl in ("signals_latest", "signals"):
                        try:
                            sigs = self.signal_rows(f"SELECT * FROM {tbl} WHERE ticker=?", (ticker_seg,))
                            break
                        except sqlite3.Error:
                            continue
                try:
                    ind_val = self.industry_valuation(ticker_seg)
                except Exception:
                    ind_val = {}
                self.send_open_json(
                    open_api.wrap_response(
                        path,
                        {
                            "ticker": ticker_seg,
                            "company": comp[0] if comp else None,
                            "snapshot": snaps[0] if snaps else None,
                            "signal": sigs[0] if sigs else None,
                            "industry_valuation": ind_val,
                        },
                        rate_info=rate_info,
                    ),
                    rate_info=rate_info,
                )
                return True

            if sub == "chart":
                data = open_api.compute_chart_with_ma(
                    self.database_path,
                    ticker_seg,
                    start=self.first(params, "start", "1900-01-01"),
                    end=self.first(params, "end", "2999-12-31"),
                    limit=self.limit(params, 120),
                )
                self.send_open_json(open_api.wrap_response(path, data, rate_info=rate_info), rate_info=rate_info)
                return True

            if sub == "financials":
                period = self.first(params, "period", "annual").strip().lower()
                fmt = self.first(params, "format", "long").strip().lower()
                is_q = period == "quarterly"
                if fmt == "wide":
                    tbl = "financial_quarterly_wide" if is_q else "financial_annual_wide"
                    rows = self.rows(f"SELECT * FROM {tbl} WHERE ticker=? ORDER BY period_end DESC LIMIT ?", (ticker_seg, min(40, self.limit(params, 12))))
                else:
                    tbl = "financial_quarterly" if is_q else "financial_annual"
                    rows = self.rows(
                        f"SELECT * FROM {tbl} WHERE ticker=? ORDER BY period_end DESC LIMIT ?",
                        (ticker_seg, self.limit(params, 40)),
                    )
                self.send_open_json(
                    open_api.wrap_response(path, {"ticker": ticker_seg, "period": period, "format": fmt, "count": len(rows), "items": rows}, rate_info=rate_info),
                    rate_info=rate_info,
                )
                return True

            if sub == "actions":
                rows = self.rows(
                    "SELECT substr(ex_date,1,10) AS ex_date, action_type, cash_dividend, stock_ratio, split_ratio, rights_ratio, rights_price "
                    "FROM corporate_actions WHERE ticker=? AND row_valid=1 ORDER BY ex_date DESC LIMIT ?",
                    (ticker_seg, min(100, self.limit(params, 30))),
                )
                self.send_open_json(
                    open_api.wrap_response(path, {"ticker": ticker_seg, "count": len(rows), "items": rows}, rate_info=rate_info),
                    rate_info=rate_info,
                )
                return True

            if sub == "anomalies":
                rows = self.rows(
                    "SELECT substr(date,1,10) AS as_of, return_1d, volume, trading_value "
                    "FROM price_daily WHERE ticker=? AND analysis_ready=1 ORDER BY date DESC LIMIT 21",
                    (ticker_seg,),
                )
                eod_res = anomaly_evidence(rows[0], list(reversed(rows[1:]))) if len(rows) >= 2 else {"status": "INSUFFICIENT_HISTORY", "items": []}
                self.send_open_json(open_api.wrap_response(path, {"ticker": ticker_seg, "eod": eod_res}, rate_info=rate_info), rate_info=rate_info)
                return True

            if sub == "liquidity":
                try:
                    cap = float(self.first(params, "capital", "500000000") or 500000000.0)
                except ValueError:
                    cap = 500000000.0
                cap = min(1_000_000_000_000.0, max(1_000_000.0, cap))
                side = str(self.first(params, "side", "BUY") or "BUY").upper()
                try:
                    part = float(self.first(params, "participation", "0.10") or 0.10)
                except ValueError:
                    part = 0.10
                part = min(0.50, max(0.01, part))
                # Pass store=None -> 100% Pure X10 offline EOD (ZERO SSI fallback or quote pass-through)
                data = liquidity_intel.build_liquidity_intel(
                    self.database_path, self.signals_database_path, None, ticker_seg,
                    capital=cap, side=side, participation=part,
                )
                self.send_open_json(open_api.wrap_response(path, data, rate_info=rate_info), rate_info=rate_info)
                return True

            if sub == "report":
                from stock_report import render_report
                import html as _html, re as _re
                sec = self.first(params, "section", "stock")
                if sec not in {"stock", "fa", "ta"}:
                    sec = "stock"
                txt = _html.unescape(_re.sub(r"<[^>]*>", "", render_report(self.local_context(ticker_seg), sec)))
                self.send_open_json(open_api.wrap_response(path, {"ticker": ticker_seg, "section": sec, "text": txt}, rate_info=rate_info), rate_info=rate_info)
                return True

            if sub == "report.pdf":
                depth_arg = self.first(params, "depth", "full").strip().lower()
                if depth_arg not in {"full", "compact"}:
                    depth_arg = "full"
                bundle = self._pure_x10_stock_bundle(ticker_seg)
                if not bundle.get("signal") and not bundle.get("company") and not bundle.get("prices"):
                    raise ValueError("Chưa có dữ liệu phân tích X10 cho mã cổ phiếu này")
                markup = pdf_report.render_stock_html(bundle, depth=depth_arg, include_news=False)
                pdf_data = pdf_report.html_to_pdf_bytes(markup)
                stamp = datetime.now(VN).strftime("%Y%m%d")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-RateLimit-Limit", str(rate_info["limit"]))
                self.send_header("X-RateLimit-Remaining", str(rate_info["remaining"]))
                self.send_header("X-RateLimit-Reset", str(rate_info["reset"]))
                self.send_header("Content-Disposition", f'attachment; filename="X10_{ticker_seg}_{stamp}.pdf"')
                self.send_header("Content-Length", str(len(pdf_data)))
                self.end_headers()
                self.wfile.write(pdf_data)
                return True

        except AuthenticationError as exc:
            status_out = HTTPStatus.UNAUTHORIZED
            self.send_open_json({"error": str(exc)}, status_out)
            return True
        except PermissionError as exc:
            status_out = HTTPStatus.FORBIDDEN
            self.send_open_json({"error": str(exc)}, status_out)
            return True
        except RateLimitExceeded as exc:
            status_out = HTTPStatus.TOO_MANY_REQUESTS
            self.send_open_json(
                {"error": "Vượt quá giới hạn request/phút", "retry_after": exc.retry_after},
                status_out,
                extra_headers={"Retry-After": str(exc.retry_after)},
            )
            return True
        except TimeoutError as exc:
            status_out = HTTPStatus.TOO_MANY_REQUESTS
            self.send_open_json({"error": str(exc)}, status_out)
            return True
        except ValueError as exc:
            status_out = HTTPStatus.BAD_REQUEST
            self.send_open_json({"error": str(exc)}, status_out, rate_info=rate_info)
            return True
        except (sqlite3.Error, FileNotFoundError):
            status_out = HTTPStatus.SERVICE_UNAVAILABLE
            self.send_open_json({"error": "Kho dữ liệu EOD X10 chưa sẵn sàng"}, status_out, rate_info=rate_info)
            return True
        finally:
            if key_id:
                try:
                    open_api.record_usage(self.store, key_id, "GET", path, int(status_out), (time.monotonic() - t0) * 1000.0)
                except Exception:
                    pass
        return False

    def _handle_open_post(self, path: str) -> bool:
        if path not in {"/v1/open/compare", "/v1/open/portfolio/risk"}:
            return False
        if not self._is_local_open_host():
            self.send_json({"error": "Invalid local host"}, HTTPStatus.FORBIDDEN)
            return True

        t0 = time.monotonic()
        key_id: str | None = None
        rate_info: dict[str, int] | None = None
        status_out = HTTPStatus.OK
        try:
            key_meta, rate_info = open_api.authenticate_and_limit(
                self.store,
                self.extract_api_key(),
                required_scope="read:analytics",
            )
            key_id = key_meta["id"]
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Content-Type phải là application/json")
            payload = super().read_json()

            if path == "/v1/open/compare":
                data = open_api.compute_compare(
                    self.database_path,
                    self.signals_database_path,
                    payload.get("tickers"),
                    sessions=int(payload.get("sessions", 120) or 120),
                )
            else:
                data = open_api.compute_stateless_portfolio_risk(
                    self.database_path,
                    self.signals_database_path,
                    payload,
                )
            self.send_open_json(open_api.wrap_response(path, data, rate_info=rate_info), rate_info=rate_info)
            return True
        except AuthenticationError as exc:
            status_out = HTTPStatus.UNAUTHORIZED
            self.send_open_json({"error": str(exc)}, status_out)
            return True
        except PermissionError as exc:
            status_out = HTTPStatus.FORBIDDEN
            self.send_open_json({"error": str(exc)}, status_out)
            return True
        except RateLimitExceeded as exc:
            status_out = HTTPStatus.TOO_MANY_REQUESTS
            self.send_open_json(
                {"error": "Vượt quá giới hạn request/phút", "retry_after": exc.retry_after},
                status_out,
                extra_headers={"Retry-After": str(exc.retry_after)},
            )
            return True
        except (ValueError, KeyError, TypeError) as exc:
            status_out = HTTPStatus.BAD_REQUEST
            self.send_open_json({"error": str(exc)}, status_out, rate_info=rate_info)
            return True
        except (sqlite3.Error, FileNotFoundError):
            status_out = HTTPStatus.SERVICE_UNAVAILABLE
            self.send_open_json({"error": "Kho dữ liệu EOD X10 chưa sẵn sàng"}, status_out, rate_info=rate_info)
            return True
        finally:
            if key_id:
                try:
                    open_api.record_usage(self.store, key_id, "POST", path, int(status_out), (time.monotonic() - t0) * 1000.0)
                except Exception:
                    pass
        return False

    def optional_session(self):
        token = bearer_token(self.headers)
        if token and self.supabase_auth.enabled:
            verified = self.supabase_auth.verify(token)
            self._x10_bearer_identity = True
            return self.store.supabase_identity(
                verified.sub,
                verified.email,
                verified.display_name,
                verified.avatar_url,
                verified.expires,
            )
        self._x10_bearer_identity = False
        return self.store.session(cookie_token(self.headers))

    def session(self):
        session = self.optional_session()
        if not session:
            raise AuthenticationError("Đăng nhập tài khoản web để sử dụng chức năng này")
        return session

    def authenticated_identity(self):
        session = self.session()
        if self.command == "POST" and not getattr(self, "_x10_bearer_identity", False):
            import hmac
            if not hmac.compare_digest(self.headers.get("X-CSRF-Token", ""), session["csrf"]):
                raise PermissionError("Phiên thao tác không hợp lệ; hãy đăng nhập lại")
        return SimpleNamespace(**session, first_name=session["username"], last_name="")

    def paper_store(self, identity):
        # Never reuse a Telegram ID as the key for a web account.
        return WebPaperStore(self.analysis_dir / "web_accounts" / str(identity.user_id) / "paper.sqlite",
                             self.database_path, self.signals_database_path, market_store=self.store)

    def health(self):
        try:
            old = super().health()
        except (sqlite3.Error, FileNotFoundError, KeyError):
            old = {"healthy": False, "data_fresh": False}
        latest = self.store.latest("quote")
        clock = quote_clock(latest)
        fresh_quotes = sum(fresh(r, "price_as_of") and r.get("price", 0) > 0 for r in latest)
        market_live = (
            self.store.source != "DEMO"
            and clock["quote_window"] == "STANDARD_WINDOW"
            and fresh_quotes > 0
        )
        return {"server": "ready", "source": self.store.source, "ssi_configured": bool(os.getenv("SSI_CONSUMER_ID") and os.getenv("SSI_CONSUMER_SECRET")),
                "ssi_api_version": 3,
                "ssi_client_installed": __import__('importlib.util', fromlist=['find_spec']).find_spec('ssi_sdk') is not None,
                "demo": self.store.source == "DEMO", "ai_status": research_status(self.research_adapter)['status'],
                "ai": research_status(self.research_adapter),
                "collector_status": getattr(self.store, "collector_status", "NOT_STARTED"),
                "catalog_status":getattr(self.store,'catalog_status','NOT_STARTED'),
                "quotes_received": len(latest), "fresh_quotes": fresh_quotes,
                "latest_market_update": max((r["as_of"] for r in latest), default=None),
                **clock, "market_live": market_live,
                "market_session": "LIVE" if market_live else ("DEMO" if self.store.source == "DEMO" else "LAST_AVAILABLE"),
                "eod": old, "timezone": "Asia/Ho_Chi_Minh", "real_trading": False, "websocket_port": self.ws_port, "websocket_url": self.ws_public_url}

    def evidence_report(self) -> dict:
        """Build public multi-session coverage, threshold rationale and Z-score sensitivity evidence."""
        eod_mtime = self.database_path.stat().st_mtime if self.database_path.exists() else 0.0
        sig_mtime = self.signals_database_path.stat().st_mtime if self.signals_database_path.exists() else 0.0
        cache_key = f"{self.database_path}|{self.signals_database_path}|{self.store.source}"
        cached = _EVIDENCE_CACHE.get(cache_key)
        now_mono = time.monotonic()
        if cached and now_mono - cached[0] < 300 and cached[1] == (eod_mtime, sig_mtime):
            return {
                **cached[2],
                "checked_at": timestamp(),
                "intraday_evidence": self.store.evidence_summary(),
            }

        eod_warehouse = {
            "available": False,
            "total_tickers": 0,
            "exchanges": {},
            "benchmark_sessions": 0,
            "benchmark_first_date": None,
            "benchmark_last_date": None,
            "price_rows": 0,
            "analysis_ready_rows": 0,
            "fa_ready": 0,
            "ta_ready": 0,
            "data_review_count": 0,
            "signal_date": None,
        }
        sensitivity = {"sample_tickers": 0, "baseline_sessions": 20, "levels": []}

        if self.database_path.exists():
            eod_warehouse["available"] = True
            with closing(sqlite3.connect(self.database_path, timeout=15)) as db:
                db.row_factory = sqlite3.Row
                bm = db.execute(
                    "SELECT COUNT(*) c, MIN(date) first_d, MAX(date) last_d FROM benchmark_daily WHERE analysis_ready=1"
                ).fetchone()
                eod_warehouse["benchmark_sessions"] = int(bm["c"] or 0)
                eod_warehouse["benchmark_first_date"] = bm["first_d"]
                eod_warehouse["benchmark_last_date"] = bm["last_d"]
                pr = db.execute(
                    "SELECT COUNT(*) total, SUM(CASE WHEN analysis_ready=1 THEN 1 ELSE 0 END) ready FROM price_daily"
                ).fetchone()
                eod_warehouse["price_rows"] = int(pr["total"] or 0)
                eod_warehouse["analysis_ready_rows"] = int(pr["ready"] or 0)
                ex_rows = db.execute("SELECT COALESCE(exchange,'UNKNOWN') ex, COUNT(*) c FROM companies GROUP BY ex").fetchall()
                eod_warehouse["exchanges"] = {r["ex"]: int(r["c"]) for r in ex_rows}
                eod_warehouse["total_tickers"] = sum(eod_warehouse["exchanges"].values())

                # Empirical Z-score sensitivity on up to 60 liquid tickers (20 prior sessions, excluding current session).
                top_tickers = []
                if self.signals_database_path.exists():
                    with closing(sqlite3.connect(self.signals_database_path, timeout=15)) as sdb:
                        sdb.row_factory = sqlite3.Row
                        top_tickers = [
                            r["ticker"]
                            for r in sdb.execute(
                                "SELECT ticker FROM signals_latest WHERE ta_status='READY' AND avg_trading_value_20d IS NOT NULL "
                                "ORDER BY avg_trading_value_20d DESC LIMIT 60"
                            ).fetchall()
                        ]
                if not top_tickers and eod_warehouse["benchmark_last_date"]:
                    top_tickers = [
                        r["ticker"]
                        for r in db.execute(
                            "SELECT ticker FROM price_daily WHERE date=? AND analysis_ready=1 ORDER BY trading_value DESC LIMIT 60",
                            (eod_warehouse["benchmark_last_date"],),
                        ).fetchall()
                    ]
                if top_tickers:
                    placeholders = ",".join("?" for _ in top_tickers)
                    recent_dates = [
                        r["date"]
                        for r in db.execute(
                            "SELECT DISTINCT date FROM price_daily WHERE analysis_ready=1 ORDER BY date DESC LIMIT 21"
                        ).fetchall()
                    ]
                    min_date = min(recent_dates) if recent_dates else "1900-01-01"
                    rows = db.execute(
                        f"SELECT ticker, date, return_1d, volume FROM price_daily "
                        f"WHERE ticker IN ({placeholders}) AND analysis_ready=1 AND date>=? ORDER BY ticker, date ASC",
                        (*top_tickers, min_date),
                    ).fetchall()
                    by_tk: dict[str, list[sqlite3.Row]] = {}
                    for row in rows:
                        by_tk.setdefault(row["ticker"], []).append(row)
                    z_pairs = []
                    for tk, series in by_tk.items():
                        if len(series) < 21:
                            continue
                        window = series[-21:-1]
                        curr = series[-1]
                        rets = [float(x["return_1d"]) for x in window if x["return_1d"] is not None]
                        vols = [float(x["volume"]) for x in window if x["volume"] is not None and x["volume"] > 0]
                        z_ret = z_vol = None
                        if len(rets) >= 15 and curr["return_1d"] is not None:
                            mean_r = sum(rets) / len(rets)
                            std_r = math.sqrt(sum((v - mean_r) ** 2 for v in rets) / (len(rets) - 1))
                            if std_r > 0:
                                z_ret = abs((float(curr["return_1d"]) - mean_r) / std_r)
                        if len(vols) >= 15 and curr["volume"] is not None:
                            mean_v = sum(vols) / len(vols)
                            std_v = math.sqrt(sum((v - mean_v) ** 2 for v in vols) / (len(vols) - 1))
                            if std_v > 0:
                                z_vol = abs((float(curr["volume"]) - mean_v) / std_v)
                        if z_ret is not None or z_vol is not None:
                            z_pairs.append((z_ret or 0.0, z_vol or 0.0))
                    n_samp = len(z_pairs)
                    if n_samp > 0:
                        levels = []
                        for thr in (2.0, 2.5, 3.0):
                            ret_hits = sum(1 for zr, _ in z_pairs if zr >= thr)
                            vol_hits = sum(1 for _, zv in z_pairs if zv >= thr)
                            any_hits = sum(1 for zr, zv in z_pairs if zr >= thr or zv >= thr)
                            levels.append({
                                "threshold": thr,
                                "return_triggers": ret_hits,
                                "volume_triggers": vol_hits,
                                "any_triggers": any_hits,
                                "trigger_rate_pct": round(any_hits * 100.0 / n_samp, 1),
                            })
                        sensitivity = {"sample_tickers": n_samp, "baseline_sessions": 20, "levels": levels}

        if self.signals_database_path.exists():
            with closing(sqlite3.connect(self.signals_database_path, timeout=15)) as sdb:
                sdb.row_factory = sqlite3.Row
                sig_stat = sdb.execute(
                    "SELECT MAX(signal_date) sd, "
                    "SUM(CASE WHEN fa_status='READY' THEN 1 ELSE 0 END) fa_r, "
                    "SUM(CASE WHEN ta_status='READY' THEN 1 ELSE 0 END) ta_r, "
                    "SUM(CASE WHEN final_action='DATA_REVIEW' THEN 1 ELSE 0 END) dr "
                    "FROM signals_latest"
                ).fetchone()
                eod_warehouse["signal_date"] = sig_stat["sd"]
                eod_warehouse["fa_ready"] = int(sig_stat["fa_r"] or 0)
                eod_warehouse["ta_ready"] = int(sig_stat["ta_r"] or 0)
                eod_warehouse["data_review_count"] = int(sig_stat["dr"] or 0)

        threshold_rationale = [
            {"rule": "Điểm tổng hợp mua", "threshold": "Unified ≥ 60 & Top 30", "basis": "Kết hợp 20% FA hiệu dụng (co về 50 theo độ phủ) + 80% TA; lọc nhóm dẫn đầu tránh dàn trải vốn."},
            {"rule": "Thanh khoản tối thiểu", "threshold": "GTGD TB20 ≥ 2 tỷ VND/phiên", "basis": "Quy tắc nghiệp vụ sàn Việt Nam, loại bỏ cổ phiếu thanh khoản mỏng dễ trượt giá."},
            {"rule": "Bộ lọc thị trường chung", "threshold": "VN-Index ≥ MA50", "basis": "Ngưỡng xu hướng trung hạn ~10 tuần, chuyển sang trạng thái phòng thủ khi thị trường yếu."},
            {"rule": "Đủ lịch sử kỹ thuật", "threshold": "≥ 200–252 phiên khớp lệnh", "basis": "Chuẩn 1 năm giao dịch để tính MA200 và r_12m; giữ nguyên tắc không điền khuyết (DATA_REVIEW)."},
            {"rule": "Bất thường thống kê", "threshold": "|z| ≥ 3,0 (20 phiên trước)", "basis": "Quy tắc 3-sigma (~0,27% đuôi phân phối chuẩn), loại trừ quan sát hiện tại khỏi baseline."},
            {"rule": "Chênh lệch phái sinh", "threshold": "|basis_pct| > 1,0% & Δ|B| > 0,25", "basis": "Ghép cặp cùng nguồn lệch ≤ 5s, loại HĐTL trái phiếu; phát hiện giãn biên độ hoặc xu hướng hội tụ/phân kỳ."},
            {"rule": "Rủi ro danh mục", "threshold": "VaR/CVaR 95% (≥ 60 phiên) & HHI > 0,25", "basis": "Cửa sổ tối thiểu 1 quý căn theo lịch VN-Index; HHI > 0,25 tương đương danh mục tập trung < 4 mã đều nhau."},
        ]

        payload = {
            "timezone": "Asia/Ho_Chi_Minh (UTC+7)",
            "safety": {"paper_only": True, "real_order_execution": False, "open_api_pure_eod": True},
            "eod_warehouse": eod_warehouse,
            "threshold_rationale": threshold_rationale,
            "zscore_sensitivity": sensitivity,
        }
        _EVIDENCE_CACHE[cache_key] = (now_mono, (eod_mtime, sig_mtime), payload)
        return {
            **payload,
            "checked_at": timestamp(),
            "intraday_evidence": self.store.evidence_summary(),
        }

    def risk(self, identity, shocks=None):
        portfolio = self.paper_store(identity).portfolio()
        histories, positions = {}, portfolio["positions"]
        if not self.database_path.exists():
            result = portfolio_risk(positions, {}, portfolio['cash'], shocks=shocks, sessions=[])
            result['reason'] = 'MISSING_VERIFIED_ADJUSTED_HISTORY' if positions else None
            return result
        for position in positions:
            ticker = position["ticker"]
            rows = self.rows("SELECT date,adjusted_close price FROM price_daily WHERE ticker=? AND analysis_ready=1 AND adjusted_close>0 ORDER BY date DESC LIMIT 253", (ticker,))
            histories[ticker] = {row["date"]: row["price"] for row in rows}
            company = self.rows("SELECT sector FROM companies WHERE ticker=?", (ticker,))
            position["sector"] = company[0].get("sector") if company else None
            signal = self.signal_rows("SELECT avg_trading_value_20d FROM signals_latest WHERE ticker=?", (ticker,))
            position["average_daily_value_20d"] = signal[0].get("avg_trading_value_20d") if signal else None
        sessions = self.rows("SELECT DISTINCT date FROM benchmark_daily WHERE analysis_ready=1 ORDER BY date") if positions else []
        result = portfolio_risk(positions, histories, portfolio["cash"], shocks=shocks, sessions=[r["date"] for r in sessions])
        if positions and not sessions:
            result["reason"] = "MISSING_BENCHMARK_SESSION_CALENDAR"
        return result

    def derivative_basis(self):
        derivative_quotes = [r for r in self.store.latest("quote") if r.get("exchange") == "DER"]
        index_quotes = [r for code in ("VN30", "VN100") for r in self.store.latest("index", code)]
        signature = tuple(sorted(
            (str(r.get("ticker")), str(r.get("price_as_of")), r.get("price"))
            for r in [*derivative_quotes, *index_quotes]
        ))
        cache_key = f"{self.store.path.resolve()}|{self.store.source}|{os.getenv('SSI_CONTRACT_EXPIRIES', '')}|{signature!r}"
        cached = _DERIVATIVE_CACHE.get(cache_key)
        now_mono = time.monotonic()
        if cached and now_mono - cached[0] < 5:
            return cached[1]
        from datetime import timedelta
        instruments = {}
        try:
            with self.store.db() as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='ssi_instruments' AND type='table'").fetchone():
                    for r in db.execute("SELECT ticker, payload FROM ssi_instruments"):
                        instruments[r[0]] = json.loads(r[1])
        except Exception:
            instruments = {}
        today = datetime.now(VN).date()
        expiries = {
            "VN30-DEMO": (today + timedelta(days=10)).isoformat(),
            "VN30F2-DEMO": (today + timedelta(days=40)).isoformat(),
            "VN100-DEMO": (today + timedelta(days=10)).isoformat(),
        } if self.store.source == "DEMO" else {}
        for sym_k, info in instruments.items():
            raw_exp = info.get("maturity_date") or info.get("last_trading_date")
            if raw_exp:
                expiries.setdefault(sym_k, str(raw_exp).replace("/", "-")[:10])
        expiries.update(json.loads(os.getenv("SSI_CONTRACT_EXPIRIES", "{}")))

        spot_by_index = {
            idx: (self.store.latest("index", idx)[0] if self.store.latest("index", idx) else {})
            for idx in ("VN30", "VN100")
        }
        spot_history_by_index = {
            idx: [r for r in self.store.history("index", idx, 2000) if r.get("price") is not None and r.get("price_as_of")]
            for idx in ("VN30", "VN100")
        }

        futures_list = derivative_quotes
        seen_futures = {f["ticker"] for f in futures_list}
        if self.store.source == "SSI":
            today_str = today.isoformat()
            for sym_k, info in instruments.items():
                if sym_k in seen_futures:
                    continue
                meta = classify_derivative(sym_k, info)
                exp = expiries.get(sym_k)
                if meta.get("contract_group") == "INDEX_FUTURE" and exp and exp >= today_str:
                    futures_list.append({"ticker": sym_k, "exchange": "DER", "source": "SSI", "price_unit": "points"})
                    seen_futures.add(sym_k)

        result = []
        for future in futures_list:
            ticker = future["ticker"]
            meta = classify_derivative(ticker, instruments.get(ticker))
            underlying = meta.get("underlying_index")
            if meta.get("contract_group") != "INDEX_FUTURE" or underlying not in spot_by_index:
                continue
            spot_latest = spot_by_index[underlying]
            spot_history = spot_history_by_index[underlying]
            row = matched_basis(spot_latest, future, expiries.get(ticker), now=datetime.now(VN), underlying=underlying)
            row["contract_name"] = (instruments.get(ticker) or {}).get("symbol_name_vi")

            by_ts = {}
            for event in self.store.history("quote", ticker, 2000):
                if event.get("price") is None or not event.get("price_as_of"):
                    continue
                prior = [r for r in spot_history if r["price_as_of"] <= event["price_as_of"]]
                if prior:
                    pair = matched_basis(prior[-1], event, expiries.get(ticker), now=datetime.fromisoformat(event["price_as_of"]), max_age=5, underlying=underlying)
                    if pair["status"] == "OK":
                        by_ts[pair["as_of"]] = {**pair, "ticker": event["ticker"]}

            if self.store.source == "SSI" and (len(by_ts) < 2 or row["status"] != "OK"):
                # Minute bars are joined only at identical source timestamps.
                spot_minutes = {r["time"]: r for r in ssi_catalog.intraday(self.store, underlying)}
                for minute in ssi_catalog.intraday(self.store, ticker):
                    spot_minute = spot_minutes.get(minute["time"])
                    if not spot_minute:
                        continue
                    st = {"ticker": underlying, "price": spot_minute["close"], "price_as_of": minute["time"], "price_unit": "index_points", "source": "SSI"}
                    ft = {"ticker": ticker, "price": minute["close"], "price_as_of": minute["time"], "price_unit": "points", "source": "SSI"}
                    pair = matched_basis(st, ft, expiries.get(ticker), now=datetime.fromisoformat(minute["time"]), underlying=underlying)
                    if pair["status"] == "OK":
                        by_ts.setdefault(pair["as_of"], {**pair, "sampling": "ONE_MINUTE_CLOSE"})

            daily_comparison = None
            if not by_ts and self.store.source == "SSI":
                # Daily OHLC has no verified trade clock. Keep it outside matched history.
                spot_days = {r["date"]: r for r in history_rows(self.store, underlying, 200)}
                for bar in history_rows(self.store, ticker, 200):
                    spot_day = spot_days.get(bar["date"])
                    if not spot_day:
                        continue
                    sp, fp = float(spot_day['close']), float(bar['close'])
                    if not math.isfinite(sp) or not math.isfinite(fp) or sp <= 0 or fp <= 0:
                        continue
                    if daily_comparison and daily_comparison['data_date'] >= bar['date']:
                        continue
                    daily_comparison = {
                        'status': 'EOD_COMPARISON', 'display_status': 'EOD_COMPARISON',
                        'sampling': 'DAILY_CLOSE', 'source': 'SSI', 'data_date': bar['date'],
                        'as_of': None, 'clock_match_verified': False, 'timestamp_skew_seconds': None,
                        'spot': sp, 'future': fp, 'basis': fp-sp, 'basis_pct': (fp-sp)/sp,
                        'market_state': 'PREMIUM' if fp > sp else ('DISCOUNT' if fp < sp else 'PAR'),
                        'annualized_simple_basis': None,
                    }

            history = [by_ts[k] for k in sorted(by_ts)]

            display_pair = dict(row, display_status="LIVE") if row["status"] == "OK" else ({**history[-1], "display_status": "LAST_MATCHED"} if history else daily_comparison)
            row["display_pair"] = display_pair
            row["contract_name"] = f"Hợp đồng {underlying} tháng {row['expiry'][5:7]}/{row['expiry'][:4]}" if row.get("expiry") else row.get("contract_name")
            ref_as_of = str((display_pair or row).get("as_of") or "")
            prior_history = [h for h in history if h["as_of"] < ref_as_of]
            row["basis_anomaly"] = basis_anomaly(prior_history, row.get("basis_pct")) if row.get("status") == "OK" else None
            row["basis_trend"] = basis_trend(prior_history, (display_pair or {}).get("basis") if ref_as_of else None)
            row["history"] = history[-200:]
            result.append(row)

        result.sort(key=lambda r: (r.get("underlying_index") or "", r.get("expiry") or "9999-99-99", r.get("ticker") or ""))
        front_by_underlying: dict[str, dict] = {}
        for row in result:
            und = row.get("underlying_index")
            dp = row.get("display_pair") or {}
            fut_px = dp.get("future")
            if und and fut_px is not None and (row.get('expiry') or '') >= today.isoformat() and und not in front_by_underlying:
                front_by_underlying[und] = dp
        for row in result:
            und = row.get("underlying_index")
            dp = row.get("display_pair") or {}
            fut_px = dp.get("future")
            front = front_by_underlying.get(und, {})
            comparable = False
            if front and fut_px is not None and (row.get('expiry') or '') >= today.isoformat() and front.get('source') == dp.get('source'):
                if front.get('sampling') == dp.get('sampling') == 'DAILY_CLOSE':
                    comparable = bool(front.get('data_date') and front['data_date'] == dp.get('data_date'))
                elif front.get('sampling') == dp.get('sampling') and front.get('as_of') and dp.get('as_of'):
                    comparable = abs((datetime.fromisoformat(front['as_of']) - datetime.fromisoformat(dp['as_of'])).total_seconds()) <= 5
            row['calendar_spread_vs_front'] = round(float(fut_px)-float(front['future']), 4) if comparable else None
        _DERIVATIVE_CACHE[cache_key] = (now_mono, result)
        return result

    def backtest_equity(self):
        import csv
        equity_path = self.analysis_dir / "backtest_equity.csv"
        if not equity_path.exists():
            return {"status": "UNAVAILABLE", "items": []}
        items = []
        s_peak, b_peak = 0.0, 0.0
        with equity_path.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    se = float(row["strategy_equity"])
                    be = float(row["benchmark_equity"])
                except (KeyError, TypeError, ValueError):
                    continue
                if se <= 0 or be <= 0:
                    continue
                s_peak = max(s_peak, se)
                b_peak = max(b_peak, be)
                items.append({
                    "date": str(row.get("date", ""))[:10],
                    "strategy_equity": se,
                    "benchmark_equity": be,
                    "strategy_drawdown": se / s_peak - 1.0 if s_peak else 0.0,
                    "benchmark_drawdown": be / b_peak - 1.0 if b_peak else 0.0,
                    "positions": float(row["positions"]) if row.get("positions") not in (None, "") else None,
                    "cash_weight": float(row["cash_weight"]) if row.get("cash_weight") not in (None, "") else None,
                })
        return {"status": "OK" if items else "UNAVAILABLE", "items": items}

    def foreign_history(self, ticker: str):
        ticker = symbol(ticker)
        by_day = {}
        if self.store.source == "SSI":
            for item in ssi_catalog.rows(self.store, "summary", ticker, 45):
                buy, sell = item.get("totalForeignBuyValue"), item.get("totalForeignSellValue")
                if buy not in (None, "") and sell not in (None, ""):
                    try:
                        buy_v, sell_v = float(buy), float(sell)
                        rem = item.get("remainForeignRoom")
                        by_day[item["data_date"]] = {
                            "date": item["data_date"],
                            "buy_value": buy_v,
                            "sell_value": sell_v,
                            "net_value": buy_v - sell_v,
                            "room_remaining": float(rem) if rem not in (None, "") else None,
                        }
                    except (TypeError, ValueError):
                        pass
        for event in self.store.history("quote", ticker, 2000):
            if event.get("foreign_as_of"):
                day = event["foreign_as_of"][:10]
                buy_v = event.get("foreign_buy_value")
                sell_v = event.get("foreign_sell_value")
                if buy_v is not None and sell_v is not None:
                    by_day[day] = {
                        "date": day,
                        "buy_value": float(buy_v),
                        "sell_value": float(sell_v),
                        "net_value": float(buy_v) - float(sell_v),
                        "room_remaining": event.get("foreign_room_remaining"),
                    }
        items = [by_day[d] for d in sorted(by_day)]
        return {"ticker": ticker, "status": "OK" if items else "UNAVAILABLE", "items": items}

    def anomaly_report(self, ticker: str) -> dict:
        ticker = symbol(ticker)
        rows = self.rows("SELECT date as as_of,close,volume,trading_value as total_value FROM price_daily WHERE ticker=? AND analysis_ready=1 ORDER BY date DESC LIMIT 22", (ticker,)) if self.database_path.exists() else []
        rows.reverse()
        for previous, current in zip(rows, rows[1:]):
            current["return_1d"] = current["close"] / previous["close"] - 1 if previous["close"] else None
        by_day = {}
        if self.store.source=='SSI':
            for item in ssi_catalog.rows(self.store,'summary',ticker,45):
                buy,sell=item.get('totalForeignBuyValue'),item.get('totalForeignSellValue')
                if buy not in (None,'') and sell not in (None,''):
                    try:by_day[item['data_date']]={'foreign_buy_value':float(buy),'foreign_sell_value':float(sell)}
                    except (TypeError,ValueError):pass
        for event in self.store.history("quote", ticker, 2000):
            if event.get("foreign_as_of"):
                day = event["foreign_as_of"][:10]
                by_day.setdefault(day, {}).update({k: v for k, v in event.items() if k.startswith("foreign_")})
        flows = [{"as_of": day, "foreign_net_value": r["foreign_buy_value"] - r["foreign_sell_value"]}
                 for day, r in sorted(by_day.items()) if r.get("foreign_buy_value") is not None and r.get("foreign_sell_value") is not None]
        return {"eod": anomaly_evidence(rows[-1], rows[:-1]) if rows else {"status": "UNAVAILABLE"},
                "foreign": anomaly_evidence(flows[-1], flows[:-1]) if flows else {"status": "UNAVAILABLE"},
                "source": self.store.source}

    def market_summary(self) -> dict:
        if not self.database_path.exists():
            return {"status": "UNAVAILABLE", "reason": "Chưa có kho EOD cho VN-Index"}
        bm_rows = self.rows("SELECT * FROM benchmark_daily WHERE analysis_ready=1 ORDER BY date DESC LIMIT 200")
        if not bm_rows:
            return {"status": "UNAVAILABLE", "reason": "Chưa có dữ liệu VN-Index trong benchmark_daily"}
        latest = dict(bm_rows[0])
        closes = [float(r.get("adjusted_close") or r.get("close")) for r in reversed(bm_rows) if (r.get("adjusted_close") or r.get("close"))]
        close = float(latest.get("adjusted_close") or latest.get("close"))
        chg = latest.get("return_1d")
        if chg is None and len(closes) >= 2 and closes[-2] > 0:
            chg = close / closes[-2] - 1.0
        high_raw, low_raw = latest.get("high"), latest.get("low")
        high = float(high_raw) if high_raw is not None else None
        low = float(low_raw) if low_raw is not None else None
        prev_close = close / (1.0 + float(chg)) if chg is not None and (1.0 + float(chg)) != 0 else None
        intraday_range = (high - low) / prev_close if (high is not None and low is not None and prev_close) else None
        close_loc = (close - low) / (high - low) if (high is not None and low is not None and high > low) else None
        ma50 = sum(closes[-50:]) / 50 if len(closes) >= 50 else None
        ma200 = sum(closes[-200:]) / 200 if len(closes) >= 200 else None
        regime = "BULL_ABOVE_REGIME_MA" if (ma50 is not None and close >= ma50) else "DEFENSIVE_BELOW_REGIME_MA" if ma50 is not None else "UNKNOWN"
        loc_text = "gần mức cao nhất phiên" if close_loc is not None and close_loc >= 0.8 else "gần mức thấp nhất phiên" if close_loc is not None and close_loc <= 0.2 else "ở vùng giữa biên độ phiên"
        chg_text = f"{float(chg)*100:+.2f}%" if chg is not None else "—"
        range_text = f"{intraday_range*100:.2f}%" if intraday_range is not None else "—"
        summary_text = (f"Phiên {str(latest['date'])[:10]}: VN-Index đóng cửa {close:,.2f} điểm ({chg_text}), {loc_text}. "
                        f"Biên độ dao động trong phiên {range_text}; khối lượng {float(latest.get('volume') or 0):,.0f} cp. "
                        f"Trạng thái bộ lọc xu hướng: {regime}.")
        actions = {}
        try:
            for row in self.signal_rows("SELECT final_action, COUNT(*) AS cnt FROM signals_latest GROUP BY final_action"):
                actions[row["final_action"]] = row["cnt"]
        except (sqlite3.Error, FileNotFoundError):
            actions = {}
        return {"status": "OK", "date": str(latest["date"])[:10], "open": latest.get("open"), "high": high, "low": low,
                "close": close, "return_1d": chg, "volume": latest.get("volume"), "previous_close": prev_close,
                "intraday_range": intraday_range, "close_location": close_loc, "ma50": ma50, "ma200": ma200,
                "regime": regime, "actions": actions, "summary_text": summary_text, "source": self.store.source}

    def local_context(self, ticker):
        """Business data for original report/research, with no live DNSE fallback."""
        def optional(query, values=()):
            try:
                return self.rows(query, values)
            except (sqlite3.Error, FileNotFoundError):
                return []
        signals = self.signal_rows("SELECT * FROM signals_latest WHERE ticker=?", (ticker,))
        if not signals:
            raise ValueError("Chưa có tín hiệu X10 cho mã này")
        context = {"ticker": ticker, "signal": signals[0],
                   "price": next(iter(optional("SELECT * FROM price_daily WHERE ticker=? AND analysis_ready=1 ORDER BY date DESC LIMIT 1", (ticker,))), {}),
                   "annual": optional("SELECT * FROM financial_annual WHERE ticker=? AND row_valid=1 ORDER BY period_end DESC LIMIT 120", (ticker,)),
                   "quarterly": optional("SELECT * FROM financial_quarterly WHERE ticker=? AND row_valid=1 ORDER BY period_end DESC LIMIT 120", (ticker,)),
                   "benchmark": next(iter(optional("SELECT * FROM benchmark_daily WHERE analysis_ready=1 ORDER BY date DESC LIMIT 1")), {}),
                   "snapshot": next(iter(optional("SELECT * FROM financial_snapshot WHERE ticker=? ORDER BY as_of_utc DESC LIMIT 1", (ticker,))), {}),
                   "actions": optional("SELECT * FROM corporate_actions WHERE ticker=? AND row_valid=1 ORDER BY ex_date DESC LIMIT 3", (ticker,)),
                   "trade": None, "trade_note": "SSI được trình bày riêng; không đổi giá EOD hay tín hiệu"}
        return context

    def research_context(self, ticker):
        from stock_report import analysis_context
        try:
            result = analysis_context(self.local_context(ticker))
        except (sqlite3.Error, FileNotFoundError, ValueError):
            # AI can explain available SSI evidence even before the adjusted/FA pipeline exists.
            # Missing rule-engine data is explicit, rather than blocking all research.
            with self.store.db() as db:
                has_instruments = db.execute("SELECT 1 FROM sqlite_master WHERE name='ssi_instruments' AND type='table'").fetchone()
                row = db.execute('SELECT payload FROM ssi_instruments WHERE ticker=?',(ticker,)).fetchone() if has_instruments else None
            info = json.loads(row[0]) if row else {}
            result = {'signal_from_rule_engine':{'ticker':ticker, 'company_name':info.get('symbol_name_vi'),
                       'industry':info.get('icb_name'), 'final_action':None},
                      'unavailable_sections':['rule_engine_signals','adjusted_history','financial_reports'],
                      'latest_daily_price':None, 'latest_trade_raw':None}
        result['ssi_market_snapshot'] = self.store.latest('quote',ticker)
        if self.store.source == 'SSI':
            public = ssi_catalog.snapshot(self.store,ticker)
            result['ssi_daily_summary'] = public['summary']
            result['ssi_instrument'] = public['instrument']
            result['ssi_corporate_events'] = public['events']
        return result

    def market_research_context(self, identity, question: str = "") -> dict:
        import re
        context: dict = {"research_scope": "MARKET_OVERVIEW", "source": self.store.source}
        try:
            context["market_summary"] = self.market_summary()
        except Exception:
            context["market_summary"] = {"status": "UNAVAILABLE"}

        try:
            cat = discover(self.database_path, self.signals_database_path)
            items = cat.get("items") or []
            compact = lambda r: {k: r.get(k) for k in ("ticker", "company_name", "exchange", "sector", "close", "change_pct", "unified_score", "fa_score", "ta_score", "fa_status", "r_6m", "volume_ratio", "trading_value", "final_action", "date")}
            liquid_hn = [
                r for r in items
                if str(r.get("exchange") or "").upper() in {"HOSE", "HNX"}
                and r.get("final_action") != "DATA_REVIEW"
                and float(r.get("trading_value") or 0) >= 2_000_000_000
            ]
            leader_pool = liquid_hn or [r for r in items if str(r.get("exchange") or "").upper() in {"HOSE", "HNX"}] or items
            context["discover_overview"] = {
                "as_of": cat.get("as_of"),
                "count": cat.get("count"),
                "breadth": cat.get("breadth"),
                "top_sectors": sorted(cat.get("sectors") or [], key=lambda x: x.get("trading_value") or 0, reverse=True)[:8],
                "top_unified_leaders": [compact(r) for r in sorted(leader_pool, key=lambda r: float(r.get("unified_score") or -1), reverse=True)[:8]],
                "top_volume_surge": [compact(r) for r in sorted([r for r in leader_pool if (r.get("volume_ratio") or 0) >= 1.3], key=lambda r: float(r.get("volume_ratio") or 0), reverse=True)[:8]],
                "top_liquidity": [compact(r) for r in sorted(items, key=lambda r: float(r.get("trading_value") or 0), reverse=True)[:8]],
            }
            known = {str(r.get("ticker") or "").upper() for r in items if r.get("ticker")}
            mentioned = []
            for tok in dict.fromkeys(re.findall(r"\b[A-Z0-9]{3,10}\b", str(question or "").upper())):
                if tok in known and tok not in mentioned:
                    mentioned.append(tok)
                if len(mentioned) >= 3:
                    break
            if mentioned:
                context["mentioned_tickers"] = {tk: self.research_context(tk) for tk in mentioned}
        except Exception:
            context["discover_overview"] = {"status": "UNAVAILABLE"}

        try:
            raw_indices = self.store.latest("index")
            raw_quotes = [q for q in self.store.latest("quote") if q.get("exchange") != "DER"]
            pulse = market_pulse(raw_indices, raw_quotes)
            f_rows = []
            f_buy = f_sell = 0.0
            for q in raw_quotes:
                fb = q.get("foreign_buy_value")
                fs = q.get("foreign_sell_value")
                if fb is not None or fs is not None:
                    b_val = float(fb or 0.0)
                    s_val = float(fs or 0.0)
                    f_buy += b_val
                    f_sell += s_val
                    f_rows.append({"ticker": q.get("ticker"), "buy_value": b_val, "sell_value": s_val, "net_value": b_val - s_val})
            f_rows.sort(key=lambda x: x["net_value"], reverse=True)
            context["live_market_ssi"] = {
                "indices": [
                    {
                        "ticker": r.get("ticker"),
                        "price": r.get("price"),
                        "change_pct": r.get("change_pct"),
                        "as_of": r.get("price_as_of") or r.get("as_of"),
                    }
                    for r in raw_indices
                ],
                "breadth": {k: pulse.get(k) for k in ("advancing", "declining", "unchanged", "total_value")},
                "foreign_flow": {
                    "buy_value": f_buy,
                    "sell_value": f_sell,
                    "net_value": f_buy - f_sell,
                    "top_net_buy": f_rows[:5],
                    "top_net_sell": sorted(f_rows, key=lambda x: x["net_value"])[:5],
                },
            }
        except Exception:
            context["live_market_ssi"] = None

        try:
            basis_rows = sorted(
                self.derivative_basis(),
                key=lambda r: (str(r.get("underlying_index") or ""), str(r.get("expiry") or "9999-99-99"), str(r.get("ticker") or "")),
            )
            der_pick = lambda r: {k: r.get(k) for k in ("ticker", "underlying_index", "status", "expiry", "days_to_expiry", "display_pair", "basis_trend", "basis_anomaly")}
            by_idx = {"VN30": [], "VN100": []}
            for r in basis_rows:
                idx = str(r.get("underlying_index") or "")
                if idx in by_idx and len(by_idx[idx]) < 4 and (r.get("display_pair") or r.get("expiry")):
                    by_idx[idx].append(der_pick(r))
            context["derivatives_by_index"] = by_idx
            context["derivatives_front"] = [
                *(by_idx["VN30"][:2]),
                *(by_idx["VN100"][:2]),
            ]
        except Exception:
            context["derivatives_by_index"] = {"VN30": [], "VN100": []}
            context["derivatives_front"] = []

        try:
            port = self.paper_store(identity).portfolio()
            context["user_portfolio"] = {
                "equity": port.get("equity"),
                "cash": port.get("cash"),
                "total_pnl": port.get("total_pnl", port.get("unrealized_pnl")),
                "positions": [
                    {k: p.get(k) for k in ("ticker", "quantity", "average_cost", "price", "market_value", "unrealized_pnl")}
                    for p in (port.get("positions") or [])[:10]
                ],
            }
        except Exception:
            context["user_portfolio"] = None
        return context

    def _company_name_for(self, ticker: str) -> str:
        if self.database_path.exists():
            try:
                rows = self.rows("SELECT company_name FROM companies WHERE ticker=?", (ticker,))
                if rows and rows[0].get("company_name"):
                    return str(rows[0]["company_name"])
            except Exception:
                pass
        if self.signals_database_path.exists():
            try:
                rows = self.signal_rows("SELECT company_name FROM signals_latest WHERE ticker=?", (ticker,))
                if rows and rows[0].get("company_name"):
                    return str(rows[0]["company_name"])
            except Exception:
                pass
        try:
            with self.store.db() as db:
                has_t = db.execute("SELECT 1 FROM sqlite_master WHERE name='ssi_instruments' AND type='table'").fetchone()
                row = db.execute("SELECT payload FROM ssi_instruments WHERE ticker=?", (ticker,)).fetchone() if has_t else None
                if row:
                    return str(json.loads(row[0]).get("symbol_name_vi") or "")
        except Exception:
            pass
        return ""

    def stock_report_bundle(self, ticker: str, *, include_news: bool = True) -> dict:
        ticker = symbol(ticker)
        def opt_db(query, values=()):
            if not self.database_path.exists():
                return []
            try:
                return self.rows(query, values)
            except (sqlite3.Error, FileNotFoundError):
                return []
        def opt_sig(query, values=()):
            if not self.signals_database_path.exists():
                return []
            try:
                return self.signal_rows(query, values)
            except (sqlite3.Error, FileNotFoundError):
                return []

        company = next(iter(opt_db("SELECT * FROM companies WHERE ticker=?", (ticker,))), {})
        signal = next(iter(opt_sig("SELECT * FROM signals_latest WHERE ticker=?", (ticker,))), {})
        snapshot = next(iter(opt_db("SELECT * FROM financial_snapshot WHERE ticker=? ORDER BY as_of_utc DESC LIMIT 1", (ticker,))), {})
        prices = list(reversed(opt_db("SELECT date,open,high,low,close,adjusted_close,volume,return_1d FROM price_daily WHERE ticker=? AND analysis_ready=1 ORDER BY date DESC LIMIT 260", (ticker,))))
        benchmark = list(reversed(opt_db("SELECT date,close,adjusted_close FROM benchmark_daily WHERE analysis_ready=1 ORDER BY date DESC LIMIT 260")))
        annual = opt_db("SELECT * FROM financial_annual WHERE ticker=? AND row_valid=1 ORDER BY period_end DESC LIMIT 120", (ticker,))
        quarterly = opt_db("SELECT * FROM financial_quarterly WHERE ticker=? AND row_valid=1 ORDER BY period_end DESC LIMIT 120", (ticker,))
        actions = opt_db("SELECT * FROM corporate_actions WHERE ticker=? AND row_valid=1 ORDER BY ex_date DESC LIMIT 10", (ticker,))

        ind_val = {}
        ind_name = company.get("industry") or signal.get("industry")
        if ind_name and self.database_path.exists():
            try:
                rows_ind = self.rows(
                    "SELECT fs.pe, fs.pb, fs.roe_ttm, fs.market_cap, fs.net_income_ttm, fs.book_value_per_share, fs.eps_ttm "
                    "FROM financial_snapshot fs JOIN companies c ON c.ticker=fs.ticker WHERE c.industry=?",
                    (ind_name,),
                )
                import statistics
                pes = []
                pbs = []
                roes = [float(r["roe_ttm"]) for r in rows_ind if r.get("roe_ttm") is not None]
                for r in rows_ind:
                    pe_v = float(r["pe"]) if r.get("pe") is not None and float(r["pe"]) > 0 else (
                        float(r["market_cap"]) / float(r["net_income_ttm"])
                        if r.get("market_cap") and r.get("net_income_ttm") and float(r["net_income_ttm"]) > 0 else None
                    )
                    if pe_v is not None and 0 < pe_v <= 200:
                        pes.append(pe_v)
                    if r.get("pb") is not None and 0 < float(r["pb"]) <= 50:
                        pbs.append(float(r["pb"]))
                ind_val = {
                    "industry": ind_name,
                    "median_pe": statistics.median(pes) if pes else None,
                    "median_pb": statistics.median(pbs) if pbs else None,
                    "median_roe": statistics.median(roes) if roes else None,
                }
            except Exception:
                ind_val = {}

        if not prices and self.store.source == "SSI":
            prices = history_rows(self.store, ticker, 260)

        quotes = self.store.latest("quote", ticker)
        ssi_snap = ssi_catalog.snapshot(self.store, ticker) if self.store.source == "SSI" else {}
        if not company and ssi_snap.get("instrument"):
            inst = ssi_snap["instrument"]
            company = {"ticker": ticker, "company_name": inst.get("symbol_name_vi"), "exchange": inst.get("exchange"), "sector": inst.get("icb_name")}

        try:
            foreign_items = self.foreign_history(ticker).get("items") or []
        except Exception:
            foreign_items = []

        report_text = ""
        try:
            from stock_report import render_report
            import html as _html, re as _re
            raw_html = render_report(self.local_context(ticker), "stock")
            report_text = _html.unescape(_re.sub(r"<[^>]*>", "", raw_html))
        except Exception:
            report_text = ""

        news_items, news_meta = [], {}
        if include_news:
            try:
                comp_name = str(company.get("company_name") or signal.get("company_name") or "")
                res = news_scraper.get_news(self.store, scope="stock", ticker=ticker, company_name=comp_name, limit=12)
                news_items = res.get("items") or []
                news_meta = {"sentiment_summary": res.get("sentiment_summary"), "digest": res.get("digest"), "fetched_at": res.get("fetched_at")}
            except Exception:
                news_items, news_meta = [], {}

        return {
            "ticker": ticker,
            "company": company,
            "signal": signal,
            "snapshot": snapshot,
            "prices": prices,
            "benchmark": benchmark,
            "annual": annual,
            "quarterly": quarterly,
            "actions": actions,
            "industry_valuation": ind_val,
            "quote": quotes[0] if quotes else {},
            "ssi": ssi_snap,
            "foreign": foreign_items,
            "report_text": report_text,
            "news": news_items,
            "news_meta": news_meta,
            "generated_at": datetime.now(VN).strftime("%Y-%m-%d %H:%M"),
        }

    def market_report_bundle(self, *, include_news: bool = True) -> dict:
        try:
            summary = self.market_summary()
        except Exception:
            summary = {}
        try:
            disc = discover(self.database_path, self.signals_database_path)
        except Exception:
            disc = {"items": [], "sectors": [], "breadth": {}}
        quotes = self.store.latest("quote")
        equities = [r for r in quotes if r.get("exchange") != "DER"]
        indices = self.store.latest("index")
        pulse = market_pulse(indices, equities)
        daily_idx = [r for code in ("VNINDEX", "VN30", "VN100", "HNXINDEX", "HNX30", "HNXUPCOMINDEX") for r in ssi_catalog.rows(self.store, "index", code, 1)] if self.store.source == "SSI" else []
        try:
            mpro = market_pro_snapshot(disc, quotes, indices, pulse.get("exchange_breadth"), daily_idx)
        except Exception:
            mpro = {}
        news_items, news_meta = [], {}
        if include_news:
            try:
                res = news_scraper.get_news(self.store, scope="market", limit=12)
                news_items = res.get("items") or []
                news_meta = {"sentiment_summary": res.get("sentiment_summary"), "digest": res.get("digest"), "fetched_at": res.get("fetched_at")}
            except Exception:
                news_items, news_meta = [], {}
        return {
            "market_summary": summary,
            "discover": disc,
            "market_pro": mpro,
            "news": news_items,
            "news_meta": news_meta,
            "generated_at": datetime.now(VN).strftime("%Y-%m-%d %H:%M"),
        }

    def do_GET(self):
        parsed, params = urlparse(self.path), parse_qs(urlparse(self.path).query)
        try:
            if self._handle_open_get(parsed.path, params):
                return
            if not self._allowed_host():
                return self.send_json({"error": "Invalid local host"}, HTTPStatus.FORBIDDEN)
            if parsed.path == "/":
                return self.send_file(ROOT / "web" / "index.html", "text/html; charset=utf-8")
            static = {"/platform.css": "text/css", "/platform.js": "application/javascript",'/vi.js':'application/javascript','/chart_theme.js':'application/javascript','/chart_embed.js':'application/javascript','/manifest.webmanifest':'application/manifest+json'}
            if parsed.path in static:
                return self.send_file(ROOT / "web" / parsed.path[1:], static[parsed.path] + "; charset=utf-8")
            if parsed.path == "/supabase-auth.js":
                return self.send_file(ROOT / "web" / "supabase-auth.js", "application/javascript; charset=utf-8")
            if parsed.path in {'/product.css','/product.js','/claude-design.css','/claude-design.js','/decor.css','/light-theme.css','/research-workspace.js','/research-workspace.css','/workspace-math.js','/workspace-polish.js','/workspace-polish.css','/motion-system.js','/motion-system.css','/ui-design-system.css','/visual-craft.css','/visual-craft.js','/po-value-upgrade.css','/po-value-upgrade.js','/po-terminal-pro.css','/po-terminal-pro.js','/news-pdf-workspace.css','/news-pdf-workspace.js','/liquidity-pro.css','/liquidity-pro.js','/foreign-pro.css','/foreign-pro.js','/api-portal.css','/api-portal.js','/account-portal.css','/account-portal.js','/macos-ai-orb.css','/macos-ai-orb.js','/ssi-iboard.css','/ssi-iboard.js','/tv-pro-chart.css','/tv-pro-chart.js','/market-treemap.js','/monoth-experience.js','/portfolio-workspace.js','/portfolio-workspace.css','/stock-workspace.js','/stock-workspace.css','/alerts-workspace.js','/alerts-workspace.css','/assistant-workspace.js','/assistant-workspace.css'}:
                return self.send_file(ROOT/'web'/parsed.path[1:],'text/css; charset=utf-8' if parsed.path.endswith('.css') else 'application/javascript; charset=utf-8')
            if parsed.path == "/vendor/lightweight-charts.js":
                return self.send_file(ROOT / "web" / "vendor" / "lightweight-charts.js", "application/javascript; charset=utf-8")
            if parsed.path == "/vendor/supabase-2.119.2.js":
                return self.send_file(ROOT / "web" / "vendor" / "supabase-2.119.2.js", "application/javascript; charset=utf-8")
            if parsed.path.startswith("/assets/"):
                assets_root = (ROOT / "web" / "assets").resolve()
                asset = (assets_root / parsed.path[len("/assets/"):]).resolve()
                if asset.is_file() and asset.is_relative_to(assets_root):
                    return self.send_file(asset, "image/svg+xml; charset=utf-8")
                return self.send_json({"error": "asset not found"}, HTTPStatus.NOT_FOUND)
            if parsed.path in {"/health", "/v1/web/status"}:
                return self.send_json({"data": self.health()})
            if parsed.path == "/v1/web/data-quality":
                diagnostics = open_api.compute_diagnostics_payload(
                    self.database_path, self.signals_database_path, ROOT
                )
                quality = lineage.quality_payload(self.analysis_dir, diagnostics)
                quality["runtime_source"] = self.store.source
                return self.send_json({"data": quality})
            if parsed.path == "/v1/web/auth-config":
                cid = os.getenv("GOOGLE_CLIENT_ID", "").strip()
                return self.send_json({"data": {
                    "google_enabled": bool(cid),
                    "google_client_id": cid,
                    **self.supabase_auth.public_config(),
                }})
            if parsed.path == "/v1/web/profile":
                session = self.session()
                summary = self.store.account_summary(session["user_id"])
                if session.get("auth_provider") == "supabase":
                    summary["active_sessions"] = max(1, int(summary.get("active_sessions") or 0))
                try:
                    p = self.paper_store(SimpleNamespace(**session, first_name=session["username"], last_name="")).portfolio()
                    summary["paper"] = {
                        "equity": p.get("equity"),
                        "cash": p.get("cash"),
                        "positions_count": len(p.get("positions") or []),
                        "trades_count": len(p.get("trades") or []),
                    }
                except Exception:
                    summary["paper"] = {"equity": None, "cash": None, "positions_count": 0, "trades_count": 0}
                return self.send_json({"data": summary})
            if parsed.path == '/v1/web/ssi':
                sym = self.ticker(params)
                if self.store.source == 'SSI':
                    request_live_symbol(self.store, sym)
                return self.send_json({'data':ssi_catalog.snapshot(self.store,sym)})
            if parsed.path == '/v1/web/discover':
                return self.send_json({'data':{**discover(self.database_path,self.signals_database_path),'store_mode':self.store.source}})
            if parsed.path == '/v1/web/market-pro':
                disc = discover(self.database_path, self.signals_database_path)
                quotes = self.store.latest("quote")
                equities = [r for r in quotes if r.get("exchange") != "DER"]
                indices = self.store.latest("index")
                pulse = market_pulse(indices, equities)
                daily_idx = [r for code in ('VNINDEX','VN30','VN100','HNXINDEX','HNX30','HNXUPCOMINDEX') for r in ssi_catalog.rows(self.store,'index',code,1)] if self.store.source=='SSI' else []
                return self.send_json({'data': market_pro_snapshot(disc, quotes, indices, pulse.get('exchange_breadth'), daily_idx)})
            if parsed.path == '/v1/web/tape':
                sym = self.ticker(params)
                if self.store.source == 'SSI':
                    request_live_symbol(self.store, sym)
                return self.send_json({'data': trade_tape(self.store, sym, self.limit(params, 60))})
            if parsed.path == '/v1/web/chart':
                return self.send_json({'data':chart_data(self.store,self.database_path,self.ticker(params),self.first(params,'interval','1d'))})
            if parsed.path=='/v1/web/ssi-export':
                ticker=self.ticker(params)
                content=ssi_catalog.export_history(self.store,ticker)
                if content is None:
                    ssi_catalog.request_summary(self.store,ticker)
                    return self.send_json({'message':'Đang chuẩn bị tệp dữ liệu SSI cho mã này. Vui lòng thử lại sau.','status':'PREPARING'},202)
                data=content.encode('utf-8-sig');self.send_response(200)
                self.send_header('Content-Type','text/csv; charset=utf-8');self.send_header('Content-Disposition',f'attachment; filename="{ticker}_SSI.csv"');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
            if parsed.path == '/v1/web/ssi-indices':
                return self.send_json({'data':[r for code in ('VNINDEX','VN30','VN100','HNXINDEX','HNX30','HNXUPCOMINDEX') for r in ssi_catalog.rows(self.store,'index',code,1)]})
            if parsed.path in {"/v1/web/me", "/v1/auth/me"}:
                return self.send_json({"data": self.session()})
            if parsed.path == "/v1/web/session":
                sess = self.optional_session()
                return self.send_json({"data": {"authenticated": bool(sess), "user": sess}})
            if parsed.path == "/v1/web/evidence":
                return self.send_json({"data": self.evidence_report()})
            if parsed.path == "/v1/web/market":
                quotes = self.store.latest("quote")
                equities = [r for r in quotes if r.get("exchange") != "DER"]
                daily_indices=[r for code in ('VNINDEX','VN30','VN100','HNXINDEX','HNX30','HNXUPCOMINDEX') for r in ssi_catalog.rows(self.store,'index',code,1)] if self.store.source=='SSI' else []
                summaries=ssi_catalog.latest_summaries(self.store) if self.store.source=='SSI' else {}
                displayed=[]
                for quote in quotes:
                    item=dict(quote);summary=summaries.get(item['ticker']) or {}
                    if item.get('price') is None and summary.get('close') not in (None,''):
                        item['display_price']=float(summary['close']);item['display_price_date']=summary['data_date']
                        if summary.get('priceChangePercentage') not in (None,''):item['display_change_pct']=float(summary['priceChangePercentage'])/100
                        if summary.get('totalMatch') not in (None,''):item['display_volume']=float(summary['totalMatch'])
                    displayed.append(item)
                return self.send_json({"data": {**market_pulse(self.store.latest("index"), equities), "quotes": displayed,'daily_indices':daily_indices}})
            if parsed.path in {"/v1/quote", "/v1/quotes", "/v1/session-candle", "/v1/paper/portfolio-live"}:
                if parsed.path.endswith("portfolio-live"):
                    paper = self.paper_store(self.authenticated_identity())
                    base = paper.portfolio()
                    quotes = {
                        r["ticker"]: {
                            "fresh": fresh(r, "price_as_of") and (r.get("price") or 0) > 0,
                            "price_vnd": r.get("price"),
                            "trade_time": r.get("price_as_of"),
                        }
                        for r in self.store.latest("quote") if r.get("exchange") != "DER"
                    }
                    marked = paper.marked_portfolio(quotes, base)
                    live_label = "DEMO_LIVE_ESTIMATE" if self.store.source == "DEMO" else "SSI_LIVE_ADJUSTED_ESTIMATE"
                    for pos in marked.get("positions", []):
                        if pos.get("price_source") == "DNSE_LIVE_ADJUSTED_ESTIMATE":
                            pos["price_source"] = live_label
                    return self.send_json({"data": marked})
                if parsed.path == "/v1/session-candle":
                    quotes = self.store.latest("quote", self.ticker(params))
                    row = quotes[0] if quotes else {}
                    candle = {**row.get("session_ohlcv", {}), "source": row.get("source"), "as_of": row.get("candle_as_of"), "provisional": True} if row.get("session_ohlcv") and fresh(row, "candle_as_of") else None
                    return self.send_json({"data": candle, "status": "PROVISIONAL" if candle else "UNAVAILABLE"})
                return self.send_json({"data": self.store.latest("quote", self.first(params, "ticker"))})
            if parsed.path == "/v1/web/capabilities":
                return self.send_json({"data": {"original_engine": True, "ai": research_status(self.research_adapter), "eod_available": self.database_path.exists(), "source": self.store.source}})
            if parsed.path == "/v1/prices" and self.store.source == "SSI" and not self.database_path.exists():
                rows = history_rows(self.store, self.ticker(params), self.limit(params, 1000))
                start, end = self.first(params, "start", "1900-01-01"), self.first(params, "end", "2999-12-31")
                rows = [r for r in rows if start <= r['date'] <= end]
                return self.send_json({"data": rows, "price_basis": "SSI_RAW_UNADJUSTED", "analysis_ready": False})
            if parsed.path == "/v1/web/report":
                from stock_report import render_report
                import html, re
                report = render_report(self.local_context(self.ticker(params)), self.first(params, "section", "stock"))
                # Legacy renderer emits Telegram HTML. Serve as plain text only.
                return self.send_json({"data": {"text": html.unescape(re.sub(r"<[^>]*>", "", report)), "source": self.store.source, "renderer": "stock_report.render_report"}})
            if parsed.path == "/v1/web/signal-history":
                return self.send_json({"data": self.signal_rows("SELECT * FROM model_events WHERE ticker=? ORDER BY signal_date DESC LIMIT 100", (self.ticker(params),))})
            if parsed.path == "/v1/web/preferences":
                with self.store.db() as db:
                    row = db.execute("SELECT daily_digest FROM web_preferences WHERE user_id=?", (self.session()["user_id"],)).fetchone()
                return self.send_json({"data": {"daily_digest": bool(row[0]) if row else False}})
            if parsed.path == "/v1/web/liquidity":
                ticker = self.ticker(params)
                if self.store.source == "SSI":
                    request_live_symbol(self.store, ticker)
                rows = self.store.latest("quote", ticker)
                if not rows:
                    return self.send_json({"data": {"status": "UNAVAILABLE", "reason": "Chưa có dữ liệu SSI cho mã này"}})
                row = rows[0]
                return self.send_json({"data": {**order_book(row), "ticker": ticker, "source": row["source"], "as_of": row.get("book_as_of"), "fresh": fresh(row, "book_as_of"), "history": self.store.history("quote", ticker, 100)}})
            if parsed.path == "/v1/web/liquidity-intel":
                ticker = self.ticker(params)
                if self.store.source == "SSI":
                    request_live_symbol(self.store, ticker)
                try:
                    capital = float(self.first(params, "capital", "500000000") or 500000000.0)
                except ValueError:
                    capital = 500000000.0
                capital = min(1_000_000_000_000.0, max(1_000_000.0, capital))
                side = str(self.first(params, "side", "BUY") or "BUY").upper()
                try:
                    part = float(self.first(params, "participation", "0.10") or 0.10)
                except ValueError:
                    part = 0.10
                part = min(0.50, max(0.01, part))
                data = liquidity_intel.build_liquidity_intel(
                    self.database_path,
                    self.signals_database_path,
                    self.store,
                    ticker,
                    capital=capital,
                    side=side,
                    participation=part,
                )
                return self.send_json({"data": data})
            if parsed.path == "/v1/web/derivatives":
                return self.send_json({"data": self.derivative_basis()})
            if parsed.path == "/v1/web/backtest-equity":
                return self.send_json({"data": self.backtest_equity()})
            if parsed.path == "/v1/web/foreign-history":
                return self.send_json({"data": self.foreign_history(self.ticker(params))})
            if parsed.path == "/v1/web/foreign-market":
                return self.send_json({"data": foreign_intel.build_market_foreign_intel(self.database_path, self.store)})
            if parsed.path == "/v1/web/foreign-intel":
                ticker = self.ticker(params)
                if self.store.source == "SSI":
                    request_live_symbol(self.store, ticker)
                return self.send_json({"data": foreign_intel.build_stock_foreign_intel(self.database_path, self.store, ticker)})
            if parsed.path == "/v1/web/api-keys":
                sess = self.store.session(cookie_token(self.headers))
                uid = sess["user_id"] if sess else None
                return self.send_json({
                    "data": {
                        "sandbox_key": open_api.SANDBOX_KEY,
                        "valid_scopes": list(open_api.VALID_SCOPES),
                        "endpoints": open_api.endpoint_catalog(),
                        "source_attribution": open_api.SOURCE_ATTRIBUTION,
                        "disclaimer": open_api.ACADEMIC_DISCLAIMER,
                        "authenticated": uid is not None,
                        "keys": open_api.list_keys(self.store, owner_user_id=uid),
                        "audit_logs": open_api.list_audit_logs(self.store, limit=30),
                    }
                })
            if parsed.path == "/v1/web/watchlist":
                return self.send_json({"data": self.store.watchlist(self.session()["user_id"])})
            if parsed.path == "/v1/web/alerts":
                return self.send_json({"data": self.store.notifications(self.session()["user_id"], ticker=self.first(params, "ticker", ""), kind=self.first(params, "kind", ""))})
            if parsed.path == "/v1/web/risk":
                return self.send_json({"data": self.risk(self.authenticated_identity())})
            if parsed.path == "/v1/web/market-summary":
                return self.send_json({"data": self.market_summary()})
            if parsed.path == "/v1/web/alert-rules":
                return self.send_json({"data": alert_rules.list_rules(self.store, self.session()["user_id"])})
            if parsed.path == "/v1/web/research-history":
                return self.send_json({"data": research_history.list_history(self.store, self.session()["user_id"])})
            if parsed.path == "/v1/web/anomalies":
                return self.send_json({"data": self.anomaly_report(self.ticker(params))})
            if parsed.path == "/v1/web/news":
                raw_ticker = self.first(params, "ticker", "").strip()
                scope_arg = self.first(params, "scope", "stock" if raw_ticker else "market").strip().lower()
                ticker_arg = self.ticker(params) if (scope_arg == "stock" or raw_ticker) else ""
                comp_name = self._company_name_for(ticker_arg) if ticker_arg else ""
                refresh_arg = self.first(params, "refresh", "0").strip().lower() in {"1", "true", "yes"}
                sentiment_arg = self.first(params, "sentiment", "").strip().lower()
                limit_arg = self.limit(params, 20)
                data = news_scraper.get_news(
                    self.store,
                    scope="stock" if ticker_arg else "market",
                    ticker=ticker_arg,
                    company_name=comp_name,
                    limit=limit_arg,
                    refresh=refresh_arg,
                    sentiment=sentiment_arg,
                )
                return self.send_json({"data": data})
            if parsed.path == "/v1/web/report-commentary":
                sym = self.ticker(params)
                refresh_arg = self.first(params, "refresh", "0").strip().lower() in {"1", "true", "yes"}
                bundle = self.stock_report_bundle(sym, include_news=True)
                if not bundle.get("signal") and not bundle.get("company") and not bundle.get("prices"):
                    raise ValueError("Chưa có dữ liệu phân tích cho mã cổ phiếu này")
                return self.send_json({"data": report_commentary.get_stock_commentary(self.store, bundle, refresh=refresh_arg)})
            if parsed.path == "/v1/web/report-pdf":
                scope_arg = self.first(params, "scope", "stock").strip().lower()
                depth_arg = self.first(params, "depth", "full").strip().lower()
                if depth_arg not in {"full", "compact"}:
                    depth_arg = "full"
                include_news_arg = self.first(params, "include_news", "1").strip().lower() not in {"0", "false", "no"}
                fmt_arg = self.first(params, "format", "pdf").strip().lower()
                if scope_arg == "market":
                    bundle = self.market_report_bundle(include_news=include_news_arg)
                    bundle["commentary"] = report_commentary.get_market_commentary(self.store, bundle)
                    markup = pdf_report.render_market_html(bundle, include_news=include_news_arg)
                    file_label = "ThiTruongVN"
                else:
                    sym = self.ticker(params)
                    bundle = self.stock_report_bundle(sym, include_news=include_news_arg)
                    if not bundle.get("signal") and not bundle.get("company") and not bundle.get("prices"):
                        raise ValueError("Chưa có dữ liệu phân tích cho mã cổ phiếu này")
                    bundle["commentary"] = report_commentary.get_stock_commentary(self.store, bundle)
                    markup = pdf_report.render_stock_html(bundle, depth=depth_arg, include_news=include_news_arg)
                    file_label = sym
                if fmt_arg == "html":
                    raw_html = markup.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Content-Length", str(len(raw_html)))
                    self.end_headers()
                    self.wfile.write(raw_html)
                    return
                try:
                    pdf_data = pdf_report.html_to_pdf_bytes(markup)
                except TimeoutError as exc:
                    return self.send_json({"error": str(exc)}, HTTPStatus.TOO_MANY_REQUESTS)
                stamp = datetime.now(VN).strftime("%Y%m%d")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Disposition", f'attachment; filename="X10_BaoCao_{file_label}_{stamp}.pdf"')
                self.send_header("Content-Length", str(len(pdf_data)))
                self.end_headers()
                self.wfile.write(pdf_data)
                return
            allowed = {"/app-icon.svg", "/brand-x10.png", "/manifest.webmanifest", "/chart_tools.js", "/v1/summary", "/v1/universe", "/v1/benchmark", "/v1/actions", "/v1/latest", "/v1/snapshot", "/v1/industry-valuation", "/v1/diagnostics", "/v1/prices", "/v1/financials", "/v1/signal", "/v1/rankings", "/v1/market-context", "/v1/backtest", "/v1/model-portfolio", "/v1/paper/portfolio"}
            if parsed.path not in allowed:
                return self.send_json({"error": "endpoint not found"}, HTTPStatus.NOT_FOUND)
            if parsed.path.startswith("/v1/") and not parsed.path.startswith("/v1/paper/"):
                if not self.database_path.exists():
                    return self.send_json({"error": "Chưa có kho EOD; dữ liệu demo chỉ có khi chạy chế độ --demo", "status": "UNAVAILABLE"}, HTTPStatus.SERVICE_UNAVAILABLE)
            return super().do_GET()
        except AuthenticationError as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.UNAUTHORIZED)
        except (ValueError, PermissionError, PaperTradingError) as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except (sqlite3.Error, FileNotFoundError):
            self.send_json({"error": "Chưa có kho EOD phù hợp; hãy cấu hình hoặc chạy pipeline dữ liệu hiện có"}, HTTPStatus.SERVICE_UNAVAILABLE)
        except Exception:
            LOG.exception("Web read failed: %s", parsed.path)
            self.send_json({"error": "Không thể đọc dữ liệu"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if self._handle_open_post(path):
                return
            if not self._allowed_origin():
                raise PermissionError("Origin không được phép")
            if not self._allowed_host():
                raise PermissionError("Invalid local host")
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Content-Type phải là application/json")
            payload = self.web_payload = super().read_json()
            if path in {"/v1/web/register", "/v1/web/login"}:
                limit = self.rate_limiter.consume("web:" + self.client_address[0], "auth", 10, 60)
                if not limit.allowed:
                    raise RateLimitExceeded(limit.retry_after)
                username, password = str(payload.get("username", "")), str(payload.get("password", ""))
                if path.endswith("register"):
                    self.store.register(username, password)
                token, session = self.store.login(username, password)
                return self.send_json({"data": session}, headers={"Set-Cookie": self._session_cookie_header(token, 86400)})
            if path == "/v1/web/auth/google":
                cid = os.getenv("GOOGLE_CLIENT_ID", "").strip()
                if not cid:
                    return self.send_json(
                        {"error": "Đăng nhập Google chưa được cấu hình (thiếu GOOGLE_CLIENT_ID trên máy chủ).", "status": "GOOGLE_NOT_CONFIGURED"},
                        HTTPStatus.SERVICE_UNAVAILABLE,
                    )
                limit = self.rate_limiter.consume("web:" + self.client_address[0], "auth", 10, 60)
                if not limit.allowed:
                    raise RateLimitExceeded(limit.retry_after)
                claims = verify_google_id_token(str(payload.get("credential") or ""), cid)
                token, session = self.store.login_google(claims["sub"], claims["email"], claims["name"], claims["picture"])
                return self.send_json({"data": session}, headers={"Set-Cookie": self._session_cookie_header(token, 86400)})
            identity = self.authenticated_identity()
            if path == "/v1/ai-analysis":
                if self.research_adapter.provider is None:
                    return self.send_json({"error": "X10 dùng Gemini/Tavily; bản web chưa nạp khóa Gemini từ cấu hình X10 đang chạy", "status": "MISSING_GEMINI_CREDENTIALS"}, HTTPStatus.SERVICE_UNAVAILABLE)
                scope = str(payload.get("scope", "")).strip().upper()
                raw_ticker = str(payload.get("ticker", "")).strip().upper()
                question = str(payload.get("question", "")).strip()
                if not 1 <= len(question) <= 1000:
                    raise ValueError("Câu hỏi phải có 1–1000 ký tự")
                self.enforce_ai_rate_limit(identity)
                if scope == "MARKET" or raw_ticker in {"", "MARKET", "ALL", "GENERAL"}:
                    ticker = "MARKET"
                    context = self.market_research_context(identity, question)
                else:
                    ticker = symbol(raw_ticker)
                    context = self.research_context(ticker)
                signal_context = context.get("signal_from_rule_engine") or {}
                market_context = context.get("market_summary") or {}
                live_context = context.get("live_market_ssi") or {}
                stock_quote = next(iter(context.get("ssi_market_snapshot") or []), {})
                price_context = context.get("latest_daily_price") or {}
                live_times = [
                    str(row.get("as_of"))
                    for row in (live_context.get("indices") or [])
                    if row.get("as_of")
                ]
                grounding = {
                    "ai_provider": "Gemini",
                    "context_engine": "X10 Investment Lab",
                    "market_source": "SSI",
                    "ai_role": "INTERPRET_ONLY",
                    "signal_date": signal_context.get("signal_date") or market_context.get("signal_date"),
                    "price_date": str(price_context.get("date") or market_context.get("date") or market_context.get("as_of") or "")[:10] or None,
                    "live_as_of": stock_quote.get("price_as_of") or max(live_times, default=None),
                    "statement": "Dữ kiện và tín hiệu do X10 cung cấp; Gemini chỉ diễn giải và không thể thay đổi kết quả X10.",
                }
                from stock_ai_reply import AIServiceError
                import requests
                try:
                    answer, sources = self.research_adapter.answer(context, question)
                except AIServiceError as exc:
                    if exc.status_code == 400 and exc.provider_status == 'FAILED_PRECONDITION':
                        return self.send_json({'error': 'Vùng máy chủ hiện tại chưa được Gemini hỗ trợ (cần bật AI Relay qua Singapore).',
                                               'status': 'AI_REGION_UNSUPPORTED'}, 502)
                    return self.send_json({'error':'Gemini đang giới hạn yêu cầu hoặc tạm thời chưa sẵn sàng. Hãy thử lại sau.',
                                           'status':'AI_PROVIDER_UNAVAILABLE'},429 if exc.status_code==429 else 502)
                except requests.Timeout:
                    return self.send_json({'error':'AI phản hồi quá thời gian chờ. Hãy thử lại câu hỏi sau.',
                                           'status':'AI_PROVIDER_TIMEOUT'},504)
                except requests.RequestException:
                    return self.send_json({'error':'Chưa kết nối được dịch vụ AI. Hãy thử lại sau.',
                                           'status':'AI_PROVIDER_UNAVAILABLE'},502)
                history_id = research_history.save_result(
                    self.store, identity.user_id, ticker, question, answer, sources, grounding=grounding
                )
                return self.send_json({"data": {"answer": answer, "sources": sources, "history_id": history_id, "grounding": grounding}})
            if path == "/v1/web/research-history/clear":
                if payload.get("confirm") != "CLEAR":
                    raise ValueError("Cần xác nhận xóa lịch sử nghiên cứu")
                return self.send_json({"data": {"deleted": research_history.clear_history(self.store, identity.user_id)}})
            if path == "/v1/web/preferences":
                if not isinstance(payload.get("daily_digest"), bool):
                    raise ValueError("daily_digest must be boolean")
                with self.store.db() as db:
                    db.execute("INSERT INTO web_preferences VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET daily_digest=excluded.daily_digest", (identity.user_id, int(payload["daily_digest"])))
                return self.send_json({"data": True})
            if path == "/v1/web/logout":
                self.store.logout(cookie_token(self.headers))
                return self.send_json({"data": True}, headers={"Set-Cookie": self._session_cookie_header("", 0)})
            if path == "/v1/web/logout-all":
                revoked = self.store.logout_all(identity.user_id)
                return self.send_json({"data": {"revoked_sessions": revoked}}, headers={"Set-Cookie": self._session_cookie_header("", 0)})
            if path == "/v1/web/profile/update":
                updated = self.store.update_profile(identity.user_id, str(payload.get("display_name", "")))
                return self.send_json({"data": updated})
            if path == "/v1/web/profile/password":
                self.store.change_password(
                    identity.user_id,
                    str(payload.get("current_password", "")),
                    str(payload.get("new_password", "")),
                )
                return self.send_json({"data": True})
            if path == "/v1/web/ws-ticket":
                return self.send_json({"data": {"ticket": issue_ws_ticket(self.store, identity)}})
            if path == "/v1/web/watchlist":
                if not isinstance(payload.get("enabled"), bool):
                    raise ValueError("enabled must be boolean")
                self.store.watch(identity.user_id, payload["ticker"], payload["enabled"])
                return self.send_json({"data": self.store.watchlist(identity.user_id)})
            if path == "/v1/web/alerts/read":
                if not isinstance(payload.get("read"), bool):
                    raise ValueError("read must be boolean")
                if not self.store.mark(identity.user_id, int(payload["id"]), payload["read"]):
                    return self.send_json({"error": "Không tìm thấy cảnh báo"}, HTTPStatus.NOT_FOUND)
                return self.send_json({"data": True})
            if path == "/v1/web/alerts/read-all":
                return self.send_json({"data": {"updated": self.store.mark_all_read(identity.user_id)}})
            if path == "/v1/web/alert-rule":
                alert_rules.save_rule(self.store, identity.user_id, payload["ticker"], payload["kind"], payload["threshold"])
                return self.send_json({"data": True})
            if path == "/v1/web/alert-rule/state":
                if not alert_rules.set_enabled(self.store, identity.user_id, payload["ticker"], payload["kind"], payload.get("enabled")):
                    return self.send_json({"error": "Không tìm thấy điều kiện cảnh báo"}, HTTPStatus.NOT_FOUND)
                return self.send_json({"data": True})
            if path == "/v1/web/alert-rule/delete":
                if not alert_rules.delete_rule(self.store, identity.user_id, payload["ticker"], str(payload["kind"])):
                    return self.send_json({"error": "Không tìm thấy điều kiện cảnh báo"}, HTTPStatus.NOT_FOUND)
                return self.send_json({"data": True})
            if path == "/v1/web/pre-trade":
                ticker = symbol(payload["ticker"])
                rows = self.store.latest("quote", ticker)
                if not rows or not fresh(rows[0], "book_as_of") or rows[0].get("exchange") == "DER":
                    raise ValueError("Cần sổ lệnh cổ phiếu SSI còn mới; không dùng độ sâu cũ để dự tính")
                portfolio = self.paper_store(identity).portfolio()
                available = next((p["quantity"] for p in portfolio["positions"] if p["ticker"] == ticker), 0)
                estimate = pre_trade(rows[0], payload["side"], payload["capital"], available_quantity=available)
                if payload["side"].upper() == "BUY":
                    estimate["cash_sufficient"] = -estimate.get("cash_effect", 0) <= portfolio["cash"]
                estimate["portfolio_equity"] = portfolio["equity"]
                estimate["estimated_notional_weight"] = estimate.get("gross", 0) / portfolio["equity"] if portfolio["equity"] else None
                estimate["portfolio_impact"] = post_trade_impact(
                    portfolio, ticker, payload["side"], estimate.get("filled_quantity", 0),
                    estimate.get("estimated_price"), estimate.get("fee", 0), estimate.get("cash_effect", 0),
                )
                estimate["execution_note"] = "Kiểm tra thanh khoản là ước tính riêng. Sổ Paper Trading gốc khớp giá giao dịch gần nhất/EOD và phí; không cam kết khớp theo độ sâu."
                if not payload.get("simulate_only") and estimate["status"] == "OK" and estimate.get("cash_sufficient", True):
                    import secrets, time
                    ticket = secrets.token_urlsafe(24)
                    with self.store.db() as db:
                        db.execute("DELETE FROM pretrade_tickets WHERE expires<?", (time.time(),))
                        db.execute("INSERT INTO pretrade_tickets(token,user_id,ticker,side,max_quantity,expires,capital) VALUES(?,?,?,?,?,?,?)", (ticket, identity.user_id, ticker, payload["side"].upper(), estimate["filled_quantity"], time.time()+30, estimate["capital"]))
                    estimate["ticket"] = ticket
                return self.send_json({"data": estimate})
            if path == "/v1/paper/order":
                import time
                quantity = payload.get("quantity")
                if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0 or quantity % 100:
                    raise ValueError("Khối lượng web phải là bội số dương của 100 cổ phiếu")
                ticker, side = symbol(payload["ticker"]), str(payload["side"]).upper()
                quotes = self.store.latest("quote", ticker)
                if not quotes or not fresh(quotes[0], "book_as_of"):
                    raise ValueError("Sổ lệnh đã cũ; cần kiểm tra trước giao dịch lại")
                with self.store.db() as db:
                    ticket = db.execute("DELETE FROM pretrade_tickets WHERE token=? AND user_id=? AND ticker=? AND side=? AND max_quantity>=? AND expires>? AND capital IS NOT NULL RETURNING token,capital", (str(payload.get("ticket", "")), identity.user_id, ticker, side, quantity, time.time())).fetchone()
                if not ticket:
                    raise ValueError("Cần Pre-Trade Check còn hiệu lực, đúng tài khoản và chưa sử dụng")
                return self.send_json({"data": self.paper_store(identity).checked_order(ticker, side, quantity, ticket["capital"])}, HTTPStatus.CREATED)
            if path == "/v1/web/stress":
                return self.send_json({"data": self.risk(identity, payload.get("shocks", {}))})
            if path == "/v1/web/api-keys":
                created = open_api.create_key(
                    self.store,
                    name=payload.get("name", ""),
                    scopes=payload.get("scopes") or [],
                    rate_limit_per_min=payload.get("rate_limit_per_min", 60),
                    owner_user_id=identity.user_id,
                )
                return self.send_json({"data": created}, HTTPStatus.CREATED)
            if path == "/v1/web/api-keys/revoke":
                if not open_api.revoke_key(self.store, str(payload.get("id", "")), owner_user_id=identity.user_id):
                    return self.send_json({"error": "Không tìm thấy API Key"}, HTTPStatus.NOT_FOUND)
                return self.send_json({"data": True})
            return super().do_POST()
        except AuthenticationError as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.UNAUTHORIZED)
        except PermissionError as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.FORBIDDEN)
        except RateLimitExceeded as exc:
            self.send_json({"error": "Quá nhiều yêu cầu; thử lại sau", "retry_after": exc.retry_after}, HTTPStatus.TOO_MANY_REQUESTS)
        except (ValueError, KeyError, TypeError, PaperTradingError) as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except (sqlite3.Error, FileNotFoundError):
            self.send_json({"error": "Chưa có dữ liệu EOD cần thiết cho thao tác"}, HTTPStatus.SERVICE_UNAVAILABLE)
        except Exception:
            LOG.exception("Web mutation failed: %s", path)
            self.send_json({"error": "Không thể thực hiện thao tác"}, HTTPStatus.INTERNAL_SERVER_ERROR)


def notification_tick(store, handler=None):
    all_rules = alert_rules.active_rules(store)
    rules = [rule for rule in all_rules if rule["kind"] != "basis_abs_pct_above"]
    basis_rules = [rule for rule in all_rules if rule["kind"] == "basis_abs_pct_above"]
    for rule in rules:
        rows = store.latest("quote", rule["ticker"])
        needs_book = rule["kind"] in {"relative_spread_above", "obi_above", "obi_below"}
        if not rows or not fresh(rows[0], "book_as_of" if needs_book else "price_as_of"):
            continue
        row, value = rows[0], None
        if rule["kind"].startswith("price_"):
            value = row.get("price")
        elif fresh(row, "book_as_of"):
            book = order_book(row)
            value = book.get("relative_spread") if rule["kind"] == "relative_spread_above" else book.get("obi")
        if value is None:
            continue
        crossed = value < rule["threshold"] if rule["kind"] in {"price_below", "obi_below"} else value > rule["threshold"]
        if crossed:
            key = f"{rule['ticker']}:{rule['kind']}:{rule['threshold']}:{row['as_of'][:10]}"
            store.alert(rule["user_id"], key, rule["ticker"], rule["kind"], "warning", f"{rule['ticker']} · {rule['kind']}", f"Giá trị {value:g}; ngưỡng bạn đặt {rule['threshold']:g}. Tối đa một thông báo/ngưỡng/ngày.")
    if basis_rules and handler is not None:
        derivs = {d["ticker"]: d for d in handler.derivative_basis() if d.get("status") == "OK" and d.get("basis_pct") is not None}
        for rule in basis_rules:
            d = derivs.get(rule["ticker"])
            if not d:
                continue
            value = abs(float(d["basis_pct"]))
            if value > rule["threshold"]:
                day = str(d.get("as_of") or "")[:10]
                key = f"{rule['ticker']}:{rule['kind']}:{rule['threshold']}:{day}"
                store.alert(rule["user_id"], key, rule["ticker"], rule["kind"], "warning", f"{rule['ticker']} · {rule['kind']}", f"|Basis %| = {value*100:.2f}%; ngưỡng bạn đặt {rule['threshold']*100:.2f}% ({d.get('underlying_index','VN30')}).")


def _ws_ticket_state(store: Store) -> tuple[threading.Lock, dict[str, tuple[str, float]]]:
    lock = getattr(store, "_ws_ticket_lock", None)
    tickets = getattr(store, "_ws_tickets", None)
    if lock is None or tickets is None:
        lock = threading.Lock()
        tickets = {}
        store._ws_ticket_lock = lock
        store._ws_tickets = tickets
    return lock, tickets


def issue_ws_ticket(store: Store, identity, ttl_seconds: int = 30) -> str:
    """Issue a single-use WebSocket ticket bound to an authenticated local user."""
    import hashlib, secrets
    user_id = int(identity.user_id if hasattr(identity, "user_id") else identity["user_id"])
    identity_expires = float(
        identity.expires if hasattr(identity, "expires") else identity.get("expires") or time.time() + 3600
    )
    now = time.time()
    raw = secrets.token_urlsafe(24)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    lock, tickets = _ws_ticket_state(store)
    with lock:
        stale = [k for k, (_, exp) in tickets.items() if exp <= now]
        for k in stale:
            tickets.pop(k, None)
        tickets[digest] = ({"user_id": user_id, "expires": identity_expires}, now + max(5, int(ttl_seconds)))
    return raw


def consume_ws_ticket(store: Store, raw_ticket: str) -> dict | None:
    """Consume a single-use WebSocket ticket and return its bound identity."""
    import hashlib
    token_str = str(raw_ticket or "").strip()
    if not token_str or len(token_str) > 128:
        return None
    digest = hashlib.sha256(token_str.encode()).hexdigest()
    now = time.time()
    lock, tickets = _ws_ticket_state(store)
    with lock:
        entry = tickets.pop(digest, None)
    if not entry:
        return None
    identity, exp = entry
    return identity if exp > now and identity.get("expires", 0) > now else None


_WS_QUOTE_KEYS = (
    "ticker", "exchange", "price", "reference", "change_pct",
    "volume", "total_value", "price_as_of", "candle_as_of", "session_ohlcv", "source",
)


def _ws_compact_quotes(rows: list[dict]) -> list[dict]:
    return [{k: r[k] for k in _WS_QUOTE_KEYS if k in r} for r in rows]


def websocket_server(store: Store, host: str, port: int, origins: list[str], stopped: threading.Event):
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.server import serve
    ws_modes: dict[int, tuple[bool, str, dict | None]] = {}
    def handshake(connection, request):
        parsed = urlparse(request.path)
        if parsed.path == "/events/public":
            ws_modes[id(connection)] = (True, "", None)
            return None
        if parsed.path != "/events":
            return connection.respond(HTTPStatus.UNAUTHORIZED, "Web session required\n")
        token = cookie_token(request.headers)
        ticket_identity = None
        if not token:
            raw_ticket = (parse_qs(parsed.query).get("ticket") or [""])[0]
            ticket_identity = consume_ws_ticket(store, raw_ticket)
        if not ticket_identity and not store.session(token):
            return connection.respond(HTTPStatus.UNAUTHORIZED, "Web session required\n")
        ws_modes[id(connection)] = (False, token, ticket_identity)
    def handle(socket):
        is_public, token, ticket_identity = ws_modes.pop(
            id(socket),
            (urlparse(socket.request.path).path == "/events/public", cookie_token(socket.request.headers), None),
        )
        previous = None
        try:
            while not stopped.is_set():
                if is_public:
                    payload = {"type": "snapshot", "notifications": None,
                               "market": {"quotes": _ws_compact_quotes(store.latest("quote")), "indices": store.latest("index")}}
                    interval = 2
                else:
                    session = (
                        ticket_identity
                        if ticket_identity and ticket_identity.get("expires", 0) > time.time()
                        else store.session(token)
                    )
                    if not session:
                        socket.close(1008, "Session expired")
                        return
                    payload = {"type": "snapshot", "notifications": store.notifications(session["user_id"]),
                               "market": {"quotes": _ws_compact_quotes(store.latest("quote")), "indices": store.latest("index")}}
                    interval = 1
                encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                if encoded != previous:
                    socket.send(encoded)
                    previous = encoded
                stopped.wait(interval)
        except (ConnectionClosed, ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
            return
        finally:
            ws_modes.pop(id(socket), None)
    server = serve(handle, host, port, origins=origins, process_request=handshake, max_size=4096, max_queue=4)
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="x10-websocket")
    thread.start()
    return server


def main():
    parser = argparse.ArgumentParser(description="X10 standalone web platform (loopback only)")
    parser.add_argument("--port", type=int, default=8870)
    parser.add_argument("--ws-port", type=int, default=8871)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "analysis_data")
    parser.add_argument("--public-origin", action="append", default=[], help="Public origin(s) allowed behind HTTPS reverse proxy")
    parser.add_argument("--ws-public-url", default="", help="Optional public wss://.../events URL announced by /v1/web/status")
    parser.add_argument("--demo", action="store_true", help="Separate labeled synthetic data; never live SSI")
    parser.add_argument("--ssi", action="store_true", help="Operator-authorized read-only SSI stream using process environment")
    parser.add_argument("--iboard-live", action="store_true", help="Poll official SSI iBoard query endpoints in-session (cloud-safe fallback)")
    args = parser.parse_args()
    if args.demo and (args.ssi or args.iboard_live):
        parser.error("demo and SSI live modes cannot be combined")
    if args.ssi and args.iboard_live:
        parser.error("choose either --ssi or --iboard-live")
    data = (ROOT / "demo_data" if args.demo and args.data_dir == ROOT / "analysis_data" else args.data_dir).resolve()
    data.mkdir(parents=True, exist_ok=True)
    Handler.database_path, Handler.signals_database_path = data / "stocks_analysis.sqlite", data / "signals.sqlite"
    Handler.analysis_dir, Handler.paper_database_path = data, data / "web_paper.sqlite"
    Handler.store = Store(data / "web_platform.sqlite", source="DEMO" if args.demo else "SSI")
    Handler.supabase_auth = SupabaseAuth.from_env()
    Handler.research_adapter = existing_adapter()
    if args.demo:
        from x10web.demo import seed_demo
        seed_demo(data, Handler.store)
    Handler.origins = [f"http://127.0.0.1:{args.port}", f"http://localhost:{args.port}"]
    for pub_origin in _parse_public_origins(args.public_origin):
        if pub_origin not in Handler.origins:
            Handler.origins.append(pub_origin)
    Handler.ws_port = args.ws_port
    Handler.ws_public_url = (args.ws_public_url or os.getenv("X10_WS_PUBLIC_URL", "")).strip()
    logging.basicConfig(level=logging.INFO)
    stopped = threading.Event()
    http = WebHTTPServer(("127.0.0.1", args.port), Handler)
    ws = websocket_server(Handler.store, "127.0.0.1", args.ws_port, Handler.origins, stopped)
    def alert_loop():
        demo_tick = 0
        while not stopped.wait(2):
            try:
                if args.demo:
                    demo_tick += 1
                    if demo_tick % 5 == 0:
                        from x10web.demo import refresh_demo
                        refresh_demo(Handler.store)
                notification_tick(Handler.store, object.__new__(Handler))
                if demo_tick % 30 == 0:
                    from x10web.alerts import business_alert_tick
                    business_alert_tick(object.__new__(Handler))
                if not args.demo:
                    demo_tick += 1
            except Exception:
                LOG.warning("Alert evaluation unavailable; saved history retained")
    threading.Thread(target=alert_loop, name="x10-alerts", daemon=True).start()
    live_mode = os.getenv("X10_LIVE_MODE", "").strip().lower()
    if args.ssi or (not args.demo and not args.iboard_live and live_mode == "ssi"):
        start_ssi(Handler.store, stopped)
    elif args.iboard_live or (not args.demo and live_mode == "iboard"):
        start_iboard_poller(Handler.store, stopped)
    print(f"X10 Web: http://127.0.0.1:{args.port}", flush=True)
    try:
        http.serve_forever()
    finally:
        stopped.set()
        ws.shutdown()
        http.server_close()


if __name__ == "__main__":
    main()
