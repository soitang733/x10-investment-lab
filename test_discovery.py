"""Synthetic boundary tests for product read models, not investment outcomes."""
import json,sqlite3,tempfile,unittest
from pathlib import Path
from datetime import datetime
from x10web.discovery import discover,chart_data
from x10web import ssi_catalog
from x10web.store import Store

class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.db=self.root/'prices.sqlite';self.signals=self.root/'signals.sqlite';self.store=Store(self.root/'public.sqlite')
        with sqlite3.connect(self.db) as db:
            db.executescript('''CREATE TABLE companies(ticker,company_name,exchange,sector,industry);
            CREATE TABLE price_daily(ticker,date,open,high,low,close,volume,trading_value,return_1d,source,ohlc_valid);
            CREATE TABLE benchmark_daily(date,open,high,low,close,volume,source,analysis_ready);''')
            db.executemany('INSERT INTO companies VALUES(?,?,?,?,?)',[('AAA','Synthetic A','HOSE','One','One'),('BBB','Synthetic B','HNX','One','One'),('CCC','Synthetic C','HOSE','Two','Two')])
            db.executemany('INSERT INTO price_daily VALUES(?,?,?,?,?,?,?,?,?,?,?)',[
                ('AAA','2026-11-19',100,110,90,100,10,1000,None,'SSI',1),
                ('AAA','2026-11-20',100,110,90,105,20,2100,.05,'SSI',1),
                ('BBB','2026-11-20',100,110,90,100,30,3000,None,'SSI',1),
                ('CCC','2026-11-19',100,110,90,101,10,1010,.01,'SSI',1)])
        db.close()
        with sqlite3.connect(self.signals) as db:
            db.execute('CREATE TABLE signals_latest(ticker,unified_score,fa_score,ta_score,fa_status,ta_status,final_action,signal_date,r_6m,volume_ratio)')
            db.execute('INSERT INTO signals_latest VALUES(?,?,?,?,?,?,?,?,?,?)',('AAA','12.5',None,'20','INSUFFICIENT_DATA','READY','WATCH','2026-11-20','.1',None))
        db.close()

    def test_current_session_coverage_never_treats_missing_or_old_returns_as_zero(self):
        d=discover(self.db,self.signals)
        self.assertEqual(d['count'],3);self.assertEqual(d['current_session_count'],1)
        self.assertEqual(d['breadth'],{'advancing':1,'declining':0,'unchanged':0})
        self.assertEqual(d['sectors'][0]['return_pct'],.05)
        a=next(r for r in d['items'] if r['ticker']=='AAA');b=next(r for r in d['items'] if r['ticker']=='BBB')
        self.assertEqual(a['unified_score'],12.5);self.assertIsNone(a['fa_score']);self.assertIsNone(b['change_pct'])
        self.assertEqual(len(a['sparkline']),2);json.dumps(d,allow_nan=False)

    def test_cache_invalidates_when_database_changes(self):
        self.assertEqual(discover(self.db,self.signals)['count'],3)
        with sqlite3.connect(self.db) as db:db.execute('INSERT INTO companies VALUES(?,?,?,?,?)',('DDD','Synthetic D','HOSE','One','One'))
        db.close()
        self.assertEqual(discover(self.db,self.signals)['count'],4)

    def test_cache_invalidates_even_when_commit_keeps_same_file_mtime(self):
        import os
        self.assertEqual(discover(self.db,self.signals)['count'],3)
        before=self.db.stat()
        with sqlite3.connect(self.db) as db:
            db.execute('INSERT INTO companies VALUES(?,?,?,?,?)',('DDD','Synthetic D','HOSE','One','One'))
        db.close()
        os.utime(self.db,ns=(before.st_atime_ns,before.st_mtime_ns))
        self.assertEqual(discover(self.db,self.signals)['count'],4)

    def test_cache_observes_wal_commits_before_checkpoint(self):
        with sqlite3.connect(self.db) as db:
            db.execute('PRAGMA journal_mode=WAL')
            self.assertEqual(discover(self.db,self.signals)['count'],3)
            db.execute('INSERT INTO companies VALUES(?,?,?,?,?)',('DDD','Synthetic D','HOSE','One','One'))
            db.commit()
            self.assertEqual(discover(self.db,self.signals)['count'],4)
        db.close()

    def test_intraday_aggregation_keeps_true_open_close_volume_and_does_not_fill_gaps(self):
        ssi_catalog.prepare(self.store)
        bars=[('09:01:00',100,104,99,102,10),('09:04:00',102,106,101,103,20),('09:06:00',103,107,102,105,5),('13:01:00',105,108,103,107,7)]
        with self.store.db() as db:
            for time,o,h,l,c,v in bars:
                at='2026-11-20T'+time+'+07:00';item={'time':at,'open':o,'high':h,'low':l,'close':c,'volume':v}
                db.execute('INSERT INTO ssi_intraday VALUES(?,?,?)',('AAA',at,json.dumps(item)))
        result=chart_data(self.store,self.db,'AAA','5m')['bars']
        self.assertEqual(len(result),3)
        self.assertEqual({k:result[0][k] for k in ['open','high','low','close','volume']},{'open':100,'high':106,'low':99,'close':103,'volume':30})
        self.assertGreater(result[-1]['time']-result[-2]['time'],3*3600)
        self.assertEqual(self.store.latest('quote','AAA'),[])

    def test_raw_daily_chart_does_not_claim_adjusted_or_live(self):
        d=chart_data(self.store,self.db,'AAA','1d')
        self.assertEqual(d['price_basis'],'RAW_OHLC');self.assertEqual(d['bars'][-1]['close'],105)
        with self.assertRaises(ValueError):chart_data(self.store,self.db,'AAA','unexpected')

    def test_fallback_ssi_raw_daily_chart_stays_strictly_ascending(self):
        from ssi_sdk.models.market_data import OHLCData
        from x10web.ssi_v3 import cache_history
        cache_history(self.store, 'ZZZ', [
            OHLCData('ZZZ', '2026/11/19', 100, 110, 90, 102, 100, 10200),
            OHLCData('ZZZ', '2026/11/20', 102, 112, 95, 108, 200, 21600),
        ])
        d = chart_data(self.store, self.db, 'ZZZ', '1d')
        self.assertEqual([b['time'] for b in d['bars']], ['2026-11-19', '2026-11-20'])
        self.assertEqual(d['source'], 'SSI')

if __name__=='__main__':unittest.main()
