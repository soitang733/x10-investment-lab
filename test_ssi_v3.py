"""Regression fixtures from public live SSI messages, never credentials."""
import sqlite3
import unittest
import tempfile
from contextlib import closing
from pathlib import Path
from datetime import datetime, timedelta
import web_platform  # Adds isolated official SDK runtime.
from ssi_sdk.models.streaming import TradeMessage, QuoteMessage, IndexTickMessage, IndexSummaryMessage, ForeignRoomMessage
from ssi_sdk.models.market_data import OHLCData
from x10web.ssi_v3 import normalize_v3, cache_history, history_rows, classify_derivative, map_connection_state, event_time
from x10web.store import Store, VN, timestamp


class V3Tests(unittest.TestCase):
    def test_live_paper_ledger_without_adjusted_analysis_database(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root/'market.sqlite')
            day = (datetime.now(VN)-timedelta(days=1)).strftime('%Y/%m/%d')
            cache_history(store,'FPT',[OHLCData('FPT',day,100,110,90,105,1000,105000)])
            now = timestamp()
            store.ingest('SSI','quote','FPT',now,{'price':106,'price_as_of':now,'exchange':'HOSE'})
            paper = web_platform.WebPaperStore(root/'paper.sqlite',root/'absent.sqlite',root/'absent-signals.sqlite',market_store=store)
            trade = paper.checked_order('FPT','BUY',100,11000)
            self.assertEqual(trade['price_source'],'SSI_REALTIME')
            portfolio = paper.portfolio()
            self.assertEqual(portfolio['positions'][0]['quantity'],100)
            self.assertEqual(portfolio['positions'][0]['position_action'],'DATA_REVIEW')
            self.assertFalse((root/'absent.sqlite').exists())

    def test_index_tick_uses_price_not_sdk_value(self):
        message = IndexTickMessage.from_dict({'s':'VN30','t':'2026/11/20 10:44:55.000','p':'1769.71','v':'80087172'})
        kind,ticker,at,patch = normalize_v3(message)
        self.assertEqual((kind,ticker),('index','VN30'))
        self.assertEqual(patch['price'],1769.71)
        self.assertEqual(patch['volume'],80087172)
        self.assertTrue(at.endswith('+07:00'))

    def test_price_units_and_channel_clock_isolation(self):
        trade = TradeMessage.from_dict({'s':'FPT','t':'2026/11/20 10:45:00.664','p':'45150','v':'6260800','o':'45600','h':'46000','l':'44900'})
        _,_,at,patch = normalize_v3(trade,{'FPT':{'exchange':'HOSE','reference':45700}})
        self.assertEqual(patch['price'],45150)
        self.assertAlmostEqual(patch['change_pct'],45150/45700-1)
        self.assertEqual(patch['session_ohlcv']['close'],45150)
        self.assertEqual(patch['price_as_of'],at)
        self.assertNotIn('book_as_of',patch)
        book = QuoteMessage.from_dict({'s':'FPT','t':'2026/11/20 10:45:01','bids':[['45100','26000']],'asks':[['45150','6800']]})
        _,_,at,patch = normalize_v3(book)
        self.assertEqual(patch['bids'][0]['price'],45100)
        self.assertEqual(patch['book_as_of'],at)
        self.assertNotIn('price_as_of',patch)

    def test_index_summary_and_room(self):
        _,_,_,p = normalize_v3(IndexSummaryMessage.from_dict({'t':'2026/11/20 10:44:55','v':'1769.71','cr':'-1.05','adv':'5','dec':'25'},'indexsummary.VN30'))
        self.assertEqual(p['advancing'],5)
        self.assertAlmostEqual(p['change_pct'],-.0105)
        _,_,at,p = normalize_v3(ForeignRoomMessage.from_dict({'s':'FPT','t':'2026/11/20 10:45:00','bv':'33919356500','sv':'121157549150'}))
        self.assertEqual(p['foreign_buy_value'],33919356500)
        self.assertEqual(p['foreign_as_of'],at)
        self.assertNotIn('price_as_of',p)

    def test_raw_ohlc_never_published_as_adjusted_or_same_day(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp)/'store.sqlite')
            today = datetime.now(VN).date()
            bars = [OHLCData('FPT',(today-timedelta(days=i)).strftime('%Y/%m/%d'),100,110,90,105,1000,105000) for i in (0,1,2)]
            cache_history(store,'FPT',bars)
            rows = history_rows(store,'FPT')
            self.assertEqual(len(rows),2)
            self.assertTrue(all(r['adjusted_close'] is None and r['analysis_ready']==0 for r in rows))
            self.assertEqual(rows,sorted(rows,key=lambda r:r['date']))
            cache_history(store,'FPT',bars)
            self.assertEqual(len(history_rows(store,'FPT')),2)

    def test_crossed_or_nonfinite_data_rejected(self):
        with self.assertRaises(KeyError):
            normalize_v3(IndexTickMessage.from_dict({'s':'VN30','t':'2026/11/20 10:45:00','v':'1000'}))
        with self.assertRaises(KeyError):
            normalize_v3(IndexSummaryMessage.from_dict({'t':'2026/11/20 10:45:00'},'indexsummary.VN30'))
        for price in ('NaN','Infinity','-1'):
            with self.assertRaises(ValueError):
                normalize_v3(TradeMessage.from_dict({'s':'FPT','t':'2026/11/20 10:45:00','p':price}))
        with self.assertRaises(ValueError):
            normalize_v3(QuoteMessage.from_dict({'s':'FPT','t':'2026/11/20 10:45:00','bids':[['46000','1']],'asks':[['45000','1']]}))


    def test_futures_last_trading_date_expiry_and_trade_value(self):
        from x10web.ssi_v3 import _normalized_expiry, discover_default_symbols
        from types import SimpleNamespace
        info = SimpleNamespace(maturity_date=None, last_trading_date='2026/12/17', stock_type='Future')
        self.assertEqual(_normalized_expiry(info), '2026-12-17')
        trade = TradeMessage.from_dict({'s': 'FPT', 't': '2026/11/20 10:45:00.664', 'p': '45150', 'v': '6260800'})
        _, _, _, patch = normalize_v3(trade, {'FPT': {'exchange': 'HOSE', 'reference': 45700}})
        self.assertEqual(patch['price'], 45150)

        fake_md = SimpleNamespace(
            get_securities_info_by_index=lambda idx: [SimpleNamespace(symbol='ACB'), SimpleNamespace(symbol='FPT')],
            get_master_data=lambda: [
                SimpleNamespace(board='DERIVATIVES', symbol='41I1GC000'),
                SimpleNamespace(board='DERIVATIVES', symbol='41I2GC000'),
                SimpleNamespace(board='DERIVATIVES', symbol='41B5GC000'),
                SimpleNamespace(board='HOSE', symbol='FPT'),
            ],
            get_securities_info=lambda sym: SimpleNamespace(
                maturity_date=None, last_trading_date='2099/12/17', stock_type='Future',
                symbol_name_vi='VN100 Index Futures' if sym.startswith('41I2') else 'VN30 Index Futures'
            ) if sym.startswith('41') else None,
        )
        discovered = discover_default_symbols(SimpleNamespace(market_data=fake_md))
        self.assertIn('ACB', discovered)
        self.assertIn('41I1GC000', discovered)
        self.assertIn('41I2GC000', discovered)
        self.assertNotIn('41B5GC000', discovered)
        self.assertLessEqual(len(discovered), 100)

    def test_derivative_classification_connection_states_and_timezone(self):
        self.assertEqual(classify_derivative('41I1GC000'), {'contract_group': 'INDEX_FUTURE', 'underlying_index': 'VN30'})
        self.assertEqual(classify_derivative('41I2GC000'), {'contract_group': 'INDEX_FUTURE', 'underlying_index': 'VN100'})
        self.assertEqual(classify_derivative('41B5GC000'), {'contract_group': 'BOND_FUTURE', 'underlying_index': None})
        self.assertEqual(map_connection_state('connected'), ('CONNECTED_WAITING_DATA', False))
        self.assertEqual(map_connection_state('reconnected', had_data=True), ('RECEIVING', False))
        self.assertEqual(map_connection_state('disconnected'), ('RECONNECTING', False))
        self.assertEqual(map_connection_state('failed'), ('FAILED', True))
        self.assertEqual(event_time('2026-11-20T03:00:00+00:00'), '2026-11-20T10:00:00.000000+07:00')

    def test_ingest_batch_matches_single_ingest_and_merges_channels(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            batch_store = Store(root / 'batch.sqlite')
            seq_store = Store(root / 'seq.sqlite')
            t1 = timestamp()
            t2 = (datetime.fromisoformat(t1) + timedelta(seconds=1)).isoformat(timespec='microseconds')
            events = [
                ('SSI', 'quote', 'FPT', t1, {'price': 47000, 'price_as_of': t1, 'exchange': 'HOSE'}),
                ('SSI', 'quote', 'FPT', t1, {'price': 47000, 'price_as_of': t1, 'exchange': 'HOSE'}),
                ('SSI', 'quote', 'FPT', t2, {'bids': [{'price': 46950, 'quantity': 1000}], 'book_as_of': t2}),
                ('SSI', 'index', 'VN30', t2, {'price': 1795.5, 'price_as_of': t2, 'price_unit': 'index_points'}),
            ]
            batch_res = batch_store.ingest_batch(events)
            seq_res = [seq_store.ingest(*e) for e in events]
            self.assertEqual([ins for _, ins in batch_res], [ins for _, ins in seq_res])
            self.assertEqual(batch_res[0][1], True)
            self.assertEqual(batch_res[1][1], False)
            self.assertEqual(batch_store.latest('quote', 'FPT')[0], seq_store.latest('quote', 'FPT')[0])
            self.assertEqual(batch_store.latest('index', 'VN30')[0], seq_store.latest('index', 'VN30')[0])

    def test_equity_trade_total_value_from_avg_and_volume(self):
        trade_eq = TradeMessage.from_dict({'s': 'FPT', 't': '2026/11/25 09:20:00', 'p': '47100', 'v': '100000', 'a': '47050.5'})
        _, _, _, eq_patch = normalize_v3(trade_eq, {'FPT': {'exchange': 'HOSE', 'reference': 46850}})
        self.assertEqual(eq_patch['total_value'], 4705050000.0)

        trade_der = TradeMessage.from_dict({'s': '41I1GC000', 't': '2026/11/25 09:20:00', 'p': '1795.0', 'v': '5000', 'a': '1794.2'})
        _, _, _, der_patch = normalize_v3(trade_der, {'41I1GC000': {'exchange': 'DER', 'reference': 1790.0}})
        self.assertNotIn('total_value', der_patch)

        trade_no_avg = TradeMessage.from_dict({'s': 'SSI', 't': '2026/11/25 09:20:00', 'p': '20000', 'v': '50000'})
        _, _, _, no_avg_patch = normalize_v3(trade_no_avg, {'SSI': {'exchange': 'HOSE', 'reference': 19900}})
        self.assertNotIn('total_value', no_avg_patch)

    def test_catalog_save_many_persists_batch_rows(self):
        from x10web import ssi_catalog
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp) / 'catalog.sqlite')
            ssi_catalog.save_many(store, [
                ('summary', 'FPT', '2026-11-23', {'close': 46850, 'open': 46500}),
                ('summary', 'SSI', '2026-11-23', {'close': 19950, 'open': 19800}),
            ])
            fpt_rows = ssi_catalog.rows(store, 'summary', 'FPT', 5)
            ssi_rows = ssi_catalog.rows(store, 'summary', 'SSI', 5)
            self.assertEqual(len(fpt_rows), 1)
            self.assertEqual(fpt_rows[0]['close'], 46850)
            self.assertEqual(len(ssi_rows), 1)
            self.assertEqual(ssi_rows[0]['close'], 19950)

    def test_live_trading_window_helper(self):
        from x10web.ssi_v3 import _in_live_trading_window
        self.assertTrue(_in_live_trading_window(datetime(2026, 11, 25, 9, 30, tzinfo=VN)))
        self.assertFalse(_in_live_trading_window(datetime(2026, 11, 25, 12, 0, tzinfo=VN)))
        self.assertTrue(_in_live_trading_window(datetime(2026, 11, 25, 13, 45, tzinfo=VN)))
        self.assertFalse(_in_live_trading_window(datetime(2026, 11, 25, 15, 30, tzinfo=VN)))
        self.assertFalse(_in_live_trading_window(datetime(2026, 11, 28, 10, 0, tzinfo=VN)))

    def test_trade_message_sets_last_qty_in_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp) / 'qty.sqlite')
            now = datetime.now(VN).replace(microsecond=0)
            trade = TradeMessage.from_dict({
                's': 'FPT',
                't': now.strftime('%Y/%m/%d %H:%M:%S'),
                'p': '47200',
                'q': '1500',
                'v': '500000',
                'o': '46900',
                'h': '47300',
                'l': '46850',
                'a': '47050',
            })
            kind, ticker, at, patch = normalize_v3(trade, {'FPT': {'exchange': 'HOSE', 'reference': 46850}})
            self.assertEqual(patch['last_qty'], 1500.0)
            store.ingest('SSI', kind, ticker, at, patch)
            snap = store.latest('quote', 'FPT')[0]
            self.assertEqual(snap['last_qty'], 1500.0)

    def test_chart_data_appends_live_daily_and_intraday_candles(self):
        from x10web.discovery import chart_data
        from x10web import ssi_catalog
        from ssi_sdk.models.market_data import OHLCData
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root / 'chart.sqlite')
            now = (datetime.now(VN) - timedelta(minutes=1)).replace(second=15, microsecond=0)
            yday = (now - timedelta(days=1)).date().isoformat()
            cache_history(store, 'FPT', [OHLCData('FPT', yday.replace('-', '/'), 46000, 47000, 45500, 46850, 100000, 4685000000)])
            at = now.isoformat(timespec='microseconds')
            store.ingest('SSI', 'quote', 'FPT', at, {
                'price': 47250, 'volume': 320000, 'price_as_of': at,
                'session_ohlcv': {'date': now.date().isoformat(), 'open': 46900, 'high': 47400, 'low': 46850, 'close': 47250, 'volume': 320000, 'provisional': True},
                'candle_as_of': at, 'exchange': 'HOSE',
            })
            daily = chart_data(store, root / 'absent.sqlite', 'FPT', '1d')
            self.assertEqual(daily['bars'][-1]['time'], now.date().isoformat())
            self.assertEqual(daily['bars'][-1]['close'], 47250.0)

            cat_bar_time = (now - timedelta(minutes=6)).replace(second=0)
            ssi_catalog.cache_intraday(store, 'FPT', [
                OHLCData('FPT', cat_bar_time.strftime('%Y/%m/%d %H:%M:%S'), 46900, 47100, 46850, 47000, 10000, 470000000)
            ])
            t_live = now.isoformat(timespec='microseconds')
            store.ingest('SSI', 'quote', 'FPT', t_live, {'price': 47350, 'volume': 335000, 'price_as_of': t_live, 'exchange': 'HOSE'})
            intra = chart_data(store, root / 'absent.sqlite', 'FPT', '5m')
            self.assertGreaterEqual(len(intra['bars']), 2)
            self.assertEqual(intra['bars'][-1]['close'], 47350.0)

    def test_chart_data_weekly_and_monthly_aggregation(self):
        from x10web.discovery import chart_data
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            db_path = root / 'market.sqlite'
            with closing(sqlite3.connect(db_path)) as db:
                db.execute('CREATE TABLE price_daily (ticker TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, source TEXT, ohlc_valid INTEGER)')
                rows = [
                    ('FPT', '2026-10-29', 90000, 91000, 89500, 90500, 100000, 'SSI', 1),
                    ('FPT', '2026-10-30', 90500, 92000, 90000, 91500, 150000, 'SSI', 1),
                    ('FPT', '2026-11-16', 92000, 93500, 91800, 93000, 200000, 'SSI', 1),
                    ('FPT', '2026-11-18', 93100, 95000, 92900, 94500, 250000, 'SSI', 1),
                    ('FPT', '2026-11-23', 94500, 96000, 94000, 95500, 180000, 'SSI', 1),
                ]
                db.executemany('INSERT INTO price_daily VALUES (?,?,?,?,?,?,?,?,?)', rows)
                db.commit()
            store = Store(root / 'store.sqlite')
            at = '2026-11-25T10:15:00+07:00'
            store.ingest('SSI', 'quote', 'FPT', at, {
                'price': 97200,
                'volume': 320000,
                'price_as_of': at,
                'candle_as_of': at,
                'session_ohlcv': {'date': '2026-11-25', 'open': 95800, 'high': 97800, 'low': 95400, 'close': 97200, 'volume': 320000, 'provisional': True},
            })
            weekly = chart_data(store, db_path, 'FPT', '1w')
            self.assertEqual([b['time'] for b in weekly['bars']], ['2026-10-26', '2026-11-16', '2026-11-23'])
            last_w = weekly['bars'][-1]
            self.assertEqual(last_w['open'], 94500.0)
            self.assertEqual(last_w['high'], 97800.0)
            self.assertEqual(last_w['low'], 94000.0)
            self.assertEqual(last_w['close'], 97200.0)
            self.assertEqual(last_w['volume'], 500000.0)
            self.assertTrue(last_w['provisional'])

            monthly = chart_data(store, db_path, 'FPT', '1M')
            self.assertEqual([b['time'] for b in monthly['bars']], ['2026-10-01', '2026-11-01'])
            last_m = monthly['bars'][-1]
            self.assertEqual(last_m['open'], 92000.0)
            self.assertEqual(last_m['high'], 97800.0)
            self.assertEqual(last_m['low'], 91800.0)
            self.assertEqual(last_m['close'], 97200.0)
            self.assertEqual(last_m['volume'], 950000.0)
            self.assertTrue(last_m['provisional'])

    def test_macro_sector_market_pro_trade_tape_and_dynamic_sub(self):
        from x10web.discovery import discover, macro_sector, market_pro_snapshot, trade_tape
        from x10web.ssi_v3 import request_live_symbol
        self.assertEqual(macro_sector('Tài chính và bảo hiểm', 'Trung gian tín dụng có nhận tiền gửi'), 'Ngân hàng')
        self.assertEqual(macro_sector('Xây dựng và Bất động sản', 'Phát triển bất động sản'), 'Bất động sản')
        self.assertEqual(macro_sector('Bán lẻ', 'Cửa hàng máy tính và phần mềm'), 'Bán lẻ & Tiêu dùng')
        self.assertEqual(macro_sector('Công nghệ và thông tin', 'Sản xuất phần mềm'), 'Công nghệ & Viễn thông')

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            db_path = root / 'market.sqlite'
            sig_path = root / 'signals.sqlite'
            with closing(sqlite3.connect(db_path)) as db:
                db.executescript('''
                    CREATE TABLE companies(ticker TEXT, company_name TEXT, exchange TEXT, sector TEXT, industry TEXT, shares_outstanding REAL, market_cap REAL);
                    CREATE TABLE price_daily(ticker TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, trading_value REAL, return_1d REAL, source TEXT, ohlc_valid INTEGER);
                    CREATE TABLE financial_snapshot(ticker TEXT, eps_ttm REAL, pb REAL, roe_ttm REAL, profit_growth_qoq REAL, dividend_yield REAL, book_value_per_share REAL, market_cap REAL);
                ''')
                db.executemany('INSERT INTO companies VALUES (?,?,?,?,?,?,?)', [
                    ('VCB', 'Vietcombank', 'HOSE', 'Trung gian tín dụng có nhận tiền gửi', 'Tài chính và bảo hiểm', 5e9, 300e12),
                    ('HPG', 'Hoa Phat', 'HOSE', 'Sản xuất sản phẩm thép từ nguyên liệu thu mua', 'Sản xuất', 6e9, 150e12),
                ])
                db.executemany('INSERT INTO price_daily VALUES (?,?,?,?,?,?,?,?,?,?,?)', [
                    ('VCB', '2026-11-23', 60000, 61000, 59500, 60500, 1e6, 60e9, 0.02, 'SSI', 1),
                    ('HPG', '2026-11-23', 26000, 26500, 25000, 25200, 2e6, 50e9, -0.02, 'SSI', 1),
                ])
                db.executemany('INSERT INTO financial_snapshot VALUES (?,?,?,?,?,?,?,?)', [
                    ('VCB', 5000, 2.2, 0.21, 0.15, 0.01, 27500, 300e12),
                    ('HPG', 2500, 1.5, 0.16, 0.20, 0.02, 16800, 150e12),
                ])
                db.commit()
            with closing(sqlite3.connect(sig_path)) as db:
                db.execute('CREATE TABLE signals_latest(ticker,unified_score,fa_score,ta_score,fa_status,ta_status,final_action,signal_date,r_6m,volume_ratio)')
                db.execute('INSERT INTO signals_latest VALUES (?,?,?,?,?,?,?,?,?,?)', ('VCB', 68, 70, 66, 'READY', 'READY', 'BUY', '2026-11-23', 0.12, 1.4))
                db.commit()
            disc = discover(db_path, sig_path)
            vcb = next(r for r in disc['items'] if r['ticker'] == 'VCB')
            self.assertEqual(vcb['sector'], 'Ngân hàng')
            self.assertEqual(vcb['pe'], 12.1)
            self.assertEqual(vcb['roe'], 0.21)

            pro = market_pro_snapshot(
                disc,
                quotes=[
                    {'ticker': 'VCB', 'exchange': 'HOSE', 'price': 61000, 'change_pct': 0.03, 'total_value': 90e9, 'price_as_of': '2026-11-25T10:30:00+07:00', 'foreign_buy_value': 50e9, 'foreign_sell_value': 10e9},
                    {'ticker': 'HPG', 'exchange': 'HOSE', 'price': 25000, 'change_pct': -0.02, 'total_value': 70e9, 'price_as_of': '2026-11-25T10:30:00+07:00', 'foreign_buy_value': 5e9, 'foreign_sell_value': 30e9},
                ],
                indices=[{'ticker': 'VNINDEX', 'price': 1700.0}],
                exchange_breadth=[{'index': 'VNINDEX', 'advancing': 200, 'declining': 150, 'unchanged': 40, 'as_of': '2026-11-25T10:30:00+07:00'}],
            )
            self.assertEqual(pro['vnindex_impact']['gainers'][0]['ticker'], 'VCB')
            self.assertEqual(pro['vnindex_impact']['losers'][0]['ticker'], 'HPG')
            self.assertEqual(pro['foreign_top']['net_buy'][0]['ticker'], 'VCB')
            self.assertEqual(pro['foreign_top']['net_sell'][0]['ticker'], 'HPG')
            self.assertEqual(pro['live_breadth']['source'], 'SSI_INDEX')
            self.assertEqual(pro['live_breadth']['advancing'], 200)

            store = Store(root / 'store.sqlite')
            store.ingest('SSI', 'quote', 'FPT', '2026-11-25T10:00:00+07:00', {
                'bids': [{'price': 46900, 'quantity': 1000}],
                'asks': [{'price': 46950, 'quantity': 1000}],
                'book_as_of': '2026-11-25T10:00:00+07:00',
            })
            store.ingest('SSI', 'quote', 'FPT', '2026-11-25T10:00:02+07:00', {
                'price': 46950, 'last_qty': 2500, 'volume': 102500, 'price_as_of': '2026-11-25T10:00:02+07:00', 'exchange': 'HOSE',
            })
            store.ingest('SSI', 'quote', 'FPT', '2026-11-25T10:00:05+07:00', {
                'price': 46900, 'last_qty': 1000, 'volume': 103500, 'price_as_of': '2026-11-25T10:00:05+07:00', 'exchange': 'HOSE',
            })
            tape = trade_tape(store, 'FPT')
            self.assertEqual(tape['status'], 'OK')
            self.assertEqual(tape['active_buy_vol'], 2500.0)
            self.assertEqual(tape['active_sell_vol'], 1000.0)
            self.assertEqual(tape['trades'][0]['side'], 'SELL')
            self.assertEqual(tape['trades'][1]['side'], 'BUY')

            self.assertTrue(request_live_symbol(store, 'dig'))
            self.assertFalse(request_live_symbol(store, 'VNINDEX'))
            self.assertIn('DIG', store._pending_live_symbols)


if __name__ == '__main__':
    unittest.main()
