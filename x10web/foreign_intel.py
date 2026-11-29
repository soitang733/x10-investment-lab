"""Foreign Flow Intelligence engine (market-wide 3-board + 60-session stock divergence & room analysis).

Strictly uses local X10 SQLite analysis data, active SSI FastConnect store, and official SSI iBoard APIs:
- https://iboard-query.ssi.com.vn
- https://iboard-api.ssi.com.vn
Zero third-party market providers.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
import logging
import math
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any
from urllib.parse import urlparse

import requests

from x10web.store import VN, symbol

LOG = logging.getLogger("x10web.foreign_intel")

ALLOWED_SSI_FOREIGN_HOSTS = frozenset({"iboard-query.ssi.com.vn", "iboard-api.ssi.com.vn"})
_SSI_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Origin": "https://iboard.ssi.com.vn",
    "Referer": "https://iboard.ssi.com.vn/",
}

_LOCK = threading.Lock()
_MARKET_CACHE: tuple[float, list[dict[str, Any]]] | None = None
_STOCK_CACHE: dict[str, tuple[float, tuple[list[dict[str, Any]], dict[str, Any]]]] = {}
_MARKET_TTL = 25.0
_STOCK_TTL = 30.0


def _num(val: Any) -> float | None:
    if val is None or isinstance(val, bool) or val == "":
        return None
    try:
        out = float(val)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def _ssi_get(url: str, *, timeout: float = 8.0) -> requests.Response:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_SSI_FOREIGN_HOSTS:
        raise ValueError(f"Blocked non-SSI host in foreign_intel: {url}")
    return requests.get(url, headers=_SSI_HEADERS, timeout=timeout)


def _table_cols(conn: sqlite3.Connection, table: str) -> set[str]:
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    if not exists:
        return set()
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _load_company_catalog(analysis_db: Path) -> dict[str, dict[str, Any]]:
    meta_map: dict[str, dict[str, Any]] = {}
    if not analysis_db.exists():
        return meta_map
    with closing(sqlite3.connect(f"file:{analysis_db.as_posix()}?mode=ro", uri=True)) as ro:
        ro.row_factory = sqlite3.Row
        comp_cols = _table_cols(ro, "companies")
        if comp_cols:
            for r in ro.execute("SELECT * FROM companies"):
                d = dict(r)
                tk = str(d.get("ticker") or "").upper()
                if tk:
                    meta_map[tk] = {
                        "ticker": tk,
                        "company_name": d.get("company_name") or tk,
                        "exchange": d.get("exchange"),
                        "sector": d.get("sector"),
                        "shares_outstanding": _num(d.get("shares_outstanding")),
                        "market_cap": _num(d.get("market_cap")),
                    }
        snap_cols = _table_cols(ro, "financial_snapshot")
        if snap_cols:
            for r in ro.execute("SELECT ticker, market_cap FROM financial_snapshot"):
                tk = str(r["ticker"] or "").upper()
                mc = _num(r["market_cap"])
                if tk in meta_map and mc:
                    meta_map[tk]["market_cap"] = mc
    return meta_map


def _fetch_exchange_board(slug_board: tuple[str, str]) -> list[dict[str, Any]]:
    slug, board = slug_board
    resp = _ssi_get(f"https://iboard-query.ssi.com.vn/stock/exchange/{slug}?boardId=MAIN", timeout=10.0)
    if resp.status_code != 200:
        return []
    rows = (resp.json() or {}).get("data") or []
    out: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("stockType") or "").strip().lower() != "s":
            continue
        sym = str(row.get("stockSymbol") or "").strip().upper()
        if not sym:
            continue
        px = _num(row.get("matchedPrice")) or _num(row.get("priorClosePrice")) or _num(row.get("refPrice"))
        prior = _num(row.get("priorClosePrice")) or _num(row.get("refPrice"))
        chg_pct = _num(row.get("priceChangePercent"))
        if chg_pct is not None:
            chg_pct = chg_pct / 100.0
        elif px and prior and prior > 0:
            chg_pct = px / prior - 1.0

        buy_val = _num(row.get("buyForeignValue"))
        sell_val = _num(row.get("sellForeignValue"))
        out.append({
            "ticker": sym,
            "exchange": board,
            "company_name": str(row.get("companyNameVi") or row.get("companyNameEn") or sym).strip(),
            "close": px,
            "change_pct": chg_pct,
            "total_value": _num(row.get("nmTotalTradedValue")) or 0.0,
            "total_volume": _num(row.get("nmTotalTradedQty")) or 0.0,
            "buy_value": buy_val if buy_val is not None else 0.0,
            "sell_value": sell_val if sell_val is not None else 0.0,
            "buy_qty": _num(row.get("buyForeignQtty")) or 0.0,
            "sell_qty": _num(row.get("sellForeignQtty")) or 0.0,
            "room_remaining": _num(row.get("remainForeignQtty")),
            "has_foreign_fields": (buy_val is not None or sell_val is not None),
        })
    return out


def _fetch_all_ssi_exchanges() -> list[dict[str, Any]]:
    global _MARKET_CACHE
    now = time.monotonic()
    with _LOCK:
        if _MARKET_CACHE and (now - _MARKET_CACHE[0]) < _MARKET_TTL:
            return _MARKET_CACHE[1]

    rows: list[dict[str, Any]] = []
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            for chunk in pool.map(_fetch_exchange_board, [("hose", "HOSE"), ("hnx", "HNX"), ("upcom", "UPCOM")]):
                rows.extend(chunk)
    except Exception as exc:
        LOG.debug("SSI exchange foreign fetch failed: %s", exc)

    if rows:
        with _LOCK:
            _MARKET_CACHE = (now, rows)
    return rows


def build_market_foreign_intel(analysis_db: Path, store: Any) -> dict[str, Any]:
    """Build 3-exchange market-wide foreign flow, 12-sector breakdown & actionable screener presets."""
    catalog = _load_company_catalog(analysis_db)
    is_live_ssi = getattr(store, "source", "") == "SSI"

    items_raw: list[dict[str, Any]] = []
    source_label = "DEMO"
    if is_live_ssi:
        items_raw = _fetch_all_ssi_exchanges()
        if items_raw:
            source_label = "SSI_IBOARD_3_EXCHANGES"

    # Merge or fallback with active store quotes (works in offline DEMO tests and live FastConnect)
    store_quotes = {q["ticker"]: q for q in (store.latest("quote") if store else []) if q.get("exchange") != "DER"}
    if not items_raw:
        source_label = "SSI_STREAM" if is_live_ssi else "DEMO_STORE"
        for tk, q in store_quotes.items():
            buy_v = _num(q.get("foreign_buy_value"))
            sell_v = _num(q.get("foreign_sell_value"))
            items_raw.append({
                "ticker": tk,
                "exchange": q.get("exchange") or (catalog.get(tk) or {}).get("exchange") or "HOSE",
                "company_name": (catalog.get(tk) or {}).get("company_name") or tk,
                "close": _num(q.get("price")),
                "change_pct": _num(q.get("change_pct")),
                "total_value": _num(q.get("total_value")) or 0.0,
                "total_volume": _num(q.get("volume")) or 0.0,
                "buy_value": buy_v if buy_v is not None else 0.0,
                "sell_value": sell_v if sell_v is not None else 0.0,
                "buy_qty": 0.0,
                "sell_qty": 0.0,
                "room_remaining": _num(q.get("foreign_room_remaining")),
                "has_foreign_fields": (buy_v is not None or sell_v is not None),
            })

    enriched: list[dict[str, Any]] = []
    for r in items_raw:
        tk = r["ticker"]
        cmeta = catalog.get(tk) or {}
        # Prefer fresher live FastConnect foreign values if store has newer non-null quote
        sq = store_quotes.get(tk)
        buy_v = float(r["buy_value"])
        sell_v = float(r["sell_value"])
        room_rem = r.get("room_remaining")
        if sq and sq.get("foreign_as_of") and _num(sq.get("foreign_buy_value")) is not None and _num(sq.get("foreign_sell_value")) is not None:
            sq_b = float(sq["foreign_buy_value"])
            sq_s = float(sq["foreign_sell_value"])
            if (sq_b + sq_s) > (buy_v + sell_v):
                buy_v, sell_v = sq_b, sq_s
            if _num(sq.get("foreign_room_remaining")) is not None:
                room_rem = float(sq["foreign_room_remaining"])

        net_v = buy_v - sell_v
        tot_v = float(r.get("total_value") or 0.0)
        shares = cmeta.get("shares_outstanding")
        close_px = _num(r.get("close"))
        if room_rem is not None and shares and shares > 0:
            room_pct = max(0.0, float(room_rem) / float(shares))
        else:
            room_pct = None
        room_vnd = (float(room_rem) * close_px) if (room_rem is not None and room_rem > 0 and close_px) else None
        fg_share = ((buy_v + sell_v) / (2.0 * tot_v)) if tot_v > 0 and (buy_v > 0 or sell_v > 0) else None

        enriched.append({
            "ticker": tk,
            "company_name": cmeta.get("company_name") or r.get("company_name") or tk,
            "exchange": cmeta.get("exchange") or r.get("exchange") or "HOSE",
            "sector": cmeta.get("sector") or "Chưa phân ngành",
            "close": close_px,
            "change_pct": _num(r.get("change_pct")),
            "total_value": tot_v,
            "buy_value": buy_v,
            "sell_value": sell_v,
            "net_value": net_v,
            "foreign_share_pct": fg_share,
            "room_remaining": room_rem,
            "room_remaining_pct": room_pct,
            "room_remaining_vnd": room_vnd,
            "shares_outstanding": shares,
            "is_active_foreign": (buy_v > 0.0 or sell_v > 0.0),
        })

    active = [x for x in enriched if x["is_active_foreign"]]
    total_buy = sum(x["buy_value"] for x in active)
    total_sell = sum(x["sell_value"] for x in active)
    total_net = total_buy - total_sell
    market_val = sum(x["total_value"] for x in enriched)
    fg_part = ((total_buy + total_sell) / (2.0 * market_val)) if market_val > 0 else None

    ex_map: dict[str, dict[str, Any]] = {
        b: {"exchange": b, "buy_value": 0.0, "sell_value": 0.0, "net_value": 0.0, "active_count": 0, "net_buy_count": 0, "net_sell_count": 0}
        for b in ("HOSE", "HNX", "UPCOM")
    }
    sec_map: dict[str, dict[str, Any]] = {}
    for x in active:
        ex = x["exchange"] if x["exchange"] in ex_map else "HOSE"
        ex_map[ex]["buy_value"] += x["buy_value"]
        ex_map[ex]["sell_value"] += x["sell_value"]
        ex_map[ex]["net_value"] += x["net_value"]
        ex_map[ex]["active_count"] += 1
        if x["net_value"] > 0:
            ex_map[ex]["net_buy_count"] += 1
        elif x["net_value"] < 0:
            ex_map[ex]["net_sell_count"] += 1

        sec = x["sector"] or "Chưa phân ngành"
        sb = sec_map.setdefault(sec, {
            "sector": sec,
            "buy_value": 0.0,
            "sell_value": 0.0,
            "net_value": 0.0,
            "active_count": 0,
            "_items": [],
        })
        sb["buy_value"] += x["buy_value"]
        sb["sell_value"] += x["sell_value"]
        sb["net_value"] += x["net_value"]
        sb["active_count"] += 1
        sb["_items"].append(x)

    sectors_out: list[dict[str, Any]] = []
    for sb in sorted(sec_map.values(), key=lambda r: r["net_value"], reverse=True):
        s_items = sb.pop("_items")
        top_b = max(s_items, key=lambda r: r["net_value"])
        top_s = min(s_items, key=lambda r: r["net_value"])
        sb["top_buy_ticker"] = top_b["ticker"] if top_b["net_value"] > 0 else None
        sb["top_buy_net"] = top_b["net_value"] if top_b["net_value"] > 0 else None
        sb["top_sell_ticker"] = top_s["ticker"] if top_s["net_value"] < 0 else None
        sb["top_sell_net"] = top_s["net_value"] if top_s["net_value"] < 0 else None
        sectors_out.append(sb)

    strong_buy = sorted([x for x in active if x["net_value"] > 0], key=lambda r: r["net_value"], reverse=True)[:12]
    strong_sell = sorted([x for x in active if x["net_value"] < 0], key=lambda r: r["net_value"])[:12]

    absorb_min = 500_000_000.0 if len(enriched) > 50 else 0.0
    domestic_absorb = sorted(
        [
            x for x in active
            if x["net_value"] < -absorb_min and x["change_pct"] is not None and x["change_pct"] >= 0.0
        ],
        key=lambda r: abs(r["net_value"]),
        reverse=True,
    )[:12]

    scarce_room = sorted(
        [
            x for x in enriched
            if x["room_remaining"] is not None
            and x["room_remaining"] >= 0.0
            and x["room_remaining_pct"] is not None
            and x["room_remaining_pct"] < 0.02
            and (x["total_value"] >= 1_000_000_000.0 or len(enriched) <= 50)
        ],
        key=lambda r: r["room_remaining_pct"],
    )[:12]

    return {
        "source": source_label,
        "as_of": datetime.now(VN).isoformat(),
        "summary": {
            "total_buy_value": total_buy,
            "total_sell_value": total_sell,
            "total_net_value": total_net,
            "market_total_value": market_val,
            "foreign_participation_pct": fg_part,
            "universe_scanned": len(enriched),
            "active_foreign_stocks": len(active),
            "net_buy_count": sum(1 for x in active if x["net_value"] > 0),
            "net_sell_count": sum(1 for x in active if x["net_value"] < 0),
        },
        "by_exchange": list(ex_map.values()),
        "sectors": sectors_out,
        "presets": {
            "strong_buy": strong_buy,
            "strong_sell": strong_sell,
            "domestic_absorb": domestic_absorb,
            "scarce_room": scarce_room,
        },
    }


def _parse_ddmmyyyy(raw: Any) -> str | None:
    text = str(raw or "").strip()
    if len(text) == 10 and text[2] == "/" and text[5] == "/":
        return f"{text[6:10]}-{text[3:5]}-{text[0:2]}"
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    return None


def _normalize_stock_info_row(row: dict[str, Any]) -> dict[str, Any] | None:
    day = _parse_ddmmyyyy(row.get("tradingDate") or row.get("date") or row.get("as_of"))
    if not day:
        return None
    buy_val = _num(row.get("foreignBuyValTotal")) if "foreignBuyValTotal" in row else _num(row.get("buy_value"))
    sell_val = _num(row.get("foreignSellValTotal")) if "foreignSellValTotal" in row else _num(row.get("sell_value"))
    net_val = _num(row.get("netBuySellVal")) if "netBuySellVal" in row else _num(row.get("net_value"))
    if net_val is None and buy_val is not None and sell_val is not None:
        net_val = buy_val - sell_val

    buy_vol = _num(row.get("foreignBuyVolTotal")) if "foreignBuyVolTotal" in row else _num(row.get("buy_vol"))
    sell_vol = _num(row.get("foreignSellVolTotal")) if "foreignSellVolTotal" in row else _num(row.get("sell_vol"))
    net_vol = _num(row.get("netBuySellVol")) if "netBuySellVol" in row else _num(row.get("net_vol"))
    if net_vol is None and buy_vol is not None and sell_vol is not None:
        net_vol = buy_vol - sell_vol

    total_match_val = _num(row.get("totalMatchVal")) or 0.0
    total_deal_val = _num(row.get("totalDealVal")) or 0.0
    total_val = _num(row.get("total_value")) or (total_match_val + total_deal_val)

    return {
        "date": day,
        "close": _num(row.get("close")) or _num(row.get("price")),
        "volume": _num(row.get("volume")) or _num(row.get("totalMatchVol")) or 0.0,
        "total_value": total_val,
        "total_match_val": total_match_val,
        "total_deal_val": total_deal_val,
        "buy_value": buy_val,
        "sell_value": sell_val,
        "net_value": net_val,
        "buy_vol": buy_vol,
        "sell_vol": sell_vol,
        "net_vol": net_vol,
        "buy_vol_matched": _num(row.get("foreignBuyVolMatched")) or _num(row.get("buy_vol_matched")),
        "buy_vol_deal": _num(row.get("foreignBuyVolDeal")) or _num(row.get("buy_vol_deal")),
        "room_remaining": _num(row.get("foreignCurrentRoom")) if "foreignCurrentRoom" in row else _num(row.get("room_remaining")),
    }


def _fetch_ssi_stock_foreign_raw(ticker: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    sym = symbol(ticker)
    now = time.monotonic()
    with _LOCK:
        cached = _STOCK_CACHE.get(sym)
        if cached and (now - cached[0]) < _STOCK_TTL:
            return cached[1]

    end_dt = datetime.now(VN).date()
    start_dt = end_dt - timedelta(days=95)
    from_s = start_dt.strftime("%d/%m/%Y")
    to_s = end_dt.strftime("%d/%m/%Y")

    stock_rows: list[dict[str, Any]] = []
    ownership: dict[str, Any] = {}
    try:
        r_info = _ssi_get(
            f"https://iboard-api.ssi.com.vn/statistics/company/ssmi/stock-info"
            f"?symbol={sym}&fromDate={from_s}&toDate={to_s}&page=1&pageSize=65",
            timeout=10.0,
        )
        if r_info.status_code == 200:
            raw = (r_info.json() or {}).get("data") or []
            if isinstance(raw, list):
                stock_rows = raw
    except Exception as exc:
        LOG.debug("SSI stock-info fetch failed for %s: %s", sym, exc)

    try:
        r_own = _ssi_get(
            f"https://iboard-api.ssi.com.vn/statistics/company/ssmi/share-holder-summary?symbol={sym}&language=vn",
            timeout=8.0,
        )
        if r_own.status_code == 200:
            od = (r_own.json() or {}).get("data") or []
            if isinstance(od, list) and od and isinstance(od[0], dict):
                ownership = od[0]
            elif isinstance(od, dict):
                ownership = od
    except Exception as exc:
        LOG.debug("SSI share-holder-summary failed for %s: %s", sym, exc)

    res = (stock_rows, ownership)
    with _LOCK:
        _STOCK_CACHE[sym] = (now, res)
    return res


def analyze_stock_foreign_series(
    raw_rows: list[dict[str, Any]],
    ownership: dict[str, Any],
    meta: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic single-stock 60-session foreign behavior, divergence & room scarcity analysis."""
    normalized: dict[str, dict[str, Any]] = {}
    for raw in raw_rows:
        item = _normalize_stock_info_row(raw)
        if item:
            normalized[item["date"]] = item

    ordered = [normalized[d] for d in sorted(normalized)][-60:]
    cum_net = 0.0
    series: list[dict[str, Any]] = []
    for row in ordered:
        b_v = row["buy_value"]
        s_v = row["sell_value"]
        n_v = row["net_value"]
        if n_v is not None:
            cum_net += n_v
        tv = float(row.get("total_value") or 0.0)
        fg_share = ((b_v or 0.0) + (s_v or 0.0)) / (2.0 * tv) if (tv > 0 and (b_v or s_v)) else None
        series.append({
            **row,
            "cum_net_value": cum_net,
            "foreign_share_pct": fg_share,
        })

    def _window_stats(slice_rows: list[dict[str, Any]]) -> dict[str, Any]:
        active_r = [r for r in slice_rows if r.get("net_value") is not None]
        return {
            "sessions": len(slice_rows),
            "active_sessions": len(active_r),
            "buy_value": sum(r.get("buy_value") or 0.0 for r in active_r),
            "sell_value": sum(r.get("sell_value") or 0.0 for r in active_r),
            "net_value": sum(r.get("net_value") or 0.0 for r in active_r),
            "net_vol": sum(r.get("net_vol") or 0.0 for r in active_r),
            "buy_days": sum(1 for r in active_r if (r.get("net_value") or 0.0) > 0),
            "sell_days": sum(1 for r in active_r if (r.get("net_value") or 0.0) < 0),
        }

    w5 = _window_stats(series[-5:])
    w20 = _window_stats(series[-20:])
    w60 = _window_stats(series)

    # Consecutive BUY/SELL streak ending at most recent non-zero foreign session
    streak_dir = "FLAT"
    streak_days = 0
    streak_net = 0.0
    for r in reversed(series):
        nv = r.get("net_value")
        if nv is None or nv == 0:
            if streak_days == 0:
                continue
            break
        cur_dir = "BUY" if nv > 0 else "SELL"
        if streak_days == 0:
            streak_dir = cur_dir
        if cur_dir == streak_dir:
            streak_days += 1
            streak_net += float(nv)
        else:
            break
    if streak_dir == "BUY":
        streak_label = f"Mua ròng {streak_days} phiên liên tiếp"
    elif streak_dir == "SELL":
        streak_label = f"Bán ròng {streak_days} phiên liên tiếp"
    else:
        streak_label = "Chưa ghi nhận chuỗi mua/bán ròng"

    # Deal vs Matched split & Dominance over last 20 sessions
    last20 = series[-20:]
    matched_b_vol = sum(r.get("buy_vol_matched") or 0.0 for r in last20)
    deal_b_vol = sum(r.get("buy_vol_deal") or 0.0 for r in last20)
    denom_vol = max(matched_b_vol + deal_b_vol, sum(r.get("buy_vol") or 0.0 for r in last20))
    deal_share_pct = min(1.0, deal_b_vol / denom_vol) if denom_vol > 0 and deal_b_vol > 0 else 0.0
    tot_match_20 = sum(r.get("total_match_val") or 0.0 for r in last20)
    tot_deal_20 = sum(r.get("total_deal_val") or 0.0 for r in last20)
    is_deal_heavy = deal_share_pct >= 0.30
    deal_note = (
        f"Có tỷ trọng thỏa thuận ngoại cao ({deal_share_pct * 100:.1f}% KL mua 20P) — có thể phản ánh sang tay quỹ."
        if is_deal_heavy
        else "Dòng tiền ngoại chủ yếu đi qua khớp lệnh trên sàn, tác động trực tiếp cung–cầu."
    )

    tot_val_20 = sum(r.get("total_value") or 0.0 for r in last20)
    fg_gross_20 = w20["buy_value"] + w20["sell_value"]
    part_20d = (fg_gross_20 / (2.0 * tot_val_20)) if tot_val_20 > 0 else None
    if part_20d is None:
        dom_label = "Chưa đủ dữ liệu tỷ trọng"
    elif part_20d >= 0.20:
        dom_label = "Khối ngoại chi phối cao"
    elif part_20d >= 0.05:
        dom_label = "Khối ngoại tham gia vừa"
    else:
        dom_label = "Dòng tiền nội dẫn dắt"

    # 20-Session Price vs Foreign Divergence Classification (purely descriptive)
    px_rows = [r for r in last20 if (r.get("close") or 0.0) > 0]
    px_chg_20d = (px_rows[-1]["close"] / px_rows[0]["close"] - 1.0) if len(px_rows) >= 2 else None
    net_20d = float(w20["net_value"])
    meaningful_flow = abs(net_20d) >= max(2_000_000_000.0, 0.015 * tot_val_20) if tot_val_20 >= 1e9 else abs(net_20d) > 0.0

    if px_chg_20d is None or not meaningful_flow:
        div_code = "NEUTRAL"
        div_title = "Cân bằng / Chưa rõ phân kỳ"
        div_desc = "Dòng tiền khối ngoại 20 phiên qua tương đối cân bằng hoặc quy mô còn nhỏ so với thanh khoản mã."
    elif net_20d > 0 and px_chg_20d >= -0.01:
        div_code = "ALIGNED_UP"
        div_title = "Đồng thuận tích cực (Ngoại mua + Giá giữ/tăng)"
        div_desc = f"Khối ngoại mua ròng trong 20 phiên đi kèm diễn biến giá +{px_chg_20d * 100:.1f}%."
    elif net_20d > 0 and px_chg_20d < -0.01:
        div_code = "FOREIGN_ACCUM_DIP"
        div_title = "Ngoại gom ngược chiều giảm"
        div_desc = f"Giá điều chỉnh {px_chg_20d * 100:.1f}% trong 20 phiên nhưng khối ngoại duy trì mua ròng tích lũy."
    elif net_20d < 0 and px_chg_20d >= -0.01:
        div_code = "DOMESTIC_ABSORB"
        div_title = "Nội hấp thụ tốt (Phân kỳ dương)"
        div_desc = f"Khối ngoại bán ròng trong 20 phiên nhưng lực cầu nội hấp thụ tốt giúp giá giữ/tăng ({px_chg_20d * 100:+.1f}%)."
    else:
        div_code = "ALIGNED_DOWN"
        div_title = "Áp lực bán ròng đồng thuận"
        div_desc = f"Khối ngoại bán ròng 20 phiên đi kèm xu hướng giá điều chỉnh ({px_chg_20d * 100:.1f}%)."

    # Ownership & Room Scarcity
    fg_pct = _num(ownership.get("foreignerPercentage"))
    fg_vol = _num(ownership.get("foreignerVolume"))
    state_pct = _num(ownership.get("statePercentage"))
    other_pct = _num(ownership.get("otherPercentage"))
    pub_date = ownership.get("publicDate")

    room_series = [r["room_remaining"] for r in series if r.get("room_remaining") is not None]
    latest_room = room_series[-1] if room_series else _num(meta.get("room_remaining"))
    room_20_ago = next((r["room_remaining"] for r in last20 if r.get("room_remaining") is not None), None)
    room_delta_20 = (latest_room - room_20_ago) if (latest_room is not None and room_20_ago is not None) else None

    latest_close = px_rows[-1]["close"] if px_rows else _num(meta.get("close"))
    shares_out = _num(meta.get("shares_outstanding"))
    room_vnd = (latest_room * latest_close) if (latest_room is not None and latest_room > 0 and latest_close) else None
    room_pct = max(0.0, latest_room / shares_out) if (latest_room is not None and shares_out and shares_out > 0) else None

    days_to_fill = None
    if latest_room is not None and latest_room > 0 and w20["active_sessions"] > 0:
        avg_daily_net_vol = w20["net_vol"] / w20["active_sessions"]
        if avg_daily_net_vol > 0:
            days_to_fill = round(latest_room / avg_daily_net_vol, 1)

    if latest_room is not None and latest_room <= 0:
        scarcity_label = "Đã kín room ngoại (0 CP)"
    elif room_pct is not None and room_pct < 0.01:
        scarcity_label = f"Rất khan hiếm room (<1%: còn {room_pct * 100:.2f}%)"
    elif room_pct is not None and room_pct < 0.05:
        scarcity_label = f"Room trung bình (còn {room_pct * 100:.2f}%)"
    elif room_pct is not None:
        scarcity_label = f"Room còn mở rộng ({room_pct * 100:.1f}%)"
    else:
        scarcity_label = "Chưa có dữ liệu giới hạn room"

    return {
        "ticker": meta["ticker"],
        "company_name": meta.get("company_name") or meta["ticker"],
        "exchange": meta.get("exchange"),
        "sector": meta.get("sector"),
        "latest_close": latest_close,
        "sessions_loaded": len(series),
        "has_foreign_data": any(r.get("net_value") is not None and (r.get("buy_value") or r.get("sell_value")) for r in series),
        "windows": {"d5": w5, "d20": w20, "d60": w60},
        "streak": {
            "direction": streak_dir,
            "days": streak_days,
            "cumulative_net_value": streak_net,
            "label": streak_label,
        },
        "deal_analysis": {
            "matched_buy_vol": matched_b_vol,
            "deal_buy_vol": deal_b_vol,
            "deal_share_pct": deal_share_pct,
            "total_match_val_20d": tot_match_20,
            "total_deal_val_20d": tot_deal_20,
            "is_deal_heavy": is_deal_heavy,
            "note": deal_note,
        },
        "dominance": {
            "participation_20d_pct": part_20d,
            "label": dom_label,
        },
        "divergence_20d": {
            "code": div_code,
            "title": div_title,
            "description": div_desc,
            "price_change_20d_pct": px_chg_20d,
            "net_20d_value": net_20d,
        },
        "ownership_room": {
            "foreigner_pct": fg_pct,
            "foreigner_vol": fg_vol,
            "state_pct": state_pct,
            "other_pct": other_pct,
            "public_date": pub_date,
            "room_remaining_shares": latest_room,
            "room_remaining_vnd": room_vnd,
            "room_remaining_pct": room_pct,
            "room_change_20d_shares": room_delta_20,
            "days_to_fill_room": days_to_fill,
            "scarcity_label": scarcity_label,
        },
        "series": series,
    }


def build_stock_foreign_intel(analysis_db: Path, store: Any, ticker: str) -> dict[str, Any]:
    """Assemble 60-session SSI foreign intelligence payload for one VN stock."""
    sym = symbol(ticker)
    catalog = _load_company_catalog(analysis_db)
    meta = dict(catalog.get(sym) or {"ticker": sym, "company_name": sym, "exchange": None, "sector": None, "shares_outstanding": None})
    is_live_ssi = getattr(store, "source", "") == "SSI"

    raw_rows: list[dict[str, Any]] = []
    ownership: dict[str, Any] = {}
    if is_live_ssi:
        raw_rows, ownership = _fetch_ssi_stock_foreign_raw(sym)

    # Merge active quote snapshot from store if newer or in offline DEMO mode
    store_quotes = store.latest("quote", sym) if store else []
    if store_quotes:
        q = store_quotes[0]
        if _num(q.get("price")):
            meta["close"] = float(q["price"])
        if _num(q.get("foreign_room_remaining")) is not None:
            meta["room_remaining"] = float(q["foreign_room_remaining"])
        if not raw_rows and _num(q.get("foreign_buy_value")) is not None and _num(q.get("foreign_sell_value")) is not None:
            raw_rows.append({
                "date": str(q.get("foreign_as_of") or q.get("price_as_of") or datetime.now(VN).date().isoformat())[:10],
                "close": _num(q.get("price")),
                "volume": _num(q.get("volume")) or 0.0,
                "total_value": _num(q.get("total_value")) or 0.0,
                "buy_value": float(q["foreign_buy_value"]),
                "sell_value": float(q["foreign_sell_value"]),
                "room_remaining": _num(q.get("foreign_room_remaining")),
            })
        elif raw_rows and _num(q.get("foreign_buy_value")) is not None and _num(q.get("foreign_sell_value")) is not None:
            q_day = str(q.get("foreign_as_of") or "")[:10]
            existing_days = {_parse_ddmmyyyy(r.get("tradingDate") or r.get("date")) for r in raw_rows}
            if q_day and q_day not in existing_days:
                raw_rows.append({
                    "date": q_day,
                    "close": _num(q.get("price")),
                    "volume": _num(q.get("volume")) or 0.0,
                    "total_value": _num(q.get("total_value")) or 0.0,
                    "buy_value": float(q["foreign_buy_value"]),
                    "sell_value": float(q["foreign_sell_value"]),
                    "room_remaining": _num(q.get("foreign_room_remaining")),
                })

    return analyze_stock_foreign_series(raw_rows, ownership, meta)
