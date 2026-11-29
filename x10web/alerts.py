"""Durable web delivery of signals, anomalies, daily digest and risk/basis heuristics.

All keys are per user and stable across restart. No Telegram/provider calls.
"""
from datetime import datetime
from types import SimpleNamespace
import sqlite3
from .store import VN


def _daily_digest_body(handler, signals: list[dict]) -> str:
    parts = []
    try:
        bms = handler.rows("SELECT date, close, return_1d FROM benchmark_daily WHERE analysis_ready=1 ORDER BY date DESC LIMIT 1")
        if bms:
            bm = bms[0]
            chg = f" ({bm['return_1d']*100:+.2f}%)" if bm.get("return_1d") is not None else ""
            parts.append(f"VN-Index {str(bm.get('date',''))[:10]}: {bm.get('close'):,.2f} điểm{chg}")
    except (sqlite3.Error, FileNotFoundError):
        pass
    try:
        buys = handler.signal_rows("SELECT ticker FROM signals_latest WHERE screen_action='BUY' ORDER BY unified_score DESC LIMIT 5")
        exits = handler.signal_rows("SELECT ticker FROM signals_latest WHERE final_action='EXIT' ORDER BY unified_score ASC LIMIT 5")
        if buys:
            parts.append("MUA mới top: " + ", ".join(r["ticker"] for r in buys))
        if exits:
            parts.append("EXIT danh mục: " + ", ".join(r["ticker"] for r in exits))
    except (sqlite3.Error, FileNotFoundError):
        pass
    watch_part = "; ".join(f"{r['ticker']}: {r.get('final_action')} / {r.get('signal_date')}" for r in signals)
    parts.append(watch_part or "Chưa có tín hiệu EOD cho watchlist.")
    return " · ".join(parts) + " Không có tin AI được xác minh; không thay đổi chiến lược."


def business_alert_tick(handler):
    store = handler.store
    now = datetime.now(VN)
    day = now.date().isoformat()
    with store.db() as db:
        users = [dict(r) for r in db.execute("SELECT id,username FROM web_users")]
        subscriptions = {r[0] for r in db.execute("SELECT user_id FROM web_preferences WHERE daily_digest=1")}
    for user in users:
        uid = user["id"]
        watch = store.watchlist(uid)
        signals = []
        for ticker in watch:
            try:
                rows = handler.signal_rows("SELECT * FROM signals_latest WHERE ticker=?", (ticker,))
            except (sqlite3.Error, FileNotFoundError):
                rows = []
            if rows:
                row = rows[0]
                signals.append(row)
                key = f"signal:{ticker}:{row.get('signal_date')}:{row.get('final_action')}"
                store.alert(
                    uid, key, ticker, "signal", "info",
                    f"{ticker} · {row.get('final_action')}",
                    f"{row.get('decision_reason') or 'Tín hiệu bộ máy gốc'}; nguồn EOD, ngày {row.get('signal_date')}",
                )
            try:
                rep = handler.anomaly_report(ticker)
            except (sqlite3.Error, FileNotFoundError, ValueError):
                rep = {}
            for channel in ("eod", "foreign"):
                block = rep.get(channel) or {}
                as_of = str(block.get("as_of") or day)
                for item in block.get("items") or []:
                    z = float(item.get("z_score") or 0)
                    sev = "critical" if abs(z) >= 4 else "warning"
                    field = str(item.get("field") or "metric")
                    store.alert(
                        uid, f"anomaly:{ticker}:{as_of}:{field}", ticker, "anomaly", sev,
                        f"{ticker} · Bất thường {field} (z={z:+.2f})",
                        f"Phát hiện |z| ≥ {item.get('threshold', 3)} trên {item.get('baseline_count', 20)} phiên nền trước ({channel.upper()} lúc {as_of}). Ngưỡng thống kê tham khảo.",
                    )
        if uid in subscriptions and now.hour >= 8:
            store.alert(uid, f"daily:{day}", "VNINDEX", "daily", "info", f"Bản tin watchlist {day}", _daily_digest_body(handler, signals))
        try:
            risk = handler.risk(SimpleNamespace(user_id=uid, username=user["username"]))
        except (sqlite3.Error, ValueError, FileNotFoundError):
            risk = {}
        breaches = []
        if risk.get("largest_weight", 0) > 0.4:
            breaches.append(("critical" if risk.get("largest_weight", 0) > 0.6 else "warning", "Một mã vượt 40% tổng tài sản"))
        if risk.get("historical_var") is not None and risk["total_value"] and risk["historical_var"] > 0.05 * risk["total_value"]:
            sev = "critical" if risk["historical_var"] > 0.10 * risk["total_value"] else "warning"
            breaches.append((sev, "VaR 95% vượt 5% tài sản"))
        if any((x.get("days_at_10pct_adv") or 0) > 5 for x in risk.get("liquidity", [])):
            breaches.append(("warning", "Thoái vị thế mất hơn 5 phiên tại 10% ADV"))
        for sev, message in breaches:
            store.alert(
                uid, f"risk:{day}:{message}", "PORTFOLIO", "risk", sev,
                "Giới hạn rủi ro tham khảo",
                message + ". Ngưỡng cảnh báo mặc định, không phải xác suất dự báo.",
            )
        for future in handler.derivative_basis():
            anom = future.get("basis_anomaly") or {}
            if future.get("status") == "OK" and (abs(future["basis_pct"]) > 0.01 or anom.get("statistical_breach")):
                underlying = future.get("underlying_index") or "VN30"
                reason_tag = "z-score bất thường" if anom.get("statistical_breach") else "vượt 1%"
                store.alert(
                    uid, f"basis:{day}:{future['ticker']}", future["ticker"], "basis", "warning",
                    f"Basis {future['ticker']} ({underlying}) {reason_tag} (ngưỡng tham khảo)",
                    f"Basis {future['basis']:g} điểm ({future['basis_pct']*100:+.2f}%); futures − {underlying}, lệch thời gian {future['timestamp_skew_seconds']:g}s. Chưa bao gồm funding/dividend.",
                )
