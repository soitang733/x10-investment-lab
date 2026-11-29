"""Quantitative liquidity intelligence, execution cost planning & market microstructure analysis.

Strictly uses local X10 SQLite analysis data, active SSI FastConnect quotes, and official SSI iBoard
(`https://iboard-query.ssi.com.vn`) when running in live SSI mode. No third-party sources.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
import logging
import math
from pathlib import Path
import sqlite3
from statistics import median, pstdev
import threading
import time
from typing import Any
from urllib.parse import urlparse

import requests

from x10web.analytics import order_book
from x10web.store import VN, symbol

LOG = logging.getLogger("x10web.liquidity_intel")

ALLOWED_SSI_QUERY_HOSTS = frozenset({"iboard-query.ssi.com.vn"})
_IBOARD_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Origin": "https://iboard.ssi.com.vn",
    "Referer": "https://iboard.ssi.com.vn/",
}
_CACHE_LOCK = threading.Lock()
_IBOARD_CACHE: dict[str, tuple[float, dict[str, Any] | None]] = {}
_CACHE_TTL_SECONDS = 20.0


def _num(val: Any) -> float | None:
    if val is None or isinstance(val, bool) or val == "":
        return None
    try:
        out = float(val)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def _ssi_iboard_get(url: str, *, timeout: float = 5.0) -> requests.Response:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_SSI_QUERY_HOSTS:
        raise ValueError(f"Blocked non-SSI host in liquidity_intel: {url}")
    return requests.get(url, headers=_IBOARD_HEADERS, timeout=timeout)


def _extract_levels(raw: dict[str, Any], side: str) -> list[dict[str, float]]:
    px_prefix = "best{}Bid" if side == "BUY" else "best{}Offer"
    vol_prefix = "best{}BidVol" if side == "BUY" else "best{}OfferVol"
    out: list[dict[str, float]] = []
    for lvl in (1, 2, 3):
        px = _num(raw.get(px_prefix.format(lvl)))
        qty = _num(raw.get(vol_prefix.format(lvl)))
        if px and px > 0 and qty and qty > 0:
            out.append({"price": px, "quantity": qty})
    return out


def _format_ssi_trading_date(raw_date: Any) -> str | None:
    text = str(raw_date or "").strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}T14:45:00+07:00"
    return None


def fetch_ssi_iboard_quote(ticker: str) -> dict[str, Any] | None:
    """Fetch 3-level order book & intraday foreign/session stats strictly from SSI iBoard (20s cache)."""
    sym = symbol(ticker)
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _IBOARD_CACHE.get(sym)
        if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
            return cached[1]

    parsed_quote: dict[str, Any] | None = None
    try:
        resp = _ssi_iboard_get(f"https://iboard-query.ssi.com.vn/stock/{sym}", timeout=5.0)
        if resp.status_code == 200:
            raw = (resp.json() or {}).get("data") or {}
            if isinstance(raw, dict) and raw:
                parsed_quote = {
                    "ticker": sym,
                    "source": "SSI_IBOARD",
                    "as_of": _format_ssi_trading_date(raw.get("tradingDate")) or datetime.now(VN).isoformat(),
                    "matched_price": _num(raw.get("matchedPrice")) or _num(raw.get("priorClosePrice")) or _num(raw.get("refPrice")),
                    "avg_price": _num(raw.get("avgPrice")),
                    "ref_price": _num(raw.get("refPrice")),
                    "prior_close": _num(raw.get("priorClosePrice")),
                    "ceiling": _num(raw.get("ceiling")),
                    "floor": _num(raw.get("floor")),
                    "highest": _num(raw.get("highest")),
                    "lowest": _num(raw.get("lowest")),
                    "total_volume": _num(raw.get("nmTotalTradedQty")),
                    "total_value": _num(raw.get("nmTotalTradedValue")),
                    "trading_status": str(raw.get("tradingStatus") or "").strip() or None,
                    "bids": _extract_levels(raw, "BUY"),
                    "asks": _extract_levels(raw, "SELL"),
                    "foreign": {
                        "buy_qty": _num(raw.get("buyForeignQtty")),
                        "buy_value": _num(raw.get("buyForeignValue")),
                        "sell_qty": _num(raw.get("sellForeignQtty")),
                        "sell_value": _num(raw.get("sellForeignValue")),
                        "remaining_room": _num(raw.get("remainForeignQtty")),
                    },
                }
    except Exception as exc:
        LOG.debug("SSI iBoard quote fallback failed for %s: %s", sym, exc)

    with _CACHE_LOCK:
        _IBOARD_CACHE[sym] = (now, parsed_quote)
    return parsed_quote


def _enrich_levels(levels_list: list[dict[str, float]]) -> list[dict[str, float]]:
    cum_qty = 0.0
    cum_val = 0.0
    enriched: list[dict[str, float]] = []
    for row in levels_list:
        px = float(row["price"])
        qty = float(row["quantity"])
        notional = px * qty
        cum_qty += qty
        cum_val += notional
        enriched.append({
            "price": px,
            "quantity": qty,
            "notional_vnd": notional,
            "cum_quantity": cum_qty,
            "cum_notional_vnd": cum_val,
        })
    return enriched


def compute_volume_profile(bars: list[dict[str, Any]], *, bins: int = 12) -> dict[str, Any]:
    """Build price-by-volume profile over recent sessions and identify POC + 70% Value Area."""
    valid = [
        b for b in bars
        if (_num(b.get("close")) or 0.0) > 0 and (_num(b.get("volume")) or 0.0) > 0
    ]
    if not valid:
        return {"status": "UNAVAILABLE", "bins": [], "poc_price": None, "val_price": None, "vah_price": None, "total_value": 0.0}

    lows = [float(_num(b.get("low")) or b["close"]) for b in valid]
    highs = [float(_num(b.get("high")) or b["close"]) for b in valid]
    lo, hi = min(lows), max(highs)
    if hi <= lo:
        hi = lo * 1.02 if lo > 0 else 1.0
    n_bins = max(4, min(20, int(bins)))
    step = (hi - lo) / n_bins

    buckets = [
        {
            "bin_index": i,
            "price_low": round(lo + i * step, 2),
            "price_high": round(lo + (i + 1) * step, 2),
            "price_mid": round(lo + (i + 0.5) * step, 2),
            "volume": 0.0,
            "trading_value": 0.0,
            "up_value": 0.0,
            "down_value": 0.0,
        }
        for i in range(n_bins)
    ]

    total_val = 0.0
    for b in valid:
        b_lo = float(_num(b.get("low")) or b["close"])
        b_hi = float(_num(b.get("high")) or b["close"])
        b_open = float(_num(b.get("open")) or b["close"])
        b_close = float(b["close"])
        b_vol = float(b["volume"])
        b_val = float(_num(b.get("trading_value")) or (b_close * b_vol))
        if b_val <= 0:
            continue
        total_val += b_val
        is_up = b_close >= b_open

        if b_hi <= b_lo:
            idx = min(n_bins - 1, max(0, int((b_close - lo) / step)))
            buckets[idx]["volume"] += b_vol
            buckets[idx]["trading_value"] += b_val
            buckets[idx]["up_value" if is_up else "down_value"] += b_val
        else:
            start_i = min(n_bins - 1, max(0, int((b_lo - lo) / step)))
            end_i = min(n_bins - 1, max(0, int((b_hi - lo) / step)))
            span = b_hi - b_lo
            weights: list[tuple[int, float]] = []
            for idx in range(start_i, end_i + 1):
                ov_lo = max(b_lo, lo + idx * step)
                ov_hi = min(b_hi, lo + (idx + 1) * step)
                w = max(0.0, ov_hi - ov_lo) / span
                if w > 0:
                    weights.append((idx, w))
            w_sum = sum(w for _, w in weights) or 1.0
            for idx, w in weights:
                frac = w / w_sum
                buckets[idx]["volume"] += b_vol * frac
                buckets[idx]["trading_value"] += b_val * frac
                buckets[idx]["up_value" if is_up else "down_value"] += b_val * frac

    poc_idx = max(range(n_bins), key=lambda i: buckets[i]["trading_value"])
    poc_price = buckets[poc_idx]["price_mid"]

    # Expand Value Area around POC until >= 70% of total traded value is captured
    va_set = {poc_idx}
    va_val = buckets[poc_idx]["trading_value"]
    left, right = poc_idx - 1, poc_idx + 1
    target_va = total_val * 0.70
    while va_val < target_va and (left >= 0 or right < n_bins):
        lv = buckets[left]["trading_value"] if left >= 0 else -1.0
        rv = buckets[right]["trading_value"] if right < n_bins else -1.0
        if rv > lv and right < n_bins:
            va_set.add(right)
            va_val += rv
            right += 1
        elif left >= 0:
            va_set.add(left)
            va_val += lv
            left -= 1
        else:
            break

    val_price = buckets[min(va_set)]["price_low"]
    vah_price = buckets[max(va_set)]["price_high"]
    latest_close = float(valid[-1]["close"])
    close_vs_poc_pct = (latest_close / poc_price - 1.0) if poc_price > 0 else None

    for idx, b in enumerate(buckets):
        b["is_poc"] = idx == poc_idx
        b["in_value_area"] = idx in va_set
        b["share_pct"] = (b["trading_value"] / total_val) if total_val > 0 else 0.0

    return {
        "status": "OK",
        "sessions_used": len(valid),
        "price_low": round(lo, 2),
        "price_high": round(hi, 2),
        "poc_price": poc_price,
        "val_price": val_price,
        "vah_price": vah_price,
        "latest_close": latest_close,
        "close_vs_poc_pct": close_vs_poc_pct,
        "total_value": total_val,
        "bins": buckets,
    }


def _score_band(value: float, anchors: list[tuple[float, float]]) -> float:
    """Piecewise-linear interpolation on monotonically increasing x anchors -> [0, 100]."""
    if value <= anchors[0][0]:
        return float(anchors[0][1])
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if value <= x1:
            t = (value - x0) / (x1 - x0) if x1 != x0 else 0.0
            return float(y0 + t * (y1 - y0))
    return float(anchors[-1][1])


def compute_liquidity_score(
    *,
    adv20_value: float | None,
    active_sessions_60: int,
    total_sessions_60: int,
    amihud_pct_per_bn: float | None,
    relative_spread: float | None,
    proxy_spread: float | None,
    turnover_pct: float | None,
    depth_vnd: float,
) -> dict[str, Any]:
    """Compute transparent 5-pillar liquidity score (0-100), grade, safe order size & risk flags."""
    adv = float(adv20_value or 0.0)
    adv_score = _score_band(
        adv / 1e9 if adv > 0 else 0.0,
        [(0.0, 5.0), (0.5, 22.0), (2.0, 46.0), (10.0, 68.0), (50.0, 86.0), (200.0, 100.0)],
    )

    continuity_ratio = (active_sessions_60 / total_sessions_60) if total_sessions_60 > 0 else 0.0
    continuity_score = _score_band(
        continuity_ratio,
        [(0.0, 0.0), (0.5, 25.0), (0.85, 65.0), (0.97, 92.0), (1.0, 100.0)],
    )

    if amihud_pct_per_bn is not None and amihud_pct_per_bn >= 0:
        impact_score = _score_band(
            amihud_pct_per_bn,
            [(0.0, 100.0), (0.05, 92.0), (0.3, 75.0), (1.5, 50.0), (5.0, 25.0), (20.0, 5.0)],
        )
    else:
        impact_score = 35.0 if adv > 0 else 10.0

    eff_spread = relative_spread if relative_spread is not None else proxy_spread
    if eff_spread is not None and eff_spread >= 0:
        spread_score = _score_band(
            eff_spread,
            [(0.0005, 100.0), (0.002, 85.0), (0.005, 65.0), (0.012, 35.0), (0.03, 10.0)],
        )
    else:
        spread_score = 35.0

    t_pct = float(turnover_pct or 0.0)
    t_sub = _score_band(t_pct, [(0.0, 10.0), (0.05, 35.0), (0.2, 62.0), (0.8, 86.0), (2.0, 100.0)])
    d_sub = _score_band(depth_vnd / 1e9 if depth_vnd > 0 else 0.0, [(0.0, 25.0), (0.5, 55.0), (3.0, 82.0), (15.0, 100.0)])
    turnover_score = (0.65 * t_sub + 0.35 * d_sub) if depth_vnd > 0 else t_sub

    overall = round(
        0.35 * adv_score
        + 0.20 * continuity_score
        + 0.20 * impact_score
        + 0.15 * spread_score
        + 0.10 * turnover_score,
        1,
    )

    if overall >= 85:
        grade, tier_label = "A+", "Thanh khoản tổ chức xuất sắc"
    elif overall >= 72:
        grade, tier_label = "A", "Thanh khoản dồi dào, trượt giá rất thấp"
    elif overall >= 55:
        grade, tier_label = "B", "Thanh khoản khá, phù hợp quy mô vừa"
    elif overall >= 38:
        grade, tier_label = "C", "Thanh khoản trung bình — cần chia nhỏ lệnh"
    else:
        grade, tier_label = "D", "Thanh khoản mỏng — rủi ro trượt giá cao"

    flags: list[dict[str, str]] = []
    if adv < 2e9:
        flags.append({"level": "high", "code": "LOW_ADV", "text": "GTGD TB20 dưới 2 tỷ/phiên (chưa đạt ngưỡng thanh khoản bộ lọc X10)"})
    if total_sessions_60 > 0 and active_sessions_60 < total_sessions_60 * 0.9:
        zero_days = total_sessions_60 - active_sessions_60
        flags.append({"level": "high", "code": "ILLIQUID_DAYS", "text": f"Có {zero_days}/{total_sessions_60} phiên mất thanh khoản gần đây"})
    if relative_spread is not None and relative_spread > 0.005:
        flags.append({"level": "medium", "code": "WIDE_SPREAD", "text": f"Chênh lệch mua-bán rộng ({relative_spread * 100:.2f}%), vào lệnh thẳng dễ mất biên giá"})
    if amihud_pct_per_bn is not None and amihud_pct_per_bn > 2.0:
        flags.append({"level": "medium", "code": "HIGH_IMPACT", "text": f"Độ nhạy giá cao (~{amihud_pct_per_bn:.2f}% biến động cho mỗi 1 tỷ giao dịch)"})
    if depth_vnd > 0 and depth_vnd < 300e6:
        flags.append({"level": "medium", "code": "THIN_BOOK", "text": "Tổng giá trị chờ khớp 3 bước giá dưới 300 triệu VND"})

    safe_5 = round(adv * 0.05, 0) if adv > 0 else 0.0
    safe_10 = round(adv * 0.10, 0) if adv > 0 else 0.0

    summary = (
        f"Lệnh vào/ra trong 1 phiên ít trượt giá khuyến nghị không vượt {safe_5 / 1e9:.2f} tỷ (5% ADV20) "
        f"đến {safe_10 / 1e9:.2f} tỷ (10% ADV20)."
        if adv > 0
        else "Chưa có GTGD trung bình 20 phiên để ước tính ngưỡng lệnh an toàn."
    )

    return {
        "overall": overall,
        "grade": grade,
        "headline": tier_label,
        "summary": summary,
        "max_safe_order_5pct": safe_5,
        "max_safe_order_10pct": safe_10,
        "pillars": [
            {"key": "adv", "label": "Quy mô dòng tiền (ADV20)", "weight": 0.35, "score": round(adv_score, 1)},
            {"key": "continuity", "label": "Độ đều đặn khớp lệnh", "weight": 0.20, "score": round(continuity_score, 1)},
            {"key": "impact", "label": "Sức chịu đựng lệnh (Amihud)", "weight": 0.20, "score": round(impact_score, 1)},
            {"key": "spread", "label": "Độ khít bước giá (Spread)", "weight": 0.15, "score": round(spread_score, 1)},
            {"key": "turnover", "label": "Vòng quay & Độ sâu sổ lệnh", "weight": 0.10, "score": round(turnover_score, 1)},
        ],
        "risk_flags": flags,
    }


def compute_execution_plan(
    *,
    book: dict[str, Any],
    ref_price: float | None,
    adv20_value: float | None,
    adv20_volume: float | None,
    daily_vol_20d: float | None,
    capital: float,
    side: str = "BUY",
    participation: float = 0.10,
    fee_rate: float = 0.0015,
    sell_tax_rate: float = 0.001,
) -> dict[str, Any]:
    """Estimate both 3-level instant book fill AND multi-session ADV execution schedule."""
    clean_side = "SELL" if str(side).upper() == "SELL" else "BUY"
    budget = max(100_000.0, float(capital))
    part = min(0.50, max(0.01, float(participation)))
    lot = 100

    levels_raw = (book.get("asks") if clean_side == "BUY" else book.get("bids")) or []
    midpoint = _num(book.get("midpoint")) or _num(ref_price)
    top_px = (_num(levels_raw[0]["price"]) if levels_raw else None) or midpoint or 0.0

    # Layer 1: Walk visible 3-level opposing order book in 100-share VN lots
    target_shares = int(math.floor(budget / top_px / lot) * lot) if top_px > 0 else 0
    remaining = target_shares
    gross = 0.0
    fills: list[dict[str, Any]] = []
    opposing_depth_qty = sum(float(r.get("quantity") or 0.0) for r in levels_raw)
    opposing_depth_vnd = sum(float(r.get("price") or 0.0) * float(r.get("quantity") or 0.0) for r in levels_raw)

    for lvl in levels_raw:
        px = float(lvl["price"])
        avail_lots = int(math.floor(float(lvl["quantity"]) / lot) * lot)
        take = min(remaining, avail_lots)
        if take > 0:
            fills.append({"price": px, "quantity": take, "value": px * take})
            gross += px * take
            remaining -= take
        if remaining <= 0:
            break

    filled_shares = target_shares - remaining
    vwap = (gross / filled_shares) if filled_shares > 0 else None
    slippage_frac = None
    if vwap is not None and midpoint and midpoint > 0:
        slippage_frac = (vwap / midpoint - 1.0) * (1.0 if clean_side == "BUY" else -1.0)
        slippage_frac = max(0.0, slippage_frac)

    slippage_bps = round(slippage_frac * 10_000.0, 1) if slippage_frac is not None else None
    slippage_vnd = round(gross * slippage_frac, 0) if slippage_frac is not None else None
    fee_vnd = round((gross if gross > 0 else budget) * fee_rate, 0)
    tax_vnd = round((gross if gross > 0 else budget) * sell_tax_rate, 0) if clean_side == "SELL" else 0.0

    if not levels_raw or target_shares <= 0:
        book_status = "NO_BOOK"
    elif remaining == 0:
        book_status = "FULL_IN_BOOK"
    elif filled_shares > 0:
        book_status = "PARTIAL_IN_BOOK"
    else:
        book_status = "NO_FILL"

    # Layer 2: Multi-session ADV & square-root market impact model
    adv_v = float(adv20_value or 0.0)
    pct_of_adv = (budget / adv_v) if adv_v > 0 else None
    days_5 = (budget / (adv_v * 0.05)) if adv_v > 0 else None
    days_10 = (budget / (adv_v * 0.10)) if adv_v > 0 else None
    days_20 = (budget / (adv_v * 0.20)) if adv_v > 0 else None
    days_sel = (budget / (adv_v * part)) if adv_v > 0 else None

    vol_20d = float(daily_vol_20d) if (daily_vol_20d is not None and daily_vol_20d > 0) else 0.02
    rel_spread = _num(book.get("relative_spread")) or 0.0025
    half_spread_vnd = round(budget * (rel_spread * 0.5), 0)

    if adv_v > 0:
        q_ratio = min(5.0, budget / adv_v)
        # Almgren-style square-root impact heuristic scaled by daily volatility
        impact_frac = 0.5 * vol_20d * math.sqrt(q_ratio)
        impact_bps = round(impact_frac * 10_000.0, 1)
        impact_vnd = round(budget * impact_frac, 0)
    else:
        impact_bps = None
        impact_vnd = None

    est_slippage_for_total = slippage_vnd if (book_status == "FULL_IN_BOOK" and slippage_vnd is not None) else (impact_vnd or half_spread_vnd)
    total_cost_vnd = round(fee_vnd + tax_vnd + (est_slippage_for_total or 0.0), 0)
    total_cost_bps = round((total_cost_vnd / budget) * 10_000.0, 1) if budget > 0 else None

    recommended_sessions = max(1, int(math.ceil(days_sel))) if days_sel is not None else 1
    per_session_budget = budget / recommended_sessions
    slices_per_session = 1 if per_session_budget < 200e6 else (2 if per_session_budget < 800e6 else (4 if per_session_budget < 3e9 else 6))
    vnd_per_slice = per_session_budget / slices_per_session
    shares_per_slice = int(max(lot, math.floor(vnd_per_slice / top_px / lot) * lot)) if top_px > 0 else 0

    if adv_v <= 0:
        guidance = "Chưa có dữ liệu ADV 20 phiên để lập lịch giải ngân."
    elif (pct_of_adv or 0.0) <= 0.03 and book_status == "FULL_IN_BOOK":
        guidance = f"Quy mô lệnh nhỏ ({pct_of_adv * 100:.2f}% ADV20) và khớp trọn trong 3 bước giá hiện tại; có thể đi {slices_per_session} lệnh LO quanh giá thị trường."
    elif recommended_sessions <= 1:
        guidance = f"Nên chia thành {slices_per_session} lệnh LO trong 1 phiên (~{vnd_per_slice / 1e6:.0f} triệu/lần, tránh quét MP hết 3 bước giá để hạn chế trượt giá)."
    else:
        guidance = (
            f"Quy mô lớn ({pct_of_adv * 100:.1f}% ADV20): nên rải đều tối thiểu {recommended_sessions} phiên "
            f"(mức tham gia {part * 100:.0f}% ADV/phiên, mỗi phiên ~{slices_per_session} đợt LO ~{vnd_per_slice / 1e6:.0f} triệu)."
        )

    return {
        "side": clean_side,
        "capital": budget,
        "participation": part,
        "ref_price": top_px if top_px > 0 else None,
        "midpoint": midpoint,
        "instant_book": {
            "status": book_status,
            "target_shares": target_shares,
            "filled_shares": filled_shares,
            "unfilled_shares": remaining,
            "fill_ratio": (filled_shares / target_shares) if target_shares > 0 else 0.0,
            "opposing_depth_shares": opposing_depth_qty,
            "opposing_depth_vnd": opposing_depth_vnd,
            "vwap": round(vwap, 2) if vwap is not None else None,
            "slippage_bps": slippage_bps,
            "slippage_vnd": slippage_vnd,
            "fills": fills,
        },
        "adv_plan": {
            "pct_of_adv20": pct_of_adv,
            "days_at_5pct": round(days_5, 2) if days_5 is not None else None,
            "days_at_10pct": round(days_10, 2) if days_10 is not None else None,
            "days_at_20pct": round(days_20, 2) if days_20 is not None else None,
            "days_at_selected": round(days_sel, 2) if days_sel is not None else None,
            "recommended_sessions": recommended_sessions,
            "slices_per_session": slices_per_session,
            "shares_per_slice": shares_per_slice,
            "vnd_per_slice": round(vnd_per_slice, 0),
            "guidance": guidance,
        },
        "costs": {
            "fee_vnd": fee_vnd,
            "tax_vnd": tax_vnd,
            "half_spread_vnd": half_spread_vnd,
            "impact_bps": impact_bps,
            "impact_vnd": impact_vnd,
            "total_cost_vnd": total_cost_vnd,
            "total_cost_bps": total_cost_bps,
        },
    }


def _classify_flow_regime(value_ratio: float | None, vol_ratio: float | None) -> str:
    ratio = value_ratio if value_ratio is not None else vol_ratio
    if ratio is None:
        return "Chưa đủ dữ liệu"
    if ratio >= 1.50:
        return "Bùng nổ dòng tiền"
    if ratio >= 1.15:
        return "Dòng tiền gia tăng"
    if ratio >= 0.80:
        return "Ổn định quanh TB20"
    if ratio >= 0.50:
        return "Thanh khoản suy giảm"
    return "Cạn kiệt thanh khoản"


def _table_cols(conn: sqlite3.Connection, table: str) -> set[str]:
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    if not exists:
        return set()
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def build_liquidity_intel(
    analysis_db: Path,
    signals_db: Path,
    store: Any,
    ticker: str,
    *,
    capital: float = 500_000_000.0,
    side: str = "BUY",
    participation: float = 0.10,
) -> dict[str, Any]:
    """Assemble full SSI-backed Liquidity Intelligence payload for any VN stock."""
    sym = symbol(ticker)

    # 1. Load 65 recent daily bars + company profile from stocks_analysis.sqlite
    bars: list[dict[str, Any]] = []
    comp_meta: dict[str, Any] = {"ticker": sym, "company_name": sym, "exchange": None, "sector": None, "shares_outstanding": None, "market_cap": None, "free_float_ratio": None}
    if analysis_db.exists():
        with closing(sqlite3.connect(f"file:{analysis_db.as_posix()}?mode=ro", uri=True)) as ro:
            ro.row_factory = sqlite3.Row
            comp_cols = _table_cols(ro, "companies")
            snap_cols = _table_cols(ro, "financial_snapshot")
            if comp_cols:
                row_c = ro.execute("SELECT * FROM companies WHERE ticker = ?", (sym,)).fetchone()
                if row_c:
                    comp_meta.update(dict(row_c))
            if snap_cols:
                row_s = ro.execute("SELECT * FROM financial_snapshot WHERE ticker = ?", (sym,)).fetchone()
                if row_s:
                    rs = dict(row_s)
                    if _num(rs.get("market_cap")):
                        comp_meta["market_cap"] = rs["market_cap"]
                    if _num(rs.get("free_float_ratio")):
                        comp_meta["free_float_ratio"] = rs["free_float_ratio"]

            px_cols = _table_cols(ro, "price_daily")
            if px_cols:
                val_parts = [c for c in ("trading_value", "estimated_trading_value") if c in px_cols]
                val_expr = f"COALESCE({', '.join(val_parts)}, close * volume)" if val_parts else "(close * volume)"
                adj_expr = "adjusted_close" if "adjusted_close" in px_cols else "close AS adjusted_close"
                r1d_expr = "return_1d" if "return_1d" in px_cols else "NULL AS return_1d"
                rpv_expr = "return_prev_session" if "return_prev_session" in px_cols else "NULL AS return_prev_session"
                ready_clause = "AND analysis_ready = 1" if "analysis_ready" in px_cols else ""
                rows = ro.execute(
                    f"""
                    SELECT substr(date, 1, 10) AS date, open, high, low, close, {adj_expr},
                           volume, {val_expr} AS trading_value, {r1d_expr}, {rpv_expr}
                    FROM price_daily
                    WHERE ticker = ? {ready_clause}
                    ORDER BY date DESC
                    LIMIT 65
                    """,
                    (sym,),
                ).fetchall()
                bars = [dict(r) for r in reversed(rows)]

    # 2. Load peer & market liquidity percentiles from signals.sqlite
    peer_benchmark: dict[str, Any] = {
        "market_rank": None,
        "market_total": 0,
        "market_percentile": None,
        "sector_rank": None,
        "sector_total": 0,
        "sector_median_adv20": None,
        "peers": [],
    }
    if signals_db.exists():
        with closing(sqlite3.connect(f"file:{signals_db.as_posix()}?mode=ro", uri=True)) as sro:
            sro.row_factory = sqlite3.Row
            sig_cols = _table_cols(sro, "signals_latest")
            if sig_cols and "avg_trading_value_20d" in sig_cols:
                signal_date_expr = "signal_date" if "signal_date" in sig_cols else "NULL AS signal_date"
                all_sig = sro.execute(
                    f"""
                    SELECT ticker, company_name, exchange, sector, close, volume, avg_vol20,
                           avg_trading_value_20d, {signal_date_expr}
                    FROM signals_latest
                    WHERE avg_trading_value_20d IS NOT NULL AND avg_trading_value_20d > 0
                    ORDER BY avg_trading_value_20d DESC
                    """
                ).fetchall()
            else:
                all_sig = []
            all_list = [dict(r) for r in all_sig]
            peer_benchmark["market_total"] = len(all_list)
            for idx, r in enumerate(all_list, 1):
                if r["ticker"] == sym:
                    peer_benchmark["market_rank"] = idx
                    peer_benchmark["market_percentile"] = round((1.0 - (idx - 1) / max(1, len(all_list))) * 100.0, 1)
                    if not comp_meta.get("sector") and r.get("sector"):
                        comp_meta["sector"] = r["sector"]
                    if not comp_meta.get("exchange") and r.get("exchange"):
                        comp_meta["exchange"] = r["exchange"]
                    if comp_meta.get("company_name") == sym and r.get("company_name"):
                        comp_meta["company_name"] = r["company_name"]
                    break

            sec = comp_meta.get("sector")
            if sec:
                sec_list = [r for r in all_list if r.get("sector") == sec]
                peer_benchmark["sector_total"] = len(sec_list)
                if sec_list:
                    adv_vals = sorted(float(r["avg_trading_value_20d"]) for r in sec_list)
                    peer_benchmark["sector_median_adv20"] = float(median(adv_vals))
                    for idx, r in enumerate(sec_list, 1):
                        if r["ticker"] == sym:
                            peer_benchmark["sector_rank"] = idx
                            break
                    # Top 6 sector peers + guarantee selected ticker included if outside top 6
                    top_peers = sec_list[:6]
                    if all(p["ticker"] != sym for p in top_peers):
                        own = next((p for p in sec_list if p["ticker"] == sym), None)
                        if own:
                            top_peers = [*sec_list[:5], own]
                    peer_benchmark["peers"] = [
                        {
                            "ticker": p["ticker"],
                            "company_name": p["company_name"],
                            "exchange": p["exchange"],
                            "close": _num(p["close"]),
                            "price_date": p.get("signal_date"),
                            "price_basis": "X10_EOD_SIGNAL",
                            "adv20_value": _num(p["avg_trading_value_20d"]),
                            "avg_vol20": _num(p["avg_vol20"]),
                            "is_current": p["ticker"] == sym,
                        }
                        for p in top_peers
                    ]

    # 3. Compute 60-session rolling liquidity metrics & Amihud illiquidity
    bars_60 = bars[-60:]
    active_bars_60 = [b for b in bars_60 if (_num(b.get("volume")) or 0.0) > 0]
    bars_20 = bars[-20:]
    bars_5 = bars[-5:]

    def _mean_val(rows_list: list[dict[str, Any]], key: str) -> float | None:
        vals = [float(_num(r.get(key)) or 0.0) for r in rows_list if _num(r.get(key)) is not None]
        return (sum(vals) / len(vals)) if vals else None

    adv5_value = _mean_val(bars_5, "trading_value")
    adv20_value = _mean_val(bars_20, "trading_value")
    adv60_value = _mean_val(bars_60, "trading_value")
    adv20_volume = _mean_val(bars_20, "volume")

    # Daily Amihud & volatility over last 20 sessions
    amihud_samples: list[float] = []
    ret_samples: list[float] = []
    spread_proxies: list[float] = []
    up_vol_20 = 0.0
    tot_vol_20 = 0.0
    surge_up_20 = 0
    surge_down_20 = 0

    for i, b in enumerate(bars_20):
        tv = float(_num(b.get("trading_value")) or 0.0)
        vol = float(_num(b.get("volume")) or 0.0)
        c = float(_num(b.get("close")) or 0.0)
        o = float(_num(b.get("open")) or c)
        h = float(_num(b.get("high")) or c)
        lo = float(_num(b.get("low")) or c)
        ret = _num(b.get("return_1d"))
        if ret is None:
            ret = _num(b.get("return_prev_session"))
        if ret is None and i > 0:
            pc = _num(bars_20[i - 1].get("close"))
            if pc and pc > 0 and c > 0:
                ret = c / pc - 1.0
        if ret is not None:
            ret_samples.append(ret)
            if tv >= 1e6:
                # Price move % per 1 billion VND traded
                amihud_samples.append(abs(ret) / (tv / 1e9) * 100.0)
        if c > 0 and h >= lo > 0:
            spread_proxies.append((h - lo) / c * 0.12)
        if vol > 0:
            tot_vol_20 += vol
            if c >= o:
                up_vol_20 += vol
            if adv20_volume and adv20_volume > 0 and vol >= 1.5 * adv20_volume:
                if (ret is not None and ret >= 0) or (ret is None and c >= o):
                    surge_up_20 += 1
                else:
                    surge_down_20 += 1

    amihud_pct = float(median(amihud_samples)) if amihud_samples else None
    daily_vol_20d = float(pstdev(ret_samples)) if len(ret_samples) >= 5 else None
    proxy_spread = float(median(spread_proxies)) if spread_proxies else None
    up_vol_ratio_20d = (up_vol_20 / tot_vol_20) if tot_vol_20 > 0 else None

    shares_out = _num(comp_meta.get("shares_outstanding"))
    turnover_pct = ((adv20_volume / shares_out) * 100.0) if (adv20_volume and shares_out and shares_out > 0) else None

    # Build 60-session chart series with rolling 20-day ADV
    history_60d: list[dict[str, Any]] = []
    for idx, b in enumerate(bars_60):
        # Look back 20 bars inside full `bars` slice when available
        full_idx = len(bars) - len(bars_60) + idx
        win_start = max(0, full_idx - 19)
        win = bars[win_start: full_idx + 1]
        win_vals = [float(_num(x.get("trading_value")) or 0.0) for x in win if _num(x.get("trading_value")) is not None]
        adv20_at = (sum(win_vals) / len(win_vals)) if win_vals else None
        tv = float(_num(b.get("trading_value")) or 0.0)
        c = float(_num(b.get("close")) or 0.0)
        o = float(_num(b.get("open")) or c)
        history_60d.append({
            "date": str(b["date"])[:10],
            "close": c,
            "volume": float(_num(b.get("volume")) or 0.0),
            "trading_value": tv,
            "adv20_value": adv20_at,
            "is_up": c >= o,
            "is_surge": bool(adv20_at and adv20_at > 0 and tv >= 1.5 * adv20_at),
        })

    # 4. Merge active SSI FastConnect quote + official SSI iBoard depth/foreign fallback
    local_rows = store.latest("quote", sym) if store else []
    local_quote = local_rows[0] if local_rows else {}
    local_book = order_book(local_quote) if local_quote else {"status": "INSUFFICIENT_DEPTH", "bids": [], "asks": [], "spread": None, "relative_spread": None, "obi": None}

    iboard_quote: dict[str, Any] | None = None
    if getattr(store, "source", "") == "SSI":
        needs_book = local_book.get("status") != "OK"
        needs_foreign = local_quote.get("foreign_buy_value") is None
        if needs_book or needs_foreign:
            iboard_quote = fetch_ssi_iboard_quote(sym)

    use_iboard_book = local_book.get("status") != "OK" and iboard_quote and (iboard_quote.get("bids") or iboard_quote.get("asks"))
    if use_iboard_book and iboard_quote is not None:
        raw_book_source = {"bids": iboard_quote["bids"], "asks": iboard_quote["asks"]}
        parsed_book = order_book(raw_book_source)
        book_source = "SSI_IBOARD"
        as_of = iboard_quote.get("as_of")
        fresh_flag = True
    elif local_quote:
        parsed_book = local_book
        book_source = str(local_quote.get("source") or "SSI")
        as_of = local_quote.get("book_as_of") or local_quote.get("price_as_of")
        fresh_flag = False
        if as_of:
            try:
                age = (datetime.now(VN) - datetime.fromisoformat(str(as_of))).total_seconds()
                fresh_flag = -5 <= age <= 30
            except ValueError:
                fresh_flag = False
    else:
        parsed_book = {"status": "INSUFFICIENT_DEPTH", "bids": [], "asks": [], "spread": None, "relative_spread": None, "obi": None}
        book_source = "X10_EOD"
        as_of = f"{bars[-1]['date']}T14:45:00+07:00" if bars else None
        fresh_flag = False

    enriched_bids = _enrich_levels(parsed_book.get("bids") or [])
    enriched_asks = _enrich_levels(parsed_book.get("asks") or [])
    bid_depth_vnd = enriched_bids[-1]["cum_notional_vnd"] if enriched_bids else 0.0
    ask_depth_vnd = enriched_asks[-1]["cum_notional_vnd"] if enriched_asks else 0.0
    total_depth_vnd = bid_depth_vnd + ask_depth_vnd

    order_book_out = {
        **parsed_book,
        "bids": enriched_bids,
        "asks": enriched_asks,
        "bid_depth_vnd": bid_depth_vnd,
        "ask_depth_vnd": ask_depth_vnd,
        "total_depth_vnd": total_depth_vnd,
    }

    # Latest session stats (live / iBoard / EOD)
    latest_bar = bars[-1] if bars else {}
    matched_px = (
        _num(local_quote.get("price"))
        or (iboard_quote.get("matched_price") if iboard_quote else None)
        or _num(latest_bar.get("close"))
    )
    avg_px = iboard_quote.get("avg_price") if iboard_quote else None
    sess_val = (
        _num(local_quote.get("total_value"))
        or (iboard_quote.get("total_value") if iboard_quote else None)
        or _num(latest_bar.get("trading_value"))
    )
    sess_vol = (
        _num(local_quote.get("volume"))
        or (iboard_quote.get("total_volume") if iboard_quote else None)
        or _num(latest_bar.get("volume"))
    )
    vwap_pct = ((matched_px / avg_px - 1.0) if (matched_px and avg_px and avg_px > 0) else None)

    foreign_out = {
        "buy_value": _num(local_quote.get("foreign_buy_value")) or (iboard_quote["foreign"]["buy_value"] if iboard_quote else None),
        "sell_value": _num(local_quote.get("foreign_sell_value")) or (iboard_quote["foreign"]["sell_value"] if iboard_quote else None),
        "buy_qty": iboard_quote["foreign"]["buy_qty"] if iboard_quote else None,
        "sell_qty": iboard_quote["foreign"]["sell_qty"] if iboard_quote else None,
        "remaining_room": _num(local_quote.get("foreign_room_remaining")) or (iboard_quote["foreign"]["remaining_room"] if iboard_quote else None),
    }
    if foreign_out["buy_value"] is not None and foreign_out["sell_value"] is not None:
        foreign_out["net_value"] = foreign_out["buy_value"] - foreign_out["sell_value"]
    else:
        foreign_out["net_value"] = None

    vol_ratio = (sess_vol / adv20_volume) if (sess_vol is not None and adv20_volume and adv20_volume > 0) else None
    val_ratio_5_20 = (adv5_value / adv20_value) if (adv5_value is not None and adv20_value and adv20_value > 0) else None

    score = compute_liquidity_score(
        adv20_value=adv20_value,
        active_sessions_60=len(active_bars_60),
        total_sessions_60=len(bars_60),
        amihud_pct_per_bn=amihud_pct,
        relative_spread=_num(parsed_book.get("relative_spread")),
        proxy_spread=proxy_spread,
        turnover_pct=turnover_pct,
        depth_vnd=total_depth_vnd,
    )

    execution_plan = compute_execution_plan(
        book=order_book_out,
        ref_price=matched_px,
        adv20_value=adv20_value,
        adv20_volume=adv20_volume,
        daily_vol_20d=daily_vol_20d,
        capital=capital,
        side=side,
        participation=participation,
    )

    volume_profile = compute_volume_profile(bars_60, bins=12)

    return {
        "ticker": sym,
        "company_name": comp_meta.get("company_name") or sym,
        "exchange": comp_meta.get("exchange"),
        "sector": comp_meta.get("sector"),
        "shares_outstanding": shares_out,
        "market_cap": _num(comp_meta.get("market_cap")),
        "free_float_ratio": _num(comp_meta.get("free_float_ratio")),
        "as_of": as_of,
        "book_source": book_source,
        "fresh": fresh_flag,
        "session_stats": {
            "matched_price": matched_px,
            "avg_price": avg_px,
            "price_vs_vwap_pct": vwap_pct,
            "total_value": sess_val,
            "total_volume": sess_vol,
            "ceiling": _num(local_quote.get("ceiling")) or (iboard_quote.get("ceiling") if iboard_quote else None),
            "floor": _num(local_quote.get("floor")) or (iboard_quote.get("floor") if iboard_quote else None),
            "reference": _num(local_quote.get("reference")) or (iboard_quote.get("ref_price") if iboard_quote else None),
        },
        "order_book": order_book_out,
        "foreign": foreign_out,
        "score": score,
        "flow_regime": {
            "adv5_value": adv5_value,
            "adv20_value": adv20_value,
            "adv60_value": adv60_value,
            "adv20_volume": adv20_volume,
            "vol_ratio_vs_20d": vol_ratio,
            "value_ratio_5_vs_20": val_ratio_5_20,
            "regime_label": _classify_flow_regime(val_ratio_5_20, vol_ratio),
            "up_volume_ratio_20d": up_vol_ratio_20d,
            "surge_up_20d": surge_up_20,
            "surge_down_20d": surge_down_20,
            "active_sessions_60": len(active_bars_60),
            "total_sessions_60": len(bars_60),
            "amihud_pct_per_bn": round(amihud_pct, 4) if amihud_pct is not None else None,
            "daily_vol_20d": daily_vol_20d,
            "turnover_pct": turnover_pct,
        },
        "execution_plan": execution_plan,
        "volume_profile": volume_profile,
        "history_60d": history_60d,
        "peer_benchmark": peer_benchmark,
        "obi_history": store.history("quote", sym, 80) if store else [],
    }
