"""Institutional A4 Vietnamese PDF research report engine for X10 Investment Lab."""
from __future__ import annotations

from datetime import datetime
import html
import math
import re
import threading
from typing import Any

from . import report_commentary
from .store import VN

_PDF_SEM = threading.Semaphore(1)

_NAVY = "#0f172a"
_TEAL = "#08776e"
_EMERALD = "#059669"
_AMBER = "#d97706"
_CRIMSON = "#dc2626"
_INDIGO = "#6366f1"
_SLATE = "#64748b"
_GRID = "#e2e8f0"


def _fin(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        num = float(value)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _fmt_num(value: Any, digits: int = 0, fallback: str = "Chưa có") -> str:
    num = _fin(value)
    if num is None:
        return fallback
    return f"{num:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_pct(value: Any, digits: int = 2, signed: bool = True, fallback: str = "Chưa có") -> str:
    num = _fin(value)
    if num is None:
        return fallback
    pct = num * 100.0
    prefix = "+" if signed and pct > 0 else ""
    return f"{prefix}{pct:,.{digits}f}%".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_bn(value: Any, digits: int = 1, fallback: str = "Chưa có") -> str:
    num = _fin(value)
    if num is None:
        return fallback
    return _fmt_num(num / 1e9, digits, fallback)


def _fmt_money(value: Any, fallback: str = "Chưa có") -> str:
    num = _fin(value)
    if num is None:
        return fallback
    ax = abs(num)
    if ax >= 1e12:
        return f"{_fmt_num(num / 1e12, 2)} nghìn tỷ"
    if ax >= 1e9:
        return f"{_fmt_num(num / 1e9, 1)} tỷ"
    if ax >= 1e6:
        return f"{_fmt_num(num / 1e6, 1)} tr"
    return f"{_fmt_num(num, 0)} đ"


def _fmt_day(value: Any, fallback: str = "Chưa có") -> str:
    txt = str(value or "").strip()
    if len(txt) >= 10 and re.match(r"^\d{4}[-/]\d{2}[-/]\d{2}", txt):
        return f"{txt[8:10]}/{txt[5:7]}/{txt[0:4]}"
    return txt or fallback


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def _rolling_mean(values: list[float], window: int) -> list[float | None]:
    out: list[float | None] = []
    acc = 0.0
    for i, v in enumerate(values):
        acc += v
        if i >= window:
            acc -= values[i - window]
        out.append(acc / window if i >= window - 1 else None)
    return out


def _polyline_points(xs: list[float], ys: list[float | None]) -> str:
    pts = [f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys) if y is not None]
    return " ".join(pts)


def chart_price_technical(prices: list[dict], ticker: str = "") -> str | None:
    rows = [r for r in prices if _fin(r.get("close")) is not None]
    if len(rows) < 5:
        return None
    full_closes = [float(r["close"]) for r in rows]
    full_vols = [_fin(r.get("volume")) or 0.0 for r in rows]
    ma20_all = _rolling_mean(full_closes, 20)
    ma50_all = _rolling_mean(full_closes, 50)
    ma200_all = _rolling_mean(full_closes, 200)
    vol20_all = _rolling_mean(full_vols, 20)

    n = min(140, len(rows))
    sub = rows[-n:]
    closes = full_closes[-n:]
    opens = [_fin(r.get("open")) or float(r["close"]) for r in sub]
    vols = full_vols[-n:]
    ma20 = ma20_all[-n:]
    ma50 = ma50_all[-n:]
    ma200 = ma200_all[-n:]
    vol20 = vol20_all[-n:]

    scale = 1000.0 if max(closes) >= 1000.0 else 1.0
    w, h = 680, 235
    left, right, p_top, p_bot = 54, 666, 24, 152
    v_top, v_bot = 166, 212
    cw = right - left

    all_p = list(closes)
    for arr in (ma20, ma50, ma200):
        all_p.extend(v for v in arr if v is not None)
    lo, hi = min(all_p), max(all_p)
    pad = max((hi - lo) * 0.09, max(lo * 0.01, 1.0))
    lo -= pad
    hi += pad
    prange = max(hi - lo, 1e-6)

    xs = [left + i * cw / max(1, n - 1) for i in range(n)]
    to_py = lambda v: (None if v is None else p_bot - (v - lo) / prange * (p_bot - p_top))

    parts: list[str] = [
        f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" class="chart-svg tech" role="img" aria-label="Biểu đồ giá và khối lượng {_esc(ticker)}">',
        '<g font-family="Segoe UI, Arial, sans-serif">',
    ]
    # Top Legend
    legend_items = [
        (_NAVY, f"Giá {ticker}".strip()),
        (_AMBER, "MA20"),
        (_TEAL, "MA50"),
        (_INDIGO, "MA200"),
    ]
    lx = left
    for col, lbl in legend_items:
        parts.append(f'<line x1="{lx}" y1="10" x2="{lx+12}" y2="10" stroke="{col}" stroke-width="2"/>')
        parts.append(f'<text x="{lx+16}" y="13.5" font-size="9.5" fill="#334155" font-weight="600">{_esc(lbl)}</text>')
        lx += 78

    # Price gridlines & Y ticks
    for i in range(5):
        frac = i / 4.0
        y = p_top + frac * (p_bot - p_top)
        val = (hi - frac * prange) / scale
        parts.append(f'<line x1="{left}" x2="{right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{_GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{left-6}" y="{y+3.5:.1f}" text-anchor="end" font-size="9" fill="{_SLATE}">{_fmt_num(val, 1 if scale == 1000 else 0)}</text>')

    # Support20 / Resistance20 dashed
    if n >= 10:
        sup20 = min(closes[-20:])
        res20 = max(closes[-20:])
        for lvl, col, name in ((res20, _CRIMSON, "KC20"), (sup20, _EMERALD, "HT20")):
            ly = to_py(lvl)
            if ly is not None:
                parts.append(f'<line x1="{left}" x2="{right}" y1="{ly:.1f}" y2="{ly:.1f}" stroke="{col}" stroke-width="1" stroke-dasharray="4 3" opacity="0.85"/>')
                parts.append(f'<text x="{right-3}" y="{ly-4:.1f}" text-anchor="end" font-size="8.2" fill="{col}" font-weight="700" paint-order="stroke" stroke="#ffffff" stroke-width="3">{name} {_fmt_num(lvl/scale, 1)}</text>')

    # MAs & Close
    for arr, col, sw in ((ma200, _INDIGO, 1.3), (ma50, _TEAL, 1.4), (ma20, _AMBER, 1.3), (closes, _NAVY, 1.9)):
        pts = _polyline_points(xs, [to_py(v) for v in arr])
        if pts and " " in pts:
            parts.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"/>')

    # Volume bars
    max_v = max([v for v in vols if v > 0] + [1.0])
    parts.append(f'<line x1="{left}" x2="{right}" y1="{v_top}" y2="{v_top}" stroke="{_GRID}" stroke-width="0.8"/>')
    parts.append(f'<line x1="{left}" x2="{right}" y1="{v_bot}" y2="{v_bot}" stroke="#cbd5e1" stroke-width="1"/>')
    parts.append(f'<text x="{left-6}" y="{v_top+8}" text-anchor="end" font-size="8.5" fill="{_SLATE}">{_fmt_num(max_v/1e6, 1)}M</text>')
    bw = max(1.8, cw / max(1, n) * 0.72)
    for i, (vol, c, o) in enumerate(zip(vols, closes, opens)):
        bh = max(1.0, (vol / max_v) * (v_bot - v_top))
        col = _TEAL if c >= o else _CRIMSON
        parts.append(f'<rect x="{xs[i]-bw/2:.1f}" y="{v_bot-bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="{col}" opacity="0.72"/>')
    v20_pts = _polyline_points(xs, [None if v is None else (v_bot - (v / max_v) * (v_bot - v_top)) for v in vol20])
    if v20_pts and " " in v20_pts:
        parts.append(f'<polyline points="{v20_pts}" fill="none" stroke="{_NAVY}" stroke-width="1"/>')

    # Date ticks
    tick_count = min(5, n)
    for t in range(tick_count):
        idx = int(round(t * (n - 1) / max(1, tick_count - 1)))
        d_txt = _fmt_day(sub[idx].get("date") or sub[idx].get("time"))
        anchor = "start" if t == 0 else ("end" if t == tick_count - 1 else "middle")
        parts.append(f'<text x="{xs[idx]:.1f}" y="{h-6}" text-anchor="{anchor}" font-size="9" fill="{_SLATE}">{_esc(d_txt)}</text>')

    parts.append("</g></svg>")
    return "".join(parts)


def chart_relative_performance(prices: list[dict], benchmark: list[dict], ticker: str) -> str | None:
    p_map = {str(r.get("date", ""))[:10]: _fin(r.get("adjusted_close") or r.get("close")) for r in prices}
    b_map = {str(r.get("date", ""))[:10]: _fin(r.get("adjusted_close") or r.get("close")) for r in benchmark}
    days = sorted(d for d in p_map if d in b_map and p_map[d] and p_map[d] > 0 and b_map[d] and b_map[d] > 0)[-253:]
    if len(days) < 10:
        return None

    p0, b0 = p_map[days[0]], b_map[days[0]]
    s_idx = [p_map[d] / p0 * 100.0 for d in days]
    b_idx = [b_map[d] / b0 * 100.0 for d in days]
    n = len(days)
    w, h = 680, 150
    left, right, top, bot = 54, 650, 22, 128
    cw = right - left

    lo = min(min(s_idx), min(b_idx), 100.0)
    hi = max(max(s_idx), max(b_idx), 100.0)
    pad = max((hi - lo) * 0.1, 2.0)
    lo -= pad
    hi += pad
    prange = max(hi - lo, 1.0)
    xs = [left + i * cw / max(1, n - 1) for i in range(n)]
    to_y = lambda v: bot - (v - lo) / prange * (bot - top)

    parts = [
        f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" class="chart-svg rel" role="img" aria-label="Tương quan {_esc(ticker)} vs VN-Index">',
        '<g font-family="Segoe UI, Arial, sans-serif">',
        f'<line x1="{left}" y1="10" x2="{left+12}" y2="10" stroke="{_TEAL}" stroke-width="2.2"/>',
        f'<text x="{left+16}" y="13.5" font-size="9.5" fill="{_NAVY}" font-weight="700">{_esc(ticker)} ({s_idx[-1]:.1f})</text>',
        f'<line x1="{left+140}" y1="10" x2="{left+152}" y2="10" stroke="{_NAVY}" stroke-width="1.8"/>',
        f'<text x="{left+156}" y="13.5" font-size="9.5" fill="{_NAVY}" font-weight="600">VN-Index ({b_idx[-1]:.1f})</text>',
    ]
    for i in range(4):
        frac = i / 3.0
        y = top + frac * (bot - top)
        val = hi - frac * prange
        parts.append(f'<line x1="{left}" x2="{right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{_GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{left-6}" y="{y+3.5:.1f}" text-anchor="end" font-size="9" fill="{_SLATE}">{val:.0f}</text>')

    y100 = to_y(100.0)
    parts.append(f'<line x1="{left}" x2="{right}" y1="{y100:.1f}" y2="{y100:.1f}" stroke="{_SLATE}" stroke-width="1" stroke-dasharray="4 3"/>')

    b_pts = _polyline_points(xs, [to_y(v) for v in b_idx])
    s_pts = _polyline_points(xs, [to_y(v) for v in s_idx])
    parts.append(f'<polyline points="{b_pts}" fill="none" stroke="{_NAVY}" stroke-width="1.5" opacity="0.85"/>')
    parts.append(f'<polyline points="{s_pts}" fill="none" stroke="{_TEAL}" stroke-width="2.1"/>')

    tick_count = min(5, n)
    for t in range(tick_count):
        idx = int(round(t * (n - 1) / max(1, tick_count - 1)))
        anchor = "start" if t == 0 else ("end" if t == tick_count - 1 else "middle")
        parts.append(f'<text x="{xs[idx]:.1f}" y="{h-5}" text-anchor="{anchor}" font-size="9" fill="{_SLATE}">{_esc(_fmt_day(days[idx]))}</text>')

    parts.append("</g></svg>")
    return "".join(parts)


def chart_x10_scores(signal: dict) -> str | None:
    items = [
        ("Tổng hợp X10", _fin(signal.get("unified_score"))),
        ("FA hiệu dụng", _fin(signal.get("effective_fa") if signal.get("effective_fa") is not None else signal.get("fa_score"))),
        ("TA kỹ thuật", _fin(signal.get("ta_score"))),
        ("Chất lượng FA", _fin(signal.get("quality_score"))),
        ("Tăng trưởng FA", _fin(signal.get("growth_score"))),
        ("Định giá FA", _fin(signal.get("value_score"))),
        ("An toàn FA", _fin(signal.get("safety_score"))),
    ]
    rows = [(label, max(0.0, min(100.0, val))) for label, val in items if val is not None]
    if not rows:
        return None

    w, h = 420, 175
    left, right, top, bot = 104, 396, 12, 155
    cw = right - left
    row_h = (bot - top) / len(rows)

    parts = [
        f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" class="chart-svg score" role="img" aria-label="Điểm thành phần X10">',
        '<g font-family="Segoe UI, Arial, sans-serif">',
    ]
    for g in (0, 25, 50, 75, 100):
        gx = left + (g / 100.0) * cw
        parts.append(f'<line x1="{gx:.1f}" x2="{gx:.1f}" y1="{top}" y2="{bot}" stroke="{_GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{gx:.1f}" y="{h-4}" text-anchor="middle" font-size="8.5" fill="{_SLATE}">{g}</text>')

    x35 = left + 0.35 * cw
    x60 = left + 0.60 * cw
    parts.append(f'<line x1="{x35:.1f}" x2="{x35:.1f}" y1="{top}" y2="{bot}" stroke="{_CRIMSON}" stroke-width="1" stroke-dasharray="3 3"/>')
    parts.append(f'<line x1="{x60:.1f}" x2="{x60:.1f}" y1="{top}" y2="{bot}" stroke="{_EMERALD}" stroke-width="1" stroke-dasharray="3 3"/>')

    for i, (label, val) in enumerate(rows):
        cy = top + i * row_h + row_h / 2.0
        bh = min(13.0, row_h * 0.64)
        bw = max(2.0, (val / 100.0) * cw)
        col = _EMERALD if val >= 60 else (_CRIMSON if val < 35 else _AMBER)
        parts.append(f'<text x="{left-8}" y="{cy+3.5:.1f}" text-anchor="end" font-size="9.5" fill="{_NAVY}" font-weight="600">{_esc(label)}</text>')
        parts.append(f'<rect x="{left}" y="{cy-bh/2:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="{col}"/>')
        parts.append(f'<text x="{left+bw+5:.1f}" y="{cy+3.5:.1f}" font-size="9.5" fill="{_NAVY}" font-weight="700">{val:.1f}</text>')

    parts.append("</g></svg>")
    return "".join(parts)


def _pivot_financials(rows: list[dict], limit_periods: int = 4) -> tuple[list[str], dict[tuple[str, str], float]]:
    clean = [r for r in rows if r.get("row_valid", 1) != 0 and _fin(r.get("value")) is not None and r.get("report_period")]
    ends: dict[str, str] = {}
    for r in clean:
        p = str(r["report_period"])
        ends[p] = str(r.get("period_end") or p)
    periods = sorted(ends, key=lambda p: ends[p], reverse=True)[:limit_periods]
    periods_chrono = list(reversed(periods))
    lookup: dict[tuple[str, str], float] = {}
    for r in clean:
        p = str(r["report_period"])
        if p not in periods_chrono:
            continue
        code = str(r.get("item_code") or "").strip()
        if code and (p, code) not in lookup:
            lookup[(p, code)] = float(r["value"])
    return periods_chrono, lookup


def chart_financial_trends(annual_rows: list[dict]) -> str | None:
    periods, lookup = _pivot_financials(annual_rows, limit_periods=5)
    if len(periods) < 2:
        return None
    rev_code = "net_revenue" if any((p, "net_revenue") in lookup for p in periods) else (
        "revenue" if any((p, "revenue") in lookup for p in periods) else "net_interest_income"
    )
    rev_vals = [lookup.get((p, rev_code)) for p in periods]
    ni_vals = [lookup.get((p, "net_income")) for p in periods]
    ocf_vals = [lookup.get((p, "operating_cash_flow")) for p in periods]

    numeric = [v / 1e9 for arr in (rev_vals, ni_vals, ocf_vals) for v in arr if v is not None]
    if not numeric:
        return None

    w, h = 680, 175
    left, right, top, bot = 58, 662, 24, 152
    cw = right - left
    lo = min(0.0, min(numeric))
    hi = max(1.0, max(numeric)) * 1.12
    span = max(hi - lo, 1.0)
    to_y = lambda v: bot - (v - lo) / span * (bot - top)
    y0 = to_y(0.0)

    parts = [
        f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" class="chart-svg fin" role="img" aria-label="Xu hướng tài chính theo năm">',
        '<g font-family="Segoe UI, Arial, sans-serif">',
        f'<rect x="{left}" y="5" width="10" height="10" rx="2" fill="{_NAVY}"/><text x="{left+14}" y="13.5" font-size="9.5" fill="#334155" font-weight="600">Doanh thu (tỷ)</text>',
        f'<rect x="{left+110}" y="5" width="10" height="10" rx="2" fill="{_TEAL}"/><text x="{left+124}" y="13.5" font-size="9.5" fill="#334155" font-weight="600">LNST (tỷ)</text>',
        f'<line x1="{left+196}" y1="10" x2="{left+210}" y2="10" stroke="{_AMBER}" stroke-width="2"/><circle cx="{left+203}" cy="10" r="3" fill="{_AMBER}"/><text x="{left+214}" y="13.5" font-size="9.5" fill="#334155" font-weight="600">CFO (tỷ)</text>',
    ]
    for i in range(4):
        frac = i / 3.0
        y = top + frac * (bot - top)
        val = hi - frac * span
        parts.append(f'<line x1="{left}" x2="{right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{_GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{left-6}" y="{y+3.5:.1f}" text-anchor="end" font-size="9" fill="{_SLATE}">{_fmt_num(val, 0)}</text>')
    parts.append(f'<line x1="{left}" x2="{right}" y1="{y0:.1f}" y2="{y0:.1f}" stroke="#94a3b8" stroke-width="1"/>')

    slot = cw / len(periods)
    bw = min(28.0, slot * 0.28)
    ocf_pts: list[tuple[float, float]] = []
    for i, p in enumerate(periods):
        cx = left + (i + 0.5) * slot
        rv = rev_vals[i]
        nv = ni_vals[i]
        ov = ocf_vals[i]
        if rv is not None:
            ry = to_y(rv / 1e9)
            bh = abs(y0 - ry)
            parts.append(f'<rect x="{cx-bw-2:.1f}" y="{min(ry, y0):.1f}" width="{bw:.1f}" height="{max(1.5, bh):.1f}" rx="2" fill="{_NAVY}"/>')
        if nv is not None:
            ny = to_y(nv / 1e9)
            bh = abs(y0 - ny)
            parts.append(f'<rect x="{cx+2:.1f}" y="{min(ny, y0):.1f}" width="{bw:.1f}" height="{max(1.5, bh):.1f}" rx="2" fill="{_TEAL}"/>')
        if ov is not None:
            ocf_pts.append((cx, to_y(ov / 1e9)))
        parts.append(f'<text x="{cx:.1f}" y="{h-5}" text-anchor="middle" font-size="9.5" fill="{_NAVY}" font-weight="600">{_esc(p)}</text>')

    if len(ocf_pts) >= 2:
        pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in ocf_pts)
        parts.append(f'<polyline points="{pts_str}" fill="none" stroke="{_AMBER}" stroke-width="2"/>')
    for x, y in ocf_pts:
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="{_AMBER}" stroke="#ffffff" stroke-width="1"/>')

    parts.append("</g></svg>")
    return "".join(parts)


def chart_foreign_flow(foreign_items: list[dict]) -> str | None:
    rows = [r for r in foreign_items if _fin(r.get("net_value")) is not None][-16:]
    if len(rows) < 2:
        return None

    vals = [float(r["net_value"]) / 1e9 for r in rows]
    w, h = 680, 150
    left, right, top, bot = 54, 662, 16, 128
    cw = right - left
    lo = min(0.0, min(vals))
    hi = max(0.0, max(vals))
    pad = max((hi - lo) * 0.14, 1.0)
    lo -= pad if lo < 0 else 0.0
    hi += pad if hi > 0 else 0.0
    span = max(hi - lo, 1.0)
    to_y = lambda v: bot - (v - lo) / span * (bot - top)
    y0 = to_y(0.0)

    parts = [
        f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" class="chart-svg flow" role="img" aria-label="Mua bán ròng khối ngoại">',
        '<g font-family="Segoe UI, Arial, sans-serif">',
    ]
    for v_tick in (hi, (hi + lo) / 2.0, lo):
        yt = to_y(v_tick)
        parts.append(f'<line x1="{left}" x2="{right}" y1="{yt:.1f}" y2="{yt:.1f}" stroke="{_GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{left-6}" y="{yt+3.5:.1f}" text-anchor="end" font-size="8.8" fill="{_SLATE}">{_fmt_num(v_tick, 1)}t</text>')
    parts.append(f'<line x1="{left}" x2="{right}" y1="{y0:.1f}" y2="{y0:.1f}" stroke="#64748b" stroke-width="1.1"/>')

    slot = cw / len(rows)
    bw = min(22.0, slot * 0.62)
    for i, (r, v) in enumerate(zip(rows, vals)):
        cx = left + (i + 0.5) * slot
        yv = to_y(v)
        col = _EMERALD if v >= 0 else _CRIMSON
        parts.append(f'<rect x="{cx-bw/2:.1f}" y="{min(yv, y0):.1f}" width="{bw:.1f}" height="{max(1.5, abs(y0-yv)):.1f}" rx="2" fill="{col}"/>')
        if len(rows) <= 8 or i in {0, len(rows) // 2, len(rows) - 1}:
            parts.append(f'<text x="{cx:.1f}" y="{h-5}" text-anchor="middle" font-size="8.8" fill="{_SLATE}">{_esc(_fmt_day(r.get("date"))[:5])}</text>')

    parts.append("</g></svg>")
    return "".join(parts)


def chart_sector_bars(sectors: list[dict]) -> str | None:
    rows = [s for s in sectors if _fin(s.get("return_pct")) is not None][:12]
    if not rows:
        return None
    rows_sorted = sorted(rows, key=lambda r: float(r["return_pct"]), reverse=True)
    vals = [float(r["return_pct"]) * 100.0 for r in rows_sorted]
    max_abs = max(0.5, max(abs(v) for v in vals) * 1.25)

    w, h = 680, 235
    left, right, top, bot = 148, 636, 12, 222
    cw = right - left
    x0 = left + cw / 2.0
    row_h = (bot - top) / len(rows_sorted)

    parts = [
        f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" class="chart-svg sector" role="img" aria-label="Biến động 12 nhóm ngành">',
        '<g font-family="Segoe UI, Arial, sans-serif">',
        f'<line x1="{x0:.1f}" x2="{x0:.1f}" y1="{top}" y2="{bot}" stroke="#94a3b8" stroke-width="1"/>',
    ]
    for i, (r, v) in enumerate(zip(rows_sorted, vals)):
        cy = top + i * row_h + row_h / 2.0
        bh = min(12.0, row_h * 0.65)
        bw = (abs(v) / max_abs) * (cw / 2.0)
        bx = x0 if v >= 0 else x0 - bw
        col = _EMERALD if v > 0 else (_CRIMSON if v < 0 else _SLATE)
        parts.append(f'<text x="{left-8}" y="{cy+3.5:.1f}" text-anchor="end" font-size="9.5" fill="{_NAVY}" font-weight="600">{_esc(str(r.get("name") or "")[:24])}</text>')
        parts.append(f'<rect x="{bx:.1f}" y="{cy-bh/2:.1f}" width="{max(1.5, bw):.1f}" height="{bh:.1f}" rx="2.5" fill="{col}"/>')
        lbl_x = (x0 + bw + 5) if v >= 0 else (x0 - bw - 5)
        anchor = "start" if v >= 0 else "end"
        parts.append(f'<text x="{lbl_x:.1f}" y="{cy+3.5:.1f}" text-anchor="{anchor}" font-size="9" fill="{col}" font-weight="700">{v:+.2f}%</text>')

    parts.append("</g></svg>")
    return "".join(parts)


_REPORT_CSS = """
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
html, body {
  margin: 0; padding: 0;
  font-family: 'Segoe UI', Arial, sans-serif;
  color: #0f172a;
  background: #f1f5f9;
  font-size: 11px;
  line-height: 1.42;
  font-variant-numeric: tabular-nums;
}
.report-page {
  width: 210mm;
  height: 297mm;
  padding: 11mm 13mm 15mm;
  position: relative;
  background: #ffffff;
  break-after: page;
  overflow: hidden;
  margin: 0 auto 8px;
}
.report-page:last-child { break-after: auto; margin-bottom: 0; }
.masthead {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-bottom: 7px;
  border-bottom: 2px solid #0f172a;
  margin-bottom: 10px;
}
.brand {
  display: flex; align-items: center; gap: 8px;
  font-size: 10px; font-weight: 800; letter-spacing: 0.7px; color: #0f172a;
}
.brand-mark {
  background: #08776e; color: #ffffff;
  border-radius: 5px; padding: 3px 7px; font-size: 10px; font-weight: 800;
}
.page-tag { font-size: 9.5px; color: #475569; font-weight: 600; }
.eyebrow {
  font-size: 9px; font-weight: 800; letter-spacing: 1px;
  color: #08776e; text-transform: uppercase; margin: 2px 0 3px;
}
h1 { font-size: 20px; font-weight: 800; margin: 0 0 8px; letter-spacing: -0.3px; color: #0f172a; }
h2 { font-size: 13px; font-weight: 700; margin: 8px 0 6px; color: #0f172a; }
h3 { font-size: 11px; font-weight: 700; margin: 0 0 5px; color: #0f172a; }
p { margin: 4px 0; }
.muted { color: #64748b; font-size: 10px; }
.hero {
  background: linear-gradient(135deg, #0f172a 0%, #134e4a 100%);
  color: #ffffff;
  border-radius: 10px;
  padding: 13px 16px;
  margin-bottom: 10px;
  display: flex;
  justify-content: space-between;
  gap: 14px;
  align-items: center;
}
.hero-left { min-width: 0; flex: 1; }
.hero-sub { font-size: 9.5px; color: #99f6e4; font-weight: 700; letter-spacing: 0.6px; text-transform: uppercase; }
.hero-title { font-size: 22px; font-weight: 800; margin: 2px 0 2px; line-height: 1.15; }
.hero-company { font-size: 12px; color: #e2e8f0; font-weight: 500; }
.hero-right { text-align: right; white-space: nowrap; }
.hero-price { font-size: 22px; font-weight: 800; line-height: 1.1; }
.hero-chg { font-size: 11px; font-weight: 700; margin-top: 3px; }
.up { color: #34d399; }
.down { color: #fda4af; }
.pos { color: #059669; font-weight: 700; }
.neg { color: #dc2626; font-weight: 700; }
.flat { color: #64748b; font-weight: 600; }
.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.grid3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.grid4 { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
.card {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 9px 11px;
}
.card.tint { background: #f8fafc; }
.kpi {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  padding: 7px 9px;
}
.kpi span { display: block; font-size: 9px; color: #64748b; text-transform: uppercase; font-weight: 600; }
.kpi strong { display: block; font-size: 13.5px; font-weight: 800; color: #0f172a; margin-top: 2px; }
.kpi small { display: block; font-size: 9px; color: #64748b; margin-top: 1px; }
.badge {
  display: inline-block;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 9.5px;
  font-weight: 800;
  border: 1px solid transparent;
}
.badge-buy { background: #d1fae5; color: #065f46; border-color: #6ee7b7; }
.badge-hold { background: #fef3c7; color: #92400e; border-color: #fcd34d; }
.badge-exit { background: #fee2e2; color: #991b1b; border-color: #fca5a5; }
.badge-watch { background: #e0f2fe; color: #075985; border-color: #7dd3fc; }
.badge-neutral { background: #f1f5f9; color: #334155; border-color: #cbd5e1; }
.chart-box {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 6px 8px;
  margin-bottom: 8px;
}
.chart-svg { display: block; width: 100%; height: auto; margin: 0 auto; }
.chart-svg.tech { max-height: 192px; }
.chart-svg.rel { max-height: 126px; }
.chart-svg.score { max-height: 158px; }
.chart-svg.fin { max-height: 148px; }
.chart-svg.flow { max-height: 126px; }
.chart-svg.sector { max-height: 185px; }
table { width: 100%; border-collapse: collapse; font-size: 9.8px; margin: 4px 0; }
th {
  background: #0f172a; color: #ffffff;
  padding: 5px 6px; text-align: right; font-weight: 700;
}
td {
  padding: 4.5px 6px; text-align: right;
  border-bottom: 1px solid #e2e8f0;
}
th:first-child, td:first-child { text-align: left; }
tr:nth-child(even) td { background: #f8fafc; }
.note-box {
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-left: 3.5px solid #d97706;
  border-radius: 6px;
  padding: 7px 10px;
  font-size: 9.8px;
  margin: 6px 0;
}
.analysis-box {
  background: #f8fafc;
  border: 1px solid #cbd5e1;
  border-left: 3.5px solid #08776e;
  border-radius: 7px;
  padding: 8px 10px;
  margin-bottom: 8px;
}
.analysis-title {
  font-size: 10.3px;
  font-weight: 800;
  color: #08776e;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  margin: 0 0 4px;
}
.analysis-box p {
  margin: 0;
  font-size: 9.6px;
  line-height: 1.46;
  color: #1e293b;
}
.thesis-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px;
  margin-top: 6px;
}
.thesis-card {
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 5px 7px;
}
.thesis-card strong {
  display: block;
  font-size: 8.8px;
  text-transform: uppercase;
  margin-bottom: 2px;
}
.thesis-card.pos strong { color: #059669; }
.thesis-card.neg strong { color: #dc2626; }
.thesis-card.neu strong { color: #08776e; }
.thesis-card span {
  display: block;
  font-size: 8.8px;
  line-height: 1.38;
  color: #334155;
}
.risk-list {
  margin: 4px 0 0;
  padding-left: 15px;
  font-size: 9.4px;
  line-height: 1.44;
  color: #1e293b;
}
.risk-list li { margin: 2px 0; }
.news-item {
  border: 1px solid #e2e8f0;
  border-left: 3px solid #08776e;
  border-radius: 7px;
  padding: 7px 10px;
  margin-bottom: 6px;
  background: #ffffff;
}
.news-item.neg-item { border-left-color: #dc2626; }
.news-item.pos-item { border-left-color: #059669; }
.news-meta { display: flex; gap: 6px; align-items: center; font-size: 8.8px; color: #64748b; margin-bottom: 2px; flex-wrap: wrap; }
.news-title { font-size: 10.6px; font-weight: 700; color: #0f172a; margin-bottom: 2px; }
.news-url { font-size: 8.4px; color: #08776e; word-break: break-all; }
.report-text {
  background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 7px;
  padding: 8px 10px; font-size: 8.5px; line-height: 1.34; white-space: pre-wrap;
  column-count: 2; column-gap: 16px; column-rule: 1px solid #e2e8f0;
}
.page-footer {
  position: absolute;
  left: 13mm; right: 13mm; bottom: 7mm;
  border-top: 1px solid #cbd5e1;
  padding-top: 5px;
  display: flex;
  justify-content: space-between;
  font-size: 8.5px;
  color: #64748b;
}
@media print {
  body { background: #ffffff; }
  .report-page { margin: 0; }
}
"""


def _action_badge(action: str | None) -> str:
    act = str(action or "CHƯA CÓ").upper()
    if act == "BUY":
        cls = "badge-buy"
    elif act == "HOLD":
        cls = "badge-hold"
    elif act == "EXIT":
        cls = "badge-exit"
    elif act in {"WATCH", "DATA_REVIEW"}:
        cls = "badge-watch"
    else:
        cls = "badge-neutral"
    return f'<span class="badge {cls}">{_esc(act)}</span>'


def _page_wrap(page_no: int, total_pages: int, header_right: str, inner_html: str) -> str:
    return (
        f'<section class="report-page">'
        f'<header class="masthead">'
        f'<div class="brand"><span class="brand-mark">X10</span><span>INVESTMENT LAB · BÁO CÁO NGHIÊN CỨU</span></div>'
        f'<div class="page-tag">{_esc(header_right)}</div>'
        f'</header>'
        f'{inner_html}'
        f'<footer class="page-footer">'
        f'<span>Nguồn: X10 Quantitative Engine & SSI FastConnect · Không phải khuyến nghị đầu tư cá nhân</span>'
        f'<span>Trang {page_no} / {total_pages}</span>'
        f'</footer>'
        f'</section>'
    )


def _fin_table_html(rows: list[dict], *, limit_periods: int = 4, is_bank: bool = False) -> str:
    periods, lookup = _pivot_financials(rows, limit_periods=limit_periods)
    if not periods:
        return '<p class="muted">Chưa có dữ liệu báo cáo tài chính hợp lệ trong kho X10 cho kỳ này.</p>'
    codes = [
        ("net_interest_income", "Thu nhập lãi thuần") if is_bank else ("revenue", "Doanh thu thuần"),
        ("net_income", "Lợi nhuận sau thuế (LNST)"),
        ("gross_profit", "Lợi nhuận gộp"),
        ("profit_before_tax", "Lợi nhuận trước thuế"),
        ("operating_cash_flow", "Dòng tiền kinh doanh (CFO)"),
        ("total_assets", "Tổng tài sản"),
        ("equity", "Vốn chủ sở hữu"),
        ("total_liabilities", "Tổng nợ phải trả"),
    ]
    if not any((p, "revenue") in lookup for p in periods) and any((p, "net_revenue") in lookup for p in periods):
        codes[0] = ("net_revenue", "Doanh thu thuần")
    head = "".join(f"<th>{_esc(p)}</th>" for p in periods)
    body = []
    for code, label in codes:
        cells = "".join(f"<td>{_fmt_bn(lookup.get((p, code)), 1, '—')}</td>" for p in periods)
        body.append(f"<tr><td>{_esc(label)}</td>{cells}</tr>")
    return f"<table><thead><tr><th>Chỉ tiêu (tỷ VND)</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _render_digest_pdf_box(digest: dict[str, Any], default_title: str) -> str:
    """Render an executive investor news brief box for A4 PDF pages."""
    if not isinstance(digest, dict) or not digest.get("executive_summary"):
        return ""
    heading = _esc(digest.get("headline") or default_title)
    tone = _esc(digest.get("tone_label") or "Phân hóa")
    mode = "Tổng hợp AI · X10" if digest.get("synthesis_mode") == "ai" else "Điểm tin nhanh"
    takeaways = (digest.get("takeaways") or digest.get("highlights") or [])[:3]
    tw_html = "".join(
        f"<li style='margin:3px 0;font-size:9.3px;line-height:1.42'>"
        f"<strong>{_esc(t.get('tag') or 'Điểm tin')}:</strong> "
        f"{_esc(t.get('text') or t.get('title') or '')} "
        f"<span class='muted'>({_esc(t.get('source') or '')} · {_esc(t.get('date_short') or t.get('published_at') or '')})</span>"
        f"</li>"
        for t in takeaways
    )
    fresh_html = (
        f"<p style='margin:4px 0 0;font-size:8.8px;color:#92400e'><b>Lưu ý độ mới:</b> {_esc(digest.get('freshness_note'))}</p>"
        if digest.get("freshness_note") else ""
    )
    watch_html = (
        f"<p style='margin:4px 0 0;font-size:9px;color:#0f766e'><b>Cần theo dõi:</b> {_esc(digest.get('watch_point'))}</p>"
        if digest.get("watch_point") else ""
    )
    return (
        f'<div class="card tint" style="margin-bottom:8px">'
        f'<h3>{heading} · {tone} <span class="muted" style="font-weight:500">({mode})</span></h3>'
        f'<p style="margin:0 0 4px;font-size:9.8px;line-height:1.46">{_esc(digest.get("executive_summary"))}</p>'
        f'{fresh_html}'
        f'{f"<ul style=\'padding-left:14px;margin:4px 0\'>{tw_html}</ul>" if tw_html else ""}'
        f'{watch_html}'
        f'</div>'
    )


def render_stock_html(bundle: dict[str, Any], *, depth: str = "full", include_news: bool = True) -> str:
    """Render an A4 multi-page HTML research report for a single stock ticker."""
    ticker = _esc(bundle.get("ticker") or "")
    company = bundle.get("company") or {}
    signal = bundle.get("signal") or {}
    snapshot = bundle.get("snapshot") or {}
    ssi_snap = bundle.get("ssi") or {}
    ssi_quote = bundle.get("quote") or {}
    prices = bundle.get("prices") or []
    benchmark = bundle.get("benchmark") or []
    annual = bundle.get("annual") or []
    quarterly = bundle.get("quarterly") or []
    actions = bundle.get("actions") or []
    foreign = bundle.get("foreign") or []
    industry_val = bundle.get("industry_valuation") or {}
    news_items = (bundle.get("news") or []) if include_news else []
    news_meta = bundle.get("news_meta") or {}
    raw_report_text = str(bundle.get("report_text") or "").strip()
    generated_at = str(bundle.get("generated_at") or datetime.now(VN).strftime("%Y-%m-%d %H:%M"))

    comp_name = company.get("company_name") or signal.get("company_name") or ticker
    exchange = company.get("exchange") or signal.get("exchange") or "—"
    sector = company.get("sector") or signal.get("sector") or "Chưa phân ngành"
    is_bank = "ngân hàng" in str(sector).lower() or "banking" in str(company.get("industry") or "").lower()

    live_px = _fin(ssi_quote.get("price"))
    eod_last = prices[-1] if prices else {}
    eod_px = _fin(eod_last.get("close")) or _fin(signal.get("close"))
    disp_px = live_px if live_px and live_px > 0 else eod_px
    chg_pct = _fin(ssi_quote.get("change_pct")) if live_px else _fin(eod_last.get("return_1d"))
    px_date = _fmt_day(ssi_quote.get("price_as_of") or eod_last.get("date") or signal.get("signal_date"))
    px_source = "SSI Live" if live_px and live_px > 0 else "Kho X10 EOD"

    pe_val = _fin(snapshot.get("pe")) or _fin(signal.get("pe"))
    pb_val = _fin(snapshot.get("pb")) or _fin(signal.get("pb"))
    roe_val = _fin(snapshot.get("roe_ttm")) or _fin(signal.get("roe"))
    roa_val = _fin(snapshot.get("roa_ttm")) or _fin(signal.get("roa"))
    roic_val = _fin(signal.get("roic"))
    de_val = _fin(snapshot.get("debt_equity_ratio")) or _fin(signal.get("debt_equity"))
    mcap_val = _fin(company.get("market_cap")) or _fin(snapshot.get("market_cap")) or _fin(signal.get("market_cap"))
    adv20 = _fin(signal.get("avg_trading_value_20d"))

    score_svg = chart_x10_scores(signal)
    tech_svg = chart_price_technical(prices, ticker)
    rel_svg = chart_relative_performance(prices, benchmark, ticker)
    fin_svg = chart_financial_trends(annual)
    for_svg = chart_foreign_flow(foreign)
    comm = (
        bundle.get("commentary")
        if isinstance(bundle.get("commentary"), dict) and bundle["commentary"].get("executive_summary")
        else report_commentary.build_stock_commentary(bundle, use_ai=False)
    )
    thesis_cards = "".join(
        f'<div class="thesis-card {"pos" if h.get("tone")=="positive" else ("neg" if h.get("tone")=="negative" else "neu")}">'
        f'<strong>{_esc(h.get("label") or "Nhận định")}</strong>'
        f'<span>{_esc(h.get("text") or "")}</span></div>'
        for h in (comm.get("highlights") or [])[:3]
    )

    pages: list[str] = []

    chg_cls = "up" if (chg_pct or 0) > 0 else ("down" if (chg_pct or 0) < 0 else "")
    p1 = f"""
    <div class="hero">
      <div class="hero-left">
        <div class="hero-sub">{_esc(exchange)} · {_esc(sector)}</div>
        <div class="hero-title">{ticker}</div>
        <div class="hero-company">{_esc(comp_name)}</div>
      </div>
      <div class="hero-right">
        <div class="hero-price">{_fmt_num(disp_px, 0)} <span style="font-size:12px;font-weight:600">VND</span></div>
        <div class="hero-chg {chg_cls}">{_fmt_pct(chg_pct)} · {_esc(px_source)} ({_esc(px_date)})</div>
      </div>
    </div>

    <div class="grid4" style="margin-bottom:10px">
      <div class="kpi"><span>Trạng thái X10</span><strong>{_action_badge(signal.get("final_action"))}</strong><small>Ngày TH: {_fmt_day(signal.get("signal_date"))}</small></div>
      <div class="kpi"><span>Điểm X10 tổng hợp</span><strong>{_fmt_num(signal.get("unified_score"), 1)} <small style="display:inline">/ 100</small></strong><small>FA: {_fmt_num(signal.get("fa_score"), 1)} · TA: {_fmt_num(signal.get("ta_score"), 1)}</small></div>
      <div class="kpi"><span>GTGD TB 20 phiên</span><strong>{_fmt_money(adv20)}</strong><small>Tỷ lệ KL: {_fmt_num(signal.get("volume_ratio"), 2)}×</small></div>
      <div class="kpi"><span>Vốn hóa thị trường</span><strong>{_fmt_money(mcap_val)}</strong><small>Độ phủ FA: {_fmt_pct(signal.get("fa_coverage"), 0, signed=False)}</small></div>
    </div>

    <div class="grid2" style="margin-bottom:10px">
      <div class="card">
        <div class="eyebrow">Điểm thành phần X10 (20% FA · 80% TA)</div>
        <h2>Phân rã hệ thống chấm điểm</h2>
        {score_svg or '<p class="muted">Chưa có đủ điểm thành phần X10.</p>'}
      </div>
      <div class="card tint">
        <div class="eyebrow">Quyết định định lượng</div>
        <h2>Lý do tín hiệu & Hiệu suất giá</h2>
        <p><strong>Diễn giải:</strong> {_esc(signal.get("decision_reason") or "Chưa có tín hiệu từ bộ máy X10.")}</p>
        <table>
          <thead><tr><th>Khung thời gian</th><th>Hiệu suất</th><th>Trạng thái</th></tr></thead>
          <tbody>
            <tr><td>3 tháng (R3M)</td><td class="{'pos' if (_fin(signal.get('r_3m')) or 0)>=0 else 'neg'}">{_fmt_pct(signal.get('r_3m'))}</td><td>{'Tích cực' if (_fin(signal.get('r_3m')) or 0)>0 else 'Trung tính/Âm'}</td></tr>
            <tr><td>6 tháng (R6M)</td><td class="{'pos' if (_fin(signal.get('r_6m')) or 0)>=0 else 'neg'}">{_fmt_pct(signal.get('r_6m'))}</td><td>RS 6M: {_fmt_num(signal.get('rs_6m'), 2)}</td></tr>
            <tr><td>12 tháng (R12M)</td><td class="{'pos' if (_fin(signal.get('r_12m')) or 0)>=0 else 'neg'}">{_fmt_pct(signal.get('r_12m'))}</td><td>MA200: {_fmt_num(signal.get('ma200'), 0)}</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="analysis-box">
      <div class="analysis-title">Nhận định tổng quan & Luận điểm phân tích · {_esc(comm.get("headline") or "")}</div>
      <p>{_esc(comm.get("executive_summary") or "")}</p>
      {f'<div class="thesis-grid">{thesis_cards}</div>' if thesis_cards else ''}
    </div>

    <div class="card">
      <div class="eyebrow">Chỉ số cơ bản & Định giá nhanh</div>
      <div class="grid3" style="margin-top:4px">
        <div class="kpi"><span>P/E</span><strong>{_fmt_num(pe_val, 2)}</strong><small>Giá / Thu nhập</small></div>
        <div class="kpi"><span>P/B</span><strong>{_fmt_num(pb_val, 2)}</strong><small>Giá / Giá trị sổ sách</small></div>
        <div class="kpi"><span>ROE (TTM/Năm)</span><strong>{_fmt_pct(roe_val, 1, signed=False)}</strong><small>Hiệu quả vốn CSH</small></div>
        <div class="kpi"><span>ROA</span><strong>{_fmt_pct(roa_val, 1, signed=False)}</strong><small>Sinh lời tổng tài sản</small></div>
        <div class="kpi"><span>ROIC</span><strong>{_fmt_pct(roic_val, 1, signed=False)}</strong><small>Hiệu quả vốn đầu tư</small></div>
        <div class="kpi"><span>Nợ / VCSH (D/E)</span><strong>{_fmt_num(de_val, 2)}</strong><small>Đòn bẩy tài chính</small></div>
      </div>
    </div>
    """
    pages.append(("Tổng quan", p1))

    gate_badge = lambda ok: '<span class="badge badge-buy">ĐẠT</span>' if ok else '<span class="badge badge-neutral">CHƯA ĐẠT</span>'
    gate_rows = [
        ("Unified Score ≥ 60", (_fin(signal.get("unified_score")) or 0) >= 60, f"{_fmt_num(signal.get('unified_score'), 1)} / 60"),
        ("TA Status READY", str(signal.get("ta_status") or "").upper() == "READY", str(signal.get("ta_status") or "Chưa có")),
        ("Thanh khoản TB20 ≥ 2 tỷ/phiên", (_fin(adv20) or 0) >= 2e9, _fmt_money(adv20)),
        ("Xu hướng VN-Index (MA50)", bool(signal.get("market_bull")), "Tích cực" if signal.get("market_bull") else "Phòng thủ"),
        ("Xu hướng & Cấu trúc MA", bool(signal.get("trend_pass")), f"MA50: {_fmt_num(signal.get('ma50'), 0)} · MA200: {_fmt_num(signal.get('ma200'), 0)}"),
        ("Sức mạnh tương đối RS6M", bool(signal.get("rs_pass")), f"RS6M: {_fmt_num(signal.get('rs_6m'), 2)}"),
        ("Động lượng & Vượt đỉnh 20P", bool(signal.get("momentum_pass")) and bool(signal.get("breakout_pass")), f"Đỉnh 20P: {_fmt_num(signal.get('high_close20'), 0)}"),
        ("Xác nhận khối lượng", bool(signal.get("volume_pass")), f"Ratio: {_fmt_num(signal.get('volume_ratio'), 2)}×"),
    ]
    gate_html = "".join(
        f"<tr><td>{_esc(label)}</td><td style='text-align:center'>{gate_badge(ok)}</td><td>{_esc(val)}</td></tr>"
        for label, ok, val in gate_rows
    )
    p2 = f"""
    <div class="eyebrow">02 / PHÂN TÍCH KỸ THUẬT & THỊ TRƯỜNG</div>
    <h1>Diễn biến giá, MA & So sánh VN-Index</h1>
    <div class="chart-box">
      <h3>Biểu đồ giá & Đường trung bình động (140 phiên gần nhất · dữ liệu X10)</h3>
      {tech_svg or '<p class="muted">Chưa đủ dữ liệu giá ngày để vẽ biểu đồ kỹ thuật.</p>'}
    </div>
    <div class="chart-box">
      <h3>Sức mạnh tương đối so với VN-Index (Chuẩn hóa gốc 100 · cùng ngày giao dịch)</h3>
      {rel_svg or '<p class="muted">Chưa đủ phiên chung để so sánh với VN-Index.</p>'}
    </div>
    <div class="analysis-box">
      <div class="analysis-title">Nhận xét Kỹ thuật & Xu hướng dòng tiền</div>
      <p>{_esc(comm.get("technical_commentary") or "")}</p>
    </div>
    <div class="card">
      <h3>Kiểm tra các điều kiện định lượng X10 (6 cổng MUA & bộ lọc TA)</h3>
      <table><thead><tr><th>Điều kiện</th><th style="text-align:center">Trạng thái</th><th>Giá trị thực tế</th></tr></thead><tbody>{gate_html}</tbody></table>
    </div>
    """
    pages.append(("Kỹ thuật & Thị trường", p2))

    if depth == "full":
        fa_rows = [
            ("Chất lượng doanh nghiệp (40%)", signal.get("quality_score"), signal.get("quality_coverage")),
            ("Tăng trưởng (25%)", signal.get("growth_score"), signal.get("growth_coverage")),
            ("Định giá (20%)", signal.get("value_score"), signal.get("value_coverage")),
            ("An toàn tài chính (15%)", signal.get("safety_score"), signal.get("safety_coverage")),
        ]
        fa_html = "".join(
            f"<tr><td>{_esc(name)}</td><td>{_fmt_num(sc, 1)}</td><td>{_fmt_pct(cov, 0, signed=False)}</td></tr>"
            for name, sc, cov in fa_rows
        )
        p3 = f"""
        <div class="eyebrow">03 / KẾT QUẢ KINH DOANH & TÀI CHÍNH</div>
        <h1>Tài chính đa kỳ & 4 Trụ cột FA X10</h1>
        <div class="chart-box">
          <h3>Xu hướng Doanh thu, Lợi nhuận sau thuế & Dòng tiền kinh doanh (BCTC năm)</h3>
          {fin_svg or '<p class="muted">Chưa đủ kỳ BCTC năm để vẽ biểu đồ xu hướng.</p>'}
        </div>
        <div class="analysis-box">
          <div class="analysis-title">Đánh giá Sức khỏe Tài chính & Kết quả kinh doanh</div>
          <p>{_esc(comm.get("financial_commentary") or "")}</p>
        </div>
        <div class="grid2" style="margin-bottom:8px">
          <div class="card">
            <h3>Báo cáo tài chính năm (Tỷ VND)</h3>
            {_fin_table_html(annual, limit_periods=4, is_bank=is_bank)}
          </div>
          <div class="card">
            <h3>Báo cáo tài chính quý gần nhất (Tỷ VND)</h3>
            {_fin_table_html(quarterly, limit_periods=4, is_bank=is_bank)}
          </div>
        </div>
        <div class="card">
          <h3>Chi tiết 4 nhóm điểm Cơ bản (FA hiệu dụng = {_fmt_num(signal.get('effective_fa'), 1)}/100)</h3>
          <table><thead><tr><th>Nhóm tiêu chí</th><th>Điểm nhóm</th><th>Độ phủ dữ liệu</th></tr></thead><tbody>{fa_html}</tbody></table>
        </div>
        """
        pages.append(("Kết quả kinh doanh", p3))

        ind_name = industry_val.get("industry") or company.get("industry") or sector
        ind_pe = _fin(industry_val.get("median_pe"))
        ind_pb = _fin(industry_val.get("median_pb"))
        ind_roe = _fin(industry_val.get("median_roe"))
        act_rows = "".join(
            f"<tr><td>{_fmt_day(a.get('ex_date'))}</td><td>{_esc(a.get('action_type') or '—')}</td>"
            f"<td>{_fmt_num(a.get('cash_dividend'), 0, '—')}</td><td>{_fmt_num(a.get('stock_ratio'), 2, '—')}</td></tr>"
            for a in actions[:5]
        )
        bids = (ssi_quote.get("bids") or [])[:3]
        asks = (ssi_quote.get("asks") or [])[:3]
        book_rows = "".join(
            f"<tr><td>{_fmt_num((bids[i] if i < len(bids) else {}).get('quantity'), 0, '—')}</td>"
            f"<td class='pos'>{_fmt_num((bids[i] if i < len(bids) else {}).get('price'), 0, '—')}</td>"
            f"<td class='neg'>{_fmt_num((asks[i] if i < len(asks) else {}).get('price'), 0, '—')}</td>"
            f"<td>{_fmt_num((asks[i] if i < len(asks) else {}).get('quantity'), 0, '—')}</td></tr>"
            for i in range(max(len(bids), len(asks), 1))
        ) if (bids or asks) else "<tr><td colspan='4' style='text-align:center' class='muted'>Chưa có dữ liệu 3 bước giá live từ SSI.</td></tr>"
        ssi_events = (ssi_snap.get("events") or [])[:5]
        ssi_ev_html = "".join(
            f"<li><strong>{_fmt_day(ev.get('issue_date') or ev.get('exright_date') or ev.get('record_date') or ev.get('publicDate') or ev.get('exRightDate'))}:</strong> "
            f"{_esc(ev.get('event_title') or ev.get('eventName') or ev.get('eventTitle') or ev.get('note') or 'Sự kiện SSI')}</li>"
            for ev in ssi_events
        )
        p4 = f"""
        <div class="eyebrow">04 / ĐỊNH GIÁ NGÀNH, SỰ KIỆN & DÒNG TIỀN SSI</div>
        <h1>Định giá tương đối & Giao dịch khối ngoại</h1>
        <div class="grid2" style="margin-bottom:8px">
          <div class="card">
            <h3>So sánh định giá với Trung vị ngành ({_esc(ind_name)})</h3>
            <table>
              <thead><tr><th>Chỉ số</th><th>{_esc(ticker)}</th><th>Trung vị ngành</th></tr></thead>
              <tbody>
                <tr><td>P/E</td><td>{_fmt_num(pe_val, 2)}</td><td>{_fmt_num(ind_pe, 2)}</td></tr>
                <tr><td>P/B</td><td>{_fmt_num(pb_val, 2)}</td><td>{_fmt_num(ind_pb, 2)}</td></tr>
                <tr><td>ROE</td><td>{_fmt_pct(roe_val, 1, signed=False)}</td><td>{_fmt_pct(ind_roe, 1, signed=False)}</td></tr>
              </tbody>
            </table>
          </div>
          <div class="card">
            <h3>Sổ lệnh SSI 3 bước giá (Snapshot hiện có)</h3>
            <table>
              <thead><tr><th>KL Mua</th><th>Giá Mua</th><th>Giá Bán</th><th>KL Bán</th></tr></thead>
              <tbody>{book_rows}</tbody>
            </table>
          </div>
        </div>
        <div class="analysis-box">
          <div class="analysis-title">Nhận xét Định giá tương đối & Dòng tiền Khối ngoại</div>
          <p>{_esc(comm.get("valuation_flow_commentary") or "")}</p>
        </div>
        <div class="chart-box">
          <h3>Dòng tiền khối ngoại mua/bán ròng các phiên gần đây (SSI)</h3>
          {for_svg or '<p class="muted">Chưa có chuỗi giao dịch khối ngoại gần đây.</p>'}
        </div>
        <div class="grid2">
          <div class="card">
            <h3>Sự kiện quyền & Cổ tức (Kho X10)</h3>
            {f'<table><thead><tr><th>Ngày GDKHQ</th><th>Loại</th><th>Cổ tức tiền</th><th>Tỷ lệ CP</th></tr></thead><tbody>{act_rows}</tbody></table>' if act_rows else '<p class="muted">Chưa ghi nhận sự kiện doanh nghiệp gần đây.</p>'}
          </div>
          <div class="card">
            <h3>Công bố sự kiện từ SSI</h3>
            {f'<ul style="padding-left:15px;margin:4px 0;font-size:9.8px">{ssi_ev_html}</ul>' if ssi_ev_html else '<p class="muted">Chưa có bản tin sự kiện từ SSI cho mã này.</p>'}
          </div>
        </div>
        """
        pages.append(("Định giá & Dòng tiền", p4))

    sent_sum = news_meta.get("sentiment_summary") or {}
    digest_box = _render_digest_pdf_box(news_meta.get("digest") or {}, f"Tóm tắt nhanh cổ phiếu {ticker}") if include_news else ""
    if not include_news:
        news_body = '<div class="note-box">Người dùng chọn chế độ xuất báo cáo không bao gồm phần quét tin tức trực tuyến.</div>'
    elif not news_items:
        news_body = '<div class="note-box">Chưa thu thập được tin tức tài chính mới hoặc đã xác thực cho mã này tại thời điểm xuất báo cáo.</div>'
    else:
        max_cards = 4 if (depth == "full" and digest_box) else (7 if depth == "full" else 2)
        cards_html = []
        for item in news_items[:max_cards]:
            s_code = item.get("sentiment", "neutral")
            item_cls = "pos-item" if s_code == "positive" else ("neg-item" if s_code == "negative" else "")
            s_badge = "badge-buy" if s_code == "positive" else ("badge-exit" if s_code == "negative" else "badge-neutral")
            summary_txt = item.get("summary") or ""
            cards_html.append(
                f'<div class="news-item {item_cls}">'
                f'<div class="news-meta">'
                f'<span class="badge badge-watch">{_esc(item.get("source") or "Báo tài chính")}</span>'
                f'<span class="badge {s_badge}">{_esc(item.get("sentiment_label") or "Trung tính")}</span>'
                f'<span>{_esc(item.get("category") or "Doanh nghiệp")}</span>'
                f'<span>· {_esc(item.get("published_at") or "Mới cập nhật")}</span>'
                f'</div>'
                f'<div class="news-title">{_esc(item.get("title"))}</div>'
                f'{f"<p>{_esc(summary_txt)}</p>" if summary_txt else ""}'
                f'<div class="news-url">{_esc(item.get("url"))}</div>'
                f'</div>'
            )
        news_body = (
            f'<div class="grid3" style="margin-bottom:8px">'
            f'<div class="kpi"><span>Tin Tích cực</span><strong class="pos">{sent_sum.get("positive", 0)}</strong></div>'
            f'<div class="kpi"><span>Tin Trung tính</span><strong class="flat">{sent_sum.get("neutral", 0)}</strong></div>'
            f'<div class="kpi"><span>Tin Tiêu cực</span><strong class="neg">{sent_sum.get("negative", 0)}</strong></div>'
            f'</div>'
            + digest_box
            + "".join(cards_html)
        )
    p_news = f"""
    <div class="eyebrow">05 / TIN TỨC TRỰC TUYẾN & TÂM LÝ THỊ TRƯỜNG</div>
    <h1>Điểm tin tài chính quét đa nguồn ({ticker})</h1>
    <p class="muted" style="margin-bottom:8px">Tổng hợp từ CafeF, Tin Nhanh Chứng Khoán, VnEconomy, VnExpress Kinh doanh & Google News RSS · Lọc nhiễu tự động & Phân loại theo từ khóa định lượng.</p>
    {news_body}
    """
    if depth == "full":
        pages.append(("Tin tức trực tuyến", p_news))

    clean_report_lines = [line.strip() for line in raw_report_text.splitlines() if line.strip()]
    compact_report = "\n".join(clean_report_lines)
    clip_lim = 1250 if depth == "full" else 750
    clipped_report = compact_report[:clip_lim] + ("\n… (xem đầy đủ trên nền tảng web X10)" if len(compact_report) > clip_lim else "")
    risk_items_html = "".join(f"<li>{_esc(r)}</li>" for r in (comm.get("risks_and_watch") or [])[:4])
    risk_box_html = (
        f'<div class="analysis-box"><div class="analysis-title">Rủi ro trọng yếu & Điểm cần theo dõi</div>'
        f'<ul class="risk-list">{risk_items_html}</ul></div>'
        if risk_items_html else ""
    )
    missing_items = []
    if _fin(signal.get("fa_coverage")) is not None and float(signal["fa_coverage"]) < 0.7:
        missing_items.append(f"Độ phủ FA đạt {_fmt_pct(signal.get('fa_coverage'), 0, signed=False)} (< 70%), điểm FA được co về trung tâm 50 theo quy tắc gốc.")
    if not annual:
        missing_items.append("Chưa có đầy đủ bảng BCTC năm trong kho.")
    if not quarterly:
        missing_items.append("Chưa có dữ liệu BCTC quý gần nhất.")
    if not for_svg:
        missing_items.append("Chưa tích lũy đủ lịch sử giao dịch khối ngoại nhiều phiên từ SSI.")
    missing_html = "".join(f"<li>{_esc(m)}</li>" for m in missing_items) or "<li>Dữ liệu cốt lõi cho tín hiệu ngày đã sẵn sàng trong kho X10.</li>"

    p_end = f"""
    <div class="eyebrow">06 / BÁO CÁO GỐC X10, KIỂM SOÁT RỦI RO & PHƯƠNG PHÁP</div>
    <h1>Rủi ro trọng yếu, Nguyên văn X10 & Miễn trừ trách nhiệm</h1>
    {risk_box_html}
    {"" if depth == "full" else f"<h2>Tin tức nổi bật</h2>{news_body}"}
    <div class="card" style="margin-bottom:8px">
      <h3>Nguyên văn phân tích từ bộ máy X10 (stock_report)</h3>
      <div class="report-text">{_esc(clipped_report or "Chưa có bản thuyết minh văn bản cho mã này.")}</div>
    </div>
    <div class="card tint" style="margin-bottom:8px">
      <h3>Kiểm tra khoảng trống dữ liệu & Minh bạch nguồn</h3>
      <ul style="padding-left:16px;margin:4px 0">{missing_html}</ul>
    </div>
    <div class="note-box">
      <strong>Tuyên bố học thuật & Miễn trừ trách nhiệm:</strong> Báo cáo được khởi tạo tự động bởi X10 Investment Lab tại thời điểm {_esc(generated_at)} (giờ Việt Nam). Mọi tín hiệu MUA / NẮM GIỮ / THOÁT là kết quả lọc định lượng (20% FA + 80% TA), KHÔNG phải khuyến nghị mua bán hay tư vấn đầu tư cá nhân. Không ghép giá intraday vào chuỗi kiểm thử quá khứ; mọi giá trị thiếu được giữ trống hoặc ghi “Chưa có”.
    </div>
    """
    pages.append(("Phương pháp & Rủi ro", p_end))

    total = len(pages)
    rendered_pages = [
        _page_wrap(i, total, f"{ticker} · {label} · {generated_at[:10]}", content)
        for i, (label, content) in enumerate(pages, 1)
    ]
    return f'<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>X10 Research · {ticker}</title><style>{_REPORT_CSS}</style></head><body>{"".join(rendered_pages)}</body></html>'


def render_market_html(bundle: dict[str, Any], *, include_news: bool = True) -> str:
    """Render a 3-page A4 Market Digest PDF report."""
    summary = bundle.get("market_summary") or {}
    pro = bundle.get("market_pro") or {}
    discover_data = bundle.get("discover") or {}
    news_items = (bundle.get("news") or []) if include_news else []
    news_meta = bundle.get("news_meta") or {}
    generated_at = str(bundle.get("generated_at") or datetime.now(VN).strftime("%Y-%m-%d %H:%M"))
    mcomm = (
        bundle.get("commentary")
        if isinstance(bundle.get("commentary"), dict) and bundle["commentary"].get("session_sector_commentary")
        else report_commentary.build_market_commentary(bundle, use_ai=False)
    )

    sectors = pro.get("sector_leaders") or discover_data.get("sectors") or []
    sector_svg = chart_sector_bars(sectors)
    breadth = pro.get("breadth") or discover_data.get("breadth") or {}
    imp = pro.get("vnindex_impact") or {}
    gainers = (imp.get("gainers") or [])[:6]
    losers = (imp.get("losers") or [])[:6]

    imp_rows = ""
    for i in range(max(len(gainers), len(losers), 1)):
        g = gainers[i] if i < len(gainers) else {}
        l = losers[i] if i < len(losers) else {}
        imp_rows += (
            f"<tr>"
            f"<td><b>{_esc(g.get('ticker', '—'))}</b></td><td class='pos'>+{_fmt_num(g.get('impact_points'), 2, '—')}</td>"
            f"<td><b>{_esc(l.get('ticker', '—'))}</b></td><td class='neg'>{_fmt_num(l.get('impact_points'), 2, '—')}</td>"
            f"</tr>"
        )
    p1 = f"""
    <div class="hero">
      <div class="hero-left">
        <div class="hero-sub">TỔNG QUAN THỊ TRƯỜNG CHỨNG KHOÁN VIỆT NAM</div>
        <div class="hero-title">Bản tin Thị trường X10</div>
        <div class="hero-company">Chế độ thị trường: {_esc(summary.get("regime") or "CHƯA XÁC ĐỊNH")} · Phiên {_fmt_day(summary.get("date") or discover_data.get("as_of"))}</div>
      </div>
      <div class="hero-right">
        <div class="hero-price">{_fmt_num(summary.get("close"), 2)} <span style="font-size:12px">điểm</span></div>
        <div class="hero-chg {'up' if (_fin(summary.get('return_1d')) or 0)>=0 else 'down'}">{_fmt_pct(summary.get("return_1d"))} · VN-Index</div>
      </div>
    </div>

    <div class="grid4" style="margin-bottom:8px">
      <div class="kpi"><span>Số mã tăng</span><strong class="pos">{breadth.get("advancing", 0)}</strong><small>Trong rổ quan sát</small></div>
      <div class="kpi"><span>Số mã tham chiếu</span><strong class="flat">{breadth.get("unchanged", 0)}</strong><small>Đứng giá</small></div>
      <div class="kpi"><span>Số mã giảm</span><strong class="neg">{breadth.get("declining", 0)}</strong><small>Sắc đỏ</small></div>
      <div class="kpi"><span>Thanh khoản VN-Index</span><strong>{_fmt_num((_fin(summary.get("volume")) or 0) / 1e6, 1)} <small style="display:inline">tr CP</small></strong><small>MA50: {_fmt_num(summary.get("ma50"), 1)}</small></div>
    </div>

    <div class="analysis-box">
      <div class="analysis-title">Nhận định phiên giao dịch & Diễn biến ngành · {_esc(mcomm.get("headline") or "")}</div>
      <p>{_esc(mcomm.get("session_sector_commentary") or "")}</p>
    </div>

    <div class="chart-box">
      <h3>Biến động 12 nhóm ngành chuẩn Việt Nam</h3>
      {sector_svg or '<p class="muted">Chưa có dữ liệu ngành.</p>'}
    </div>

    <div class="card">
      <h3>Nhóm cổ phiếu tác động mạnh nhất lên VN-Index (Ước tính điểm)</h3>
      <table><thead><tr><th>Đóng góp tăng</th><th>Điểm</th><th>Đóng góp giảm</th><th>Điểm</th></tr></thead><tbody>{imp_rows}</tbody></table>
    </div>
    """

    ft = pro.get("foreign_top") or {}
    f_buy = (ft.get("net_buy") or [])[:5]
    f_sell = (ft.get("net_sell") or [])[:5]
    f_rows = ""
    for i in range(max(len(f_buy), len(f_sell), 1)):
        b = f_buy[i] if i < len(f_buy) else {}
        s = f_sell[i] if i < len(f_sell) else {}
        f_rows += (
            f"<tr><td><b>{_esc(b.get('ticker', '—'))}</b></td><td class='pos'>{_fmt_money(b.get('net_value'), '—')}</td>"
            f"<td><b>{_esc(s.get('ticker', '—'))}</b></td><td class='neg'>{_fmt_money(s.get('net_value'), '—')}</td></tr>"
        )
    leaders = sorted(discover_data.get("items") or [], key=lambda r: _fin(r.get("unified_score")) or -1, reverse=True)[:10]
    leader_rows = "".join(
        f"<tr><td><b>{_esc(r.get('ticker'))}</b></td><td>{_esc(str(r.get('sector') or '')[:18])}</td>"
        f"<td>{_fmt_num(r.get('close'), 0)}</td><td class=\"{'pos' if (_fin(r.get('change_pct')) or 0)>=0 else 'neg'}\">{_fmt_pct(r.get('change_pct'))}</td>"
        f"<td><strong>{_fmt_num(r.get('unified_score'), 1)}</strong></td><td>{_fmt_num(r.get('ta_score'), 0)}</td>"
        f"<td>{_fmt_money(r.get('trading_value'))}</td><td>{_action_badge(r.get('final_action'))}</td></tr>"
        for r in leaders
    )
    watch_html = "".join(f"<li>{_esc(w)}</li>" for w in (mcomm.get("key_watch_points") or [])[:3])
    p2 = f"""
    <div class="eyebrow">02 / DÒNG TIỀN KHỐI NGOẠI & BẢNG XẾP HẠNG X10</div>
    <h1>Khối ngoại SSI Live & Top cổ phiếu dẫn đầu bộ lọc X10</h1>
    <div class="grid3" style="margin-bottom:8px">
      <div class="kpi"><span>Khối ngoại mua (Live)</span><strong class="pos">{_fmt_money(ft.get("total_buy"))}</strong></div>
      <div class="kpi"><span>Khối ngoại bán (Live)</span><strong class="neg">{_fmt_money(ft.get("total_sell"))}</strong></div>
      <div class="kpi"><span>Khối ngoại ròng</span><strong>{_fmt_money(ft.get("total_net"))}</strong></div>
    </div>
    <div class="card" style="margin-bottom:8px">
      <h3>Top mua ròng & bán ròng khối ngoại (SSI Live)</h3>
      <table><thead><tr><th>Mua ròng mạnh</th><th>Giá trị</th><th>Bán ròng mạnh</th><th>Giá trị</th></tr></thead><tbody>{f_rows}</tbody></table>
    </div>
    <div class="analysis-box">
      <div class="analysis-title">Nhận xét Dòng tiền Khối ngoại & Cổ phiếu dẫn dắt X10</div>
      <p>{_esc(mcomm.get("flow_leadership_commentary") or "")}</p>
      {f'<ul class="risk-list">{watch_html}</ul>' if watch_html else ''}
    </div>
    <div class="card">
      <h3>Top 10 cổ phiếu điểm tổng hợp X10 cao nhất</h3>
      <table>
        <thead><tr><th>Mã</th><th>Ngành</th><th>Giá</th><th>Biến động</th><th>Điểm X10</th><th>TA</th><th>GTGD</th><th>Trạng thái</th></tr></thead>
        <tbody>{leader_rows or "<tr><td colspan='8' style='text-align:center'>Chưa có dữ liệu bảng xếp hạng.</td></tr>"}</tbody>
      </table>
    </div>
    """

    sent_sum = news_meta.get("sentiment_summary") or {}
    digest_box = _render_digest_pdf_box(news_meta.get("digest") or {}, "Bản tin Tổng hợp thị trường")
    cards_html = []
    for item in news_items[:(4 if digest_box else 6)]:
        s_code = item.get("sentiment", "neutral")
        item_cls = "pos-item" if s_code == "positive" else ("neg-item" if s_code == "negative" else "")
        s_badge = "badge-buy" if s_code == "positive" else ("badge-exit" if s_code == "negative" else "badge-neutral")
        cards_html.append(
            f'<div class="news-item {item_cls}">'
            f'<div class="news-meta">'
            f'<span class="badge badge-watch">{_esc(item.get("source") or "Báo tài chính")}</span>'
            f'<span class="badge {s_badge}">{_esc(item.get("sentiment_label") or "Trung tính")}</span>'
            f'<span>{_esc(item.get("category") or "Thị trường")}</span>'
            f'<span>· {_esc(item.get("published_at") or "Mới cập nhật")}</span>'
            f'</div>'
            f'<div class="news-title">{_esc(item.get("title"))}</div>'
            f'<div class="news-url">{_esc(item.get("url"))}</div>'
            f'</div>'
        )
    p3 = f"""
    <div class="eyebrow">03 / ĐIỂM TIN TÀI CHÍNH TRỰC TUYẾN</div>
    <h1>Tin tức chứng khoán & Kinh tế vĩ mô mới nhất</h1>
    <div class="grid3" style="margin-bottom:8px">
      <div class="kpi"><span>Tin Tích cực</span><strong class="pos">{sent_sum.get("positive", 0)}</strong></div>
      <div class="kpi"><span>Tin Trung tính</span><strong class="flat">{sent_sum.get("neutral", 0)}</strong></div>
      <div class="kpi"><span>Tin Tiêu cực</span><strong class="neg">{sent_sum.get("negative", 0)}</strong></div>
    </div>
    {digest_box}
    {"".join(cards_html) or '<div class="note-box">Chưa có tin tức mới tại thời điểm xuất bản tin.</div>'}
    <div class="note-box">
      <strong>Ghi chú:</strong> Bản tin thị trường tổng hợp tại {_esc(generated_at)} từ dữ liệu EOD/tín hiệu X10, luồng SSI FastConnect và nguồn báo chí tài chính Việt Nam công khai. Tài liệu phục vụ theo dõi định lượng, không phải tư vấn đầu tư.
    </div>
    """

    pages = [
        ("Toàn cảnh & 12 ngành", p1),
        ("Khối ngoại & Top X10", p2),
        ("Tin tức thị trường", p3),
    ]
    total = len(pages)
    rendered = [
        _page_wrap(i, total, f"THỊ TRƯỜNG VN · {label} · {generated_at[:10]}", body)
        for i, (label, body) in enumerate(pages, 1)
    ]
    return f'<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>X10 Bản tin Thị trường</title><style>{_REPORT_CSS}</style></head><body>{"".join(rendered)}</body></html>'


def html_to_pdf_bytes(markup: str, *, timeout: float = 25.0) -> bytes:
    """Render HTML report markup to A4 PDF bytes via headless Chromium/Edge."""
    import sys
    if not _PDF_SEM.acquire(timeout=timeout):
        raise TimeoutError("Đang có một tiến trình xuất báo cáo PDF khác. Vui lòng thử lại sau vài giây.")
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            launch_args = ["--no-sandbox", "--disable-dev-shm-usage"]
            if sys.platform.startswith("win"):
                try:
                    browser = pw.chromium.launch(channel="msedge", headless=True, args=launch_args)
                except Exception:
                    browser = pw.chromium.launch(headless=True, args=launch_args)
            else:
                browser = pw.chromium.launch(headless=True, args=launch_args)
            try:
                page = browser.new_page(viewport={"width": 1120, "height": 1584})
                page.set_content(markup, wait_until="load")
                page.evaluate("document.fonts.ready")
                return page.pdf(format="A4", print_background=True, prefer_css_page_size=True)
            finally:
                browser.close()
    finally:
        _PDF_SEM.release()
