"""Institutional brokerage-style Vietnamese analytical commentary for X10 reports & PDFs."""
from __future__ import annotations

from datetime import datetime
import json
import logging
import math
import re
from typing import Any

from .store import VN, symbol

LOG = logging.getLogger("x10web.commentary")

_ACTION_LABELS = {
    "BUY": "MUA ĐỊNH LƯỢNG",
    "WATCH": "THEO DÕI",
    "HOLD": "NẮM GIỮ",
    "EXIT": "THOÁT / THẬN TRỌNG",
}


def _fin(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        num = float(value)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _fmt_num(value: Any, digits: int = 1, fallback: str = "Chưa có") -> str:
    num = _fin(value)
    if num is None:
        return fallback
    return f"{num:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_pct(value: Any, digits: int = 1, signed: bool = True, fallback: str = "Chưa có") -> str:
    num = _fin(value)
    if num is None:
        return fallback
    pct = num * 100.0
    prefix = "+" if signed and pct > 0 else ""
    return f"{prefix}{pct:,.{digits}f}%".replace(",", "X").replace(".", ",").replace("X", ".")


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


def _strip_md(text: Any) -> str:
    txt = re.sub(r"[*`#]+", "", str(text or ""))
    return re.sub(r"\s+", " ", txt).strip()


def _rolling_mean_last(values: list[float], window: int) -> float | None:
    if len(values) < window or window <= 0:
        return None
    return sum(values[-window:]) / float(window)


def _latest_two_annual_items(annual: list[dict]) -> tuple[list[str], dict[str, dict[str, float]]]:
    """Pivot annual financial rows into newest-first periods and item_code->period->value."""
    periods: list[str] = []
    by_code: dict[str, dict[str, float]] = {}
    rows = sorted(
        [r for r in (annual or []) if r.get("row_valid", 1)],
        key=lambda r: str(r.get("period_end") or r.get("report_period") or ""),
        reverse=True,
    )
    for r in rows:
        p = str(r.get("report_period") or str(r.get("period_end") or "")[:4]).strip()
        code = str(r.get("item_code") or "").strip().lower()
        val = _fin(r.get("value"))
        if not p or not code or val is None:
            continue
        if p not in periods:
            periods.append(p)
        by_code.setdefault(code, {})
        if p not in by_code[code]:
            by_code[code][p] = val
    return periods, by_code


def _extract_stock_metrics(bundle: dict[str, Any]) -> dict[str, Any]:
    ticker = symbol(bundle.get("ticker") or "")
    company = bundle.get("company") or {}
    signal = bundle.get("signal") or {}
    snapshot = bundle.get("snapshot") or {}
    ssi_quote = bundle.get("quote") or {}
    prices = bundle.get("prices") or []
    annual = bundle.get("annual") or []
    foreign = bundle.get("foreign") or []
    industry_val = bundle.get("industry_valuation") or {}
    news_meta = bundle.get("news_meta") or {}

    comp_name = str(company.get("company_name") or signal.get("company_name") or ticker).strip()
    sector = str(company.get("sector") or signal.get("sector") or "Chưa phân ngành").strip()
    industry = str(industry_val.get("industry") or company.get("industry") or sector).strip()

    closes = [float(p["close"]) for p in prices if _fin(p.get("close")) is not None]
    live_px = _fin(ssi_quote.get("price"))
    eod_px = closes[-1] if closes else _fin(signal.get("close"))
    ref_px = live_px if live_px and live_px > 0 else eod_px

    ma20 = _rolling_mean_last(closes, 20)
    ma50 = _fin(signal.get("ma50")) or _rolling_mean_last(closes, 50)
    ma200 = _fin(signal.get("ma200")) or _rolling_mean_last(closes, 200)
    high20 = _fin(signal.get("high_close20")) or (max(closes[-20:]) if len(closes) >= 5 else None)

    dist_ma20 = ((ref_px - ma20) / ma20) if (ref_px and ma20 and ma20 > 0) else None
    dist_ma50 = ((ref_px - ma50) / ma50) if (ref_px and ma50 and ma50 > 0) else None
    dist_ma200 = ((ref_px - ma200) / ma200) if (ref_px and ma200 and ma200 > 0) else None
    dist_high20 = ((ref_px - high20) / high20) if (ref_px and high20 and high20 > 0) else None

    gates = {
        "market_bull": bool(signal.get("market_bull")),
        "trend_pass": bool(signal.get("trend_pass")),
        "rs_pass": bool(signal.get("rs_pass")),
        "momentum_pass": bool(signal.get("momentum_pass")),
        "breakout_pass": bool(signal.get("breakout_pass")),
        "volume_pass": bool(signal.get("volume_pass")),
    }
    gates_passed = sum(1 for v in gates.values() if v)

    periods, by_code = _latest_two_annual_items(annual)
    rev_map = by_code.get("revenue") or by_code.get("net_revenue") or by_code.get("toi") or {}
    ni_map = by_code.get("net_income") or by_code.get("profit_after_tax") or {}
    ocf_map = by_code.get("operating_cash_flow") or by_code.get("ocf") or {}

    latest_p = periods[0] if len(periods) >= 1 else None
    prev_p = periods[1] if len(periods) >= 2 else None
    rev_yoy = None
    ni_yoy = None
    if latest_p and prev_p:
        if rev_map.get(latest_p) is not None and rev_map.get(prev_p) and rev_map[prev_p] != 0:
            rev_yoy = (rev_map[latest_p] - rev_map[prev_p]) / abs(rev_map[prev_p])
        if ni_map.get(latest_p) is not None and ni_map.get(prev_p) and ni_map[prev_p] != 0:
            ni_yoy = (ni_map[latest_p] - ni_map[prev_p]) / abs(ni_map[prev_p])

    net_margin = None
    ocf_ratio = None
    if latest_p and rev_map.get(latest_p) and ni_map.get(latest_p) is not None and rev_map[latest_p] > 0:
        net_margin = ni_map[latest_p] / rev_map[latest_p]
    if latest_p and ni_map.get(latest_p) and ocf_map.get(latest_p) is not None and ni_map[latest_p] > 0:
        ocf_ratio = ocf_map[latest_p] / ni_map[latest_p]

    pillars = {
        "Chất lượng": _fin(signal.get("quality_score")),
        "Tăng trưởng": _fin(signal.get("growth_score")),
        "Định giá": _fin(signal.get("value_score")),
        "An toàn tài chính": _fin(signal.get("safety_score")),
    }
    valid_pillars = {k: v for k, v in pillars.items() if v is not None}
    best_pillar = max(valid_pillars.items(), key=lambda kv: kv[1]) if valid_pillars else None
    weak_pillar = min(valid_pillars.items(), key=lambda kv: kv[1]) if valid_pillars else None

    pe = _fin(snapshot.get("pe")) or _fin(signal.get("pe"))
    pb = _fin(snapshot.get("pb")) or _fin(signal.get("pb"))
    roe = _fin(snapshot.get("roe_ttm")) or _fin(signal.get("roe"))
    roa = _fin(snapshot.get("roa_ttm")) or _fin(signal.get("roa"))
    roic = _fin(signal.get("roic"))
    de_val = _fin(snapshot.get("debt_equity_ratio")) or _fin(signal.get("debt_equity"))
    ind_pe = _fin(industry_val.get("median_pe"))
    ind_pb = _fin(industry_val.get("median_pb"))
    ind_roe = _fin(industry_val.get("median_roe"))

    pe_diff_pct = ((pe - ind_pe) / ind_pe) if (pe and ind_pe and ind_pe > 0) else None
    pb_diff_pct = ((pb - ind_pb) / ind_pb) if (pb and ind_pb and ind_pb > 0) else None
    roe_spread_pp = ((roe - ind_roe) * 100.0) if (roe is not None and ind_roe is not None) else None

    f_vals = [_fin(x.get("net_value")) for x in foreign if _fin(x.get("net_value")) is not None]
    f_net_sum = sum(f_vals) if f_vals else None
    f_buy_days = sum(1 for v in f_vals if v > 0)
    f_sell_days = sum(1 for v in f_vals if v < 0)

    bids = ssi_quote.get("bids") or []
    asks = ssi_quote.get("asks") or []
    bid_qty = sum((_fin(b.get("quantity")) or 0.0) for b in bids[:3])
    ask_qty = sum((_fin(a.get("quantity")) or 0.0) for a in asks[:3])

    digest = news_meta.get("digest") if isinstance(news_meta.get("digest"), dict) else {}

    return {
        "ticker": ticker,
        "company_name": comp_name,
        "sector": sector,
        "industry": industry,
        "action": str(signal.get("final_action") or "").upper(),
        "action_vi": _ACTION_LABELS.get(str(signal.get("final_action") or "").upper(), "CHƯA XÁC ĐỊNH"),
        "decision_reason": str(signal.get("decision_reason") or "").strip(),
        "unified_score": _fin(signal.get("unified_score")),
        "fa_score": _fin(signal.get("fa_score")),
        "effective_fa": _fin(signal.get("effective_fa")),
        "fa_coverage": _fin(signal.get("fa_coverage")),
        "ta_score": _fin(signal.get("ta_score")),
        "ta_status": str(signal.get("ta_status") or "").upper(),
        "ref_px": ref_px,
        "ma20": ma20,
        "ma50": ma50,
        "ma200": ma200,
        "high20": high20,
        "dist_ma20": dist_ma20,
        "dist_ma50": dist_ma50,
        "dist_ma200": dist_ma200,
        "dist_high20": dist_high20,
        "r_3m": _fin(signal.get("r_3m")),
        "r_6m": _fin(signal.get("r_6m")),
        "r_12m": _fin(signal.get("r_12m")),
        "rs_6m": _fin(signal.get("rs_6m")),
        "volume_ratio": _fin(signal.get("volume_ratio")),
        "adv20": _fin(signal.get("avg_trading_value_20d")),
        "gates": gates,
        "gates_passed": gates_passed,
        "latest_annual_period": latest_p,
        "prev_annual_period": prev_p,
        "latest_revenue": rev_map.get(latest_p) if latest_p else None,
        "latest_net_income": ni_map.get(latest_p) if latest_p else None,
        "rev_yoy": rev_yoy,
        "ni_yoy": ni_yoy,
        "net_margin": net_margin,
        "ocf_ratio": ocf_ratio,
        "best_pillar": best_pillar,
        "weak_pillar": weak_pillar,
        "pe": pe,
        "pb": pb,
        "roe": roe,
        "roa": roa,
        "roic": roic,
        "de_val": de_val,
        "ind_pe": ind_pe,
        "ind_pb": ind_pb,
        "ind_roe": ind_roe,
        "pe_diff_pct": pe_diff_pct,
        "pb_diff_pct": pb_diff_pct,
        "roe_spread_pp": roe_spread_pp,
        "foreign_sessions": len(f_vals),
        "foreign_net_sum": f_net_sum,
        "foreign_buy_days": f_buy_days,
        "foreign_sell_days": f_sell_days,
        "bid_qty": bid_qty,
        "ask_qty": ask_qty,
        "news_headline": str(digest.get("headline") or "").strip(),
        "news_tone": str(digest.get("tone_label") or "").strip(),
    }


def _build_quant_stock_commentary(m: dict[str, Any]) -> dict[str, Any]:
    tk = m["ticker"]
    fa = m["fa_score"]
    ta = m["ta_score"]
    uni = m["unified_score"]

    fa_desc = (
        "vững chắc" if (fa or 0) >= 65 else ("trung bình khá" if (fa or 0) >= 50 else "còn khiêm tốn")
    ) if fa is not None else "chưa đủ dữ liệu"
    ta_desc = (
        "tích cực" if (ta or 0) >= 65 else ("trung tính" if (ta or 0) >= 45 else "đang chịu áp lực")
    ) if ta is not None else "chưa kích hoạt"

    headline = f"{tk}: Nền tảng cơ bản {fa_desc}, xu hướng kỹ thuật {ta_desc}"

    # Executive summary
    exec_parts: list[str] = []
    score_txt = (
        f"Mô hình X10 xếp hạng {tk} ở trạng thái {m['action_vi']} với điểm tổng hợp {_fmt_num(uni, 1)}/100 "
        f"(FA {_fmt_num(fa, 1)} · TA {_fmt_num(ta, 1)})."
        if uni is not None else f"{tk} hiện ở trạng thái {m['action_vi']} theo bộ quy tắc X10."
    )
    exec_parts.append(score_txt)

    if m["best_pillar"] and m["weak_pillar"]:
        exec_parts.append(
            f"Về nội tại doanh nghiệp, trụ cột {m['best_pillar'][0]} dẫn dắt điểm số ({_fmt_num(m['best_pillar'][1], 1)} điểm), "
            f"trong khi {m['weak_pillar'][0]} ({_fmt_num(m['weak_pillar'][1], 1)} điểm) là khía cạnh cần cải thiện."
        )
    if m["pe_diff_pct"] is not None:
        rel_word = "cao hơn" if m["pe_diff_pct"] > 0 else "thấp hơn"
        exec_parts.append(
            f"Cổ phiếu đang giao dịch ở mức P/E {_fmt_num(m['pe'], 2)}x ({rel_word} {_fmt_num(abs(m['pe_diff_pct'] * 100), 1)}% so với trung vị ngành {m['industry']})."
        )
    if not m["gates"]["market_bull"]:
        exec_parts.append("Bối cảnh VN-Index đang dưới MA50 khiến bộ lọc thị trường chung duy trì chế độ phòng thủ.")
    elif m["decision_reason"]:
        exec_parts.append(m["decision_reason"].rstrip(".") + ".")

    # Highlights (3 thesis boxes)
    pos_txt = ""
    if m["roe"] is not None and m["best_pillar"]:
        pos_txt = (
            f"Hiệu quả sinh lời ROE đạt {_fmt_pct(m['roe'], 1, signed=False)}, "
            f"nổi bật ở trụ cột {m['best_pillar'][0]} ({_fmt_num(m['best_pillar'][1], 1)} điểm)"
            + (f"; thanh khoản ổn định {_fmt_money(m['adv20'])}/phiên." if m["adv20"] else ".")
        )
    elif m["adv20"]:
        pos_txt = f"Thanh khoản bình quân 20 phiên đạt {_fmt_money(m['adv20'])} giúp cổ phiếu đáp ứng tiêu chuẩn quy mô giao dịch."
    else:
        pos_txt = "Doanh nghiệp có dữ liệu giao dịch niêm yết đầy đủ để theo dõi diễn biến giá theo ngày."

    neg_txt = ""
    if not m["gates"]["market_bull"]:
        neg_txt = "Thị trường chung (VN-Index) đang ở trạng thái phòng thủ dưới MA50"
        if m["dist_ma50"] is not None and m["dist_ma50"] < 0:
            neg_txt += f", đồng thời giá {tk} thấp hơn MA50 {_fmt_num(abs(m['dist_ma50'] * 100), 1)}%."
        else:
            neg_txt += ", hạn chế xác suất thành công của các điểm mua bứt phá."
    elif m["pe_diff_pct"] is not None and m["pe_diff_pct"] > 0.15:
        neg_txt = f"Định giá P/E {_fmt_num(m['pe'], 2)}x cao hơn {_fmt_num(m['pe_diff_pct'] * 100, 1)}% so với trung vị ngành ({_fmt_num(m['ind_pe'], 2)}x), thu hẹp biên an toàn nếu tăng trưởng chậm lại."
    elif m["fa_coverage"] is not None and m["fa_coverage"] < 0.7:
        neg_txt = f"Độ phủ dữ liệu cơ bản đạt {_fmt_pct(m['fa_coverage'], 0, signed=False)} (<70%), nên điểm FA bị co về vùng trung tính theo nguyên tắc thận trọng."
    else:
        neg_txt = f"Áp lực chốt lời quanh vùng đỉnh 20 phiên ({_fmt_num(m['high20'], 0)} đ) cần thêm xác nhận khối lượng."

    cond_txt = ""
    if not m["gates"]["market_bull"]:
        cond_txt = (
            f"VN-Index cần phục hồi lên trên MA50 và {tk} giữ vững cấu trúc xu hướng với khối lượng bùng nổ vượt MA20/đỉnh 20 phiên ({_fmt_num(m['high20'], 0)} đ)."
        )
    elif not m["gates"]["breakout_pass"] or not m["gates"]["volume_pass"]:
        cond_txt = f"Giá cần đóng cửa vượt vùng {_fmt_num(m['high20'], 0)} đ đi kèm tỷ lệ khối lượng vượt ngưỡng xác nhận dòng tiền."
    else:
        cond_txt = f"Duy trì đà tăng trưởng lợi nhuận và giữ vững nền hỗ trợ MA50 ({_fmt_num(m['ma50'], 0)} đ) trong các nhịp rung lắc."

    highlights = [
        {"label": "Điểm mạnh nổi bật", "tone": "positive", "text": pos_txt},
        {"label": "Điểm hạn chế", "tone": "negative", "text": neg_txt},
        {"label": "Điều kiện cải thiện", "tone": "neutral", "text": cond_txt},
    ]

    # Technical commentary
    tech_parts: list[str] = []
    if m["ref_px"] and m["ma50"] and m["ma200"]:
        rel50 = "trên" if (m["dist_ma50"] or 0) >= 0 else "dưới"
        rel200 = "trên" if (m["dist_ma200"] or 0) >= 0 else "dưới"
        tech_parts.append(
            f"Thị giá {tk} ({_fmt_num(m['ref_px'], 0)} đ) hiện giao dịch {rel50} MA50 ({_fmt_num(m['ma50'], 0)} đ, cách {_fmt_num((m['dist_ma50'] or 0) * 100, 1)}%) "
            f"và {rel200} MA200 ({_fmt_num(m['ma200'], 0)} đ, {_fmt_num((m['dist_ma200'] or 0) * 100, 1)}%)."
        )
    elif m["ref_px"]:
        tech_parts.append(f"Thị giá tham chiếu gần nhất của {tk} đạt {_fmt_num(m['ref_px'], 0)} đ với điểm kỹ thuật TA {_fmt_num(ta, 1)}/100.")
    if m["rs_6m"] is not None:
        rs_desc = "khỏe hơn mặt bằng chung" if m["rs_6m"] >= 1.0 else "yếu hơn VN-Index"
        tech_parts.append(
            f"Sức mạnh tương đối 6 tháng (RS6M) đạt {_fmt_num(m['rs_6m'], 2)} ({rs_desc}), hiệu suất 3T/6T/12T lần lượt là "
            f"{_fmt_pct(m['r_3m'])} / {_fmt_pct(m['r_6m'])} / {_fmt_pct(m['r_12m'])}."
        )
    if m["volume_ratio"] is not None or m["adv20"] is not None:
        tech_parts.append(
            f"Thanh khoản bình quân 20 phiên đạt {_fmt_money(m['adv20'])} với tỷ lệ khối lượng phiên gần nhất ở mức {_fmt_num(m['volume_ratio'], 2)}×; "
            f"tổng cộng {m['gates_passed']}/6 tiêu chí định lượng của mô hình X10 đang ở trạng thái đạt."
        )
    if m["high20"]:
        tech_parts.append(
            f"Vùng kháng cự ngắn hạn đáng chú ý nằm quanh đỉnh 20 phiên {_fmt_num(m['high20'], 0)} đ (cách {_fmt_num((m['dist_high20'] or 0) * 100, 1)}%)."
        )

    # Financial commentary
    fin_parts: list[str] = []
    if m["latest_annual_period"] and m["prev_annual_period"] and (m["rev_yoy"] is not None or m["ni_yoy"] is not None):
        fin_parts.append(
            f"Trong kỳ BCTC năm {m['latest_annual_period']}, {tk} ghi nhận doanh thu {_fmt_money(m['latest_revenue'])} "
            f"({_fmt_pct(m['rev_yoy'])} YoY so với {m['prev_annual_period']}) và lợi nhuận sau thuế {_fmt_money(m['latest_net_income'])} "
            f"({_fmt_pct(m['ni_yoy'])} YoY)."
        )
    elif m["latest_annual_period"] and (m["latest_revenue"] or m["latest_net_income"]):
        fin_parts.append(
            f"Kỳ BCTC năm {m['latest_annual_period']} ghi nhận doanh thu {_fmt_money(m['latest_revenue'])} và lợi nhuận {_fmt_money(m['latest_net_income'])}; dữ liệu so sánh nhiều năm đang được tiếp tục bổ sung."
        )
    else:
        fin_parts.append(
            f"Kho dữ liệu BCTC chi tiết theo kỳ của {tk} chưa đủ độ sâu đa năm (độ phủ FA đạt {_fmt_pct(m['fa_coverage'], 0, signed=False)})."
        )
    if m["net_margin"] is not None or m["ocf_ratio"] is not None:
        margin_txt = f"Biên lợi nhuận ròng đạt {_fmt_pct(m['net_margin'], 1, signed=False)}" if m["net_margin"] is not None else ""
        ocf_txt = (
            f", tỷ lệ chuyển đổi dòng tiền kinh doanh OCF/LNST đạt {_fmt_num(m['ocf_ratio'], 2)}× "
            + ("(dòng tiền thực thu vượt lợi nhuận sổ sách)." if m["ocf_ratio"] >= 1.0 else "(cần theo dõi vốn lưu động và khoản phải thu).")
            if m["ocf_ratio"] is not None else "."
        )
        fin_parts.append((margin_txt + ocf_txt).lstrip(", "))
    if m["roe"] is not None or m["de_val"] is not None:
        fin_parts.append(
            f"Hiệu suất sinh lời trên vốn chủ ROE đạt {_fmt_pct(m['roe'], 1, signed=False)}, ROIC {_fmt_pct(m['roic'], 1, signed=False)}, "
            f"trong khi đòn bẩy Nợ/VCSH duy trì ở mức {_fmt_num(m['de_val'], 2)} lần."
        )
    if m["best_pillar"] and m["weak_pillar"]:
        fin_parts.append(
            f"Trên hệ quy chiếu 4 trụ cột FA, {m['best_pillar'][0]} đạt điểm cao nhất ({_fmt_num(m['best_pillar'][1], 1)}), "
            f"còn {m['weak_pillar'][0]} đạt {_fmt_num(m['weak_pillar'][1], 1)}."
        )

    # Valuation & flow commentary
    val_parts: list[str] = []
    if m["pe"] is not None and m["ind_pe"] is not None:
        prem = "cao hơn" if (m["pe_diff_pct"] or 0) >= 0 else "chiết khấu"
        val_parts.append(
            f"So với trung vị ngành {m['industry']} (P/E {_fmt_num(m['ind_pe'], 2)}x · P/B {_fmt_num(m['ind_pb'], 2)}x · ROE {_fmt_pct(m['ind_roe'], 1, signed=False)}), "
            f"{tk} đang giao dịch với P/E {_fmt_num(m['pe'], 2)}x ({prem} {_fmt_num(abs((m['pe_diff_pct'] or 0) * 100), 1)}%) và P/B {_fmt_num(m['pb'], 2)}x."
        )
        if m["roe_spread_pp"] is not None:
            just = "phần nào tương xứng với phần bù hiệu quả sinh lời" if m["roe_spread_pp"] >= 2.0 else "khiến dư địa định giá lại phụ thuộc lớn vào tăng trưởng lợi nhuận tới"
            val_parts.append(
                f"Chênh lệch ROE so với trung vị ngành đạt {_fmt_num(m['roe_spread_pp'], 1)} điểm %, {just}."
            )
    elif m["pe"] is not None or m["pb"] is not None:
        val_parts.append(
            f"Định giá hiện tại của {tk} ở mức P/E {_fmt_num(m['pe'], 2)}x và P/B {_fmt_num(m['pb'], 2)}x (đang đối chiếu thêm dữ liệu trung vị ngành)."
        )
    if m["foreign_sessions"] > 0 and m["foreign_net_sum"] is not None:
        f_dir = "mua ròng lũy kế" if m["foreign_net_sum"] >= 0 else "bán ròng lũy kế"
        val_parts.append(
            f"Về dòng vốn ngoại SSI, trong {m['foreign_sessions']} phiên gần nhất khối ngoại {f_dir} {_fmt_money(abs(m['foreign_net_sum']))} "
            f"({m['foreign_buy_days']} phiên mua ròng / {m['foreign_sell_days']} phiên bán ròng)."
        )
    else:
        val_parts.append("Chưa ghi nhận đủ chuỗi phiên giao dịch khối ngoại gần nhất từ SSI cho mã này.")
    if m["bid_qty"] > 0 or m["ask_qty"] > 0:
        side_note = "lực cầu kê mua áp đảo ngắn hạn" if m["bid_qty"] > m["ask_qty"] * 1.15 else (
            "lượng cung chờ bán đang nhỉnh hơn" if m["ask_qty"] > m["bid_qty"] * 1.15 else "cung cầu 3 bước giá khá cân bằng"
        )
        val_parts.append(
            f"Sổ lệnh SSI 3 bước giá ghi nhận tổng khối lượng đặt mua {_fmt_num(m['bid_qty'], 0)} CP so với bên bán {_fmt_num(m['ask_qty'], 0)} CP ({side_note})."
        )

    # Risks & watch points
    risks: list[str] = []
    if not m["gates"]["market_bull"]:
        risks.append("Rủi ro thị trường chung: VN-Index nằm dưới MA50 làm tăng xác suất bẫy tăng giá khi cổ phiếu chưa đồng thuận dòng tiền.")
    if m["pe_diff_pct"] is not None and m["pe_diff_pct"] > 0.12:
        risks.append(f"Rủi ro định giá: P/E cao hơn {_fmt_num(m['pe_diff_pct'] * 100, 1)}% trung vị ngành dễ chịu áp lực điều chỉnh nếu KQKD quý tới hụt kỳ vọng.")
    if m["fa_coverage"] is not None and m["fa_coverage"] < 0.7:
        risks.append(f"Giới hạn dữ liệu cơ bản: Độ phủ FA chỉ đạt {_fmt_pct(m['fa_coverage'], 0, signed=False)}, cần đối chiếu thêm BCTC thuyết minh gốc trước khi đánh giá dài hạn.")
    if m["de_val"] is not None and m["de_val"] > 1.5:
        risks.append(f"Đòn bẩy tài chính: Hệ số Nợ/VCSH ở mức {_fmt_num(m['de_val'], 2)} lần có thể nhạy cảm nếu mặt bằng lãi suất biến động.")
    if m["ma50"] or m["ma200"]:
        risks.append(
            f"Mốc kỹ thuật cần theo dõi: Hỗ trợ trung hạn tại MA50 ({_fmt_num(m['ma50'], 0)} đ) / MA200 ({_fmt_num(m['ma200'], 0)} đ); kháng cự gần tại đỉnh 20 phiên {_fmt_num(m['high20'], 0)} đ."
        )
    if m["news_headline"]:
        risks.append(f"Yếu tố truyền thông ({m['news_tone'] or 'Trung tính'}): {m['news_headline']}.")

    return {
        "mode": "quant",
        "headline": headline,
        "executive_summary": " ".join(exec_parts),
        "highlights": highlights,
        "technical_commentary": " ".join(tech_parts),
        "financial_commentary": " ".join(fin_parts),
        "valuation_flow_commentary": " ".join(val_parts),
        "risks_and_watch": risks[:4],
    }


def _polish_stock_commentary_ai(m: dict[str, Any], draft: dict[str, Any]) -> dict[str, Any] | None:
    try:
        from .research import _generate_via_relay, _relay_configured, configured
    except Exception:
        return None
    has_relay = _relay_configured()
    has_direct = configured("GEMINI_API_KEY") or configured("GEMINI_FALLBACK_API_KEYS")
    if not (has_relay or has_direct):
        return None

    compact_facts = {
        "ticker": m["ticker"],
        "company_name": m["company_name"],
        "industry": m["industry"],
        "action_x10": m["action_vi"],
        "unified_score": m["unified_score"],
        "fa_score": m["fa_score"],
        "ta_score": m["ta_score"],
        "fa_coverage": m["fa_coverage"],
        "ref_px": m["ref_px"],
        "ma50": m["ma50"],
        "ma200": m["ma200"],
        "high20": m["high20"],
        "r_3m_pct": round(m["r_3m"] * 100, 1) if m["r_3m"] is not None else None,
        "r_6m_pct": round(m["r_6m"] * 100, 1) if m["r_6m"] is not None else None,
        "r_12m_pct": round(m["r_12m"] * 100, 1) if m["r_12m"] is not None else None,
        "rs_6m": m["rs_6m"],
        "adv20_vnd": m["adv20"],
        "volume_ratio": m["volume_ratio"],
        "gates_passed": f"{m['gates_passed']}/6",
        "market_bull": m["gates"]["market_bull"],
        "rev_yoy_pct": round(m["rev_yoy"] * 100, 1) if m["rev_yoy"] is not None else None,
        "ni_yoy_pct": round(m["ni_yoy"] * 100, 1) if m["ni_yoy"] is not None else None,
        "net_margin_pct": round(m["net_margin"] * 100, 1) if m["net_margin"] is not None else None,
        "ocf_to_ni": round(m["ocf_ratio"], 2) if m["ocf_ratio"] is not None else None,
        "pe": m["pe"],
        "pb": m["pb"],
        "roe_pct": round(m["roe"] * 100, 1) if m["roe"] is not None else None,
        "ind_pe": m["ind_pe"],
        "ind_pb": m["ind_pb"],
        "ind_roe_pct": round(m["ind_roe"] * 100, 1) if m["ind_roe"] is not None else None,
        "foreign_net_sum": m["foreign_net_sum"],
        "foreign_sessions": m["foreign_sessions"],
        "news_headline": m["news_headline"],
    }
    prompt = (
        "Bạn là Chuyên viên Phân tích Cao cấp (Equity Research) phong cách SSI Research / Vietcap / HSC. "
        f"Hãy biên tập báo cáo phân tích chuyên sâu cho mã {m['ticker']} ({m['company_name']}) dựa CHỈ trên số liệu xác thực và bản nháp định lượng dưới đây.\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Văn phong báo cáo CTCK chuyên nghiệp, súc tích, mạch lạc; KHÔNG bịa số liệu hay giá mục tiêu, KHÔNG khuyến nghị mua/bán, KHÔNG dùng Markdown (`**`, `#`, `` ` ``).\n"
        "2. Trả về DUY NHẤT JSON hợp lệ đúng schema:\n"
        '{"headline": "1 tiêu đề nhận định <=16 từ", '
        '"executive_summary": "3 câu tóm tắt luận điểm chính, định giá và lý do trạng thái mô hình", '
        '"highlights": [{"label": "Điểm mạnh nổi bật", "tone": "positive", "text": "1-2 câu"}, {"label": "Điểm hạn chế", "tone": "negative", "text": "1-2 câu"}, {"label": "Điều kiện cải thiện", "tone": "neutral", "text": "1-2 câu"}], '
        '"technical_commentary": "3 câu nhận xét kỹ thuật, MA50/MA200, RS6M và thanh khoản", '
        '"financial_commentary": "3 câu phân tích KQKD, biên lợi nhuận/dòng tiền và hiệu quả ROE/ROIC", '
        '"valuation_flow_commentary": "3 câu so sánh P/E P/B ROE với ngành và dòng vốn khối ngoại/sổ lệnh", '
        '"risks_and_watch": ["3-4 gạch đầu dòng súc tích về rủi ro và ngưỡng kỹ thuật/cơ bản cần theo dõi"]}\n'
        "Số liệu xác thực:\n"
        + json.dumps(compact_facts, ensure_ascii=False)
        + "\nBản nháp tham chiếu:\n"
        + json.dumps(draft, ensure_ascii=False)
    )
    try:
        if has_relay:
            raw = _generate_via_relay(prompt, max_tokens=1100)
        else:
            from stock_ai_reply import generate_content
            raw, _ = generate_content(prompt, search=False, max_tokens=1100)
    except Exception as exc:
        LOG.warning("Stock commentary AI polish skipped: %s", exc)
        return None

    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(raw or "").strip(), flags=re.IGNORECASE)
    s_idx, e_idx = cleaned.find("{"), cleaned.rfind("}")
    if s_idx < 0 or e_idx <= s_idx:
        return None
    try:
        parsed = json.loads(cleaned[s_idx:e_idx + 1])
    except Exception as exc:
        LOG.warning("Failed to parse stock commentary JSON: %s", exc)
        return None
    if not isinstance(parsed, dict):
        return None

    needed = ("executive_summary", "technical_commentary", "financial_commentary", "valuation_flow_commentary")
    if not all(_strip_md(parsed.get(k)) for k in needed):
        return None

    raw_highs = parsed.get("highlights") if isinstance(parsed.get("highlights"), list) else []
    highs_out: list[dict[str, str]] = []
    for item in raw_highs[:3]:
        if isinstance(item, dict) and _strip_md(item.get("text")):
            tone = str(item.get("tone") or "neutral").strip().lower()
            if tone not in {"positive", "negative", "neutral"}:
                tone = "neutral"
            highs_out.append({
                "label": _strip_md(item.get("label")) or "Nhận định",
                "tone": tone,
                "text": _strip_md(item.get("text")),
            })
    raw_risks = parsed.get("risks_and_watch") if isinstance(parsed.get("risks_and_watch"), list) else []
    risks_out = [_strip_md(r) for r in raw_risks if _strip_md(r)][:4]

    return {
        "mode": "ai",
        "headline": _strip_md(parsed.get("headline")) or draft["headline"],
        "executive_summary": _strip_md(parsed.get("executive_summary")),
        "highlights": highs_out if len(highs_out) == 3 else draft["highlights"],
        "technical_commentary": _strip_md(parsed.get("technical_commentary")),
        "financial_commentary": _strip_md(parsed.get("financial_commentary")),
        "valuation_flow_commentary": _strip_md(parsed.get("valuation_flow_commentary")),
        "risks_and_watch": risks_out or draft["risks_and_watch"],
    }


def build_stock_commentary(bundle: dict[str, Any], *, use_ai: bool = True) -> dict[str, Any]:
    """Generate grounded Vietnamese brokerage-style research commentary for a single stock."""
    metrics = _extract_stock_metrics(bundle)
    quant = _build_quant_stock_commentary(metrics)
    if use_ai:
        ai_ver = _polish_stock_commentary_ai(metrics, quant)
        if ai_ver:
            return ai_ver
    return quant


def build_market_commentary(bundle: dict[str, Any], *, use_ai: bool = True) -> dict[str, Any]:
    """Generate grounded institutional commentary for the 3-page Market Digest PDF."""
    summary = bundle.get("market_summary") or {}
    pro = bundle.get("market_pro") or {}
    discover_data = bundle.get("discover") or {}
    news_meta = bundle.get("news_meta") or {}

    vni_close = _fin(summary.get("close"))
    ret1d = _fin(summary.get("return_1d"))
    ma50 = _fin(summary.get("ma50"))
    regime = str(summary.get("regime") or "").upper()
    breadth = pro.get("breadth") or discover_data.get("breadth") or {}
    adv = int(breadth.get("advancing") or 0)
    dec = int(breadth.get("declining") or 0)
    unch = int(breadth.get("unchanged") or 0)

    sectors = sorted(
        [s for s in (pro.get("sector_leaders") or discover_data.get("sectors") or []) if _fin(s.get("return_pct")) is not None],
        key=lambda s: float(s.get("return_pct") or 0),
        reverse=True,
    )
    top_sec = sectors[:2]
    top_names = {s.get("name") for s in top_sec}
    lagging = [s for s in reversed(sectors) if s.get("name") not in top_names]
    bot_sec = [s for s in lagging if (_fin(s.get("return_pct")) or 0) < 0][:2] or (lagging[:2] if len(sectors) >= 4 else [])

    imp = pro.get("vnindex_impact") or {}
    top_gainers = [f"{g.get('ticker')} (+{_fmt_num(g.get('impact_points'), 2)}đ)" for g in (imp.get("gainers") or [])[:3] if g.get("ticker")]
    top_losers = [f"{l.get('ticker')} ({_fmt_num(l.get('impact_points'), 2)}đ)" for l in (imp.get("losers") or [])[:3] if l.get("ticker")]

    ft = pro.get("foreign_top") or {}
    f_net = _fin(ft.get("total_net"))
    f_buy_names = ", ".join(str(x.get("ticker")) for x in (ft.get("net_buy") or [])[:3] if x.get("ticker"))
    f_sell_names = ", ".join(str(x.get("ticker")) for x in (ft.get("net_sell") or [])[:3] if x.get("ticker"))

    leaders = sorted(discover_data.get("items") or [], key=lambda r: _fin(r.get("unified_score")) or -1, reverse=True)[:10]
    sec_counts: dict[str, int] = {}
    scores: list[float] = []
    for row in leaders:
        sc = _fin(row.get("unified_score"))
        if sc is not None:
            scores.append(sc)
        sec_n = str(row.get("sector") or "").strip()
        if sec_n:
            sec_counts[sec_n] = sec_counts.get(sec_n, 0) + 1
    dom_sec = max(sec_counts.items(), key=lambda kv: kv[1])[0] if sec_counts else "đa ngành"
    avg_top_score = sum(scores) / len(scores) if scores else None

    headline = (
        "VN-Index tích cực trên MA50, dòng tiền lan tỏa nhóm dẫn dắt"
        if "BULL" in regime or (vni_close and ma50 and vni_close >= ma50 and (ret1d or 0) >= 0)
        else "VN-Index thận trọng dưới MA50, ưu tiên quản trị tỷ trọng và lọc cổ phiếu giữ nền"
    )

    p1_parts: list[str] = []
    if vni_close is not None:
        ma_rel = "trên" if (ma50 and vni_close >= ma50) else "dưới"
        ma_gap = ((vni_close - ma50) / ma50 * 100.0) if (ma50 and ma50 > 0) else None
        p1_parts.append(
            f"VN-Index đóng cửa ở {_fmt_num(vni_close, 2)} điểm ({_fmt_pct(ret1d)}), duy trì {ma_rel} đường trung bình MA50 ({_fmt_num(ma50, 1)} điểm"
            + (f", cách {_fmt_num(ma_gap, 1)}%" if ma_gap is not None else "") + ")."
        )
    if adv or dec:
        tone = "sắc xanh áp đảo" if adv > dec * 1.15 else ("áp lực bán chiếm ưu thế" if dec > adv * 1.15 else "diễn biến giằng co phân hóa")
        p1_parts.append(f"Độ rộng thị trường phản ánh {tone} với {adv} mã tăng, {dec} mã giảm và {unch} mã tham chiếu.")
    if top_sec or bot_sec:
        strong_txt = ", ".join(f"{s.get('name')} ({_fmt_pct(s.get('return_pct'))})" for s in top_sec)
        weak_txt = ", ".join(f"{s.get('name')} ({_fmt_pct(s.get('return_pct'))})" for s in bot_sec)
        p1_parts.append(
            (f"Dòng tiền nâng đỡ tập trung ở nhóm {strong_txt}" if strong_txt else "")
            + (f"; trong khi áp lực điều chỉnh rõ nét tại {weak_txt}." if weak_txt else ".")
        )
    if top_gainers or top_losers:
        p1_parts.append(
            (f"Nhóm trụ nâng chỉ số gồm {', '.join(top_gainers)}" if top_gainers else "")
            + (f", đối trọng lực kéo giảm từ {', '.join(top_losers)}." if top_losers else ".")
        )

    p2_parts: list[str] = []
    if f_net is not None:
        f_dir = "mua ròng" if f_net >= 0 else "bán ròng"
        p2_parts.append(
            f"Trên kênh SSI Live, nhà đầu tư nước ngoài {f_dir} {_fmt_money(abs(f_net))} "
            f"(mua {_fmt_money(ft.get('total_buy'))} · bán {_fmt_money(ft.get('total_sell'))})."
        )
        if f_buy_names or f_sell_names:
            p2_parts.append(
                (f"Tâm điểm gom ròng tập trung ở {f_buy_names}" if f_buy_names else "")
                + (f"; chiều ngược lại áp lực rút vốn ghi nhận tại {f_sell_names}." if f_sell_names else ".")
            )
    if leaders:
        p2_parts.append(
            f"Bảng xếp hạng định lượng X10 cho thấy nhóm Top 10 cổ phiếu mạnh nhất đạt điểm tổng hợp bình quân {_fmt_num(avg_top_score, 1)}/100, "
            f"tập trung nổi bật ở nhóm {dom_sec}."
        )

    news_digest = news_meta.get("digest") if isinstance(news_meta.get("digest"), dict) else {}
    watch_points = [
        f"Phản ứng của VN-Index quanh ngưỡng trung bình MA50 ({_fmt_num(ma50, 1)} điểm) kèm độ rộng tăng/giảm." if ma50 else "Xu hướng thanh khoản khớp lệnh và độ rộng thị trường qua các phiên.",
        "Diễn biến mua/bán ròng của khối ngoại trên nhóm vốn hóa lớn VN30.",
        news_digest.get("watch_point") or "Các biến động vĩ mô (tỷ giá, lãi suất, thông tin thuế quan) ảnh hưởng tới tâm lý dòng tiền.",
    ]

    quant = {
        "mode": "quant",
        "headline": headline,
        "session_sector_commentary": " ".join(p1_parts) or "Chưa đủ dữ liệu phiên để bình luận xu hướng chỉ số.",
        "flow_leadership_commentary": " ".join(p2_parts) or "Dòng tiền ngoại và bảng xếp hạng X10 đang được cập nhật từ kho dữ liệu.",
        "key_watch_points": watch_points[:3],
    }

    if not use_ai:
        return quant

    try:
        from .research import _generate_via_relay, _relay_configured, configured
    except Exception:
        return quant
    has_relay = _relay_configured()
    has_direct = configured("GEMINI_API_KEY") or configured("GEMINI_FALLBACK_API_KEYS")
    if not (has_relay or has_direct):
        return quant

    prompt = (
        "Bạn là Trưởng phòng Phân tích Thị trường tại CTCK. Hãy biên tập lại ngắn gọn, sắc bén và chuẩn thể chế Việt Nam bản nhận định thị trường dưới đây (KHÔNG bịa số, KHÔNG Markdown, KHÔNG khuyến nghị mua/bán).\n"
        'Trả về DUY NHẤT JSON: {"headline": "<=16 từ", "session_sector_commentary": "3 câu nhận định VN-Index, độ rộng và phân hóa ngành", "flow_leadership_commentary": "2-3 câu về dòng tiền khối ngoại SSI và nhóm dẫn đầu X10", "key_watch_points": ["3 gạch đầu dòng ngắn"]}\n'
        + json.dumps(quant, ensure_ascii=False)
    )
    try:
        if has_relay:
            raw = _generate_via_relay(prompt, max_tokens=750)
        else:
            from stock_ai_reply import generate_content
            raw, _ = generate_content(prompt, search=False, max_tokens=750)
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(raw or "").strip(), flags=re.IGNORECASE)
        s_i, e_i = cleaned.find("{"), cleaned.rfind("}")
        if s_i >= 0 and e_i > s_i:
            parsed = json.loads(cleaned[s_i:e_i + 1])
            if isinstance(parsed, dict) and _strip_md(parsed.get("session_sector_commentary")) and _strip_md(parsed.get("flow_leadership_commentary")):
                wps = [_strip_md(w) for w in (parsed.get("key_watch_points") or []) if _strip_md(w)][:3]
                return {
                    "mode": "ai",
                    "headline": _strip_md(parsed.get("headline")) or quant["headline"],
                    "session_sector_commentary": _strip_md(parsed.get("session_sector_commentary")),
                    "flow_leadership_commentary": _strip_md(parsed.get("flow_leadership_commentary")),
                    "key_watch_points": wps or quant["key_watch_points"],
                }
    except Exception as exc:
        LOG.warning("Market commentary AI polish skipped: %s", exc)
    return quant


def get_stock_commentary(store, bundle: dict[str, Any], *, refresh: bool = False, use_ai: bool = True, ttl_seconds: int = 900) -> dict[str, Any]:
    """Return cached or freshly computed stock research commentary."""
    tk = symbol(bundle.get("ticker") or "")
    cache_key = f"commentary:stock:{tk}"
    if store is not None and not refresh:
        cached = store.get_news_cache(cache_key)
        if isinstance(cached, dict) and cached.get("executive_summary"):
            return {**cached, "cached": True}
    res = build_stock_commentary(bundle, use_ai=use_ai)
    payload = {
        **res,
        "ticker": tk,
        "generated_at": datetime.now(VN).strftime("%Y-%m-%d %H:%M"),
        "cached": False,
    }
    if store is not None:
        try:
            store.set_news_cache(cache_key, "commentary", payload, ttl_seconds=ttl_seconds)
        except Exception as exc:
            LOG.warning("Failed to cache stock commentary %s: %s", tk, exc)
    return payload


def get_market_commentary(store, bundle: dict[str, Any], *, refresh: bool = False, use_ai: bool = True, ttl_seconds: int = 900) -> dict[str, Any]:
    """Return cached or freshly computed market digest commentary."""
    cache_key = "commentary:market:VN"
    if store is not None and not refresh:
        cached = store.get_news_cache(cache_key)
        if isinstance(cached, dict) and cached.get("session_sector_commentary"):
            return {**cached, "cached": True}
    res = build_market_commentary(bundle, use_ai=use_ai)
    payload = {
        **res,
        "generated_at": datetime.now(VN).strftime("%Y-%m-%d %H:%M"),
        "cached": False,
    }
    if store is not None:
        try:
            store.set_news_cache(cache_key, "commentary", payload, ttl_seconds=ttl_seconds)
        except Exception as exc:
            LOG.warning("Failed to cache market commentary: %s", exc)
    return payload
