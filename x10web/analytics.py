"""Deterministic analytics on normalized VND/share data, without trading APIs."""
from __future__ import annotations

from datetime import date, datetime
import math
from statistics import mean, stdev
from typing import Any


def number(value: Any, name: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(result) or (minimum is not None and result < minimum):
        raise ValueError(f"invalid {name}")
    return result


def levels(values: list[dict], side: str) -> list[dict]:
    merged: dict[float, float] = {}
    for row in values[:3]:
        price = number(row.get("price"), "price", minimum=0)
        quantity = number(row.get("quantity"), "quantity", minimum=0)
        if price > 0 and quantity > 0:
            merged[price] = merged.get(price, 0) + quantity
    return [{"price": p, "quantity": merged[p]} for p in sorted(merged, reverse=side == "BUY")]


def order_book(snapshot: dict) -> dict:
    bids, asks = levels(snapshot.get("bids", []), "BUY"), levels(snapshot.get("asks", []), "SELL")
    if not bids or not asks:
        return {"status": "INSUFFICIENT_DEPTH", "bids": bids, "asks": asks,
                "spread": None, "relative_spread": None, "obi": None}
    if asks[0]["price"] < bids[0]["price"]:
        raise ValueError("crossed order book; verify provider units/session")
    midpoint = (bids[0]["price"] + asks[0]["price"]) / 2
    bid_volume, ask_volume = sum(x["quantity"] for x in bids), sum(x["quantity"] for x in asks)
    spread = asks[0]["price"] - bids[0]["price"]
    return {"status": "OK", "bids": bids, "asks": asks, "midpoint": midpoint,
            "spread": spread, "relative_spread": spread / midpoint,
            "bid_depth": bid_volume, "ask_depth": ask_volume,
            "obi": (bid_volume - ask_volume) / (bid_volume + ask_volume),
            "method": "OBI uses shares across the first three quoted levels; not executed order flow"}


def pre_trade(snapshot: dict, side: str, capital: Any, *, fee_rate: float = .0015,
              lot_size: int = 100, available_quantity: float | None = None) -> dict:
    side = str(side).upper()
    if side not in {"BUY", "SELL"}:
        raise ValueError("side must be BUY or SELL")
    budget = number(capital, "capital", minimum=.01)
    fee_rate = number(fee_rate, "fee_rate", minimum=0)
    if fee_rate >= 1 or isinstance(lot_size, bool) or not isinstance(lot_size, int) or lot_size < 1:
        raise ValueError("invalid execution assumptions")
    book = order_book(snapshot)
    if book["status"] != "OK":
        return {"status": "UNAVAILABLE", "reason": "A two-sided order book is required", "simulated": True}
    depth = book["asks"] if side == "BUY" else book["bids"]
    # Capital means maximum all-in BUY spend, or target gross SELL notional.
    target = math.floor(budget / (depth[0]["price"] * (1 + fee_rate if side == "BUY" else 1)) / lot_size) * lot_size
    if available_quantity is not None and side == "SELL":
        target = min(target, math.floor(number(available_quantity, "available_quantity", minimum=0) / lot_size) * lot_size)
    remaining, gross, fills = target, 0., []
    for row in depth:
        quantity = min(remaining, math.floor(row["quantity"] / lot_size) * lot_size)
        if side == "BUY":
            affordable = math.floor(max(0, budget / (1 + fee_rate) - gross) / row["price"] / lot_size) * lot_size
            quantity = min(quantity, affordable)
        if quantity > 0:
            fills.append({"price": row["price"], "quantity": quantity})
            gross += quantity * row["price"]
            remaining -= quantity
    filled = target - remaining
    vwap = gross / filled if filled else None
    return {"status": "OK" if filled and not remaining else "PARTIAL" if filled else "NO_FILL",
            "side": side, "capital": budget, "target_quantity": target, "filled_quantity": filled,
            "unfilled_quantity": remaining, "fills": fills, "gross": gross, "fee": gross * fee_rate,
            "cash_effect": -gross * (1 + fee_rate) if side == "BUY" else gross * (1 - fee_rate),
            "estimated_price": vwap, "slippage_vs_midpoint": ((vwap / book["midpoint"] - 1) * (1 if side == "BUY" else -1)) if vwap else None,
            "simulated": True, "method": "Visible three-level depth only; no queue priority, hidden liquidity, impact or guaranteed fill"}


def market_pulse(indices: list[dict], equities: list[dict]) -> dict:
    valid = [x for x in equities if x.get("change_pct") is not None]
    changes = [number(x["change_pct"], "change_pct") for x in valid]
    advancing, declining = sum(x > 0 for x in changes), sum(x < 0 for x in changes)
    flows = []
    for row in equities:
        buy, sell = row.get("foreign_buy_value"), row.get("foreign_sell_value")
        if buy is not None and sell is not None:
            buy_v = number(buy, "foreign buy", minimum=0)
            sell_v = number(sell, "foreign sell", minimum=0)
            net = buy_v - sell_v
            total, left = row.get("foreign_room_total"), row.get("foreign_room_remaining")
            total = number(total, "room total", minimum=0) if total is not None else None
            left = number(left, "room remaining", minimum=0) if left is not None else None
            flows.append({"ticker": row["ticker"], "net_value": net, "buy_value": buy_v, "sell_value": sell_v,
                          "room_total": total, "room_remaining": left,
                          "as_of": row.get("foreign_as_of"), "source": row.get("source"),
                          "remaining_room_ratio": left / total if total and left is not None and left <= total else None})
    traded = [number(x["total_value"], "total_value", minimum=0) for x in equities if x.get("total_value") is not None]
    exchange_breadth = [
        {k: row[k] for k in ("ticker", "price", "change_pct", "advancing", "declining", "unchanged", "total_value", "volume", "price_as_of") if k in row}
        for row in indices if row.get("advancing") is not None or row.get("declining") is not None
    ]
    return {"status": "OK" if valid else "UNAVAILABLE", "indices": indices, "exchange_breadth": exchange_breadth,
            "coverage": len(valid), "advancing": advancing, "declining": declining,
            "unchanged": len(changes)-advancing-declining,
            "breadth": (advancing-declining)/len(changes) if changes else None,
            "total_value": sum(traded) if traded else None, "value_coverage": len(traded),
            "foreign_flows": sorted(flows, key=lambda x: x["net_value"], reverse=True),
            "method": "Breadth describes only received symbols; exchange_breadth reports index-level counts when available"}


def anomalies(current: dict, history: list[dict], *, window: int = 20, threshold: float = 3.) -> list[dict]:
    if window < 20 or threshold <= 0:
        raise ValueError("At least 20 prior observations and a positive z threshold are required")
    # Current event must never contribute to its own rolling baseline.
    previous = sorted((r for r in history if r["as_of"] < current["as_of"]), key=lambda r: r["as_of"])[-window:]
    found = []
    for field in ("return_1d", "volume", "total_value", "foreign_net_value"):
        values = [number(r[field], field) for r in previous if r.get(field) is not None]
        if current.get(field) is None or len(values) < window:
            continue
        scale = stdev(values)
        if not scale:
            continue
        z = (number(current[field], field) - mean(values)) / scale
        if abs(z) >= threshold:
            found.append({"field": field, "z_score": z, "baseline_count": len(values), "threshold": threshold,
                          "method": "Rolling sample z-score; normal-tail heuristic, not a calibrated probability"})
    return found


def anomaly_evidence(current: dict, history: list[dict]) -> dict:
    previous = sorted((r for r in history if r["as_of"] < current["as_of"]), key=lambda r:r["as_of"])[-20:]
    samples = {field: sum(row.get(field) is not None for row in previous) for field in ("return_1d","volume","total_value","foreign_net_value")}
    return {"items": anomalies(current,history), "as_of": current["as_of"], "prior_sample_counts": samples,
            "required_prior_sessions": 20, "threshold_absolute_z": 3,
            "eligible_fields": [f for f,n in samples.items() if n>=20 and current.get(f) is not None],
            "missing_data_is_not_no_anomaly": True}


def basis(spot: Any, future: Any, expiry: str, as_of: str, *, underlying: str = "VN30") -> dict:
    spot, future = number(spot, "spot", minimum=.000001), number(future, "future", minimum=.000001)
    days = (date.fromisoformat(expiry) - datetime.fromisoformat(as_of).date()).days
    value = future - spot
    market_state = "PREMIUM" if value > 0 else "DISCOUNT" if value < 0 else "PAR"
    return {"basis": value, "basis_pct": value / spot, "spot": spot, "future": future,
            "underlying_index": underlying, "market_state": market_state,
            "expiry": expiry, "days_to_expiry": days, "expired": days < 0,
            "annualized_simple_basis": value / spot * 365 / days if days > 0 else None,
            "method": f"Futures minus matched {underlying} spot; excludes dividends/funding, not an arbitrage recommendation"}


def matched_basis(spot: dict, future: dict, expiry: str | None, *, now: datetime, max_age: float = 30, max_skew: float = 5, underlying: str = "VN30") -> dict:
    days_to_expiry = None
    if expiry:
        ref_day = now.date()
        if future.get("price_as_of"):
            try:
                ref_day = datetime.fromisoformat(future["price_as_of"]).date()
            except (TypeError, ValueError):
                ref_day = now.date()
        try:
            days_to_expiry = (date.fromisoformat(expiry) - ref_day).days
        except (TypeError, ValueError):
            days_to_expiry = None
    result = {"status": "UNAVAILABLE", "ticker": future.get("ticker"), "underlying_index": underlying,
              "as_of": future.get("price_as_of"), "source": future.get("source"), "expiry": expiry}
    if days_to_expiry is not None:
        result["days_to_expiry"] = days_to_expiry
    if not expiry:
        return {**result, "reason": "MISSING_VERIFIED_EXPIRY"}
    if spot.get("ticker") and str(spot.get("ticker")).strip().upper() != underlying:
        return {**result, "reason": "UNDERLYING_MISMATCH"}
    if spot.get("price_unit") != "index_points" or future.get("price_unit") != "points" or spot.get("source") != future.get("source"):
        return {**result, "reason": "UNIT_OR_SOURCE_MISMATCH"}
    try:
        st, ft = datetime.fromisoformat(spot["price_as_of"]), datetime.fromisoformat(future["price_as_of"])
        ages = [(now-t).total_seconds() for t in (st,ft)]
        skew = abs((st-ft).total_seconds())
    except (KeyError,TypeError,ValueError):
        return {**result, "reason": "MISSING_TIMESTAMP"}
    if any(a < -5 or a > max_age for a in ages):
        return {**result, "reason": "STALE"}
    if skew > max_skew or st.date() != ft.date():
        return {**result, "reason": "TIMESTAMP_MISMATCH"}
    calculated = basis(spot["price"], future["price"], expiry, future["price_as_of"], underlying=underlying)
    return {**result, **calculated, "status": "EXPIRED" if calculated["expired"] else "OK", "timestamp_skew_seconds": skew}


def basis_trend(history: list[dict], current_basis: float | None, *, window: int = 5, tolerance: float = 0.25) -> dict:
    """Classify convergence vs divergence of |basis| against recent distinct timestamps."""
    dedup: dict[str, dict] = {}
    for row in history:
        ts = row.get("as_of")
        val = row.get("basis")
        if not ts or val is None:
            continue
        try:
            num = float(val)
        except (TypeError, ValueError):
            continue
        if math.isfinite(num):
            dedup[str(ts)] = {"as_of": str(ts), "basis": num}
    prior = [dedup[k] for k in sorted(dedup)]
    if current_basis is None or not math.isfinite(float(current_basis)) or not prior:
        return {"state": "INSUFFICIENT_HISTORY", "delta_abs": None, "delta_basis": None,
                "prior_mean_abs": None, "observations": len(prior)}
    cur = float(current_basis)
    tail = prior[-max(1, window):]
    prior_mean_abs = mean(abs(r["basis"]) for r in tail)
    delta_abs = abs(cur) - prior_mean_abs
    delta_basis = cur - tail[-1]["basis"]
    if delta_abs < -tolerance:
        state = "CONVERGING"
    elif delta_abs > tolerance:
        state = "DIVERGING"
    else:
        state = "STABLE"
    return {
        "state": state,
        "delta_abs": delta_abs,
        "delta_basis": delta_basis,
        "prior_mean_abs": prior_mean_abs,
        "observations": len(prior),
    }


def portfolio_risk(positions: list[dict], prices: dict[str, dict[str, float]], cash: Any = 0,
                   *, confidence: float = .95, shocks: dict[str, float] | None = None,
                   min_observations: int = 60, sessions: list[str] | None = None) -> dict:
    import numpy as np
    if not .5 < confidence < 1 or min_observations < 2:
        raise ValueError("invalid risk assumptions")
    cash = number(cash, "cash", minimum=0)
    valid = [{**p, "market_value": number(p["quantity"], "quantity", minimum=0) * number(p["price"], "price", minimum=0)} for p in positions]
    total = cash + sum(p["market_value"] for p in valid)
    if total <= 0:
        return {"status": "EMPTY", "total_value": total, "historical_var": None, "correlation": None}
    if len({p["ticker"] for p in valid}) != len(valid):
        raise ValueError("aggregate duplicate position symbols before risk analysis")
    weights = {p["ticker"]: p["market_value"] / total for p in valid}
    sectors: dict[str, float] = {}
    for p in valid:
        sector = p.get("sector") or "Chưa phân ngành"
        sectors[sector] = sectors.get(sector, 0) + weights[p["ticker"]]
    active = [p["ticker"] for p in valid if p["market_value"] > 0]
    calendar = sorted(set(sessions) if sessions is not None else {d for t in active for d in prices.get(t, {})})
    adjacent = set(zip(calendar, calendar[1:]))
    by_symbol = {}
    for ticker in active:
        series = prices.get(ticker, {})
        days = sorted(series)
        by_symbol[ticker] = {
            (a, b): number(series[b], "adjusted close", minimum=.000001) / number(series[a], "adjusted close", minimum=.000001) - 1
            for a, b in zip(days, days[1:]) if (a, b) in adjacent
        }
    pairs = sorted(set.intersection(*(set(by_symbol[t]) for t in active))) if active else []
    returns = [[by_symbol[t][pair] for t in active] for pair in pairs]
    var, correlations, expected_shortfall, ann_vol = None, None, None, None
    if not active:
        var, correlations, expected_shortfall, ann_vol = 0., {}, 0., 0.
    elif len(returns) >= min_observations:
        matrix = np.array(returns)
        pnl = matrix @ np.array([weights[t] for t in active])
        var_q = float(np.quantile(pnl, 1-confidence))
        var = max(0., -var_q) * total
        tail = pnl[pnl <= var_q]
        expected_shortfall = max(0., float(-tail.mean())) * total if len(tail) else var
        ann_vol = float(np.std(pnl, ddof=1) * math.sqrt(252)) if len(pnl) > 1 else 0.
        correlations = {}
        for i, a in enumerate(active):
            correlations[a] = {}
            for j, b in enumerate(active):
                correlations[a][b] = float(np.corrcoef(matrix[:, i], matrix[:, j])[0, 1]) if np.std(matrix[:, i]) > 0 and np.std(matrix[:, j]) > 0 else None
    stress = None
    if shocks is not None:
        clean_shocks = {t: number(v, "stress shock", minimum=-1) for t, v in shocks.items()}
        stress = {"pnl": sum(p["market_value"] * clean_shocks.get(p["ticker"], 0) for p in valid), "shocks": clean_shocks}
    liquidity = []
    for p in valid:
        adv = p.get("average_daily_value_20d")
        liquidity.append({"ticker": p["ticker"], "days_at_10pct_adv": p["market_value"] / (.1*number(adv, "ADV", minimum=.000001)) if adv else None})
    return {"status": "OK" if var is not None else "INSUFFICIENT_HISTORY", "total_value": total,
            "cash_weight": cash / total, "weights": weights, "sector_weights": sectors,
            "concentration_hhi": sum(w*w for w in weights.values()), "largest_weight": max(weights.values(), default=0),
            "confidence": confidence, "horizon_sessions": 1, "observations": len(returns),
            "required_observations": min_observations, "historical_var": var,
            "expected_shortfall_95": expected_shortfall, "annualized_volatility": ann_vol,
            "correlation": correlations, "stress": stress, "liquidity": liquidity,
            "return_session_pairs": pairs, "calendar_source": "benchmark" if sessions is not None else "observed_union",
            "method": "Aligned adjusted-price returns and current constant weights; cash has zero return; no fill-forward or square-root scaling"}


def post_trade_impact(portfolio: dict, ticker: str, side: str, filled_quantity: float,
                      estimated_price: float | None, fee: float, cash_effect: float) -> dict:
    """Compute pre/post-trade portfolio concentration and cash impact without mutating state."""
    positions = {p["ticker"]: dict(p) for p in portfolio.get("positions", [])}
    cash = float(portfolio.get("cash") or 0)
    equity = float(portfolio.get("equity") or cash)
    before_weights = {t: float(p.get("market_value") or 0) / equity for t, p in positions.items()} if equity > 0 else {}
    before_hhi = sum(w * w for w in before_weights.values())
    pos = positions.get(ticker, {})
    qty_before = float(pos.get("quantity") or 0)
    val_before = float(pos.get("market_value") or 0)
    side_u = str(side).upper()
    delta_qty = float(filled_quantity or 0) * (1 if side_u == "BUY" else -1)
    qty_after = max(0.0, qty_before + delta_qty)
    delta_val = float(filled_quantity or 0) * float(estimated_price or 0) * (1 if side_u == "BUY" else -1)
    val_after = max(0.0, val_before + delta_val)
    after_cash = cash + float(cash_effect or 0)
    after_values = {t: float(p.get("market_value") or 0) for t, p in positions.items()}
    if val_after > 0:
        after_values[ticker] = val_after
    else:
        after_values.pop(ticker, None)
    after_equity = after_cash + sum(after_values.values())
    after_weights = {t: v / after_equity for t, v in after_values.items()} if after_equity > 0 else {}
    after_hhi = sum(w * w for w in after_weights.values())
    warnings = []
    after_weight = after_weights.get(ticker, 0.0)
    if after_weight > 0.40:
        warnings.append(f"Tỷ trọng {ticker} sau giao dịch ({after_weight*100:.1f}%) vượt ngưỡng tham khảo 40%.")
    if after_cash < 0:
        warnings.append("Tiền mặt dự kiến âm sau lệnh.")
    if side_u == "SELL" and float(filled_quantity or 0) > qty_before:
        warnings.append("Khối lượng bán vượt số cổ phiếu đang nắm giữ.")
    return {
        "ticker": ticker,
        "side": side_u,
        "before_weight": before_weights.get(ticker, 0.0),
        "after_weight": after_weight,
        "before_cash": cash,
        "after_cash": after_cash,
        "before_hhi": before_hhi,
        "after_hhi": after_hhi,
        "position_quantity_before": qty_before,
        "position_quantity_after": qty_after,
        "warnings": warnings,
    }


def basis_anomaly(history: list[dict], current_basis_pct: float | None, *, window: int = 20, threshold: float = 3.0) -> dict:
    """Detect heuristic (>1%) and statistical (|z| >= threshold) basis anomalies."""
    if current_basis_pct is None or not math.isfinite(float(current_basis_pct)):
        return {"flagged": False, "heuristic_breach": False, "statistical_breach": False,
                "z_score": None, "baseline_count": 0, "required_observations": window}
    cur = float(current_basis_pct)
    heuristic = abs(cur) > 0.01
    vals = [float(r["basis_pct"]) for r in history if r.get("basis_pct") is not None and math.isfinite(float(r["basis_pct"]))][-window:]
    z_score = None
    stat_breach = False
    if len(vals) >= window:
        scale = stdev(vals)
        if scale > 0:
            z_score = (cur - mean(vals)) / scale
            stat_breach = abs(z_score) >= threshold
    return {
        "flagged": heuristic or stat_breach,
        "heuristic_breach": heuristic,
        "statistical_breach": stat_breach,
        "z_score": z_score,
        "baseline_count": len(vals),
        "required_observations": window,
        "threshold_pct": 0.01,
        "threshold_z": threshold,
    }
