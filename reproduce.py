"""Dựng lại fixture X10 công khai và xác minh đầu ra tất định.

Không đọc khóa, không gọi mạng và không sử dụng kho dữ liệu vận hành.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

from x10web.demo import seed_demo
from x10web.store import Store


ROOT = Path(__file__).resolve().parent
EXPECTED_PATH = ROOT / "repro_expected.json"
FIXED_AS_OF = date(2026, 11, 27)
sys.stdout.reconfigure(encoding="utf-8")


def canonical_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def normalize(value: object) -> object:
    """Loại sai khác dấu phẩy động không có ý nghĩa giữa CPU/BLAS."""
    if isinstance(value, float):
        return round(value, 8)
    if isinstance(value, dict):
        return {key: normalize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item) for item in value]
    return value


def build_summary() -> dict:
    with tempfile.TemporaryDirectory(prefix=".repro-", dir=ROOT) as directory:
        data = Path(directory)
        store = Store(data / "web_platform.sqlite", source="DEMO")
        seed_demo(data, store, as_of=FIXED_AS_OF)

        report = json.loads((data / "backtest_report.json").read_text(encoding="utf-8"))
        marker = json.loads((data / "DEMO.json").read_text(encoding="utf-8"))
        with closing(sqlite3.connect(data / "stocks_analysis.sqlite")) as database:
            companies = database.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
            price_rows = database.execute("SELECT COUNT(*) FROM price_daily").fetchone()[0]
            first_date, last_date = database.execute("SELECT MIN(date), MAX(date) FROM price_daily").fetchone()
        with closing(sqlite3.connect(data / "signals.sqlite")) as database:
            columns = {row[1] for row in database.execute("PRAGMA table_info(signals_latest)")}
            action_column = "final_action" if "final_action" in columns else "signal"
            signal_rows = database.execute("SELECT COUNT(*) FROM signals_latest").fetchone()[0]
            signal_counts = dict(database.execute(
                f"SELECT {action_column}, COUNT(*) FROM signals_latest GROUP BY {action_column} ORDER BY {action_column}"
            ).fetchall())

        execution = report.get("execution_assumptions", {})
        metrics = report.get("strategy_metrics", {})
        summary = {
            "fixture": {
                "as_of": FIXED_AS_OF.isoformat(),
                "source": marker.get("source"),
                "synthetic": marker.get("synthetic"),
                "companies": companies,
                "price_rows": price_rows,
                "first_date": first_date,
                "last_date": last_date,
            },
            "signals": {"rows": signal_rows, "counts": signal_counts},
            "backtest": {
                "simulation_version": report.get("simulation_version"),
                "source": report.get("source"),
                "synthetic": report.get("synthetic"),
                "performance_claim": report.get("performance_claim"),
                "cagr": metrics.get("cagr"),
                "sharpe": metrics.get("sharpe"),
                "maximum_drawdown": metrics.get("maximum_drawdown"),
                "trade_count": metrics.get("trade_count"),
                "open_trade_count": metrics.get("open_trade_count"),
                "execution_assumptions": {
                    "board_lot": execution.get("board_lot"),
                    "max_adv_participation": execution.get("max_adv_participation"),
                    "cash_settlement_delay_sessions": execution.get("cash_settlement_delay_sessions"),
                },
            },
        }
        return normalize(summary)


def main() -> int:
    parser = argparse.ArgumentParser(description="Tái lập fixture và backtest tổng hợp của X10")
    parser.add_argument("--update-expected", action="store_true", help="Cập nhật chuẩn sau khi chủ động duyệt thay đổi")
    args = parser.parse_args()
    summary = build_summary()
    digest = hashlib.sha256(canonical_bytes(summary)).hexdigest()
    result = {"schema_version": 1, "sha256": digest, "summary": summary}
    if args.update_expected:
        EXPECTED_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Đã cập nhật chuẩn tái lập: {digest}")
        return 0
    if not EXPECTED_PATH.exists():
        print("Thiếu repro_expected.json; chỉ dùng --update-expected sau khi đã duyệt kết quả.")
        return 2
    expected = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
    if expected.get("sha256") != digest or expected.get("summary") != summary:
        print(json.dumps({"status": "MISMATCH", "expected": expected.get("sha256"), "actual": digest}, ensure_ascii=False))
        return 1
    print(json.dumps({"status": "PASS", "sha256": digest, "fixture_as_of": FIXED_AS_OF.isoformat()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
