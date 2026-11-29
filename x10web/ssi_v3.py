"""Official SSI V3 SDK, exclusively Auth(no OTP), Data and DATA subscriptions.

Public raw OHLC is stored separately from the original adjusted analysis store.
SDK 3.3.2 IndexTickMessage.value misreads trade.v; use raw.p for those ticks.
"""
from datetime import datetime, timedelta
from dataclasses import asdict
import json
import logging
import os
import queue
import threading
import time
from .store import VN, timestamp, symbol
from .analytics import number, order_book

LOG = logging.getLogger(__name__)


def event_time(value):
    dt = datetime.fromisoformat(str(value).replace('/', '-'))
    dt = dt.replace(tzinfo=VN) if dt.tzinfo is None else dt.astimezone(VN)
    return timestamp(dt.isoformat())


def normalize_v3(message, metadata=None):
    """Typed SDK messages only; preserve channel clocks and source price units."""
    name = type(message).__name__
    row = asdict(message)
    if name == 'IndexSummaryMessage':
        data = row['data']
        ticker = symbol(row['index'])
        at = event_time(data['t'])
        patch = {'price': number(data['v'], 'index', minimum=0), 'price_as_of': at,
                 'exchange': data.get('b'), 'price_unit': 'index_points', 'quantity_unit': 'shares'}
        for key, target in [('cr','change_pct'),('adv','advancing'),('dec','declining'),('nc','unchanged'),('tv','total_value'),('tq','volume')]:
            if key in data:
                patch[target] = number(data[key], key, minimum=None if key == 'cr' else 0) / (100 if key == 'cr' else 1)
        return 'index', ticker, at, patch
    ticker = symbol(row.get('symbol', ''))
    at = event_time(row['trading_time'])
    info = (metadata or {}).get(ticker, {})
    exchange = info.get('exchange')
    patch = {'exchange': exchange, 'price_unit': 'points' if exchange == 'DER' else 'VND',
             'quantity_unit': 'contracts' if exchange == 'DER' else 'shares'}
    if name == 'IndexTickMessage':
        raw = row['raw']
        # V3 trade.index payload uses p=price, v=cumulative quantity, as live proof confirms.
        patch.update(price=number(raw['p'], 'index', minimum=0), price_as_of=at,
                     volume=number(raw['v'], 'volume', minimum=0), price_unit='index_points')
        return 'index', ticker, at, patch
    if name == 'TradeMessage':
        price = number(row['price'], 'price', minimum=.000001)
        patch.update(price=price, price_as_of=at, volume=number(row['total_volume'], 'volume', minimum=0))
        if row.get('quantity') is not None:
            patch['last_qty'] = number(row['quantity'], 'quantity', minimum=0)
        for val_key in ('total_value', 'value'):
            if row.get(val_key) is not None:
                patch['total_value'] = number(row[val_key], 'total_value', minimum=0)
                break
        if 'total_value' not in patch and exchange != 'DER' and row.get('avg') is not None and patch['volume'] > 0:
            avg_px = number(row['avg'], 'avg', minimum=0)
            if avg_px > 0:
                patch['total_value'] = round(avg_px * patch['volume'], 2)
        if (info.get('reference') or 0) > 0:
            patch['change_pct'] = price / info['reference'] - 1
        if all(row.get(k) is not None and row[k] > 0 for k in ('open','high','low')):
            candle = {k: number(row[k], k, minimum=.000001) for k in ('open','high','low')}
            if candle['low'] <= min(candle['open'], price) <= max(candle['open'], price) <= candle['high']:
                candle.update(date=at[:10], close=price, volume=patch['volume'], provisional=True)
                patch.update(session_ohlcv=candle, candle_as_of=at)
    elif name == 'QuoteMessage':
        for side in ('bid', 'ask'):
            patch[side+'s'] = [{'price':number(p,'price',minimum=0), 'quantity':number(q,'quantity',minimum=0)}
                              for p,q in zip(row[side+'_prices'][:3], row[side+'_volumes'][:3])]
        order_book(patch)
        patch['book_as_of'] = at
    elif name == 'ForeignRoomMessage':
        for source, target in [('total_room','foreign_room_total'),('current_room','foreign_room_remaining'),('buy_value','foreign_buy_value'),('sell_value','foreign_sell_value')]:
            patch[target] = number(row[source], source, minimum=0)
        patch['foreign_as_of'] = at
    elif name == 'PutMessage':
        patch.update(put_price=number(row['price'],'price',minimum=0),put_quantity=number(row['quantity'],'quantity',minimum=0),
                     put_total_quantity=number(row['total_quantity'],'quantity',minimum=0),put_total_value=number(row['total_value'],'value',minimum=0),put_as_of=at)
    elif name == 'OddLotMessage':
        patch.update(odd_price=number(row['price'],'price',minimum=0),odd_quantity=number(row['quantity'],'quantity',minimum=0),odd_as_of=at)
    elif name == 'MarketDataMessage':
        for key in ('ceiling','floor','ref_price'):
            if row.get(key) is not None:patch['reference' if key=='ref_price' else key]=number(row[key],key,minimum=0)
        patch['market_as_of'] = at
    else:
        raise ValueError('Unsupported public market message')
    return 'quote', ticker, at, patch


def prepare_cache(store):
    with store.db() as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS ssi_raw_daily(ticker TEXT,date TEXT,payload TEXT,PRIMARY KEY(ticker,date));
        CREATE TABLE IF NOT EXISTS ssi_instruments(ticker TEXT PRIMARY KEY,payload TEXT);''')


def history_rows(store, ticker, limit=1000):
    prepare_cache(store)
    with store.db() as db:
        return list(reversed([json.loads(r[0]) for r in db.execute('SELECT payload FROM ssi_raw_daily WHERE ticker=? ORDER BY date DESC LIMIT ?', (symbol(ticker),limit))]))


def cache_history(store, ticker, bars):
    """No adjustment factors available: never publish these rows to strategy/VaR."""
    prepare_cache(store)
    today = datetime.now(VN).date().isoformat()
    with store.db() as db:
        for bar in bars:
            day = str(bar.trading_date).replace('/', '-')[:10]
            datetime.strptime(day, '%Y-%m-%d')
            if day >= today:
                continue
            row = {'ticker': symbol(ticker), 'date':day, 'adjusted_close':None,
                   'source':'SSI', 'price_basis':'RAW_UNADJUSTED', 'analysis_ready':0,
                   'open':number(bar.open_price,'open',minimum=.000001),
                   'high':number(bar.high_price,'high',minimum=.000001),
                   'low':number(bar.low_price,'low',minimum=.000001),
                   'close':number(bar.close_price,'close',minimum=.000001),
                   'volume':number(bar.volume,'volume',minimum=0),
                   'trading_value':number(bar.value,'value',minimum=0)}
            if row['low'] > min(row['open'],row['close']) or row['high'] < max(row['open'],row['close']):
                raise ValueError('Invalid OHLC')
            db.execute('INSERT OR REPLACE INTO ssi_raw_daily VALUES(?,?,?)', (ticker,day,json.dumps(row)))


def _normalized_expiry(info) -> str | None:
    raw = getattr(info, 'maturity_date', None) or getattr(info, 'last_trading_date', None)
    if not raw:
        return None
    text = str(raw).replace('/', '-')[:10]
    try:
        datetime.strptime(text, '%Y-%m-%d')
        return text
    except ValueError:
        return None


def classify_derivative(ticker: str, info: dict | None = None) -> dict:
    """Classify a derivative instrument into equity index future (VN30/VN100), bond future, or unknown."""
    code = symbol(ticker)
    name = str((info or {}).get('symbol_name_vi') or '').upper()
    if code.startswith(('41B5', '41BA')) or 'BOND' in name or 'TPCP' in name:
        return {'contract_group': 'BOND_FUTURE', 'underlying_index': None}
    if code.startswith('41I1') or code.startswith('VN30') or ('VN30' in name and 'FUTURE' in name):
        return {'contract_group': 'INDEX_FUTURE', 'underlying_index': 'VN30'}
    if code.startswith('41I2') or code.startswith('VN100') or ('VN100' in name and 'FUTURE' in name):
        return {'contract_group': 'INDEX_FUTURE', 'underlying_index': 'VN100'}
    return {'contract_group': 'UNKNOWN', 'underlying_index': None}


def map_connection_state(state: str, *, had_data: bool = False) -> tuple[str, bool]:
    """Map SSI SDK ConnectionEvent.state to (collector_status, fatal_restart_required)."""
    s = str(state or '').strip().lower()
    if s in {'connected', 'open'}:
        return ('CONNECTED_WAITING_DATA', False)
    if s == 'reconnected':
        return ('RECEIVING' if had_data else 'CONNECTED_WAITING_DATA', False)
    if s == 'disconnected':
        return ('RECONNECTING', False)
    if s == 'failed':
        return ('FAILED', True)
    return ('RECONNECTING', False)


def discover_default_symbols(data) -> list[str]:
    """Discover VN30 + active futures + VN100 equities (leaving headroom for dynamic requests)."""
    ordered = ['FPT', 'SSI', 'VCB']
    seen = set(ordered)

    def add(value: str, limit: int = 100) -> None:
        item = symbol(value)
        if item not in seen and len(ordered) < limit:
            seen.add(item)
            ordered.append(item)

    try:
        for row in data.market_data.get_securities_info_by_index('VN30'):
            add(row.symbol, 92)
    except Exception:
        LOG.warning('SSI VN30 member discovery unavailable; keeping core tickers')
    today = datetime.now(VN).date().isoformat()
    by_underlying: dict[str, list[tuple[str, str]]] = {'VN30': [], 'VN100': []}
    try:
        candidates = sorted({
            symbol(r.symbol) for r in data.market_data.get_master_data()
            if 'DERIV' in str(getattr(r.board, 'value', r.board)).upper()
            and str(r.symbol).upper().startswith(('41I1', '41I2'))
        })
        for sym in candidates[:24]:
            try:
                info = data.market_data.get_securities_info(sym)
                if info and str(getattr(info, 'stock_type', '') or '').lower() == 'future':
                    exp = _normalized_expiry(info)
                    meta = classify_derivative(sym, asdict(info) if hasattr(info, '__dataclass_fields__') else {'symbol_name_vi': getattr(info, 'symbol_name_vi', None)})
                    und = meta.get('underlying_index')
                    if exp and exp >= today and und in by_underlying:
                        by_underlying[und].append((exp, sym))
            except Exception:
                continue
        for und in ('VN30', 'VN100'):
            for _, sym in sorted(by_underlying[und])[:4]:
                add(sym, 92)
    except Exception:
        LOG.warning('SSI active futures discovery unavailable')
    try:
        for row in data.market_data.get_securities_info_by_index('VN100'):
            if len(ordered) >= 92:
                break
            add(row.symbol, 92)
    except Exception:
        LOG.warning('SSI VN100 member discovery unavailable')
    return ordered


_LIVE_INDEX_CODES = frozenset({'VNINDEX', 'VN30', 'VN100', 'HNXINDEX', 'HNX30', 'HNXUPCOMINDEX'})


def request_live_symbol(store, ticker: str) -> bool:
    """Queue a ticker for dynamic SSI FastConnect subscription inside the active stream."""
    try:
        sym = symbol(ticker)
    except ValueError:
        return False
    if sym in _LIVE_INDEX_CODES:
        return False
    lock = getattr(store, '_pending_live_lock', None)
    if lock is None:
        lock = threading.Lock()
        store._pending_live_lock = lock
        store._pending_live_symbols = []
    with lock:
        pending = getattr(store, '_pending_live_symbols', None)
        if pending is None:
            pending = []
            store._pending_live_symbols = pending
        if sym not in pending and len(pending) < 40:
            pending.append(sym)
            return True
    return False


def _in_live_trading_window(now: datetime | None = None) -> bool:
    """Return True during Mon-Fri active HOSE/HNX/DER session windows (09:00-11:30, 13:00-14:45)."""
    cur = (now or datetime.now(VN)).astimezone(VN)
    if cur.weekday() >= 5:
        return False
    hhmm = cur.hour * 100 + cur.minute
    return 900 <= hhmm <= 1130 or 1300 <= hhmm <= 1445


def start_ssi(store, stopped):
    key, secret = os.getenv('SSI_CONSUMER_ID',''), os.getenv('SSI_CONSUMER_SECRET','')
    if not key or not secret:
        store.collector_status = 'MISSING_CREDENTIALS'
        return None
    try:
        from ssi_sdk import Auth, Config, Data, Stream
    except ImportError:
        store.collector_status = 'MISSING_OFFICIAL_CLIENT'
        return None
    env_symbols = os.getenv('SSI_SYMBOLS', '').strip()
    explicit_tickers = [symbol(s) for s in env_symbols.split(',') if s.strip()] if env_symbols else None
    if explicit_tickers is not None and len(explicit_tickers) > 100:
        raise ValueError('At most 100 explicit market subscriptions')
    prepare_cache(store)

    def run():
        # Disable SDK HTTP logging; provider exception text is never exposed.
        logging.getLogger('ssi_sdk').setLevel(logging.CRITICAL)
        logging.getLogger('httpx').setLevel(logging.WARNING)
        config = Config(api_key=key, api_secret=secret, timeout_ms=15000, max_retries=2,
                        rate_limit_per_second=3, log_level='CRITICAL')
        metadata = {}
        consecutive_failures = 0
        while not stopped.is_set() and consecutive_failures < 12:
            if stopped.is_set():
                break
            store.collector_status = 'CONNECTING'
            session_start = time.monotonic()
            had_data = False
            stream_failed = threading.Event()
            try:
                with Auth(config) as auth:
                    auth.authenticate()  # No OTP/private key or trading services.
                    with Data(auth) as data:
                        tickers = explicit_tickers if explicit_tickers is not None else discover_default_symbols(data)
                        references = {}
                        try:
                            references = {r.symbol:r.ref_price for r in data.market_data.get_master_data()
                                          if str(r.trading_date).replace('/','-')[:10] == datetime.now(VN).date().isoformat()}
                        except Exception:
                            LOG.warning('SSI daily reference unavailable; price change left unknown')
                        for ticker in tickers:
                            try:
                                with store.db() as db:
                                    cached=db.execute('SELECT payload FROM ssi_instruments WHERE ticker=?',(ticker,)).fetchone()
                                info = None if cached else data.market_data.get_securities_info(ticker)
                                if info or cached:
                                    raw = json.loads(cached[0]) if cached else asdict(info)
                                    board = str(raw.get('board') or '').replace('Board.','')
                                    exchange = 'DER' if board == 'DERIVATIVES' else board
                                    expiry = str(raw.get('maturity_date') or raw.get('last_trading_date') or '').replace('/','-')[:10] or None
                                    metadata[ticker] = {'exchange':exchange, 'expiry':expiry, 'reference':references.get(ticker)}
                                    with store.db() as db:
                                        db.execute('INSERT OR REPLACE INTO ssi_instruments VALUES(?,?)',(ticker,json.dumps(raw,default=str)))
                                saved=history_rows(store,ticker,1)
                                if not saved or saved[-1]['date']<(datetime.now(VN)-timedelta(days=4)).date().isoformat():
                                    bars = data.market_data.get_ohlc_1day_historical(ticker,(datetime.now(VN)-timedelta(days=550)).strftime('%Y/%m/%d'),datetime.now(VN).strftime('%Y/%m/%d'),size=1000)
                                    cache_history(store,ticker,bars)
                            except Exception as exc:
                                LOG.warning('SSI history unavailable for %s (%s)',ticker,type(exc).__name__)
                    with Stream(auth) as stream:
                        ingest_queue: queue.Queue = queue.Queue(maxsize=10000)
                        writer_stop = threading.Event()
                        queue_drop_logged = False
                        latest_event_dt: datetime | None = None
                        stale_since: float | None = None

                        def write_worker():
                            while not writer_stop.is_set() or not ingest_queue.empty():
                                try:
                                    first = ingest_queue.get(timeout=0.05)
                                except queue.Empty:
                                    continue
                                batch = [first]
                                while len(batch) < 256:
                                    try:
                                        batch.append(ingest_queue.get_nowait())
                                    except queue.Empty:
                                        break
                                try:
                                    store.ingest_batch(batch)
                                except Exception as exc:
                                    LOG.warning('SSI V3 batch ingest error (%s)', type(exc).__name__)

                        writer = threading.Thread(target=write_worker, daemon=True, name='ssi-v3-ingest-writer')
                        writer.start()

                        def receive(message):
                            nonlocal had_data, queue_drop_logged, latest_event_dt
                            if isinstance(message, dict):
                                # SDK 3.3.2 forwards subscription acknowledgements as dictionaries.
                                return
                            try:
                                kind, ticker, at, patch = normalize_v3(message, metadata)
                                ev_dt = datetime.fromisoformat(at)
                                if latest_event_dt is None or ev_dt > latest_event_dt:
                                    latest_event_dt = ev_dt
                                item = ('SSI', kind, ticker, at, patch)
                                try:
                                    ingest_queue.put_nowait(item)
                                except queue.Full:
                                    try:
                                        ingest_queue.get_nowait()
                                    except queue.Empty:
                                        pass
                                    try:
                                        ingest_queue.put_nowait(item)
                                    except queue.Full:
                                        pass
                                    if not queue_drop_logged:
                                        queue_drop_logged = True
                                        LOG.warning('SSI V3 ingest queue saturated; dropping oldest tick')
                                had_data = True
                                store.collector_status = 'RECEIVING'
                            except (ValueError, KeyError, TypeError) as exc:
                                # Message bodies can contain sensitive session details. Log types only.
                                LOG.warning('Discarded SSI V3 message (%s, %s)', type(message).__name__, type(exc).__name__)
                        stream.streaming.on_data = receive
                        def connection(event):
                            mapped, fatal = map_connection_state(getattr(event, 'state', ''), had_data=had_data)
                            store.collector_status = mapped
                            if fatal:
                                stream_failed.set()
                        stream.streaming.on_connection = connection
                        stream.streaming.connect()
                        store.collector_status = 'CONNECTED_WAITING_DATA'
                        stream.streaming.subscribe_symbol_trade(tickers)
                        stream.streaming.subscribe_symbol_quote(tickers)
                        stream.streaming.subscribe_symbol_room(tickers)
                        stream.streaming.subscribe_symbol_put_through(tickers)
                        stream.streaming.subscribe_symbol_odd_lot(tickers)
                        stream.streaming.subscribe_market(tickers)
                        live_indices = ['VNINDEX', 'VN30', 'VN100', 'HNXINDEX', 'HNX30', 'HNXUPCOMINDEX']
                        stream.streaming.subscribe_index_trade(live_indices)
                        stream.streaming.subscribe_index_summary(live_indices)
                        if not getattr(store, 'catalog_started', False):
                            from .ssi_catalog import start_catalog
                            store.catalog_started = True
                            start_catalog(store, stopped, tickers, auth)
                        subscribed_set = set(tickers)
                        try:
                            while not stopped.wait(1) and not stream_failed.is_set():
                                lock = getattr(store, '_pending_live_lock', None)
                                if lock is not None:
                                    with lock:
                                        pending = list(getattr(store, '_pending_live_symbols', []) or [])
                                        store._pending_live_symbols = []
                                    dyn = [s for s in pending if s not in subscribed_set and len(subscribed_set) < 100]
                                    if dyn:
                                        add_batch = dyn[:max(0, 100 - len(subscribed_set))]
                                        for s in add_batch:
                                            subscribed_set.add(s)
                                            metadata.setdefault(s, {'exchange': 'HOSE', 'expiry': None, 'reference': references.get(s)})
                                        try:
                                            stream.streaming.subscribe_symbol_trade(add_batch)
                                            stream.streaming.subscribe_symbol_quote(add_batch)
                                            stream.streaming.subscribe_symbol_room(add_batch)
                                            stream.streaming.subscribe_market(add_batch)
                                        except Exception:
                                            LOG.warning('Dynamic SSI subscribe failed (%d symbols)', len(add_batch))
                                if had_data and latest_event_dt is not None and _in_live_trading_window():
                                    lag = (datetime.now(VN) - latest_event_dt).total_seconds()
                                    if lag > 35:
                                        stale_since = stale_since or time.monotonic()
                                        if time.monotonic() - stale_since >= 15:
                                            LOG.warning('SSI V3 stream stale (lag=%.1fs); forcing reconnect', lag)
                                            store.collector_status = 'RECONNECTING'
                                            stream_failed.set()
                                    else:
                                        stale_since = None
                                else:
                                    stale_since = None
                        finally:
                            writer_stop.set()
                            writer.join(timeout=3)
                if not stream_failed.is_set():
                    break
            except Exception as exc:
                LOG.warning('SSI V3 collector unavailable (%s)', type(exc).__name__)
                store.collector_status = 'RECONNECTING' if consecutive_failures < 2 else 'DISCONNECTED'
            if had_data and (time.monotonic() - session_start) >= 45:
                consecutive_failures = 0
            else:
                consecutive_failures += 1
            delay = 2 if consecutive_failures == 0 else min(60, 2 ** min(consecutive_failures, 6))
            if stopped.wait(delay):
                break
        if stopped.is_set():
            store.collector_status = 'STOPPED'
        elif store.collector_status in {'FAILED', 'DISCONNECTED', 'RECONNECTING'}:
            store.collector_status = 'RETRY_LIMIT_REACHED'
    thread = threading.Thread(target=run, daemon=True, name='ssi-v3-market-data')
    thread.start()
    return thread
