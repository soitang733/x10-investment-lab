"""Offline unit tests for x10web.ssi_pipeline. Zero network calls, no real credentials."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from x10web import ssi_pipeline
from x10web.store import VN
import pandas as pd
import daily_data_pipeline
import prepare_analysis_data
import strategy_engine
import validate_analysis_data


def _bar(day_slash: str, o: float, h: float, l: float, c: float, vol: int = 1000):
    return SimpleNamespace(
        symbol="FPT", trading_date=day_slash,
        open_price=o, high_price=h, low_price=l, close_price=c,
        volume=vol, value=c * vol,
    )


class SsiPipelineTests(unittest.TestCase):
    def test_ssi_bars_to_frame_units_cutoff_and_ohlc_validation(self):
        now_early = datetime(2026, 11, 20, 11, 0, tzinfo=VN)
        now_close = datetime(2026, 11, 20, 16, 5, tzinfo=VN)
        bars = [
            _bar("2026/11/19", 46950.0, 47950.0, 45600.0, 45700.0, 2000),
            _bar("2026/11/20", 45800.0, 46100.0, 45500.0, 46000.0, 500),
        ]
        early = ssi_pipeline.ssi_bars_to_frame("FPT", bars, "2026-11-20T04:00:00+00:00", now_vn=now_early)
        self.assertEqual(list(early["date"]), ["2026-11-19"])
        self.assertEqual(float(early.iloc[0]["close"]), 45700.0)
        self.assertEqual(float(early.iloc[0]["adjusted_close"]), 45700.0)
        self.assertEqual(early.iloc[0]["source"], "SSI")
        self.assertEqual(early.iloc[0]["adjustment_status"], "SOURCE_ADJUSTED")
        self.assertTrue(pd.isna(early.iloc[0]["dnse_checksum"]))

        late = ssi_pipeline.ssi_bars_to_frame("FPT", bars, "2026-11-20T09:05:00+00:00", now_vn=now_close)
        self.assertEqual(list(late["date"]), ["2026-11-19", "2026-11-20"])

        with self.assertRaises(ValueError):
            ssi_pipeline.ssi_bars_to_frame("FPT", [_bar("2026/11/19", 50000, 49000, 48000, 48500)], "2026-11-20T00:00:00+00:00")

    def test_merge_rescaled_seamlessly_on_corporate_action_factor_difference(self):
        fetched = "2026-11-20T00:00:00+00:00"
        existing = pd.DataFrame([
            {"ticker": "FPT", "date": "2026-09-18", "open": 50000.0, "high": 51000.0, "low": 49500.0, "close": 50000.0,
             "adjusted_open": 50000.0, "adjusted_high": 51000.0, "adjusted_low": 49500.0, "adjusted_close": 50000.0,
             "volume": 1000, "trading_value": 50000000.0, "trading_value_is_estimated": True,
             "adjustment_status": "SOURCE_ADJUSTED", "adjustment_source": "DNSE", "source": "DNSE",
             "fetched_at": fetched, "data_version": 1, "row_checksum": None, "dnse_checksum": None},
            {"ticker": "FPT", "date": "2026-09-21", "open": 50000.0, "high": 50500.0, "low": 49500.0, "close": 50000.0,
             "adjusted_open": 50000.0, "adjusted_high": 50500.0, "adjusted_low": 49500.0, "adjusted_close": 50000.0,
             "volume": 1000, "trading_value": 50000000.0, "trading_value_is_estimated": True,
             "adjustment_status": "SOURCE_ADJUSTED", "adjustment_source": "DNSE", "source": "DNSE",
             "fetched_at": fetched, "data_version": 1, "row_checksum": None, "dnse_checksum": None},
        ])
        existing = daily_data_pipeline.ensure_lineage(existing, fetched)
        # Suppose 10% bonus share occurred on 2026-10-01 -> SSI adjusted 2026-09-21 down to 45454.55 (ratio 1/1.1)
        ratio = 1.0 / 1.1
        ssi_df = ssi_pipeline.ssi_bars_to_frame(
            "FPT",
            [
                _bar("2026/09/21", 50000 * ratio, 50500 * ratio, 49500 * ratio, 50000 * ratio, 1000),
                _bar("2026/10/01", 46000.0, 47000.0, 45500.0, 46500.0, 1200),
            ],
            fetched,
            now_vn=datetime(2026, 11, 20, 18, 0, tzinfo=VN),
        )
        # A constant factor must be supported by several independent overlap days.
        for day in ('2026-09-22','2026-09-23'):
            old_extra = existing.iloc[-1].copy()
            old_extra['date'] = day
            existing = pd.concat([existing,pd.DataFrame([old_extra])],ignore_index=True)
            new_extra = ssi_df.iloc[0].copy()
            new_extra['date'] = day
            ssi_df = pd.concat([ssi_df,pd.DataFrame([new_extra])],ignore_index=True)
        merged, needs_deep, scale = ssi_pipeline.merge_ssi_into_existing(existing, ssi_df, fetched)
        self.assertTrue(needs_deep)
        self.assertAlmostEqual(scale, ratio, places=4)
        self.assertEqual(len(merged), 5)
        old_row = merged.loc[merged["date"] == "2026-09-18"].iloc[0]
        self.assertEqual(old_row["source"], "DNSE_SSI_ADJUSTED")
        self.assertAlmostEqual(float(old_row["adjusted_close"]), 50000.0 * ratio, places=2)
        self.assertTrue(pd.isna(old_row["dnse_checksum"]))
        overlap_row = merged.loc[merged["date"] == "2026-09-21"].iloc[0]
        self.assertEqual(overlap_row["source"], "SSI")

    def test_alignment_rejects_unproven_or_inconsistent_rescaling(self):
        fetched = '2026-11-20T00:00:00+00:00'
        now = datetime(2026,11,20,18,tzinfo=VN)
        old = ssi_pipeline.ssi_bars_to_frame('FPT',[_bar('2026/09/17',100,101,99,100),_bar('2026/09/18',100,101,99,100),_bar('2026/09/21',100,101,99,100)],fetched,now_vn=now)
        cases = [
            [_bar('2026/10/01',90,91,89,90)],  # no overlap
            [_bar('2026/09/21',90,91,89,90)],  # one day cannot prove a factor
            [_bar('2026/09/18',90,91,89,90),_bar('2026/09/21',80,81,79,80)],
        ]
        before = old.copy(deep=True)
        for bars in cases:
            new = ssi_pipeline.ssi_bars_to_frame('FPT',bars,fetched,now_vn=now)
            with self.assertRaises(ssi_pipeline.HistoryAlignmentError):
                ssi_pipeline.merge_ssi_into_existing(old,new,fetched)
        pd.testing.assert_frame_equal(old,before)

    def test_ssi_actions_parser_handles_dividends_bonus_rights_and_skips_agm(self):
        actions = [
            SimpleNamespace(symbol="FPT", event_title="FPT - Tổ chức ĐHĐCĐ thường niên 2026", exright_date="2026/03/09", ratio=""),
            SimpleNamespace(symbol="FPT", event_title="FPT - Trả cổ tức Đợt 2 năm 2025 bằng tiền 1000 đồng/cổ phiếu", exright_date="2026/05/28", ratio="0.9864"),
            SimpleNamespace(symbol="FPT", event_title="FPT - Phát hành cổ phiếu thưởng tỷ lệ 10%", exright_date="2026/09/21", ratio="0.9091"),
            SimpleNamespace(symbol="SSI", event_title="SSI - Phát hành cổ phiếu cho cổ đông hiện hữu tỷ lệ 5 : 1 giá 15.000 đồng/cp", exright_date="2025/12/08", ratio="0.9109"),
        ]
        df = ssi_pipeline.ssi_actions_to_frame(actions)
        self.assertEqual(len(df), 3)
        cash = df.loc[df["action_type"] == "cash_dividend"].iloc[0]
        self.assertEqual(float(cash["cash_dividend"]), 1000.0)
        bonus = df.loc[df["action_type"] == "bonus_shares"].iloc[0]
        self.assertAlmostEqual(float(bonus["stock_ratio"]), 0.10)
        rights = df.loc[df["action_type"] == "rights_issue"].iloc[0]
        self.assertAlmostEqual(float(rights["rights_ratio"]), 0.20)
        self.assertEqual(float(rights["rights_price"]), 15000.0)

    def test_end_to_end_offline_build_and_validate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "strategy_config.json").write_text(
                (Path(__file__).resolve().parent / "strategy_config.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            raw_dir = root / "scraper_output"
            analysis_dir = root / "analysis_data"
            fpt_dir = raw_dir / "FPT"
            fpt_dir.mkdir(parents=True)
            fetched = "2026-11-20T00:00:00+00:00"
            start = datetime(2025, 11, 1)
            bars = []
            bm_bars = []
            for idx in range(260):
                d = start + timedelta(days=idx)
                if d.weekday() >= 5:
                    continue
                ds = d.strftime("%Y/%m/%d")
                p = 40000.0 + idx * 50.0
                bars.append(_bar(ds, p - 100, p + 200, p - 200, p, 200000))
                bm_bars.append(_bar(ds, 1200 + idx, 1210 + idx, 1195 + idx, 1205 + idx, 500000000))
            ta = ssi_pipeline.ssi_bars_to_frame("FPT", bars, fetched, now_vn=datetime(2026, 11, 20, 18, 0, tzinfo=VN))
            bm = ssi_pipeline.ssi_bars_to_frame("VNINDEX", bm_bars, fetched, now_vn=datetime(2026, 11, 20, 18, 0, tzinfo=VN))
            daily_data_pipeline.atomic_csv(fpt_dir / "ta_daily.csv", ta)
            daily_data_pipeline.atomic_csv(raw_dir / "vnindex_daily.csv", bm)
            (fpt_dir / "metadata.json").write_text(json.dumps({"ticker": "FPT", "company_name": "CTCP FPT", "exchange": "HOSE", "sector": "IT"}), encoding="utf-8")
            (fpt_dir / "diagnostics.json").write_text(json.dumps({"ticker": "FPT", "statuses": {"ta_status": "OK"}}), encoding="utf-8")
            (fpt_dir / "corporate_actions.csv").write_text("ticker,ex_date,action_type,cash_dividend,stock_ratio,split_ratio,rights_ratio,rights_price,source\nFPT,2026-05-28,cash_dividend,1000.0,,,,,SSI_TEST\n", encoding="utf-8")
            (fpt_dir / "fa_annual.csv").write_text("ticker,statement,report_period,period_type,published_date,item_code,item_name,value,source\nFPT,is,2024,annual,2025-03-31,net_income,Net income,1000000000,SSI_TEST\nFPT,bs,2024,annual,2025-03-31,equity,Equity,5000000000,SSI_TEST\n", encoding="utf-8")
            (fpt_dir / "fa_quarterly.csv").write_text("ticker,statement,report_period,period_type,published_date,item_code,item_name,value,source\nFPT,is,2025-Q4,quarterly,2026-01-30,net_income,Net income,300000000,SSI_TEST\n", encoding="utf-8")
            (fpt_dir / "coverage_report.csv").write_text("variable,available,periods_available\nnet_income,true,4\n", encoding="utf-8")

            state = ssi_pipeline.run_pipeline(raw_dir, analysis_dir, seed_dir=None, skip_fetch=True, skip_backtest=False)
            self.assertEqual(state["status"], "success")
            self.assertEqual(state["primary_source"], "SSI")
            self.assertTrue((analysis_dir / "stocks_analysis.sqlite").exists())
            self.assertTrue((analysis_dir / "signals.sqlite").exists())
            self.assertTrue((analysis_dir / "backtest_report.json").exists())
            self.assertTrue((analysis_dir / "market_context.json").exists())
            from contextlib import closing
            import sqlite3
            with closing(sqlite3.connect(analysis_dir / "stocks_analysis.sqlite")) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("SELECT COUNT(*) FROM price_daily WHERE analysis_ready=1 AND adjusted_close IS NULL").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM price_daily WHERE source='DNSE' AND (dnse_checksum IS NULL OR dnse_checksum='')").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
