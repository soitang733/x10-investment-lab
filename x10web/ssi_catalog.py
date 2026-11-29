"""Public SSI REST enrichment cached apart from execution clocks and ledgers."""
from dataclasses import asdict
from datetime import datetime, timedelta
import json
import queue,threading
import logging
from .store import VN, symbol, timestamp


def prepare(store):
    if getattr(store, '_catalog_prepared', False):
        return
    with store.db() as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS ssi_catalog(kind TEXT,ticker TEXT,day TEXT,payload TEXT,received_at TEXT,PRIMARY KEY(kind,ticker,day));
        CREATE TABLE IF NOT EXISTS ssi_instruments(ticker TEXT PRIMARY KEY,payload TEXT);
        CREATE TABLE IF NOT EXISTS ssi_bulk_history(ticker TEXT PRIMARY KEY,csv_data TEXT,received_at TEXT);
        CREATE TABLE IF NOT EXISTS ssi_intraday(ticker TEXT,time TEXT,payload TEXT,PRIMARY KEY(ticker,time));''')
    store._catalog_prepared = True


def save_many(store, items):
    """Persist multiple ssi_catalog records in a single SQLite transaction."""
    rows_data = list(items)
    if not rows_data:
        return
    prepare(store)
    now_ts = timestamp()
    params = [
        (kind, symbol(ticker), str(day), json.dumps(payload, ensure_ascii=False, default=str), now_ts)
        for kind, ticker, day, payload in rows_data
    ]
    with store.db() as db:
        db.executemany('INSERT OR REPLACE INTO ssi_catalog VALUES(?,?,?,?,?)', params)


def save(store, kind, ticker, day, payload):
    save_many(store, [(kind, ticker, day, payload)])


def rows(store,kind,ticker,limit=100):
    prepare(store)
    with store.db() as db:
        return [dict(json.loads(r[0]),ticker=symbol(ticker),source='SSI',data_date=r[1]) for r in db.execute('SELECT payload,day FROM ssi_catalog WHERE kind=? AND ticker=? ORDER BY day DESC LIMIT ?',(kind,symbol(ticker),limit))]


def latest_summaries(store):
    prepare(store)
    with store.db() as db:
        return {r[0]:dict(json.loads(r[1]),data_date=r[2],source='SSI') for r in db.execute("SELECT s.ticker,s.payload,s.day FROM ssi_catalog s WHERE s.kind='summary' AND s.day=(SELECT MAX(x.day) FROM ssi_catalog x WHERE x.kind='summary' AND x.ticker=s.ticker)")}


def snapshot(store,ticker):
    ticker=symbol(ticker)
    prepare(store)
    info={}
    with store.db() as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='ssi_instruments'").fetchone():
            item=db.execute('SELECT payload FROM ssi_instruments WHERE ticker=?',(ticker,)).fetchone()
            if item:info=json.loads(item[0])
    request_summary(store,ticker)
    return {'ticker':ticker,'source':store.source,'instrument':info,'master':next(iter(rows(store,'master',ticker,1)),{}),
            'summary':next(iter(rows(store,'summary',ticker,1)),{}),'history':rows(store,'summary',ticker,45),
            'events':rows(store,'event',ticker,30),'intraday':intraday(store,ticker)}


def intraday(store,ticker,limit=1500):
    prepare(store)
    with store.db() as db:
        return list(reversed([json.loads(r[0]) for r in db.execute('SELECT payload FROM ssi_intraday WHERE ticker=? ORDER BY time DESC LIMIT ?',(symbol(ticker),limit))]))


def cache_intraday(store,ticker,bars):
    prepare(store)
    from .analytics import number
    with store.db() as db:
        for bar in bars:
            raw=asdict(bar)
            at=str(bar.trading_date).replace('/','-')
            if len(at)<=10:continue
            at=datetime.fromisoformat(at).replace(tzinfo=VN).isoformat()
            if min(float(bar.open_price),float(bar.high_price),float(bar.low_price),float(bar.close_price))<=0:continue
            item={'ticker':symbol(ticker),'time':at,'date':at,'open':number(bar.open_price,'open',minimum=0),
                  'high':number(bar.high_price,'high',minimum=0),'low':number(bar.low_price,'low',minimum=0),
                  'close':number(bar.close_price,'close',minimum=0),'volume':number(bar.volume,'volume',minimum=0),'source':'SSI'}
            db.execute('INSERT OR REPLACE INTO ssi_intraday VALUES(?,?,?)',(ticker,at,json.dumps(item)))


def enrich(store,data,tickers):
    """Uses only the official SSI data service, retaining actual trading dates.

    The pinned SDK REST client supplies authentication, rate limits and refresh.
    Raw summary dictionaries preserve absent fields instead of SDK default zeros.
    """
    prepare(store)
    md=data.market_data
    today=datetime.now(VN)
    from ssi_sdk.enums import Board
    for board in (Board.DERIVATIVES, Board.HOSE, Board.HNX, Board.UPCOM):
        try:
            board_rows = [
                (symbol(info.symbol), json.dumps(asdict(info), default=str, ensure_ascii=False))
                for info in md.get_securities_info_by_board(board)
            ]
            if board_rows:
                with store.db() as db:
                    db.executemany('INSERT OR REPLACE INTO ssi_instruments VALUES(?,?)', board_rows)
        except Exception:
            pass
    for index in ('VNINDEX', 'VN30', 'VN100', 'HNXINDEX', 'HNX30', 'HNXUPCOMINDEX'):
        try:
            value = md.get_index_summary(index)
            if value:
                save(store, 'index', index, str(value.trading_date).replace('/', '-')[:10], asdict(value))
        except Exception:
            pass
    for ticker in ['VN30', 'VN100', 'FPT', 'SSI', 'VCB'] + [t for t in tickers if t.startswith(('41I1', '41I2'))]:
        try:
            bars = md.get_ohlc_1minute_historical(ticker, (today - timedelta(days=4)).strftime('%Y/%m/%d 00:00:00'), today.strftime('%Y/%m/%d 23:59:59'), size=1000)
            cache_intraday(store, ticker, bars)
        except Exception:
            pass
    from .ssi_v3 import history_rows, cache_history
    for index in ('VN30', 'VN100', 'HNXINDEX', 'HNX30', 'HNXUPCOMINDEX'):
        try:
            saved = history_rows(store, index, 1)
            if not saved or saved[-1]['date'] < (today - timedelta(days=4)).date().isoformat():
                bars = md.get_ohlc_1day_historical(index, (today - timedelta(days=550)).strftime('%Y/%m/%d'), today.strftime('%Y/%m/%d'), size=1000)
                cache_history(store, index, bars)
        except Exception:
            pass
    save_many(store, (('master', item.symbol, str(item.trading_date).replace('/', '-')[:10], asdict(item)) for item in md.get_master_data()))
    for ticker in tickers:
        try:
            fetch_summary(store, md, ticker)
        except Exception:
            pass
    cursor = today - timedelta(days=90)
    horizon = today + timedelta(days=60)
    while cursor <= horizon:
        end = min(horizon, cursor + timedelta(days=4))
        try:
            event_rows = []
            for item in md.get_corporate_actions_historical(cursor.strftime('%Y/%m/%d'), end.strftime('%Y/%m/%d'), language='vn'):
                value = asdict(item)
                day = str(item.exright_date or item.issue_date or cursor.date()).replace('/', '-')[:10]
                # Distinct events on the same date must not overwrite each other.
                event_rows.append(('event', item.symbol, day + '|' + str(item.event_title), value))
            save_many(store, event_rows)
        except Exception:
            pass
        cursor = end + timedelta(days=1)
    try:
        save_many(store, (('index-info', item.index, '', asdict(item)) for item in md.get_indexes()))
    except Exception:
        pass
    for ticker in ('FPT', 'SSI', 'VCB'):
        try:
            cache_bulk_file(store, md, ticker)
        except Exception as exc:
            logging.getLogger(__name__).info('SSI public file unavailable for %s (%s)', ticker, type(exc).__name__)


def start_catalog(store, stopped, tickers, auth):
    import time
    intraday_tickers = ['VN30', 'VN100'] + [t for t in tickers if t.startswith(('41I1', '41I2'))]

    def run():
        from ssi_sdk import Data
        store.catalog_status = 'LOADING'
        try:
            # Share one Auth/token/rate limiter with the stream. A second login
            # can invalidate the first SSI session for the same API key.
            with Data(auth) as data:
                enrich(store, data, tickers)
                store.catalog_status = 'READY'
                last_intraday_refresh = time.monotonic()
                while not stopped.is_set():
                    try:
                        ticker = store.catalog_queue.get(timeout=2)
                    except queue.Empty:
                        now = datetime.now(VN)
                        hhmm = now.hour * 100 + now.minute
                        if time.monotonic() - last_intraday_refresh >= 180:
                            last_intraday_refresh = time.monotonic()
                            if now.weekday() < 5 and 900 <= hhmm <= 1505:
                                for item in intraday_tickers:
                                    if stopped.is_set():
                                        break
                                    try:
                                        bars = data.market_data.get_ohlc_1minute_historical(
                                            item,
                                            (now - timedelta(days=4)).strftime('%Y/%m/%d 00:00:00'),
                                            now.strftime('%Y/%m/%d 23:59:59'),
                                            size=1000,
                                        )
                                        cache_intraday(store, item, bars)
                                    except Exception:
                                        pass
                        continue
                    success = False
                    try:
                        fetch_summary(store, data.market_data, ticker)
                        now = datetime.now(VN)
                        bars = data.market_data.get_ohlc_1minute_historical(ticker, (now - timedelta(days=4)).strftime('%Y/%m/%d 00:00:00'), now.strftime('%Y/%m/%d 23:59:59'), size=1000)
                        cache_intraday(store, ticker, bars)
                        success = True
                        try:
                            cache_bulk_file(store, data.market_data, ticker)
                        except Exception as exc:
                            logging.getLogger(__name__).info('SSI public file unavailable for %s (%s)', ticker, type(exc).__name__)
                    except Exception as exc:
                        logging.getLogger(__name__).warning('SSI public symbol enrichment unavailable for %s (%s)', ticker, type(exc).__name__)
                    finally:
                        finish_request(store, ticker, success=success)
                        store.catalog_queue.task_done()
        except Exception as exc:
            store.catalog_status = 'RETRY_REQUIRED'
            logging.getLogger(__name__).warning('SSI public catalog unavailable (%s)', type(exc).__name__)
    init_requests(store)
    thread = threading.Thread(target=run, name='ssi-public-catalog', daemon=True)
    thread.start()
    return thread


_request_lock=threading.Lock()
def init_requests(store):
    with _request_lock:
        if not hasattr(store,'catalog_queue'):
            store.catalog_queue=queue.Queue(maxsize=100);store.catalog_requested=set()
            store.catalog_refresh_after={}


def finish_request(store,ticker,*,success):
    import time
    with _request_lock:
        store.catalog_requested.discard(ticker)
        # Short failure backoff; successful cache expires within the next session.
        store.catalog_refresh_after[ticker]=time.monotonic()+(300 if success else 15)


def request_summary(store,ticker):
    import time
    init_requests(store)
    if store.source!='SSI':return
    with _request_lock:
        if ticker in store.catalog_requested:return
        if time.monotonic()<store.catalog_refresh_after.get(ticker,0):return
        with store.db() as db:
            if not db.execute('SELECT 1 FROM ssi_instruments WHERE ticker=?',(ticker,)).fetchone():return
        if not store.catalog_queue.full():
            store.catalog_requested.add(ticker);store.catalog_queue.put_nowait(ticker)


def fetch_summary(store, md, ticker):
    today = datetime.now(VN)
    summary_rows = []
    for page in range(1, 5):
        body = md._rest.get('/api/v3/data/securitiesSummary', params={'symbol': symbol(ticker), 'from': (today - timedelta(days=45)).strftime('%Y/%m/%d'), 'to': today.strftime('%Y/%m/%d'), 'pageIndex': page, 'pageSize': 1000})
        items = body.get('data', []) if isinstance(body, dict) else body
        for item in items or []:
            if item.get('symbol') and item.get('tradingDate'):
                summary_rows.append(('summary', item['symbol'], str(item['tradingDate']).replace('/', '-')[:10], item))
        if not isinstance(body, dict) or page >= int(body.get('pagesCount') or 1):
            break
    save_many(store, summary_rows)


def cache_bulk_file(store,md,ticker):
    """marketFile/download stays server-side; token-bearing links are never stored."""
    from urllib.parse import urljoin,urlparse
    from io import BytesIO
    import sys
    from pathlib import Path
    import requests
    prepare(store)
    with store.db() as db:
        cached=db.execute('SELECT received_at FROM ssi_bulk_history WHERE ticker=?',(symbol(ticker),)).fetchone()
    if cached and str(cached[0])[:10]==datetime.now(VN).date().isoformat():return
    body=md._rest.get('/api/v3/data/file',params={'symbol':symbol(ticker),'timeFrame':'1d'})
    items=body.get('files',[]) if isinstance(body,dict) else body
    if not items:raise ValueError('SSI public file manifest is empty')
    link=items[0].get('dataLink')
    if not isinstance(link,str):return
    url=urljoin('https://api.ssi.com.vn',link)
    parsed=urlparse(url)
    if parsed.scheme!='https' or parsed.hostname!='api.ssi.com.vn' or parsed.port not in (None,443) or parsed.path!='/api/v3/data/download' or parsed.username or parsed.password:
        raise ValueError('Unexpected SSI public download origin')
    # Use the shared SDK token manager; no OTP or trading service.
    auth_headers={k:v for k,v in md._rest._headers.items() if k.lower()=='authorization'}
    if not auth_headers:raise ValueError('SSI authentication header unavailable')
    content=bytearray()
    import time;time.sleep(.35)
    with requests.get(url,headers=auth_headers,stream=True,timeout=(5,30),allow_redirects=False) as response:
        if response.status_code!=200:
            logging.getLogger(__name__).warning('SSI public file download status: %s',response.status_code)
            raise ValueError('SSI file download unavailable')
        for chunk in response.iter_content(65536):
            content.extend(chunk)
            if len(content)>20*1024*1024:raise ValueError('SSI public history file is too large')
    runtime=Path(__file__).resolve().parents[1]/'.runtime/pipeline-python'
    if runtime.is_dir() and str(runtime) not in sys.path:sys.path.insert(0,str(runtime))
    import pyarrow.parquet as pq
    table=pq.read_table(BytesIO(content))
    allowed={'symbol','tradingDate','open','high','low','close','volume'}
    table=table.select([name for name in table.column_names if name in allowed])
    if not {'symbol','tradingDate','close'}.issubset(table.column_names):raise ValueError('Unexpected SSI history schema')
    frame=table.to_pandas()
    if not frame['symbol'].astype(str).eq(ticker).all():raise ValueError('Unexpected symbol in SSI history file')
    csv_data=frame.to_csv(index=False)
    with store.db() as db:db.execute('INSERT OR REPLACE INTO ssi_bulk_history VALUES(?,?,?)',(ticker,csv_data,timestamp()))


def export_history(store,ticker):
    """Export SSI raw daily bars even if the optional bulk-file scope is unavailable."""
    import csv
    from io import StringIO
    prepare(store)
    with store.db() as db:
        item=db.execute('SELECT csv_data FROM ssi_bulk_history WHERE ticker=?',(symbol(ticker),)).fetchone()
    if item:return item[0]
    from .ssi_v3 import history_rows
    bars={r['date']:r for r in history_rows(store,ticker,100000)}
    for r in rows(store,'summary',ticker,45):
        if all(r.get(k) not in (None,'') for k in ('open','high','low','close')):
            bars[r['data_date']]={**r,'date':r['data_date'],'volume':r.get('totalMatch')}
    if not bars:return None
    output=StringIO(newline='')
    writer=csv.writer(output);writer.writerow(['symbol','tradingDate','open','high','low','close','volume'])
    for day,bar in sorted(bars.items()):writer.writerow([symbol(ticker),day,*[bar.get(k) for k in ('open','high','low','close','volume')]])
    return output.getvalue()
