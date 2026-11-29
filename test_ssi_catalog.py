"""SSI enrichment never promotes daily REST snapshots to fresh execution quotes."""
from dataclasses import dataclass
from datetime import datetime,timedelta
from pathlib import Path
import tempfile,unittest,json
from unittest.mock import Mock,patch
import web_platform
from x10web import ssi_catalog
from x10web.store import Store,VN,timestamp
from x10web.ssi_v3 import normalize_v3
from ssi_sdk.models.streaming import PutMessage,OddLotMessage,MarketDataMessage


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'public.sqlite')

    def test_daily_summary_keeps_source_date_and_does_not_create_a_trade(self):
        ssi_catalog.save(self.store,'summary','FPT','2026-11-19',{'symbol':'FPT','tradingDate':'2026/11/19','close':'45700','totalForeignBuyValue':None})
        snap=ssi_catalog.snapshot(self.store,'FPT')
        self.assertEqual(snap['summary']['data_date'],'2026-11-19')
        self.assertEqual(snap['summary']['source'],'SSI')
        self.assertIsNone(snap['summary']['totalForeignBuyValue'])
        self.assertEqual(self.store.latest('quote','FPT'),[])

    def test_rest_metadata_does_not_refresh_existing_price_or_orderbook(self):
        at=timestamp((datetime.now(VN)-timedelta(hours=1)).isoformat())
        self.store.ingest('SSI','quote','FPT',at,{'price':45000,'price_as_of':at,'book_as_of':at})
        before=self.store.latest('quote','FPT')
        ssi_catalog.save(self.store,'master','FPT','2026-11-20',{'ceiling':48000,'floor':42000})
        ssi_catalog.save(self.store,'summary','FPT','2026-11-20',{'close':'46000'})
        self.assertEqual(self.store.latest('quote','FPT'),before)

    def test_multiple_events_same_day_are_retained(self):
        for title in ('Cổ tức tiền mặt','Thưởng cổ phiếu'):
            ssi_catalog.save(self.store,'event','FPT','2026-11-20|'+title,{'event_title':title})
        self.assertEqual(len(ssi_catalog.snapshot(self.store,'FPT')['events']),2)

    def test_download_rejects_untrusted_destinations_before_sending_authorization(self):
        md=Mock();md._rest._headers={'Authorization':'Bearer synthetic-only'}
        for link in ('https://other.invalid/api/v3/data/download','http://api.ssi.com.vn/api/v3/data/download','https://api.ssi.com.vn:8443/api/v3/data/download','https://api.ssi.com.vn/api/v3/data/other','https://user@api.ssi.com.vn/api/v3/data/download'):
            with self.subTest(link=link),patch('requests.get') as get:
                md._rest.get.return_value={'files':[{'dataLink':link}]}
                with self.assertRaises(ValueError):ssi_catalog.cache_bulk_file(self.store,md,'FPT')
                get.assert_not_called()

    def test_download_never_follows_redirects_or_forwards_extra_headers(self):
        md=Mock();md._rest._headers={'Authorization':'Bearer synthetic-only','X-Private':'not-forwarded'}
        md._rest.get.return_value={'files':[{'dataLink':'/api/v3/data/download?token=synthetic'}]}
        response=Mock();response.status_code=302
        with patch('requests.get') as get,patch('time.sleep'):
            get.return_value.__enter__.return_value=response
            with self.assertRaises(ValueError):ssi_catalog.cache_bulk_file(self.store,md,'FPT')
            self.assertFalse(get.call_args.kwargs['allow_redirects'])
            self.assertEqual(get.call_args.kwargs['headers'],{'Authorization':'Bearer synthetic-only'})
        self.assertIsNone(ssi_catalog.export_history(self.store,'FPT'))

    def test_export_fallback_merges_only_ssi_raw_bars_without_creating_fresh_quotes(self):
        from x10web.ssi_v3 import prepare_cache
        import csv,io
        prepare_cache(self.store)
        bar={'ticker':'FPT','date':'2026-11-19','open':45000,'high':46000,'low':44000,'close':45700,'volume':100}
        with self.store.db() as db:db.execute('INSERT INTO ssi_raw_daily VALUES(?,?,?)',('FPT',bar['date'],json.dumps(bar)))
        ssi_catalog.save(self.store,'summary','FPT','2026-11-20',{'open':'45700','high':'46000','low':'44800','close':'45000','totalMatch':'200'})
        result=list(csv.DictReader(io.StringIO(ssi_catalog.export_history(self.store,'FPT'))))
        self.assertEqual([r['tradingDate'] for r in result],['2026-11-19','2026-11-20'])
        self.assertEqual(result[-1]['close'],'45000')
        self.assertEqual(self.store.latest('quote','FPT'),[])

    def test_new_stream_channels_do_not_overwrite_main_match_price_and_persist_in_snapshot(self):
        base_dt = datetime.now(VN)
        now = timestamp((base_dt - timedelta(seconds=5)).isoformat())
        self.store.ingest('SSI', 'quote', 'FPT', now, {'price': 45000, 'price_as_of': now, 'exchange': 'HOSE'})
        messages=[PutMessage.from_dict({'s':'FPT','t':'2026/11/20 15:00:00','p':'45100','q':'100','tq':'1000','tv':'45100000'}),OddLotMessage.from_dict({'s':'FPT','t':'2026/11/20 15:00:00','p':'45200','q':'1'}),MarketDataMessage.from_dict({'s':'FPT','t':'2026/11/20','ce':'48000','fl':'42000','ref':'45000'})]
        for message in messages:
            kind,ticker,at,payload=normalize_v3(message)
            self.assertEqual((kind,ticker),('quote','FPT'))
            self.assertNotIn('price_as_of',payload)
            self.assertNotIn('book_as_of',payload)
            self.assertNotIn('price',payload)
            same_day_ts = timestamp((base_dt - timedelta(seconds=1)).isoformat())
            for k in ('market_as_of', 'put_as_of', 'odd_as_of'):
                if k in payload:
                    payload[k] = same_day_ts
            self.store.ingest('SSI', 'quote', 'FPT', same_day_ts, payload)
        snap = self.store.latest('quote', 'FPT')[0]
        self.assertEqual(snap['price'], 45000)
        self.assertEqual(snap['price_as_of'], now)
        self.assertEqual(snap['ceiling'], 48000)
        self.assertEqual(snap['put_price'], 45100)
        self.assertEqual(snap['odd_price'], 45200)

    def test_vn30_vn100_matching_excludes_bonds_and_dedups_history(self):
        handler=object.__new__(web_platform.Handler);handler.store=self.store
        now = datetime.now(VN)
        t1 = timestamp((now - timedelta(seconds=20)).isoformat())
        t2 = timestamp((now - timedelta(seconds=10)).isoformat())
        t3 = timestamp((now - timedelta(seconds=2)).isoformat())
        expiry = (now + timedelta(days=15)).date().isoformat()
        for ts, s30, f30, s100, f100 in [(t1, 1300, 1308, 1400, 1392), (t2, 1300, 1305, 1400, 1395), (t3, 1300, 1302, 1400, 1398)]:
            self.store.ingest('SSI', 'index', 'VN30', ts, {'price': s30, 'price_as_of': ts, 'price_unit': 'index_points'})
            self.store.ingest('SSI', 'index', 'VN100', ts, {'price': s100, 'price_as_of': ts, 'price_unit': 'index_points'})
            self.store.ingest('SSI', 'quote', '41I1GC000', ts, {'price': f30, 'price_as_of': ts, 'price_unit': 'points', 'exchange': 'DER'})
            self.store.ingest('SSI', 'quote', '41I2GC000', ts, {'price': f100, 'price_as_of': ts, 'price_unit': 'points', 'exchange': 'DER'})
        # Duplicate timestamp tick (different volume) must not create duplicate history timestamps
        self.store.ingest('SSI', 'quote', '41I1GC000', t3, {'price': 1302, 'volume': 999, 'price_as_of': t3, 'price_unit': 'points', 'exchange': 'DER'})
        # Bond future must be excluded from equity index basis
        self.store.ingest('SSI', 'quote', '41B5GC000', t3, {'price': 102000, 'price_as_of': t3, 'price_unit': 'points', 'exchange': 'DER'})
        with patch.dict('os.environ', {'SSI_CONTRACT_EXPIRIES': json.dumps({'41I1GC000': expiry, '41I2GC000': expiry, '41B5GC000': expiry})}):
            rows = handler.derivative_basis()
        tickers = [r['ticker'] for r in rows]
        self.assertEqual(tickers, ['41I2GC000', '41I1GC000'])
        vn100_row = next(r for r in rows if r['ticker'] == '41I2GC000')
        vn30_row = next(r for r in rows if r['ticker'] == '41I1GC000')
        self.assertEqual(vn100_row['underlying_index'], 'VN100')
        self.assertEqual(vn100_row['basis'], -2)
        self.assertEqual(vn100_row['market_state'], 'DISCOUNT')
        self.assertEqual(vn100_row['basis_trend']['state'], 'CONVERGING')
        self.assertEqual(vn30_row['underlying_index'], 'VN30')
        self.assertEqual(vn30_row['basis'], 2)
        self.assertEqual(vn30_row['market_state'], 'PREMIUM')
        self.assertEqual(vn30_row['basis_trend']['state'], 'CONVERGING')
        self.assertEqual(len({h['as_of'] for h in vn30_row['history']}), len(vn30_row['history']))

    def test_after_hours_vn100_instrument_discovery_uses_intraday_or_daily_fallback(self):
        from x10web.ssi_v3 import cache_history
        from ssi_sdk.models.market_data import OHLCData
        handler = object.__new__(web_platform.Handler)
        handler.store = self.store
        ssi_catalog.prepare(self.store)
        expiry = (datetime.now(VN) + timedelta(days=20)).date().isoformat()
        with self.store.db() as db:
            db.execute('INSERT OR REPLACE INTO ssi_instruments VALUES(?,?)', (
                '41I2TEST', json.dumps({'symbol': '41I2TEST', 'board': 'Board.DERIVATIVES', 'last_trading_date': expiry, 'stock_type': 'Future'})
            ))
            for hhmm, s_px, f_px in [('14:30:00', 1700.0, 1690.0), ('14:45:00', 1710.0, 1705.0)]:
                ts = f'2026-11-23T{hhmm}+07:00'
                db.execute('INSERT INTO ssi_intraday VALUES(?,?,?)', ('VN100', ts, json.dumps({'time': ts, 'close': s_px})))
                db.execute('INSERT INTO ssi_intraday VALUES(?,?,?)', ('41I2TEST', ts, json.dumps({'time': ts, 'close': f_px})))
        cache_history(self.store, 'VN100', [OHLCData('VN100', '2026/11/20', 1700, 1710, 1690, 1700, 100, 1000)])
        rows = handler.derivative_basis()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['ticker'], '41I2TEST')
        self.assertEqual(row['underlying_index'], 'VN100')
        self.assertEqual(row['status'], 'UNAVAILABLE')
        self.assertEqual(row['display_pair']['display_status'], 'LAST_MATCHED')
        self.assertEqual(row['display_pair']['basis'], -5.0)
        self.assertEqual(row['basis_trend']['state'], 'CONVERGING')
        self.assertIsNone(row['basis_anomaly'])

    def test_daily_close_has_no_invented_clock_or_matched_history(self):
        ssi_catalog.prepare(self.store)
        expiry=(datetime.now(VN)+timedelta(days=20)).date().isoformat()
        with self.store.db() as db:
            for ticker in ('41I1TEST1','41I1TEST2'):
                db.execute('INSERT INTO ssi_instruments VALUES(?,?)',(ticker,json.dumps({'maturity_date':expiry})))
        handler=object.__new__(web_platform.Handler);handler.store=self.store
        fixtures={'VN30':[{'date':'2026-11-20','close':1300},{'date':'2026-11-23','close':1310}],
                  '41I1TEST1':[{'date':'2026-11-23','close':1305}],
                  '41I1TEST2':[{'date':'2026-11-20','close':1290}]}
        with patch('web_platform.history_rows',side_effect=lambda _,ticker,limit:fixtures.get(ticker,[])),patch('web_platform.ssi_catalog.intraday',return_value=[]):
            rows=handler.derivative_basis()
        self.assertEqual(rows[0]['display_pair']['basis'],-5)
        self.assertEqual(rows[0]['display_pair']['display_status'],'EOD_COMPARISON')
        self.assertIsNone(rows[0]['display_pair']['as_of'])
        self.assertFalse(rows[0]['display_pair']['clock_match_verified'])
        self.assertEqual(rows[0]['history'],[])
        self.assertIsNone(rows[1]['calendar_spread_vs_front'])

    def test_calendar_spread_requires_matching_clocks_and_excludes_expired_front(self):
        now=datetime.now(VN)
        expiries={t:(now+timedelta(days=d)).date().isoformat() for t,d in [('41I1OLD',-1),('41I1NEAR',20),('41I1FAR',50)]}
        for ticker,offset,price in [('41I1OLD',1,1200),('41I1NEAR',20,1300),('41I1FAR',1,1310)]:
            at=timestamp((now-timedelta(seconds=offset)).isoformat())
            self.store.ingest('SSI','index','VN30',at,{'price':1300,'price_as_of':at,'price_unit':'index_points'})
            self.store.ingest('SSI','quote',ticker,at,{'price':price,'price_as_of':at,'price_unit':'points','exchange':'DER'})
        handler=object.__new__(web_platform.Handler);handler.store=self.store
        with patch.dict('os.environ',{'SSI_CONTRACT_EXPIRIES':json.dumps(expiries)}):
            rows={r['ticker']:r for r in handler.derivative_basis()}
        self.assertIsNone(rows['41I1OLD']['calendar_spread_vs_front'])
        self.assertEqual(rows['41I1NEAR']['calendar_spread_vs_front'],0)
        self.assertIsNone(rows['41I1FAR']['calendar_spread_vs_front'])

    def test_catalog_failed_request_can_retry_after_backoff_and_success_expires(self):
        ssi_catalog.prepare(self.store)
        with self.store.db() as db:db.execute('INSERT INTO ssi_instruments VALUES(?,?)',('FPT','{}'))
        with patch('time.monotonic',return_value=100):
            ssi_catalog.request_summary(self.store,'FPT')
            self.assertEqual(self.store.catalog_queue.get_nowait(),'FPT')
            ssi_catalog.request_summary(self.store,'FPT')
            self.assertTrue(self.store.catalog_queue.empty())
            ssi_catalog.finish_request(self.store,'FPT',success=False)
            ssi_catalog.request_summary(self.store,'FPT')
            self.assertTrue(self.store.catalog_queue.empty())
        with patch('time.monotonic',return_value=116):
            ssi_catalog.request_summary(self.store,'FPT')
            self.assertEqual(self.store.catalog_queue.get_nowait(),'FPT')
            ssi_catalog.finish_request(self.store,'FPT',success=True)
        with patch('time.monotonic',return_value=417):
            ssi_catalog.request_summary(self.store,'FPT')
            self.assertEqual(self.store.catalog_queue.get_nowait(),'FPT')

    def test_historical_basis_display_is_not_a_fresh_signal(self):
        handler=object.__new__(web_platform.Handler);handler.store=self.store
        at=timestamp((datetime.now(VN)-timedelta(hours=1)).isoformat())
        expiry=(datetime.now(VN)+timedelta(days=15)).date().isoformat()
        self.store.ingest('SSI','index','VN30',at,{'price':1300,'price_as_of':at,'price_unit':'index_points'})
        self.store.ingest('SSI','quote','41I1TEST',at,{'price':1305,'price_as_of':at,'price_unit':'points','exchange':'DER'})
        from unittest.mock import patch
        with patch.dict('os.environ',{'SSI_CONTRACT_EXPIRIES':json.dumps({'41I1TEST':expiry})}):
            row=handler.derivative_basis()[0]
        self.assertEqual(row['status'],'UNAVAILABLE')
        self.assertEqual(row['reason'],'STALE')
        self.assertEqual(row['display_pair']['basis'],5)
        self.assertEqual(row['display_pair']['display_status'],'LAST_MATCHED')
        self.assertIsNone(row['basis_anomaly'])
        json.dumps(row,allow_nan=False)


if __name__=='__main__':unittest.main()
