"""Offline business and HTTP integration checks. No live SSI/AI claims."""
from contextlib import closing
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
import http.client
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from x10web.analytics import basis, matched_basis, order_book, portfolio_risk, pre_trade, anomalies, anomaly_evidence
from x10web.store import Store, timestamp, VN
from x10web.ssi_feed import SSIIngestor, normalize
from web_platform import Handler, WebHTTPServer, fresh, notification_tick, websocket_server


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'store.sqlite'
        self.store=Store(self.path)
        self.now=timestamp()

    def test_metadata_identity_and_source_are_not_payload_controlled(self):
        for key in ('source','ticker','as_of','id','received_at'):
            with self.assertRaises(ValueError): self.store.ingest('SSI','quote','FPT',self.now,{key:'spoof'})
        with self.assertRaises(ValueError): self.store.ingest('DEMO','quote','FPT',self.now,{})
        with self.assertRaises(ValueError): self.store.ingest('SSI','quote','FPT',self.now,{'price':float('nan')})
        with self.assertRaises(ValueError): self.store.ingest('SSI','quote','FPT',self.now,{'price_as_of':'2020-01-01T00:00:00+07:00'})

    def test_late_channels_duplicate_and_restart(self):
        newer=timestamp('2026-01-01T10:00:10+07:00');old=timestamp('2026-01-01T10:00:05+07:00')
        self.store.ingest('SSI','quote','FPT',newer,{'price':100000,'price_as_of':newer})
        payload={'bids':[{'price':99900,'quantity':100}],'asks':[{'price':100100,'quantity':100}],'book_as_of':old}
        first=self.store.ingest('SSI','quote','FPT',old,payload)
        self.assertTrue(first[1]);self.assertFalse(self.store.ingest('SSI','quote','FPT',old,payload)[1])
        stale=timestamp('2026-01-01T10:00:01+07:00')
        self.store.ingest('SSI','quote','FPT',stale,{'price':1,'price_as_of':stale})
        row=Store(self.path).latest('quote','FPT')[0]
        self.assertEqual(row['price'],100000);self.assertEqual(row['book_as_of'],old);self.assertEqual(row['as_of'],newer)
        next_day=timestamp('2026-01-02T10:00:00+07:00')
        self.store.ingest('SSI','quote','FPT',next_day,{'price':110000,'price_as_of':next_day})
        self.assertNotIn('bids',self.store.latest('quote','FPT')[0])

    def test_equivalent_timezone_clocks_are_canonical_and_cannot_reverse_updates(self):
        self.store.ingest('SSI','quote','FPT','2026-01-01T03:00:00Z',{'price':100000,'price_as_of':'2026-01-01T03:00:00Z'})
        row=self.store.latest('quote','FPT')[0]
        self.assertEqual(row['price_as_of'],'2026-01-01T10:00:00.000000+07:00')
        self.store.ingest('SSI','quote','FPT','2026-01-01T10:00:01+07:00',{'price':101000,'price_as_of':'2026-01-01T10:00:01+07:00'})
        self.store.ingest('SSI','quote','FPT','2026-01-01T02:59:59Z',{'price':1,'price_as_of':'2026-01-01T02:59:59Z'})
        self.assertEqual(self.store.latest('quote','FPT')[0]['price'],101000)

    def test_ssi_units_partial_fields_and_no_timestamp_refresh(self):
        base={'TradingDate':'01/01/2026','Time':'10:00:00','Symbol':'FPT','Exchange':'HOSE','RType':'X-TRADE','LastPrice':22950,'RatioChange':.22,'TotalVol':100}
        ing=SSIIngestor(self.store);ing.receive(base)
        row=self.store.latest('quote','FPT')[0]
        self.assertEqual(row['price'],22950);self.assertAlmostEqual(row['change_pct'],.0022);self.assertEqual(row['price_unit'],'VND')
        ing.receive({**base,'RType':'R','Time':'10:00:05','BuyVal':200,'SellVal':100})
        row=self.store.latest('quote','FPT')[0]
        self.assertTrue(row['price_as_of'].startswith('2026-01-01T10:00:00'));self.assertEqual(row['foreign_buy_value'],200)
        _,_,_,der=normalize({**base,'Symbol':'VN30-DEMO','Exchange':'DER','LastPrice':1300})
        self.assertEqual(der['price'],1300);self.assertEqual(der['price_unit'],'points')
        _,_,_,partial=normalize({'TradingDate':'01/01/2026','Time':'10:00:10','Symbol':'FPT','Exchange':'HOSE','RType':'X-TRADE'})
        self.assertNotIn('price_as_of',partial)
        with self.assertRaises(ValueError):normalize({**base,'LastPrice':float('inf')})
        _,_,_,full=normalize({**base,'RType':'X','Open':22900,'High':23000,'Low':22800})
        self.assertEqual(full['session_ohlcv']['close'],22950);self.assertTrue(full['session_ohlcv']['provisional'])
        _,_,_,missing=normalize({**base,'RType':'X','Open':22900})
        self.assertNotIn('session_ohlcv',missing)

    def test_sessions_notifications_and_private_state_survive_restart(self):
        self.store.register('alice','safe-test-password-123');self.store.register('bob','safe-test-password-456')
        token,a=self.store.login('alice','safe-test-password-123');_,b=self.store.login('bob','safe-test-password-456')
        self.store.watch(a['user_id'],'FPT',True)
        self.assertEqual(self.store.watchlist(b['user_id']),[])
        self.assertTrue(self.store.alert(a['user_id'],'one','FPT','test','info','Title','Body'))
        other=Store(self.path)
        self.assertFalse(other.alert(a['user_id'],'one','FPT','test','info','Title','Body'))
        self.assertEqual(other.notifications(b['user_id'])['items'],[])
        alert_id=other.notifications(a['user_id'])['items'][0]['id']
        self.assertFalse(other.mark(b['user_id'],alert_id,True));self.assertTrue(other.mark(a['user_id'],alert_id,True))
        self.assertEqual(other.notifications(a['user_id'])['unread'],0)
        with other.db() as db: db.execute('UPDATE web_sessions SET expires=?',(time.time()-1,))
        self.assertIsNone(other.session(token))


class FinanceTests(unittest.TestCase):
    def test_basis_requires_source_units_matching_clocks_expiry_and_freshness(self):
        now=datetime.now(VN)
        spot={'price':1300,'source':'SSI','price_unit':'index_points','price_as_of':now.isoformat()}
        future={'ticker':'VN30','price':1313,'source':'SSI','price_unit':'points','price_as_of':now.isoformat()}
        expiry=(now.date()+timedelta(days=10)).isoformat()
        self.assertEqual(matched_basis(spot,future,expiry,now=now)['status'],'OK')
        for changed,reason in [({'source':'DEMO'},'UNIT_OR_SOURCE_MISMATCH'),({'price_unit':'VND'},'UNIT_OR_SOURCE_MISMATCH'),({'price_as_of':(now-timedelta(seconds=6)).isoformat()},'TIMESTAMP_MISMATCH'),({'price_as_of':(now-timedelta(minutes=1)).isoformat()},'STALE')]:
            self.assertEqual(matched_basis(spot,{**future,**changed},expiry,now=now)['reason'],reason)
        stale=matched_basis(spot,{**future,'price_as_of':(now-timedelta(minutes=1)).isoformat()},expiry,now=now)
        self.assertEqual(stale['expiry'],expiry)
        self.assertEqual(stale['days_to_expiry'],10)
        self.assertNotIn('basis',stale)
        missing_exp=matched_basis(spot,future,None,now=now)
        self.assertEqual(missing_exp['reason'],'MISSING_VERIFIED_EXPIRY')
        self.assertIsNone(missing_exp['expiry'])
    def test_research_adapter_passes_business_context_and_blocks_missing_provider(self):
        from x10web.legacy import ResearchAdapter
        context={'signal_from_rule_engine':{'ticker':'FPT','final_action':'HOLD','unified_score':50}}
        called=[]
        adapter=ResearchAdapter(lambda c,q:(called.append((c,q)) or ('Explanation',[])))
        self.assertEqual(adapter.answer(context,'Explain'),('Explanation',[]))
        self.assertEqual(called,[(context,'Explain')])
        with self.assertRaises(LookupError):ResearchAdapter().answer(context,'Explain')

    def test_depth_slippage_fees_budget_and_invalid_book(self):
        quote={'bids':[{'price':99,'quantity':500}], 'asks':[{'price':101,'quantity':100},{'price':102,'quantity':100}]}
        b=order_book(quote);self.assertEqual(b['spread'],2);self.assertAlmostEqual(b['obi'],300/700)
        r=pre_trade(quote,'BUY',21000)
        self.assertEqual(r['filled_quantity'],200);self.assertEqual(r['estimated_price'],101.5);self.assertGreater(r['slippage_vs_midpoint'],0)
        self.assertLessEqual(-r['cash_effect'],21000)
        self.assertEqual(pre_trade(quote,'BUY',100000)['status'],'PARTIAL')
        self.assertEqual(pre_trade(quote,'SELL',100000,available_quantity=100)['filled_quantity'],100)
        self.assertEqual(order_book({'bids':[],'asks':[]})['status'],'INSUFFICIENT_DEPTH')
        with self.assertRaises(ValueError):order_book({'bids':[{'price':110,'quantity':100}],'asks':[{'price':100,'quantity':100}]})

    def test_var_aligns_return_intervals_not_intersection_of_prices(self):
        prices={'A':{'1':100,'2':110,'3':121,'4':100},'B':{'1':100,'3':100,'4':90}}
        r=portfolio_risk([{'ticker':'A','quantity':1,'price':100},{'ticker':'B','quantity':1,'price':90}],prices,min_observations=2,sessions=['1','2','3','4'])
        self.assertEqual(r['observations'],1);self.assertEqual(r['return_session_pairs'],[('3','4')]);self.assertIsNone(r['historical_var'])
        dates=[f'{i:03d}' for i in range(61)]
        p={'A':{d:100*(1.01 if i%2 else 1) for i,d in enumerate(dates)}}
        r=portfolio_risk([{'ticker':'A','quantity':10,'price':100,'sector':'Tech'}],p,sessions=dates)
        self.assertEqual(r['observations'],60);self.assertEqual(r['status'],'OK');self.assertGreater(r['historical_var'],0)
        self.assertEqual(r['weights']['A'],1)

    def test_basis_expiry_and_stale_gates(self):
        r=basis(1300,1313,'2026-01-20','2026-01-10T10:00:00+07:00')
        self.assertEqual(r['basis'],13);self.assertAlmostEqual(r['basis_pct'],.01);self.assertEqual(r['days_to_expiry'],10)
        self.assertTrue(basis(1300,1313,'2026-01-09','2026-01-10T10:00:00+07:00')['expired'])
        self.assertFalse(fresh({'price_as_of':'2020-01-01T10:00:00+07:00'},'price_as_of'))
        self.assertFalse(fresh({},'price_as_of'))

    def test_cash_only_var_is_zero_and_empty_calendar_cannot_imply_daily_history(self):
        result=portfolio_risk([],{},cash=1000,sessions=[])
        self.assertEqual(result['status'],'OK');self.assertEqual(result['historical_var'],0)
        self.assertEqual(result['cash_weight'],1)
        prices={'A':{str(i):100+i for i in range(100)}}
        result=portfolio_risk([{'ticker':'A','quantity':1,'price':100}],prices,sessions=[])
        self.assertEqual(result['observations'],0);self.assertIsNone(result['historical_var'])

    def test_anomaly_uses_prior_only_and_minimum_sample(self):
        prior=[{'as_of':f'{i:03d}','volume':100+i%3} for i in range(20)]
        current={'as_of':'021','volume':1000}
        self.assertEqual(anomalies(current,prior[:-1]),[])
        r=anomalies(current,prior+[current]);self.assertEqual(r[0]['baseline_count'],20);self.assertGreater(r[0]['z_score'],3)
        evidence=anomaly_evidence(current,prior[:-1])
        self.assertEqual(evidence['prior_sample_counts']['volume'],19)
        self.assertEqual(evidence['eligible_fields'],[])
        self.assertTrue(evidence['missing_data_is_not_no_anomaly'])


class HttpIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name)
        cls.handler=type('TestHandler',(Handler,),{})
        h=cls.handler;h.store=Store(cls.root/'web.sqlite',source='DEMO');h.analysis_dir=cls.root
        h.database_path=cls.root/'stocks_analysis.sqlite';h.signals_database_path=cls.root/'signals.sqlite';h.paper_database_path=cls.root/'unused.sqlite'
        from x10web.demo import seed_demo
        seed_demo(cls.root,h.store)
        cls.server=WebHTTPServer(('127.0.0.1',0),h);cls.port=cls.server.server_port
        h.origins=[f'http://127.0.0.1:{cls.port}'];h.ws_port=0
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(3);cls.temp.cleanup()

    def req(self,path,payload=None,cookie='',csrf='',origin=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10)
        headers={'Cookie':cookie,'X-CSRF-Token':csrf}
        if payload is not None:headers.update({'Content-Type':'application/json','Origin':origin or f'http://127.0.0.1:{self.port}'})
        conn.request('GET' if payload is None else 'POST',path,None if payload is None else json.dumps(payload).encode(),headers)
        r=conn.getresponse();raw=r.read();status=r.status;hdr=dict(r.getheaders());conn.close()
        return status,json.loads(raw) if 'json' in hdr.get('Content-Type','') else raw,hdr

    def register(self,name):
        status,p,h=self.req('/v1/web/register',{'username':name,'password':'safe-test-password-123'})
        self.assertEqual(status,200,p)
        return p['data'],h['Set-Cookie'].split(';')[0]

    def test_full_follow_analysis_liquidity_risk_paper_alert_journey(self):
        from x10web.demo import refresh_demo
        refresh_demo(self.handler.store)
        a,cookie=self.register('journey');b,other=self.register('other')
        csrf=a['csrf'];opts={'cookie':cookie,'csrf':csrf}
        self.assertEqual(self.req('/v1/web/watchlist',{'ticker':'FPT','enabled':True},**opts)[0],200)
        self.assertEqual(self.req('/v1/web/watchlist',cookie=other)[1]['data'],[])
        self.assertEqual(self.req('/v1/signal?ticker=FPT')[0],200)
        self.assertEqual(self.req('/v1/web/liquidity?ticker=FPT')[1]['data']['status'],'OK')
        # Server rejects bypasses, forged CSRF, wrong origins and cross-user tickets.
        order={'ticker':'FPT','side':'BUY','quantity':100}
        self.assertEqual(self.req('/v1/paper/order',order,**opts)[0],400)
        self.assertEqual(self.req('/v1/web/watchlist',{'ticker':'SSI','enabled':True},cookie=cookie)[0],403)
        self.assertEqual(self.req('/v1/web/watchlist',{'ticker':'SSI','enabled':True},origin='https://evil.invalid',**opts)[0],403)
        status,result,_=self.req('/v1/web/pre-trade',{'ticker':'FPT','side':'BUY','capital':20_000_000},**opts)
        self.assertEqual(status,200,result);ticket=result['data']['ticket']
        self.assertEqual(self.req('/v1/paper/order',{**order,'ticket':ticket},cookie=other,csrf=b['csrf'])[0],400)
        status,result,_=self.req('/v1/paper/order',{**order,'ticket':ticket},**opts)
        self.assertEqual(status,201,result);self.assertEqual(result['data']['price_source'],'DEMO_EOD')
        self.assertEqual(self.req('/v1/paper/order',{**order,'ticket':ticket},**opts)[0],400)
        self.assertEqual(len(self.req('/v1/paper/portfolio',cookie=cookie)[1]['data']['positions']),1)
        self.assertEqual(self.req('/v1/paper/portfolio',cookie=other)[1]['data']['positions'],[])
        risk=self.req('/v1/web/risk',cookie=cookie)[1]['data'];self.assertEqual(risk['status'],'OK');self.assertGreaterEqual(risk['observations'],60)
        self.assertEqual(self.req('/v1/web/alert-rule',{'ticker':'FPT','kind':'price_above','threshold':1},**opts)[0],200)
        notification_tick(self.handler.store);notification_tick(self.handler.store)
        alerts=self.req('/v1/web/alerts',cookie=cookie)[1]['data'];self.assertEqual(len(alerts['items']),1)
        self.assertEqual(self.req('/v1/web/alerts/read',{'id':alerts['items'][0]['id'],'read':True},cookie=other,csrf=b['csrf'])[0],404)
        self.assertEqual(self.req('/v1/web/alerts/read',{'id':alerts['items'][0]['id'],'read':True},**opts)[0],200)
        self.assertEqual(self.req('/v1/web/alerts',cookie=cookie)[1]['data']['unread'],0)
        self.assertEqual(self.req('/v1/ai-analysis',{'ticker':'FPT','question':'Explain'},**opts)[0],503)
        self.assertEqual(self.req('/v1/web/logout',{},**opts)[0],200)
        self.assertEqual(self.req('/v1/web/watchlist',cookie=cookie)[0],401)

    def test_static_assets_and_unavailable_eod_do_not_claim_live(self):
        for path in ('/','/platform.js','/platform.css','/chart_tools.js','/vendor/lightweight-charts.js'):
            status,raw,_=self.req(path);self.assertEqual(status,200);self.assertTrue(raw)
        self.assertTrue(self.req('/v1/web/status')[1]['data']['demo'])
        self.assertEqual(self.req('/admin')[0],404)
        candle=self.req('/v1/session-candle?ticker=FPT')[1]
        self.assertEqual(candle['status'],'PROVISIONAL');self.assertEqual(candle['data']['source'],'DEMO')
        with patch.object(self.handler,'database_path',self.root/'missing.sqlite'):
            self.assertFalse(self.req('/v1/web/capabilities')[1]['data']['eod_available'])
            self.assertEqual(self.req('/v1/prices?ticker=FPT')[0],503)
        self.assertIn('prior_sample_counts',self.req('/v1/web/anomalies?ticker=FPT')[1]['data']['eod'])
        future=self.req('/v1/web/derivatives')[1]['data'][0]
        self.assertEqual(future['status'],'OK');self.assertTrue(future['history'])
        all_derivs = self.req('/v1/web/derivatives')[1]['data']
        self.assertIn('VN30', {d['underlying_index'] for d in all_derivs})
        self.assertIn('VN100', {d['underlying_index'] for d in all_derivs})
        self.assertIn('calendar_spread_vs_front', all_derivs[0])
        self.assertIn('basis_trend', all_derivs[0])
        status_eq, eq_res, _ = self.req('/v1/web/backtest-equity')
        self.assertEqual(status_eq, 200)
        self.assertIn('status', eq_res['data'])
        status_fh, fh_res, _ = self.req('/v1/web/foreign-history?ticker=FPT')
        self.assertEqual(status_fh, 200)
        self.assertEqual(fh_res['data']['status'], 'OK')
        status_dq, dq_res, _ = self.req('/v1/web/data-quality')
        self.assertEqual(status_dq, 200)
        self.assertEqual(dq_res['data']['source'], 'SSI')
        self.assertEqual(dq_res['data']['runtime_source'], 'DEMO')
        self.assertIn('artifact_integrity', dq_res['data'])
        self.assertEqual(dq_res['data']['status'], 'REVIEW')

    def test_execution_cannot_exceed_the_capital_checked_by_pretrade(self):
        from web_platform import WebPaperStore
        a,cookie=self.register('budget-user');opts={'cookie':cookie,'csrf':a['csrf']}
        status,result,_=self.req('/v1/web/pre-trade',{'ticker':'FPT','side':'BUY','capital':20_000_000},**opts)
        self.assertEqual(status,200,result)
        quote={'ticker':'FPT','date':'2026-01-01','price':300000,'price_source':'TEST_ONLY','trade_time':None}
        with patch.object(WebPaperStore,'_execution_quote',return_value=quote):
            status,result,_=self.req('/v1/paper/order',{'ticker':'FPT','side':'BUY','quantity':100,'ticket':result['data']['ticket']},**opts)
        self.assertEqual(status,400,result);self.assertIn('vượt số vốn',result['error'])
        portfolio=self.req('/v1/paper/portfolio',cookie=cookie)[1]['data']
        self.assertEqual(portfolio['positions'],[]);self.assertEqual(portfolio['cash'],1_000_000_000)

    def test_concurrent_tickets_cannot_double_spend_one_paper_account(self):
        from concurrent.futures import ThreadPoolExecutor
        from types import SimpleNamespace
        from x10web.demo import refresh_demo
        from web_platform import WebPaperStore
        refresh_demo(self.handler.store)
        a,cookie=self.register('concurrent-user');opts={'cookie':cookie,'csrf':a['csrf']}
        store=object.__new__(self.handler).paper_store(SimpleNamespace(user_id=a['user_id']))
        with closing(store._connect()) as db, db:
            db.execute('UPDATE paper_account SET initial_cash=15000000,cash=15000000')
        tickets=[]
        for _ in range(2):
            status,result,_=self.req('/v1/web/pre-trade',{'ticker':'FPT','side':'BUY','capital':20_000_000},**opts)
            self.assertEqual(status,200,result);tickets.append(result['data']['ticket'])
        barrier=threading.Barrier(2)
        def submit(ticket):
            barrier.wait(timeout=3)
            return self.req('/v1/paper/order',{'ticker':'FPT','side':'BUY','quantity':100,'ticket':ticket},**opts)
        # Fix the execution price explicitly: the original seeded EOD price is
        # different from the synthetic live book and may make both orders affordable.
        quote={'ticker':'FPT','date':'2026-01-01','price':100000,'price_source':'TEST_ONLY','trade_time':None}
        with patch.object(WebPaperStore,'_execution_quote',return_value=quote), ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(submit,tickets))
        self.assertEqual(sorted(result[0] for result in results),[201,400])
        portfolio=self.req('/v1/paper/portfolio',cookie=cookie)[1]['data']
        self.assertEqual(len(portfolio['trades']),1);self.assertEqual(portfolio['positions'][0]['quantity'],100)
        self.assertGreaterEqual(portfolio['cash'],0)
        self.assertAlmostEqual(portfolio['cash'],15_000_000-portfolio['trades'][0]['gross_amount']-portfolio['trades'][0]['fee'])

    def test_missing_benchmark_calendar_prevents_a_false_one_session_var(self):
        handler=object.__new__(self.handler)
        identity=type('Identity',(),{'user_id':9999})()
        position={'ticker':'FPT','quantity':100,'price':100000}
        portfolio={'positions':[position],'cash':1000}
        with patch.object(handler,'paper_store') as paper, patch.object(handler,'rows',side_effect=[[],[],[]]), patch.object(handler,'signal_rows',return_value=[]):
            paper.return_value.portfolio.return_value=portfolio
            result=handler.risk(identity)
        self.assertIsNone(result['historical_var']);self.assertEqual(result['reason'],'MISSING_BENCHMARK_SESSION_CALENDAR')

    def test_original_report_history_research_and_business_alert_adapters(self):
        from x10web.alerts import business_alert_tick
        from x10web.legacy import ResearchAdapter
        a,cookie=self.register('business');opts={'cookie':cookie,'csrf':a['csrf']}
        self.req('/v1/web/watchlist',{'ticker':'FPT','enabled':True},**opts)
        self.assertEqual(self.req('/v1/web/preferences',{'daily_digest':True},**opts)[0],200)
        self.assertTrue(self.req('/v1/web/preferences',cookie=cookie)[1]['data']['daily_digest'])
        report=self.req('/v1/web/report?ticker=FPT')[1]['data']
        self.assertEqual(report['renderer'],'stock_report.render_report');self.assertIn('FPT',report['text'])
        self.assertEqual(self.req('/v1/web/signal-history?ticker=FPT')[0],200)
        business_alert_tick(object.__new__(self.handler))
        first=self.handler.store.notifications(a['user_id'])
        business_alert_tick(object.__new__(self.handler))
        self.assertEqual(len(first['items']),len(self.handler.store.notifications(a['user_id'])['items']))
        self.assertIn('signal',{r['kind'] for r in first['items']})
        recorded=[]
        adapter=ResearchAdapter(lambda c,q:(recorded.append((c,q)) or ('Offline injected explanation',[])))
        with patch.object(self.handler,'research_adapter',adapter):
            status,result,_=self.req('/v1/ai-analysis',{'ticker':'FPT','question':'Explain rules'},**opts)
        self.assertEqual(status,200,result);self.assertEqual(result['data']['answer'],'Offline injected explanation')
        self.assertEqual(result['data']['grounding']['ai_provider'],'Gemini')
        self.assertEqual(result['data']['grounding']['context_engine'],'X10 Investment Lab')
        self.assertEqual(result['data']['grounding']['ai_role'],'INTERPRET_ONLY')
        self.assertIn('không thể thay đổi',result['data']['grounding']['statement'])
        saved = self.req('/v1/web/research-history', cookie=cookie)[1]['data'][0]
        self.assertEqual(saved['grounding'], result['data']['grounding'])
        self.assertEqual(recorded[0][0]['signal_from_rule_engine']['ticker'],'FPT')
        self.assertEqual(self.req('/v1/ai-analysis',{'ticker':'FPT','question':'Explain rules'},**opts)[0],503)

    def test_ai_provider_failures_return_safe_actionable_status(self):
        import requests
        from stock_ai_reply import AIServiceError
        from x10web.legacy import ResearchAdapter
        a,cookie=self.register('ai-errors');opts={'cookie':cookie,'csrf':a['csrf']}
        for exc,code,state in [(requests.Timeout('private diagnostic'),504,'AI_PROVIDER_TIMEOUT'),
                               (AIServiceError(429),429,'AI_PROVIDER_UNAVAILABLE'),
                               (requests.ConnectionError('private diagnostic'),502,'AI_PROVIDER_UNAVAILABLE')]:
            def provider(context,question,error=exc):
                raise error
            with patch.object(self.handler,'research_adapter',ResearchAdapter(provider)):
                status,result,_=self.req('/v1/ai-analysis',{'ticker':'FPT','question':'Explain'},**opts)
            self.assertEqual(status,code)
            self.assertEqual(result['status'],state)
            self.assertNotIn('private diagnostic',json.dumps(result))

    def test_demo_public_valuation_and_benchmark_have_complete_schema(self):
        status,result,_=self.req('/v1/industry-valuation?ticker=FPT')
        self.assertEqual(status,200,result)
        self.assertIn('median_pe_ttm',result['data'])
        status,result,_=self.req('/v1/benchmark')
        self.assertEqual(status,200,result)
        self.assertGreater(result['data']['close'],0)

    def test_websocket_auth_origin_snapshot_and_logout(self):
        from websockets.sync.client import connect
        from websockets.exceptions import InvalidStatus
        a,cookie=self.register('socketuser');self.handler.store.watch(a['user_id'],'FPT',True)
        stopped=threading.Event();ws=websocket_server(self.handler.store,'127.0.0.1',0,self.handler.origins,stopped)
        port=ws.socket.getsockname()[1]
        try:
            with self.assertRaises(InvalidStatus):
                connect(f'ws://127.0.0.1:{port}/events',origin=self.handler.origins[0],open_timeout=3)
            with self.assertRaises(InvalidStatus):
                connect(f'ws://127.0.0.1:{port}/events',origin='https://evil.invalid',additional_headers={'Cookie':cookie},open_timeout=3)
            with connect(f'ws://127.0.0.1:{port}/events',origin=self.handler.origins[0],additional_headers={'Cookie':cookie},open_timeout=3) as client:
                data=json.loads(client.recv(timeout=3));self.assertEqual(data['type'],'snapshot');self.assertEqual(data['notifications']['items'],[])
                self.handler.store.alert(a['user_id'],'ws-test','FPT','test','info','Test','Body')
                update=json.loads(client.recv(timeout=4));self.assertEqual(len(update['notifications']['items']),1)
                self.req('/v1/web/logout',{},cookie=cookie,csrf=a['csrf'])
                from websockets.exceptions import ConnectionClosed
                with self.assertRaises(ConnectionClosed):client.recv(timeout=4)
        finally:
            stopped.set();ws.shutdown()

    def test_two_websocket_sessions_only_receive_their_own_private_alerts(self):
        from websockets.sync.client import connect
        from websockets.exceptions import ConnectionClosed
        a,ca=self.register('ws-private-a');b,cb=self.register('ws-private-b')
        stopped=threading.Event();ws=websocket_server(self.handler.store,'127.0.0.1',0,self.handler.origins,stopped)
        url=f'ws://127.0.0.1:{ws.socket.getsockname()[1]}/events'
        try:
            with connect(url,origin=self.handler.origins[0],additional_headers={'Cookie':ca},open_timeout=3) as first, connect(url,origin=self.handler.origins[0],additional_headers={'Cookie':cb},open_timeout=3) as second:
                self.assertEqual(json.loads(first.recv(timeout=3))['notifications']['items'],[])
                self.assertEqual(json.loads(second.recv(timeout=3))['notifications']['items'],[])
                self.handler.store.alert(a['user_id'],'private-a','FPT','test','info','Only A','A-private-body')
                self.handler.store.alert(b['user_id'],'private-b','SSI','test','info','Only B','B-private-body')
                ar=json.loads(first.recv(timeout=4))['notifications']['items']
                br=json.loads(second.recv(timeout=4))['notifications']['items']
                self.assertEqual([x['body'] for x in ar],['A-private-body'])
                self.assertEqual([x['body'] for x in br],['B-private-body'])
                self.req('/v1/web/logout',{},cookie=ca,csrf=a['csrf'])
                with self.assertRaises(ConnectionClosed):first.recv(timeout=4)
                self.req('/v1/web/logout',{},cookie=cb,csrf=b['csrf'])
                with self.assertRaises(ConnectionClosed):second.recv(timeout=4)
        finally:
            stopped.set();ws.shutdown()

    def test_new_analytics_market_summary_alerts_rules_and_simulate_pretrade(self):
        from x10web.analytics import basis_anomaly, post_trade_impact, market_pulse
        from x10web.alerts import business_alert_tick
        # Check market_pulse exchange_breadth & foreign buy/sell details
        pulse = market_pulse(
            [{'ticker': 'VNINDEX', 'price': 1689.0, 'advancing': 180, 'declining': 120, 'unchanged': 40}],
            [{'ticker': 'FPT', 'change_pct': 0.01, 'foreign_buy_value': 500, 'foreign_sell_value': 200, 'foreign_room_total': 1000, 'foreign_room_remaining': 100}],
        )
        self.assertEqual(len(pulse['exchange_breadth']), 1)
        self.assertEqual(pulse['foreign_flows'][0]['buy_value'], 500)
        self.assertEqual(pulse['foreign_flows'][0]['sell_value'], 200)

        # Check basis_anomaly heuristic and statistical breach
        hist = [{'basis_pct': 0.001 * ((i % 3) - 1)} for i in range(20)]
        anom = basis_anomaly(hist, 0.015)
        self.assertTrue(anom['flagged'])
        self.assertTrue(anom['heuristic_breach'])
        self.assertTrue(anom['statistical_breach'])

        # Check post_trade_impact concentration warnings
        impact = post_trade_impact({'cash': 500_000_000, 'equity': 1_000_000_000, 'positions': [{'ticker': 'FPT', 'quantity': 1000, 'market_value': 450_000_000}]}, 'FPT', 'BUY', 1000, 100_000, 150_000, -100_150_000)
        self.assertGreater(impact['after_weight'], 0.40)
        self.assertTrue(impact['warnings'])

        a, cookie = self.register('upgraded-user')
        opts = {'cookie': cookie, 'csrf': a['csrf']}
        # Portfolio risk includes expected_shortfall_95 and annualized_volatility
        self.assertEqual(self.req('/v1/web/market-summary')[0], 200)
        self.assertEqual(self.req('/v1/diagnostics')[0], 200)
        # simulate_only pre-trade returns portfolio_impact without issuing a ticket
        status, sim, _ = self.req('/v1/web/pre-trade', {'ticker': 'FPT', 'side': 'BUY', 'capital': 20_000_000, 'simulate_only': True}, **opts)
        self.assertEqual(status, 200, sim)
        self.assertNotIn('ticket', sim['data'])
        self.assertIn('portfolio_impact', sim['data'])
        # live valuation endpoint & paper reset
        status, live_p, _ = self.req('/v1/paper/portfolio-live', cookie=cookie)
        self.assertEqual(status, 200, live_p)
        status, reset_p, _ = self.req('/v1/paper/reset', {'confirm': 'RESET'}, **opts)
        self.assertEqual(status, 200, reset_p)
        # Alert rules listing, delete, and mark-all-read
        self.assertEqual(self.req('/v1/web/watchlist', {'ticker': 'FPT', 'enabled': True}, **opts)[0], 200)
        self.assertEqual(self.req('/v1/web/alert-rule', {'ticker': 'FPT', 'kind': 'price_above', 'threshold': 1}, **opts)[0], 200)
        self.assertEqual(self.req('/v1/web/alert-rule', {'ticker': 'FPT', 'kind': 'obi_below', 'threshold': -0.2}, **opts)[0], 200)
        self.assertEqual(self.req('/v1/web/alert-rule', {'ticker': 'VN30-DEMO', 'kind': 'basis_abs_pct_above', 'threshold': 0.005}, **opts)[0], 200)
        rules = self.req('/v1/web/alert-rules', cookie=cookie)[1]['data']
        self.assertEqual(len(rules), 3)
        notification_tick(self.handler.store, object.__new__(self.handler))
        alerts_now = self.req('/v1/web/alerts', cookie=cookie)[1]['data']['items']
        self.assertIn('basis_abs_pct_above', {x['kind'] for x in alerts_now})
        for r_item in rules:
            self.assertEqual(self.req('/v1/web/alert-rule/delete', {'ticker': r_item['ticker'], 'kind': r_item['kind']}, **opts)[0], 200)
        self.assertEqual(self.req('/v1/web/alert-rules', cookie=cookie)[1]['data'], [])
        self.req('/v1/web/watchlist', {'ticker': 'FPT', 'enabled': True}, **opts)
        business_alert_tick(object.__new__(self.handler))
        self.assertGreater(self.req('/v1/web/alerts', cookie=cookie)[1]['data']['unread'], 0)
        self.assertEqual(self.req('/v1/web/alerts/read-all', {}, **opts)[0], 200)
        self.assertEqual(self.req('/v1/web/alerts', cookie=cookie)[1]['data']['unread'], 0)


if __name__=='__main__': unittest.main(verbosity=2)
