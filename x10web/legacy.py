"""Business adapter for original engines, without Telegram, network or Parquet.

Original strategy_engine.build also writes Parquet. The web runtime only needs
SQLite, so this adapter invokes its unchanged business functions and SQLite
writer directly. It never substitutes a new scoring or execution algorithm.
"""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3


def build_signals(database: Path, output: Path, config_path: Path):
    import pandas as pd
    from strategy_engine import (read_table, build_signal_fa, build_ta, combine,
                                 load_model_state, apply_model_portfolio, write_model_state)
    config=json.loads(config_path.read_text(encoding='utf-8'))
    with closing(sqlite3.connect(database)) as db:
        companies=read_table(db,'companies');annual=read_table(db,'financial_annual_wide')
        prices=read_table(db,'price_daily');benchmark=read_table(db,'benchmark_daily')
    signals=combine(build_signal_fa(companies,annual,config),build_ta(prices,benchmark,config),config)
    day=str(signals['signal_date'].dropna().astype(str).max())[:10]
    state,events,runs=load_model_state(output/'signals.sqlite')
    calendar=pd.to_datetime(benchmark.loc[benchmark['analysis_ready'].astype(bool),'date']).dt.strftime('%Y-%m-%d').tolist()
    signals,state,current_events=apply_model_portfolio(signals,config,state,day,calendar)
    signals['fa_score_basis']='ANNUAL_ONLY_ASSUMED_REPORTING_LAG'
    now=datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    output.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(output/'signals.sqlite')) as db:
        signals.to_sql('signals_latest',db,if_exists='replace',index=False)
        write_model_state(db,state,current_events,events,runs,day,now,signals)
        db.commit()
    return {'signal_date':day,'tickers':len(signals),'persistence':'SQLite','original_business_functions':True}


class ResearchAdapter:
    """Dependency injected research; no default provider or implied paid access."""
    def __init__(self, provider=None): self.provider=provider

    def answer(self, context, question):
        if self.provider is None:
            raise LookupError('UNAVAILABLE_REQUIRES_APPROVED_PROVIDER')
        return self.provider(context,question)
