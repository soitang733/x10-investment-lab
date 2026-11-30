"""Full-market VN stock backfill engine (HOSE + HNX + UPCOM) strictly using official SSI endpoints.

Data sources are locked exclusively to:
- https://iboard-query.ssi.com.vn
- https://iboard-api.ssi.com.vn

Resumable, thread-safe, staged SQLite build, and zero modification to original strategy engines.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import math
from pathlib import Path
import shutil
import sqlite3
import threading
import time
from typing import Any
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import prepare_analysis_data
from x10web.legacy import build_signals

LOG = logging.getLogger("x10web.market_backfill")
ROOT = Path(__file__).resolve().parent.parent
VN_TZ = timezone(timedelta(hours=7))
MARKET_DATA_READY_HOUR = 15
MARKET_DATA_READY_MINUTE = 30

ALLOWED_SSI_HOSTS = frozenset({"iboard-query.ssi.com.vn", "iboard-api.ssi.com.vn"})
SSI_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Origin": "https://iboard.ssi.com.vn",
    "Referer": "https://iboard.ssi.com.vn/",
}

_SESSION_LOCAL = threading.local()


BASELINE_PRICE_SOURCES = ("DNSE", "DNSE_SSI_ADJUSTED", "SSI", "vnstock KBS")
BASELINE_BENCHMARK_SOURCES = ("DNSE", "SSI", "vnstock KBS")
BASELINE_FINANCIAL_SOURCES = (
    "DNSE",
    "vnfinancialdata (HNX)",
    "vnfinancialdata (HSX)",
    "vnstock KBS",
    "vnstock VCI",
)


def _session() -> requests.Session:
    sess = getattr(_SESSION_LOCAL, "session", None)
    if sess is None:
        sess = requests.Session()
        retry = Retry(
            total=4,
            backoff_factor=0.6,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"],
        )
        adapter = HTTPAdapter(pool_connections=16, pool_maxsize=32, max_retries=retry)
        sess.mount("https://", adapter)
        sess.mount("http://", adapter)
        _SESSION_LOCAL.session = sess
    return sess


def _ssi_get(url: str, *, timeout: float = 15.0) -> requests.Response:
    """Strictly allow HTTP GET requests only to official SSI iBoard domains."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_SSI_HOSTS:
        raise ValueError(f"Blocked non-SSI host in strict SSI mode: {url}")
    return _session().get(url, headers=SSI_HEADERS, timeout=timeout)


def _fin(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _normalize_board(raw: Any) -> str | None:
    text = str(raw or "").strip().upper()
    if text in {"HSX", "HOSE"}:
        return "HOSE"
    if text in {"HNX", "UPCOM"}:
        return text
    return None


def _normalize_listing_date(raw: Any) -> str | None:
    text = str(raw or "").strip()
    if not text:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:10], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def last_completed_market_day(now_vn: datetime | None = None) -> str:
    """Return the latest Vietnamese weekday whose daily SSI bar is complete.

    SSI can expose an in-progress daily candle while the market is open.  The
    research pipeline must never score that partial candle as a completed
    session, so weekdays before 15:30 ICT roll back to the previous session.
    """
    current = now_vn.astimezone(VN_TZ) if now_vn is not None else datetime.now(VN_TZ)
    candidate = current.date()
    market_data_ready = (current.hour, current.minute) >= (
        MARKET_DATA_READY_HOUR,
        MARKET_DATA_READY_MINUTE,
    )
    if current.weekday() < 5 and not market_data_ready:
        candidate -= timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate -= timedelta(days=1)
    return candidate.isoformat()


def _quarter_period_end(year: int, quarter: int) -> str:
    ends = {1: f"{year:04d}-03-31", 2: f"{year:04d}-06-30", 3: f"{year:04d}-09-30", 4: f"{year:04d}-12-31"}
    return f"{ends[quarter]} 00:00:00"


def _row_checksum(ticker: str, date_str: str, o: float, h: float, l: float, c: float, v: float) -> str:
    fmt = lambda x: format(float(x), ".8f").rstrip("0").rstrip(".") or "0"
    payload = "|".join([ticker, date_str[:10], fmt(o), fmt(h), fmt(l), fmt(c), fmt(v)])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def fetch_universe() -> dict[str, dict[str, Any]]:
    """Fetch all active HOSE + HNX + UPCOM equities strictly from official SSI iBoard."""
    universe: dict[str, dict[str, Any]] = {}
    for slug, board in (("hose", "HOSE"), ("hnx", "HNX"), ("upcom", "UPCOM")):
        resp = _ssi_get(f"https://iboard-query.ssi.com.vn/stock/exchange/{slug}?boardId=MAIN", timeout=20.0)
        resp.raise_for_status()
        rows = (resp.json() or {}).get("data") or []
        for row in rows:
            if str(row.get("stockType") or "").strip().lower() != "s":
                continue
            sym = str(row.get("stockSymbol") or "").strip().upper()
            if not sym or len(sym) > 12:
                continue
            ref_px = _fin(row.get("matchedPrice")) or _fin(row.get("priorClosePrice")) or _fin(row.get("refPrice"))
            name = str(row.get("companyNameVi") or row.get("companyNameEn") or sym).strip()
            trading_status = str(row.get("tradingStatus") or "").strip() or None
            universe[sym] = {
                "ticker": sym,
                "company_name": name,
                "exchange": board,
                "sector": None,
                "industry": None,
                "market_cap": None,
                "ref_price": ref_px,
                "trading_status": trading_status,
            }
    return universe


def fetch_ssi_ohlc(symbol_name: str, *, start_date: str = "2018-01-01", is_index: bool = False) -> list[dict[str, Any]]:
    """Fetch daily OHLC strictly from SSI charts API; scales stock prices x1000 to VND/share."""
    start_ts = int(datetime.fromisoformat(start_date[:10]).replace(tzinfo=timezone.utc).timestamp()) - 86400
    end_ts = int(time.time()) + 86400 * 2
    url = (
        f"https://iboard-api.ssi.com.vn/statistics/charts/history"
        f"?resolution=1D&symbol={symbol_name}&from={start_ts}&to={end_ts}"
    )
    resp = _ssi_get(url, timeout=15.0)
    if resp.status_code != 200:
        return []
    raw_json = resp.json() or {}
    payload = raw_json.get("data") if isinstance(raw_json.get("data"), dict) else raw_json
    ts_list = payload.get("t") or []
    os_list = payload.get("o") or []
    hs_list = payload.get("h") or []
    ls_list = payload.get("l") or []
    cs_list = payload.get("c") or []
    vs_list = payload.get("v") or []

    scale = 1.0 if is_index else 1000.0
    completed_day = last_completed_market_day()
    by_day: dict[str, dict[str, Any]] = {}
    for ts, o, h, l, c, v in zip(ts_list, os_list, hs_list, ls_list, cs_list, vs_list):
        try:
            o_f, h_f, l_f, c_f = float(o) * scale, float(h) * scale, float(l) * scale, float(c) * scale
            v_f = max(0.0, float(v or 0.0))
        except (TypeError, ValueError):
            continue
        if min(o_f, h_f, l_f, c_f) <= 0 or h_f < max(o_f, c_f) or l_f > min(o_f, c_f):
            continue
        day = datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(VN_TZ).strftime("%Y-%m-%d")
        if day > completed_day:
            continue
        by_day[day] = {
            "date": f"{day} 00:00:00",
            "open": round(o_f, 2),
            "high": round(h_f, 2),
            "low": round(l_f, 2),
            "close": round(c_f, 2),
            "volume": v_f,
        }
    return [by_day[d] for d in sorted(by_day)]


def extract_ssi_financial_rows(
    ticker: str,
    indicator_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Map official SSI finance-indicator rows into canonical annual & quarterly statement rows."""
    annual_out: list[dict[str, Any]] = []
    quarterly_out: list[dict[str, Any]] = []

    seen: dict[tuple[int, int], dict[str, Any]] = {}
    for row in indicator_rows or []:
        if not isinstance(row, dict):
            continue
        try:
            yr = int(row.get("yearReport"))
            lr = int(row.get("lengthReport"))
        except (TypeError, ValueError):
            continue
        if yr < 2010 or lr not in {1, 2, 3, 4, 5}:
            continue
        seen.setdefault((yr, lr), row)

    for (yr, lr), row in sorted(seen.items()):
        rev = _fin(row.get("revenue"))
        ni = _fin(row.get("profit"))
        if ni is None:
            ni = _fin(row.get("netProfit"))
        eps = _fin(row.get("eps"))
        if eps is None:
            eps = _fin(row.get("dilutedEPS"))
        gpm = _fin(row.get("grossProfitMargin"))
        asset = _fin(row.get("asset"))
        bv = _fin(row.get("bv"))
        shares = _fin(row.get("sharesOutstanding"))
        debt_asset = _fin(row.get("debtAsset"))

        # Skip pure placeholder rows where SSI returns all zeros/nulls
        if (rev or 0.0) == 0.0 and (ni or 0.0) == 0.0 and (asset or 0.0) == 0.0 and (bv or 0.0) == 0.0:
            continue

        gross_profit = (rev * gpm) if (rev is not None and gpm is not None and gpm != 0.0) else None
        equity = (bv * shares) if (bv is not None and bv != 0.0 and shares is not None and shares > 0.0) else None
        total_liabilities = (
            (asset * debt_asset)
            if (asset is not None and asset > 0.0 and debt_asset is not None and debt_asset > 0.0)
            else None
        )

        if lr == 5:
            target_list = annual_out
            report_period = f"{yr:04d}"
            period_type = "annual"
            fiscal_quarter = None
            period_end = f"{yr:04d}-12-31 00:00:00"
        else:
            target_list = quarterly_out
            report_period = f"{yr:04d}-Q{lr}"
            period_type = "quarterly"
            fiscal_quarter = lr
            period_end = _quarter_period_end(yr, lr)

        mapped: list[tuple[str, str, str, float | None, str]] = [
            ("income_statement", "revenue", "NET_REVENUE", rev if (rev is not None and (rev != 0.0 or (asset or 0.0) > 0.0)) else None, "VND"),
            ("income_statement", "gross_profit", "GROSS_PROFIT", gross_profit, "VND"),
            ("income_statement", "net_income", "PROFIT_AFTER_TAX_PARENT_COMPANY", ni, "VND"),
            ("income_statement", "eps", "EPS", eps, "VND/cp"),
            ("balance_sheet", "total_assets", "TOTAL_ASSETS", asset if (asset is not None and asset > 0.0) else None, "VND"),
            ("balance_sheet", "total_liabilities", "TOTAL_LIABILITIES", total_liabilities, "VND"),
            ("balance_sheet", "equity", "OWNERS_EQUITY", equity, "VND"),
        ]

        for stmt, code, item_name, value, unit in mapped:
            if value is None:
                continue
            target_list.append({
                "ticker": ticker,
                "statement": stmt,
                "report_period": report_period,
                "period_type": period_type,
                "published_date": None,
                "item_code": code,
                "item_name": item_name,
                "value": float(value),
                "source": "SSI_IBOARD",
                "source_priority": 5,
                "unit": unit,
                "point_in_time_ready": 0,
                "row_valid": 1,
                "fiscal_year": yr,
                "fiscal_quarter": fiscal_quarter,
                "period_end": period_end,
            })

    return annual_out, quarterly_out


def build_ssi_snapshot_record(
    ticker: str,
    meta: dict[str, Any],
    profile: dict[str, Any],
    indicator_rows: list[dict[str, Any]],
    annual_rows: list[dict[str, Any]],
    quarterly_rows: list[dict[str, Any]],
    latest_close: float | None,
    *,
    is_bank: bool = False,
) -> tuple[dict[str, Any], float | None, float | None]:
    """Build financial_snapshot record strictly from SSI profile, indicators & prices without fabricating."""
    def _sort_key(row: dict[str, Any]) -> tuple[int, float]:
        try:
            yr = int(row.get("yearReport") or 0)
            lr = int(row.get("lengthReport") or 0)
        except (TypeError, ValueError):
            return (0, 0.0)
        # Treat annual FY (lengthReport=5) as occurring after Q4 of that same year -> 4.5
        return (yr, 4.5 if lr == 5 else float(lr))

    ordered = sorted(
        [r for r in (indicator_rows or []) if isinstance(r, dict)],
        key=_sort_key,
    )
    latest = ordered[-1] if ordered else {}

    q_by_period: dict[str, dict[str, float]] = {}
    for r in quarterly_rows:
        q_by_period.setdefault(r["report_period"], {})[r["item_code"]] = float(r["value"])
    recent_q = [q_by_period[p] for p in sorted(q_by_period)[-4:]]

    a_by_period: dict[str, dict[str, float]] = {}
    for r in annual_rows:
        a_by_period.setdefault(r["report_period"], {})[r["item_code"]] = float(r["value"])
    latest_a = a_by_period[max(a_by_period)] if a_by_period else {}

    def ttm_sum(code: str) -> float | None:
        if len(recent_q) == 4 and all(code in q for q in recent_q):
            return sum(q[code] for q in recent_q)
        return latest_a.get(code)

    rev_ttm = ttm_sum("revenue")
    ni_ttm = ttm_sum("net_income")
    latest_bs = recent_q[-1] if recent_q else latest_a
    latest_assets = _fin(latest.get("asset"))
    if latest_assets is not None and latest_assets <= 0.0:
        latest_assets = None
    if latest_assets is None:
        latest_assets = latest_bs.get("total_assets") or latest_a.get("total_assets")
    latest_equity = latest_bs.get("equity") or latest_a.get("equity")

    shares = (
        _fin(profile.get("issueShare"))
        or _fin(profile.get("quantity"))
        or _fin(latest.get("sharesOutstanding"))
        or _fin(meta.get("shares_outstanding"))
    )
    if shares is not None and shares <= 0.0:
        shares = None

    mcap = None
    if latest_close and latest_close > 0.0 and shares and shares > 0.0:
        mcap = float(latest_close) * float(shares)
    else:
        raw_mcap = _fin(latest.get("marketCap")) or _fin(meta.get("market_cap"))
        if raw_mcap and raw_mcap > 0.0:
            mcap = raw_mcap

    if (not shares or shares <= 0.0) and mcap and mcap > 0.0 and latest_close and latest_close > 0.0:
        shares = float(mcap) / float(latest_close)

    eps_ttm = _fin(latest.get("eps"))
    if eps_ttm == 0.0 and ni_ttm is None:
        eps_ttm = None
    if eps_ttm is None and ni_ttm is not None and shares and shares > 0.0:
        eps_ttm = float(ni_ttm) / float(shares)

    bvps = _fin(latest.get("bv"))
    if bvps is not None and bvps <= 0.0:
        bvps = None
    if bvps is None and latest_equity and latest_equity > 0.0 and shares and shares > 0.0:
        bvps = float(latest_equity) / float(shares)

    pe_val = None
    if latest_close and latest_close > 0.0 and eps_ttm and eps_ttm > 0.0:
        pe_val = round(float(latest_close) / float(eps_ttm), 2)
    else:
        raw_pe = _fin(latest.get("pe"))
        if raw_pe and raw_pe > 0.0:
            pe_val = round(float(raw_pe), 2)
    if pe_val is not None and (pe_val <= 0.0 or pe_val > 500.0):
        pe_val = None

    pb_val = None
    if latest_close and latest_close > 0.0 and bvps and bvps > 0.0:
        pb_val = round(float(latest_close) / float(bvps), 2)
    else:
        raw_pb = _fin(latest.get("pb"))
        if raw_pb and raw_pb > 0.0:
            pb_val = round(float(raw_pb), 2)
    if pb_val is not None and (pb_val <= 0.0 or pb_val > 100.0):
        pb_val = None

    ps_val = None
    if mcap and mcap > 0.0 and rev_ttm and rev_ttm > 0.0:
        cand_ps = float(mcap) / float(rev_ttm)
        if 0.0 < cand_ps <= 200.0:
            ps_val = round(cand_ps, 4)

    roe_ttm = _fin(latest.get("roe"))
    if roe_ttm == 0.0 and ni_ttm is None:
        roe_ttm = None
    if roe_ttm is None and ni_ttm is not None and latest_equity and latest_equity > 0.0:
        roe_ttm = float(ni_ttm) / float(latest_equity)

    roa_ttm = _fin(latest.get("roa"))
    if roa_ttm == 0.0 and ni_ttm is None:
        roa_ttm = None
    if roa_ttm is None and ni_ttm is not None and latest_assets and latest_assets > 0.0:
        roa_ttm = float(ni_ttm) / float(latest_assets)

    gross_margin = _fin(latest.get("grossProfitMargin"))
    if gross_margin == 0.0 and not rev_ttm:
        gross_margin = None

    de_ratio = _fin(latest.get("debtEquity"))
    if is_bank and de_ratio == 0.0:
        de_ratio = None

    div_yield = _fin(latest.get("dividendYield"))
    if div_yield is not None and div_yield <= 0.0:
        div_yield = None

    beta = _fin(latest.get("beta"))
    if beta == 0.0:
        beta = None

    free_float = _fin(profile.get("freeFloatRate"))
    if free_float is not None:
        if free_float <= 0.0:
            free_float = None
        elif free_float > 1.0:
            free_float = round(free_float / 100.0, 6)

    has_any = any(v is not None for v in (pe_val, pb_val, roe_ttm, latest_assets))
    snap = {
        "ticker": ticker,
        "as_of_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "company_type": meta.get("company_type") or ("Ngân hàng" if is_bank else "Doanh nghiệp"),
        "status": "OK" if has_any else "PARTIAL",
        "error": None,
        "total_assets": latest_assets,
        "eps_ttm": eps_ttm,
        "pe": pe_val,
        "ps": ps_val,
        "pb": pb_val,
        "beta": beta,
        "roe_ttm": roe_ttm,
        "roa_ttm": roa_ttm,
        "gross_margin_ttm": gross_margin,
        "debt_equity_ratio": de_ratio,
        "free_float_ratio": free_float,
        "dividend_yield": div_yield,
        "book_value_per_share": bvps,
        "revenue_ttm": rev_ttm,
        "net_income_ttm": ni_ttm,
        "market_cap": mcap,
    }
    return snap, shares, mcap


def _fetch_ssi_indicators(ticker: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    r1 = _ssi_get(
        f"https://iboard-api.ssi.com.vn/statistics/company/ssmi/finance-indicator?symbol={ticker}&language=vn&size=40&page=1",
        timeout=12.0,
    )
    if r1.status_code != 200:
        return rows
    j1 = r1.json() or {}
    d1 = j1.get("data") or []
    if isinstance(d1, list):
        rows.extend(d1)
    total = int((j1.get("paging") or {}).get("total") or len(rows))
    if total > len(rows):
        r2 = _ssi_get(
            f"https://iboard-api.ssi.com.vn/statistics/company/ssmi/finance-indicator?symbol={ticker}&language=vn&size=40&page=2",
            timeout=12.0,
        )
        if r2.status_code == 200:
            d2 = (r2.json() or {}).get("data") or []
            if isinstance(d2, list):
                rows.extend(d2)
    return rows


def fetch_one_ticker(ticker: str, meta: dict[str, Any], *, ohlc_start: str, cache_path: Path) -> dict[str, Any]:
    """Fetch company profile, financial indicators & OHLC strictly from SSI for one ticker."""
    prof_resp = _ssi_get(
        f"https://iboard-api.ssi.com.vn/statistics/company/ssmi/company-profile?symbol={ticker}&language=vn",
        timeout=12.0,
    )
    profile = (prof_resp.json() or {}).get("data") if prof_resp.status_code == 200 else {}
    if not isinstance(profile, dict):
        profile = {}

    indicator_rows = _fetch_ssi_indicators(ticker)
    ohlc_rows = fetch_ssi_ohlc(ticker, start_date=ohlc_start, is_index=False)

    sec_primary = str(profile.get("industryName") or profile.get("superSector") or "").strip()
    sec_sub = str(profile.get("sector") or profile.get("subSector") or sec_primary).strip()
    is_bank = "ngân hàng" in f"{sec_primary} {sec_sub}".lower()

    enriched_meta = dict(meta)
    if profile.get("companyName"):
        enriched_meta["company_name"] = str(profile["companyName"]).strip()
    if sec_primary:
        enriched_meta["sector"] = sec_primary
        enriched_meta["industry"] = sec_sub or sec_primary
    list_dt = _normalize_listing_date(profile.get("listingDate"))
    if list_dt:
        enriched_meta["listing_date"] = list_dt
    sh_prof = _fin(profile.get("issueShare")) or _fin(profile.get("quantity"))
    if sh_prof and sh_prof > 0.0:
        enriched_meta["shares_outstanding"] = sh_prof

    annual_rows, quarterly_rows = extract_ssi_financial_rows(ticker, indicator_rows)
    latest_close = ohlc_rows[-1]["close"] if ohlc_rows else _fin(meta.get("ref_price"))
    snapshot_rec, shares, mcap = build_ssi_snapshot_record(
        ticker,
        enriched_meta,
        profile,
        indicator_rows,
        annual_rows,
        quarterly_rows,
        latest_close,
        is_bank=is_bank,
    )
    if shares and not enriched_meta.get("shares_outstanding"):
        enriched_meta["shares_outstanding"] = shares
    if mcap and not enriched_meta.get("market_cap"):
        enriched_meta["market_cap"] = mcap

    payload = {
        "ticker": ticker,
        "status": "ok",
        "source": "SSI_IBOARD",
        "meta": enriched_meta,
        "annual": annual_rows,
        "quarterly": quarterly_rows,
        "ohlc": ohlc_rows,
        "snapshot": snapshot_rec,
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    tmp.replace(cache_path)
    return payload


def run_fetch(data_dir: Path, *, workers: int = 12, refresh_cache: bool = False) -> dict[str, Any]:
    """Download & cache full-market universe, SSI indicators & OHLC into .backfill_cache/."""
    cache_dir = data_dir / ".backfill_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    db_path = data_dir / "stocks_analysis.sqlite"
    existing_comp: dict[str, dict[str, Any]] = {}
    existing_max_date: dict[str, str] = {}
    existing_price_cnt: dict[str, int] = {}
    bm_max_date = "2018-01-01"
    if db_path.exists():
        with closing(sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)) as ro:
            ro.row_factory = sqlite3.Row
            for r in ro.execute("SELECT * FROM companies"):
                existing_comp[r["ticker"]] = dict(r)
            # Measure ONLY preserved original baseline rows (exclude backfilled rows)
            placeholders_p = ",".join("?" for _ in BASELINE_PRICE_SOURCES)
            for tk, mx, cnt in ro.execute(
                f"SELECT ticker, MAX(date), COUNT(*) FROM price_daily WHERE source IN ({placeholders_p}) GROUP BY ticker",
                BASELINE_PRICE_SOURCES,
            ):
                existing_max_date[tk] = str(mx)[:10]
                existing_price_cnt[tk] = int(cnt)
            placeholders_b = ",".join("?" for _ in BASELINE_BENCHMARK_SOURCES)
            bm_row = ro.execute(
                f"SELECT MAX(date) FROM benchmark_daily WHERE source IN ({placeholders_b})",
                BASELINE_BENCHMARK_SOURCES,
            ).fetchone()
            if bm_row and bm_row[0]:
                bm_max_date = str(bm_row[0])[:10]

    bm_start_dt = max("2018-01-01", (datetime.fromisoformat(bm_max_date) - pd.Timedelta(days=15)).strftime("%Y-%m-%d"))
    bm_bars = fetch_ssi_ohlc("VNINDEX", start_date=bm_start_dt, is_index=True)
    (cache_dir / "_VNINDEX.json").write_text(json.dumps(bm_bars), encoding="utf-8")

    universe = fetch_universe()
    # Keep existing metadata fallback for baseline companies while letting SSI overwrite fresh fields
    baseline_dirs = set()
    scrap_dir = ROOT / "scraper_output"
    if scrap_dir.exists():
        baseline_dirs = {p.name.upper() for p in scrap_dir.iterdir() if p.is_dir() and (p / "diagnostics.json").exists()}

    for tk, comp in existing_comp.items():
        if tk not in universe and tk in baseline_dirs:
            universe[tk] = {
                "ticker": tk,
                "company_name": comp.get("company_name") or tk,
                "exchange": comp.get("exchange") or "HOSE",
                "sector": comp.get("sector"),
                "industry": comp.get("industry"),
                "market_cap": _fin(comp.get("market_cap")),
                "ref_price": None,
                "trading_status": comp.get("trading_status"),
            }
        elif tk in universe:
            if comp.get("sector") and not universe[tk].get("sector"):
                universe[tk]["sector"] = comp["sector"]
            if comp.get("industry") and not universe[tk].get("industry"):
                universe[tk]["industry"] = comp["industry"]

    tickers = sorted(universe)
    (cache_dir / "_UNIVERSE.json").write_text(json.dumps(universe, ensure_ascii=False, indent=2), encoding="utf-8")

    pending: list[str] = []
    for tk in tickers:
        cfile = cache_dir / f"{tk}.json"
        if refresh_cache or not cfile.exists():
            pending.append(tk)

    LOG.info("SSI Universe: %d tickers (%d pending fetch, %d cached)", len(tickers), len(pending), len(tickers) - len(pending))
    ok_cnt, fail_list = 0, []

    def _task(sym: str) -> tuple[str, bool, str]:
        cnt = existing_price_cnt.get(sym, 0)
        mx = existing_max_date.get(sym, "2018-01-01")
        if cnt >= 800 and mx >= "2025-01-01":
            ohlc_start = (datetime.fromisoformat(mx) - pd.Timedelta(days=20)).strftime("%Y-%m-%d")
        else:
            ohlc_start = "2018-01-01"
        try:
            fetch_one_ticker(sym, universe[sym], ohlc_start=ohlc_start, cache_path=cache_dir / f"{sym}.json")
            return sym, True, ""
        except Exception as exc:
            return sym, False, f"{type(exc).__name__}: {exc}"

    if pending:
        with ThreadPoolExecutor(max_workers=max(1, min(16, workers))) as pool:
            futs = [pool.submit(_task, tk) for tk in pending]
            for idx, fut in enumerate(as_completed(futs), 1):
                sym, ok, err = fut.result()
                if ok:
                    ok_cnt += 1
                else:
                    fail_list.append((sym, err))
                if idx % 100 == 0 or idx == len(futs):
                    LOG.info("SSI fetch progress %d / %d (ok=%d, fail=%d)", idx, len(futs), ok_cnt, len(fail_list))

        if fail_list:
            LOG.info("Retrying %d failed tickers at lower concurrency...", len(fail_list))
            still_failed = []
            with ThreadPoolExecutor(max_workers=4) as pool:
                futs = [pool.submit(_task, sym) for sym, _ in fail_list]
                for fut in as_completed(futs):
                    sym, ok, err = fut.result()
                    if ok:
                        ok_cnt += 1
                    else:
                        still_failed.append((sym, err))
            fail_list = still_failed

    return {
        "source": "SSI_ONLY",
        "universe": len(tickers),
        "fetched_ok": ok_cnt,
        "failed": len(fail_list),
        "failed_sample": fail_list[:10],
    }


def _upsert_price_rows(conn: sqlite3.Connection, table: str, ticker: str, incoming_bars: list[dict[str, Any]], benchmark_dates: list[pd.Timestamp] | None = None) -> None:
    if not incoming_bars:
        return
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    existing = pd.read_sql_query(f"SELECT * FROM {table} WHERE ticker=? ORDER BY date", conn, params=(ticker,))
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")

    new_rows = []
    for b in incoming_bars:
        c = float(b["close"])
        v = float(b.get("volume") or 0.0)
        new_rows.append({
            "ticker": ticker,
            "date": b["date"],
            "open": b["open"],
            "high": b["high"],
            "low": b["low"],
            "close": c,
            "adjusted_open": b["open"],
            "adjusted_high": b["high"],
            "adjusted_low": b["low"],
            "adjusted_close": c,
            "volume": v,
            "trading_value": c * v,
            "trading_value_is_estimated": 1,
            "adjustment_status": "UNADJUSTED" if table == "benchmark_daily" else "ADJUSTED",
            "adjustment_source": "SSI_IBOARD",
            "source": "SSI_IBOARD",
            "fetched_at": now_iso,
            "data_version": 1,
            "row_checksum": _row_checksum(ticker, b["date"], b["open"], b["high"], b["low"], c, v),
            "dnse_checksum": None,
            "source_priority": 20,
            "ohlc_valid": 1,
            "volume_valid": 1,
            "analysis_ready": 1,
            "estimated_trading_value": c * v,
            "price_unit": "index_points" if table == "benchmark_daily" else "VND/share",
            "volume_unit": "shares",
            "trading_value_unit": "VND",
        })
    inc_df = pd.DataFrame(new_rows)
    if not existing.empty:
        exist_dates = set(existing["date"].astype(str).str[:10])
        add_df = inc_df.loc[~inc_df["date"].astype(str).str[:10].isin(exist_dates)]
        if add_df.empty:
            return
        merged = pd.concat([existing, add_df], ignore_index=True)
    else:
        merged = inc_df

    merged["_dt"] = pd.to_datetime(merged["date"], errors="coerce")
    merged = merged.dropna(subset=["_dt"]).sort_values("_dt").drop_duplicates("_dt", keep="first").reset_index(drop=True)
    merged["date"] = merged["_dt"].dt.strftime("%Y-%m-%d 00:00:00")

    valid_mask = (merged["analysis_ready"].fillna(1).astype(int) == 1) & (pd.to_numeric(merged["adjusted_close"], errors="coerce") > 0) & (pd.to_numeric(merged["volume"], errors="coerce").fillna(0) > 0)
    vp = merged.loc[valid_mask, ["_dt", "adjusted_close"]].copy()
    prev_dt = vp["_dt"].shift(1)
    prev_close = pd.to_numeric(vp["adjusted_close"], errors="coerce").shift(1)
    ret_prev = pd.to_numeric(vp["adjusted_close"], errors="coerce") / prev_close - 1.0
    log_prev = np.log(pd.to_numeric(vp["adjusted_close"], errors="coerce") / prev_close)

    merged.loc[valid_mask, "previous_price_date"] = prev_dt.dt.strftime("%Y-%m-%d 00:00:00")
    merged.loc[valid_mask, "return_gap_calendar_days"] = (vp["_dt"] - prev_dt).dt.days
    merged.loc[valid_mask, "return_prev_session"] = ret_prev.astype(object)
    merged.loc[valid_mask, "log_return_prev_session"] = log_prev.astype(object)

    if table == "benchmark_daily":
        merged["return_gap_trading_sessions"] = pd.Series([1 if pd.notna(x) else None for x in merged.get("previous_price_date", pd.Series())], dtype=object)
        merged["return_1d"] = merged["return_prev_session"]
        merged["log_return_1d"] = merged["log_return_prev_session"]
    elif benchmark_dates:
        sess_map = {d: i for i, d in enumerate(benchmark_dates, start=1)}
        cur_s = merged["_dt"].map(sess_map)
        prev_s = pd.to_datetime(merged["previous_price_date"], errors="coerce").map(sess_map)
        gap = cur_s - prev_s
        merged["return_gap_trading_sessions"] = gap
        consec = gap == 1
        merged["return_1d"] = merged["return_prev_session"].where(consec, None)
        merged["log_return_1d"] = merged["log_return_prev_session"].where(consec, None)

    merged = merged.drop(columns=["_dt"]).reindex(columns=cols)
    conn.execute(f"DELETE FROM {table} WHERE ticker=?", (ticker,))
    merged.to_sql(table, conn, if_exists="append", index=False)


def _purge_non_ssi_and_reset_snapshots(conn: sqlite3.Connection, universe: dict[str, Any]) -> None:
    """Remove all non-baseline/non-SSI backfill rows and restore baseline snapshots from scraper_output CSV."""
    ph_fin = ",".join("?" for _ in BASELINE_FINANCIAL_SOURCES)
    ph_px = ",".join("?" for _ in BASELINE_PRICE_SOURCES)
    ph_bm = ",".join("?" for _ in BASELINE_BENCHMARK_SOURCES)
    conn.execute(f"DELETE FROM financial_annual WHERE source IS NULL OR source NOT IN ({ph_fin})", BASELINE_FINANCIAL_SOURCES)
    conn.execute(f"DELETE FROM financial_quarterly WHERE source IS NULL OR source NOT IN ({ph_fin})", BASELINE_FINANCIAL_SOURCES)
    conn.execute(f"DELETE FROM price_daily WHERE source IS NULL OR source NOT IN ({ph_px})", BASELINE_PRICE_SOURCES)
    conn.execute(f"DELETE FROM benchmark_daily WHERE source IS NULL OR source NOT IN ({ph_bm})", BASELINE_BENCHMARK_SOURCES)
    conn.execute("DELETE FROM financial_snapshot")

    snap_csv = ROOT / "scraper_output" / "financial_snapshot.csv"
    if snap_csv.exists():
        snap_cols = [r[1] for r in conn.execute("PRAGMA table_info(financial_snapshot)")]
        df = pd.read_csv(snap_csv)
        df["ticker"] = df["ticker"].astype(str).str.strip().str.upper()
        df = df.reindex(columns=snap_cols)
        df.to_sql("financial_snapshot", conn, if_exists="append", index=False)

    # Remove ghost tickers not present in SSI universe or original scraper_output baseline
    scrap_dir = ROOT / "scraper_output"
    baseline_tickers = set()
    if scrap_dir.exists():
        baseline_tickers = {p.name.upper() for p in scrap_dir.iterdir() if p.is_dir() and (p / "diagnostics.json").exists()}
    keep_tickers = set(universe) | baseline_tickers
    if keep_tickers:
        existing_tickers = {r[0] for r in conn.execute("SELECT ticker FROM companies")}
        drop_tickers = sorted(existing_tickers - keep_tickers)
        for tk in drop_tickers:
            conn.execute("DELETE FROM companies WHERE ticker=?", (tk,))
            conn.execute("DELETE FROM price_daily WHERE ticker=?", (tk,))
            conn.execute("DELETE FROM financial_annual WHERE ticker=?", (tk,))
            conn.execute("DELETE FROM financial_quarterly WHERE ticker=?", (tk,))
            conn.execute("DELETE FROM financial_snapshot WHERE ticker=?", (tk,))
    conn.commit()


def run_build(data_dir: Path) -> dict[str, Any]:
    """Purge non-SSI backfill rows, load SSI cache into staged SQLite, verify, swap DB & rebuild signals."""
    cache_dir = data_dir / ".backfill_cache"
    db_path = data_dir / "stocks_analysis.sqlite"
    staged = data_dir / "stocks_analysis.sqlite.staging"
    shutil.copy2(db_path, staged)

    universe_path = cache_dir / "_UNIVERSE.json"
    universe = json.loads(universe_path.read_text(encoding="utf-8")) if universe_path.exists() else {}

    all_cached: list[dict[str, Any]] = []
    for p in sorted(cache_dir.glob("*.json")):
        if p.name.startswith("_"):
            continue
        try:
            all_cached.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass

    bm_path = cache_dir / "_VNINDEX.json"
    bm_bars = json.loads(bm_path.read_text(encoding="utf-8")) if bm_path.exists() else []

    with closing(sqlite3.connect(staged)) as conn:
        LOG.info("Purging legacy non-SSI backfill rows before applying SSI data...")
        _purge_non_ssi_and_reset_snapshots(conn, universe)

        if bm_bars:
            _upsert_price_rows(conn, "benchmark_daily", "VNINDEX", bm_bars)
            conn.commit()
        bm_dates = sorted(
            pd.to_datetime(
                [r[0] for r in conn.execute("SELECT DISTINCT date FROM benchmark_daily WHERE analysis_ready=1")],
                errors="coerce",
            ).dropna().tolist()
        )

        snap_cols = [r[1] for r in conn.execute("PRAGMA table_info(financial_snapshot)")]
        existing_snaps = {
            r[0]: dict(zip(snap_cols, r))
            for r in conn.execute(f"SELECT {','.join(snap_cols)} FROM financial_snapshot")
        }

        annual_insert: list[tuple] = []
        quarterly_insert: list[tuple] = []

        existing_price_dates: dict[str, set[str]] = {}
        existing_prev_row: dict[str, tuple[str, float]] = {}
        for tk, dt_str, adj_c, vol in conn.execute(
            "SELECT ticker, date, adjusted_close, volume FROM price_daily WHERE analysis_ready=1 ORDER BY ticker, date"
        ):
            d10 = str(dt_str)[:10]
            existing_price_dates.setdefault(tk, set()).add(d10)
            if adj_c and adj_c > 0 and (vol or 0) > 0:
                existing_prev_row[tk] = (d10, float(adj_c))

        sess_num = {d.strftime("%Y-%m-%d"): i for i, d in enumerate(bm_dates, start=1)}
        price_cols = [r[1] for r in conn.execute("PRAGMA table_info(price_daily)")]
        new_price_records: list[dict[str, Any]] = []
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")

        for item in all_cached:
            tk = item["ticker"]
            meta = item.get("meta") or universe.get(tk) or {}
            conn.execute(
                """
                INSERT INTO companies(ticker, company_name, exchange, sector, industry, listing_date, shares_outstanding, market_cap, trading_status)
                VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(ticker) DO UPDATE SET
                    company_name=COALESCE(NULLIF(excluded.company_name,''), companies.company_name),
                    exchange=COALESCE(NULLIF(excluded.exchange,''), companies.exchange),
                    sector=COALESCE(NULLIF(excluded.sector,''), companies.sector),
                    industry=COALESCE(NULLIF(excluded.industry,''), companies.industry),
                    listing_date=COALESCE(excluded.listing_date, companies.listing_date),
                    shares_outstanding=COALESCE(excluded.shares_outstanding, companies.shares_outstanding),
                    market_cap=COALESCE(excluded.market_cap, companies.market_cap),
                    trading_status=COALESCE(excluded.trading_status, companies.trading_status)
                """,
                (
                    tk,
                    meta.get("company_name") or tk,
                    meta.get("exchange") or "HOSE",
                    meta.get("sector"),
                    meta.get("industry") or meta.get("sector"),
                    meta.get("listing_date"),
                    str(meta["shares_outstanding"]) if meta.get("shares_outstanding") else None,
                    str(meta["market_cap"]) if meta.get("market_cap") else None,
                    meta.get("trading_status"),
                ),
            )

            old_s = dict(existing_snaps.get(tk) or {})
            new_s = item.get("snapshot") or {}
            merged_s = {c: old_s.get(c) for c in snap_cols}
            merged_s["ticker"] = tk
            for k, v in new_s.items():
                if k in merged_s and v is not None:
                    merged_s[k] = v
            if not merged_s.get("status"):
                merged_s["status"] = "OK"
            conn.execute(
                f"INSERT OR REPLACE INTO financial_snapshot({','.join(snap_cols)}) VALUES({','.join(['?']*len(snap_cols))})",
                [merged_s.get(c) for c in snap_cols],
            )

            seen_d = existing_price_dates.get(tk, set())
            prev_info = existing_prev_row.get(tk)
            for b in sorted(item.get("ohlc") or [], key=lambda x: str(x["date"])):
                d10 = str(b["date"])[:10]
                if d10 in seen_d:
                    continue
                seen_d.add(d10)
                c = float(b["close"])
                v = float(b.get("volume") or 0.0)
                prev_dt_str, gap_days, ret_prev, log_prev, gap_sess, r1d, l1d = None, None, None, None, None, None, None
                if prev_info and c > 0 and v > 0:
                    p_d10, p_close = prev_info
                    prev_dt_str = f"{p_d10} 00:00:00"
                    gap_days = (datetime.fromisoformat(d10) - datetime.fromisoformat(p_d10)).days
                    ret_prev = c / p_close - 1.0
                    log_prev = math.log(c / p_close)
                    if d10 in sess_num and p_d10 in sess_num:
                        gap_sess = sess_num[d10] - sess_num[p_d10]
                        if gap_sess == 1:
                            r1d, l1d = ret_prev, log_prev
                if c > 0 and v > 0:
                    prev_info = (d10, c)

                new_price_records.append({
                    "ticker": tk,
                    "date": b["date"],
                    "open": b["open"],
                    "high": b["high"],
                    "low": b["low"],
                    "close": c,
                    "adjusted_open": b["open"],
                    "adjusted_high": b["high"],
                    "adjusted_low": b["low"],
                    "adjusted_close": c,
                    "volume": v,
                    "trading_value": c * v,
                    "trading_value_is_estimated": 1,
                    "adjustment_status": "ADJUSTED",
                    "adjustment_source": "SSI_IBOARD",
                    "source": "SSI_IBOARD",
                    "fetched_at": now_iso,
                    "data_version": 1,
                    "row_checksum": _row_checksum(tk, b["date"], b["open"], b["high"], b["low"], c, v),
                    "dnse_checksum": None,
                    "source_priority": 20,
                    "ohlc_valid": 1,
                    "volume_valid": 1,
                    "analysis_ready": 1,
                    "previous_price_date": prev_dt_str,
                    "return_gap_calendar_days": gap_days,
                    "return_prev_session": str(ret_prev) if ret_prev is not None else None,
                    "log_return_prev_session": str(log_prev) if log_prev is not None else None,
                    "return_gap_trading_sessions": gap_sess,
                    "return_1d": str(r1d) if r1d is not None else None,
                    "log_return_1d": str(l1d) if l1d is not None else None,
                    "estimated_trading_value": c * v,
                    "price_unit": "VND/share",
                    "volume_unit": "shares",
                    "trading_value_unit": "VND",
                })

            for row in item.get("annual") or []:
                annual_insert.append((
                    row["ticker"], row["statement"], row["report_period"], row["period_type"],
                    row["published_date"], row["item_code"], row["item_name"], row["value"],
                    row["source"], row["source_priority"], row["unit"], row["point_in_time_ready"],
                    row["row_valid"], row["fiscal_year"], row["fiscal_quarter"], row["period_end"],
                ))
            for row in item.get("quarterly") or []:
                quarterly_insert.append((
                    row["ticker"], row["statement"], row["report_period"], row["period_type"],
                    row["published_date"], row["item_code"], row["item_name"], row["value"],
                    row["source"], row["source_priority"], row["unit"], row["point_in_time_ready"],
                    row["row_valid"], row["fiscal_year"], row["fiscal_quarter"], row["period_end"],
                ))

        if new_price_records:
            pd.DataFrame(new_price_records).reindex(columns=price_cols).to_sql("price_daily", conn, if_exists="append", index=False)

        if annual_insert:
            conn.executemany("INSERT INTO financial_annual VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", annual_insert)
        if quarterly_insert:
            conn.executemany("INSERT INTO financial_quarterly VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", quarterly_insert)
        conn.commit()

        LOG.info("Rebuilding financial_annual_wide & financial_quarterly_wide...")
        ann_df = pd.read_sql_query("SELECT * FROM financial_annual", conn)
        ann_df["row_valid"] = ann_df["row_valid"].astype(bool)
        ann_wide = prepare_analysis_data.financial_wide(ann_df)
        ann_wide.to_sql("financial_annual_wide", conn, if_exists="replace", index=False)

        q_df = pd.read_sql_query("SELECT * FROM financial_quarterly", conn)
        q_df["row_valid"] = q_df["row_valid"].astype(bool)
        q_wide = prepare_analysis_data.financial_wide(q_df)
        q_wide.to_sql("financial_quarterly_wide", conn, if_exists="replace", index=False)
        conn.commit()

        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Staged SQLite failed PRAGMA integrity_check")

    prepare_analysis_data.replace_sqlite_database(staged, db_path)
    LOG.info("Rebuilding signals.sqlite via original strategy_engine...")
    sig_info = build_signals(db_path, data_dir, ROOT / "strategy_config.json")

    with closing(sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)) as ro:
        stats = {
            "companies": ro.execute("SELECT COUNT(*) FROM companies").fetchone()[0],
            "by_exchange": dict(ro.execute("SELECT exchange, COUNT(*) FROM companies GROUP BY exchange").fetchall()),
            "price_max_date": ro.execute("SELECT MAX(date) FROM price_daily").fetchone()[0],
            "price_tickers": ro.execute("SELECT COUNT(DISTINCT ticker) FROM price_daily").fetchone()[0],
            "price_sources": dict(ro.execute("SELECT source, COUNT(*) FROM price_daily GROUP BY source").fetchall()),
            "benchmark_sources": dict(ro.execute("SELECT source, COUNT(*) FROM benchmark_daily GROUP BY source").fetchall()),
            "annual_sources": dict(ro.execute("SELECT source, COUNT(*) FROM financial_annual GROUP BY source").fetchall()),
            "quarterly_sources": dict(ro.execute("SELECT source, COUNT(*) FROM financial_quarterly GROUP BY source").fetchall()),
            "snapshot_pe": ro.execute("SELECT COUNT(*) FROM financial_snapshot WHERE pe IS NOT NULL").fetchone()[0],
            "snapshot_pb": ro.execute("SELECT COUNT(*) FROM financial_snapshot WHERE pb IS NOT NULL").fetchone()[0],
            "snapshot_roe": ro.execute("SELECT COUNT(*) FROM financial_snapshot WHERE roe_ttm IS NOT NULL").fetchone()[0],
            "annual_revenue_tickers": ro.execute("SELECT COUNT(DISTINCT ticker) FROM financial_annual WHERE item_code='revenue'").fetchone()[0],
            "annual_assets_tickers": ro.execute("SELECT COUNT(DISTINCT ticker) FROM financial_annual WHERE item_code='total_assets'").fetchone()[0],
            "signals": sig_info,
        }
    return stats


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Backfill full VN market data strictly from SSI into X10 SQLite")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "analysis_data")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--fetch-only", action="store_true")
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("--refresh-cache", action="store_true")
    args = parser.parse_args(argv)

    if not args.build_only:
        res = run_fetch(args.data_dir, workers=args.workers, refresh_cache=args.refresh_cache)
        print("FETCH_RESULT:", json.dumps(res, ensure_ascii=False))
    if not args.fetch_only:
        stats = run_build(args.data_dir)
        print("BUILD_RESULT:", json.dumps(stats, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
