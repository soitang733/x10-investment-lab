"""Unit tests for strictly SSI-only full-market backfill mapping & valuation logic."""
from __future__ import annotations

from pathlib import Path
from datetime import datetime
import re
import unittest
import pandas as pd

import strategy_engine
import prepare_analysis_data
from x10web import market_backfill


class MarketBackfillPureSSITests(unittest.TestCase):
    def test_last_completed_market_day_never_uses_an_open_session(self):
        vn_tz = market_backfill.VN_TZ
        self.assertEqual(
            market_backfill.last_completed_market_day(datetime(2026, 11, 30, 9, 30, tzinfo=vn_tz)),
            "2026-11-27",
        )
        self.assertEqual(
            market_backfill.last_completed_market_day(datetime(2026, 11, 30, 15, 29, tzinfo=vn_tz)),
            "2026-11-27",
        )
        self.assertEqual(
            market_backfill.last_completed_market_day(datetime(2026, 11, 30, 15, 30, tzinfo=vn_tz)),
            "2026-11-30",
        )
        self.assertEqual(
            market_backfill.last_completed_market_day(datetime(2026, 11, 29, 18, 0, tzinfo=vn_tz)),
            "2026-11-27",
        )

    def test_strict_ssi_only_enforcement(self):
        src_path = Path(market_backfill.__file__)
        text = src_path.read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"vietcap|entrade|vietstock", text, re.IGNORECASE),
            "market_backfill.py must never reference non-SSI market data providers",
        )
        for bad_url in (
            "https://trading.vietcap.com.vn/api/price/symbols/getAll",
            "https://services.entrade.com.vn/chart-api/v2/ohlcs/stock",
            "http://iboard-api.ssi.com.vn/statistics/charts/history",
        ):
            with self.assertRaises(ValueError):
                market_backfill._ssi_get(bad_url)

    def test_extract_ssi_financial_rows_corporate_and_bank(self):
        # 1. Corporate (annual + quarterly) matching live SSI finance-indicator payload
        ann_corp, q_corp = market_backfill.extract_ssi_financial_rows(
            "FPT",
            [
                {
                    "yearReport": 2025,
                    "lengthReport": 5,
                    "revenue": "70112825100710",
                    "profit": "11232339450734",
                    "eps": "5515.573995291",
                    "grossProfitMargin": "0.369240998",
                    "asset": "88089621779862",
                    "bv": "21414.7587028326",
                    "sharesOutstanding": "1703507121",
                    "debtAsset": "0.5036640319",
                },
                {
                    "yearReport": 2026,
                    "lengthReport": 3,
                    "revenue": "13754159003395",
                    "profit": "2729313537249",
                    "eps": "5479.1072813836",
                    "grossProfitMargin": "0.3292427114",
                    "asset": "75329492718303",
                    "bv": "22735.8336538119",
                    "sharesOutstanding": "1885727648",
                    "debtAsset": "0.4153766373",
                },
            ],
        )
        codes = {r["item_code"]: r["value"] for r in ann_corp}
        self.assertTrue(all(r["source"] == "SSI_IBOARD" for r in ann_corp + q_corp))
        self.assertAlmostEqual(codes["revenue"], 70112825100710.0)
        self.assertAlmostEqual(codes["net_income"], 11232339450734.0)
        self.assertAlmostEqual(codes["eps"], 5515.573995291)
        self.assertAlmostEqual(codes["gross_profit"], 70112825100710.0 * 0.369240998)
        self.assertAlmostEqual(codes["total_assets"], 88089621779862.0)
        self.assertAlmostEqual(codes["equity"], 21414.7587028326 * 1703507121.0)
        self.assertAlmostEqual(codes["total_liabilities"], 88089621779862.0 * 0.5036640319)
        self.assertEqual(len({r["report_period"] for r in q_corp}), 1)
        self.assertEqual(q_corp[0]["report_period"], "2026-Q3")

        # 2. Bank (VCB-style SSI response with debtEquity=0)
        ann_bank, _ = market_backfill.extract_ssi_financial_rows(
            "VCB",
            [
                {
                    "yearReport": 2025,
                    "lengthReport": 5,
                    "revenue": "72454622000000",
                    "profit": "35197940000000",
                    "eps": "4210.0323964582",
                    "grossProfitMargin": "0.6516054007",
                    "asset": "2441928945000000",
                    "bv": "26866.435383683",
                    "sharesOutstanding": "8355675094",
                    "debtAsset": "0",
                }
            ],
        )
        bank_codes = {r["item_code"]: r["value"] for r in ann_bank}
        self.assertAlmostEqual(bank_codes["revenue"], 72454622000000.0)
        self.assertAlmostEqual(bank_codes["net_income"], 35197940000000.0)
        self.assertNotIn("total_liabilities", bank_codes)

    def test_build_ssi_snapshot_record_and_negative_eps_guard(self):
        indicators = [
            {
                "yearReport": 2026,
                "lengthReport": 3,
                "revenue": "12500000000000",
                "profit": "2500000000000",
                "eps": "5000",
                "bv": "25000",
                "roe": "0.21",
                "roa": "0.12",
                "grossProfitMargin": "0.35",
                "debtEquity": "0.8",
                "dividendYield": "0.03",
                "beta": "0.65",
                "asset": "80000000000000",
                "sharesOutstanding": "2000000000",
            }
        ]
        profile = {"issueShare": "2000000000", "freeFloatRate": "85.5", "industryName": "Công nghệ Thông tin"}
        snap, shares, mcap = market_backfill.build_ssi_snapshot_record(
            "TEST", {}, profile, indicators, [], [], 50_000.0, is_bank=False
        )
        self.assertEqual(shares, 2e9)
        self.assertEqual(mcap, 100e12)
        self.assertEqual(snap["pe"], 10.0)
        self.assertEqual(snap["pb"], 2.0)
        self.assertAlmostEqual(snap["free_float_ratio"], 0.855)

        # Negative EPS -> pe must be None, bank debtEquity==0 -> None
        loss_ind = [
            {
                "yearReport": 2026,
                "lengthReport": 3,
                "profit": "-2000000000000",
                "eps": "-1000",
                "pe": "-25.0",
                "bv": "25000",
                "debtEquity": "0",
                "sharesOutstanding": "2000000000",
            }
        ]
        snap_loss, _, _ = market_backfill.build_ssi_snapshot_record(
            "LOSS", {}, {"issueShare": "2000000000"}, loss_ind, [], [], 25_000.0, is_bank=True
        )
        self.assertIsNone(snap_loss["pe"])
        self.assertEqual(snap_loss["pb"], 1.0)
        self.assertIsNone(snap_loss["debt_equity_ratio"])

    def test_financial_wide_compatibility_with_strategy_engine(self):
        indicators = [
            {
                "yearReport": yr,
                "lengthReport": 5,
                "revenue": str(40e12 + (yr - 2021) * 7e12),
                "profit": str(6e12 + (yr - 2021) * 1.2e12),
                "eps": str(3500 + (yr - 2021) * 500),
                "grossProfitMargin": str(0.32 + (yr - 2021) * 0.01),
                "asset": str(60e12 + (yr - 2021) * 5e12),
                "bv": str(18000 + (yr - 2021) * 2000),
                "sharesOutstanding": "1700000000",
                "debtAsset": "0.45",
            }
            for yr in (2021, 2022, 2023, 2024, 2025)
        ]
        ann, _ = market_backfill.extract_ssi_financial_rows("FPT", indicators)
        df = pd.DataFrame(ann)
        df["row_valid"] = df["row_valid"].astype(bool)
        wide = prepare_analysis_data.financial_wide(df)
        comp = pd.DataFrame([{"ticker": "FPT", "company_name": "CTCP FPT", "exchange": "HOSE", "sector": "IT", "trading_status": None}])
        cfg = {
            "fa_group_weights": {"quality": 0.4, "growth": 0.25, "value": 0.2, "safety": 0.15},
            "minimum_fa_coverage": 0.5,
            "buy_fa_score": 50,
        }
        fa = strategy_engine.build_signal_fa(comp, wide, cfg)
        row = fa.iloc[0]
        self.assertGreaterEqual(float(row["fa_coverage"]), 0.50)
        self.assertEqual(row["fa_status"], "READY")
        self.assertTrue(pd.notna(row["roe"]))
        self.assertTrue(pd.notna(row["roa"]))


if __name__ == "__main__":
    unittest.main()
