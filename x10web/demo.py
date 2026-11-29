"""Explicit synthetic fixture, isolated from operational SSI and EOD stores.

Signal computation delegates to the original engine unchanged. Returns are not
evidence of investment performance. No network or credential file access.
"""
from contextlib import closing
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3

from .store import timestamp, VN


def seed_demo(data: Path, store, as_of=None):
    if store.source != "DEMO":
        raise ValueError("Demo requires a DEMO store")
    import numpy as np
    import pandas as pd
    from .legacy import build_signals
    root = Path(__file__).resolve().parents[1]
    db_path = data / "stocks_analysis.sqlite"
    # Never replace a pre-existing data directory that isn't our own fixture.
    marker = data / "DEMO.json"
    if db_path.exists() and not marker.exists():
        raise ValueError("Refusing to seed an unmarked existing EOD database")
    if not marker.exists():
        marker.write_text(json.dumps({"source": "DEMO", "synthetic": True, "version": 1}), encoding="utf-8")
        end_date = as_of or (datetime.now(VN).date() - timedelta(days=1))
        days = pd.bdate_range(end=end_date, periods=360)
        rng = np.random.default_rng(10)
        companies, prices, financials, annual_long = [], [], [], []
        for i, ticker in enumerate(("FPT", "SSI", "VCB")):
            companies.append({"ticker": ticker, "company_name": f"DEMO {ticker}", "exchange": "HOSE", "sector": ("Technology", "Finance", "Banking")[i], "trading_status": "normal", "market_cap": 1e14})
            values = (70000+10000*i)*np.exp(np.cumsum(rng.normal(.001, .012, len(days))))
            for day, price in zip(days, values):
                volume = int(rng.integers(1_000_000, 3_000_000))
                prices.append({"ticker": ticker, "date": day.strftime("%Y-%m-%d"), "open": price*.99, "high": price*1.01, "low": price*.98, "close": price, "adjusted_close": price, "volume": volume, "trading_value": price*volume, "analysis_ready": 1, "adjustment_status": "DEMO_SYNTHETIC", "source": "DEMO"})
            for year in range(2020, 2026):
                scale = 1.12**(year-2020)
                row = {"ticker": ticker, "period_end": f"{year}-12-31", "net_income": 2e12*scale, "equity": 1e13*scale, "total_assets": 2e13*scale, "revenue": 1e13*scale, "operating_cash_flow": 2.5e12*scale, "total_liabilities": 1e13*scale, "cash_and_cash_equivalents": 3e12, "short_term_borrowings": 1e12, "long_term_borrowings": 1e12, "ebit": 3e12*scale, "is_ebitda": 3.5e12*scale, "profit_before_tax": 2.5e12*scale, "eps": 2000*scale, "gross_profit": 4e12*scale, "interest_expense": 1e11, "current_assets": 8e12, "current_liabilities": 4e12}
                financials.append(row)
                annual_long.append({"ticker": ticker,"period_end": row["period_end"],"statement":"income","item_code":"net_income","item": "DEMO net income","value": row["net_income"],"row_valid":1})
        benchmark = pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "ticker": "VNINDEX", "adjusted_close": 1000*np.exp(np.cumsum(rng.normal(.0004,.007,len(days)))), "analysis_ready": 1, "source": "DEMO"})
        benchmark["close"] = benchmark["adjusted_close"]
        snapshots = pd.DataFrame(columns=["ticker","as_of_utc","company_type","status","error","market_share","total_assets","eps_ttm","pe","ps","pb","beta","profit_growth_qoq","roe_ttm","roa_ttm","gross_margin_ttm","debt_equity_ratio","inventory_growth_qoq","free_float_ratio","dividend_yield","book_value_per_share","revenue_ttm","net_income_ttm","market_cap"])
        actions = pd.DataFrame(columns=["ticker","ex_date","action_type","cash_dividend","stock_ratio","split_ratio","rights_ratio","rights_price","source","row_valid"])
        with closing(sqlite3.connect(db_path)) as db:
            for name, rows in (("companies",companies),("price_daily",prices),("financial_annual_wide",financials),("financial_annual",annual_long),("financial_quarterly",annual_long)):
                pd.DataFrame(rows).to_sql(name,db,index=False,if_exists="fail")
            snapshots.to_sql("financial_snapshot",db,index=False,if_exists="fail")
            actions.to_sql("corporate_actions",db,index=False,if_exists="fail")
            benchmark.to_sql("benchmark_daily",db,index=False,if_exists="fail")
        (data / "market_context.json").write_text(json.dumps({"source":"DEMO","status":"SYNTHETIC","note":"See original engine signals; no real market inference"}),encoding="utf-8")
    # Keep earlier explicitly marked DEMO stores compatible with original read APIs.
    # This migration never touches the operational analysis_data database.
    with closing(sqlite3.connect(db_path)) as db:
        schema = {'companies':{'industry':'TEXT'},
                  'price_daily':{'return_1d':'REAL','ohlc_valid':'INTEGER'},
                  'benchmark_daily':{'open':'REAL','high':'REAL','low':'REAL','volume':'REAL','return_1d':'REAL'},
                  'financial_annual':{'item_name':'TEXT','report_period':'TEXT','published_date':'TEXT'},
                  'financial_quarterly':{'item_name':'TEXT','report_period':'TEXT','published_date':'TEXT'}}
        for table,fields in schema.items():
            columns = {r[1] for r in db.execute(f'PRAGMA table_info({table})')}
            for field,kind in fields.items():
                if field not in columns:
                    db.execute(f'ALTER TABLE {table} ADD COLUMN {field} {kind}')
        db.execute('UPDATE companies SET industry=sector WHERE industry IS NULL')
        db.execute('UPDATE price_daily SET ohlc_valid=1 WHERE ohlc_valid IS NULL')
        db.execute('''WITH ordered AS (SELECT rowid AS rid, close/LAG(close) OVER(PARTITION BY ticker ORDER BY date)-1 AS change FROM price_daily)
                      UPDATE price_daily SET return_1d=(SELECT change FROM ordered WHERE rid=price_daily.rowid) WHERE return_1d IS NULL''')
        db.execute('UPDATE benchmark_daily SET open=COALESCE(open,close),high=COALESCE(high,close),low=COALESCE(low,close),volume=COALESCE(volume,0)')
        for table in ('financial_annual','financial_quarterly'):
            db.execute(f"UPDATE {table} SET item_name=COALESCE(item_name,item),report_period=COALESCE(report_period,substr(period_end,1,4)),published_date=COALESCE(published_date,substr(period_end,1,4)||'-12-31')")
        db.commit()
    if not (data / "signals.sqlite").exists():
        build_signals(db_path,data,root / "strategy_config.json")
    if data.parent == root and not (data / "backtest_report.json").exists():
        # Original runner resolves strategy_config.json from data.parent.parent.
        # Only its supported project-local layout is used; no monkeypatching.
        from backtest_engine import run
        report = run(db_path, data)
        report.update(source="DEMO", synthetic=True, performance_claim="NONE")
        (data / "backtest_report.json").write_text(json.dumps(report,ensure_ascii=False,default=str),encoding="utf-8")
    refresh_demo(store)


def refresh_demo(store):
    """Fresh synthetic quotes for interactive local checks; visibly DEMO."""
    if store.source != "DEMO":
        raise ValueError("Wrong store")
    for offset in range(8, -1, -1):
        as_of = timestamp((datetime.now(VN)-timedelta(seconds=offset)).isoformat())
        for i,ticker in enumerate(("FPT","SSI","VCB")):
            price = 100000+1000*i
            store.ingest("DEMO","quote",ticker,as_of,{
                "price":price,"change_pct":.01*(i-1),"volume":2e6,"total_value":price*2e6,
                "exchange":"HOSE","price_unit":"VND","quantity_unit":"shares",
                "bids":[{"price":price-100*n,"quantity":10000+n*1000+offset*100} for n in range(1,4)],
                "asks":[{"price":price+100*n,"quantity":10000+n*2000} for n in range(1,4)],
                "foreign_buy_value":3e9,"foreign_sell_value":2e9,"foreign_room_total":1e9,"foreign_room_remaining":5e8,
                "price_as_of":as_of,"book_as_of":as_of,"foreign_as_of":as_of})
            store.ingest("DEMO","quote",ticker,as_of,{"session_ohlcv":{"date":as_of[:10],"open":price-500,"high":price+1000,"low":price-1000,"close":price,"volume":2e6,"provisional":True},"candle_as_of":as_of})
        for ticker,price,kind,exchange in (("VNINDEX",1250,"index","HOSE"),("VN30",1300,"index","HOSE"),("VN100",1420,"index","HOSE"),("VN30-DEMO",1315+offset/10,"quote","DER"),("VN30F2-DEMO",1320+offset/10,"quote","DER"),("VN100-DEMO",1412+offset/10,"quote","DER")):
            store.ingest("DEMO",kind,ticker,as_of,{"price":price,"price_as_of":as_of,"exchange":exchange,"price_unit":"points" if exchange=="DER" else "index_points","change_pct":.01})
