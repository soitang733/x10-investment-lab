"""Read models for browsing the market; never write strategy or execution data."""
import math
import sqlite3
import threading
import unicodedata
from contextlib import closing
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from .store import symbol

_cache={}
_lock=threading.Lock()


def database_version(path):
    """SQLite commit counters also change when Windows file mtimes do not."""
    stat=path.stat()
    with path.open('rb') as handle:
        header=handle.read(100)
    wal_version=None
    try:
        with Path(str(path)+'-wal').open('rb') as handle:
            wal_stat=Path(str(path)+'-wal').stat()
            wal_header=handle.read(32)
            page_size=int.from_bytes(wal_header[8:12],'big')
            frames=(wal_stat.st_size-32)//(24+page_size) if page_size else 0
            last_frame=b''
            if frames>0:
                handle.seek(32+(frames-1)*(24+page_size))
                last_frame=handle.read(24)
            wal_version=(wal_stat.st_size,wal_stat.st_mtime_ns,wal_header,last_frame)
    except FileNotFoundError:
        pass
    return (str(path.resolve()),stat.st_size,stat.st_mtime_ns,header,wal_version)


def finite(value):
    try:
        value=float(value)
        return value if math.isfinite(value) else None
    except (ValueError,TypeError):return None


MACRO_SECTORS = (
    'Ngân hàng',
    'Chứng khoán',
    'Tài chính & Bảo hiểm',
    'Bất động sản',
    'Xây dựng & VLXD',
    'Thép & Kim loại',
    'Công nghệ & Viễn thông',
    'Dầu khí & Năng lượng',
    'Điện & Tiện ích',
    'Bán lẻ & Tiêu dùng',
    'Vận tải & Logistics',
    'Hóa chất & Sản xuất',
)


def _norm_vn(text):
    folded = unicodedata.normalize('NFKD', str(text or ''))
    return ''.join(ch for ch in folded if not unicodedata.combining(ch)).replace('đ', 'd').replace('Đ', 'D').lower().strip()


def macro_sector(industry, sector):
    ind = _norm_vn(industry)
    sec = _norm_vn(sector)
    both = f'{ind} {sec}'.strip()
    if not both:
        return 'Hóa chất & Sản xuất'
    if 'ngan hang' in both or 'trung gian tin dung' in both or ind == 'banking':
        return 'Ngân hàng'
    if 'chung khoan' in both or 'thi truong von' in both or ind == 'finance' or sec == 'finance':
        return 'Chứng khoán'
    if 'bao hiem' in both or 'dau tu tai chinh' in both or 'tai chinh' in both:
        return 'Tài chính & Bảo hiểm'
    if 'bat dong san' in sec:
        return 'Bất động sản'
    if any(k in both for k in ('xay dung', 'nha thau', 'xi mang', 'vat lieu xay dung', 'dat set', 'da va khoang san phi kim')):
        return 'Xây dựng & VLXD'
    if any(k in both for k in ('thep', 'kim loai', 'nhom', 'sat', 'quang kim loai')):
        return 'Thép & Kim loại'
    if any(k in both for k in ('dau khi', 'dau va cac san pham dau', 'loc dau', 'khoan gieng', 'khai thac than', 'tram xang', 'nang luong', 'khi dot')):
        return 'Dầu khí & Năng lượng'
    if any(k in both for k in ('phat dien', 'truyen tai', 'phan phoi dien', 'thuy loi', 'cung cap nuoc', 'tien ich')):
        return 'Điện & Tiện ích'
    if 'ban le' in ind or 'cua hang' in sec or any(k in both for k in ('ban le', 'thuc pham', 'thuy san', 'sua', 'duong va banh', 'do uong', 'chan nuoi', 'nong nghiep', 'thuoc la', 'may mac', 'det', 'luu tru', 'an uong', 'tieu dung', 'vui choi', 'giet mo', 'trong trot', 'bao quan rau', 'thuc an cho dong vat')):
        return 'Bán lẻ & Tiêu dùng'
    if any(k in both for k in ('phan mem', 'cong nghe', 'vien thong', 'ban dan', 'thong tin', 'xuat ban bao', 'technology')):
        return 'Công nghệ & Viễn thông'
    if any(k in both for k in ('van tai', 'kho bai', 'duong thuy', 'hang khong', 'duong bien', 'taxi', 'duong bo', 'van chuyen')):
        return 'Vận tải & Logistics'
    if any(k in both for k in ('san xuat', 'hoa chat', 'phan bon', 'nhua', 'cao su', 'duoc pham', 'giay', 'go', 'son', 'thiet bi dien', 'ban buon', 'khai khoang', 'dich vu', 'bat dong san', 'cong nghiep')):
        return 'Hóa chất & Sản xuất'
    return str(sector or industry or 'Hóa chất & Sản xuất')


def discover(database,signals):
    database,signals=Path(database),Path(signals)
    key=(database_version(database),database_version(signals))
    with _lock:
        if key in _cache:return _cache[key]
        with closing(sqlite3.connect(database)) as db:
            db.row_factory=sqlite3.Row
            comp_cols={r[1] for r in db.execute('PRAGMA table_info(companies)')}
            sel_cols=['ticker','company_name','exchange','sector','industry']
            if 'shares_outstanding' in comp_cols: sel_cols.append('shares_outstanding')
            if 'market_cap' in comp_cols: sel_cols.append('market_cap')
            companies={r['ticker']:dict(r) for r in db.execute(f"SELECT {','.join(sel_cols)} FROM companies")}
            has_snap=bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='financial_snapshot'").fetchone())
            snaps={}
            if has_snap:
                snap_cols={r[1] for r in db.execute('PRAGMA table_info(financial_snapshot)')}
                wanted=[c for c in ('ticker','eps_ttm','pe','pb','roe_ttm','roa_ttm','profit_growth_qoq','dividend_yield','book_value_per_share','market_cap') if c in snap_cols]
                if 'ticker' in wanted:
                    snaps={r['ticker']:dict(r) for r in db.execute(f"SELECT {','.join(wanted)} FROM financial_snapshot")}
            # Use the existing (ticker,date) index for bounded lookups rather
            # than ranking all 1.2m historical rows just to draw 21-day sparks.
            prices=[]
            for ticker in companies:
                recent=db.execute('''SELECT ticker,date,close,volume,trading_value,return_1d,source
                  FROM price_daily WHERE ticker=? AND ohlc_valid=1 AND close>0
                  ORDER BY date DESC LIMIT 21''',(ticker,)).fetchall()
                prices.extend(reversed(recent))
        with closing(sqlite3.connect(signals)) as db:
            db.row_factory=sqlite3.Row
            scores={r['ticker']:dict(r) for r in db.execute('SELECT ticker,unified_score,fa_score,ta_score,fa_status,ta_status,final_action,signal_date,r_6m,volume_ratio FROM signals_latest')}
        for row in scores.values():
            for name in ('unified_score','fa_score','ta_score','r_6m','volume_ratio'):row[name]=finite(row.get(name))
        histories=defaultdict(list)
        for row in prices:histories[row['ticker']].append(dict(row))
        items=[]
        for ticker,company in companies.items():
            history=histories.get(ticker,[])
            last=history[-1] if history else {}
            snap=snaps.get(ticker,{})
            close_px=finite(last.get('close'))
            eps=finite(snap.get('eps_ttm'))
            bvps=finite(snap.get('book_value_per_share'))
            shares=finite(company.get('shares_outstanding'))
            mcap=finite(company.get('market_cap')) or finite(snap.get('market_cap')) or (close_px*shares if close_px and shares else None)
            pe=finite(snap.get('pe')) or (round(close_px/eps,2) if close_px and eps and eps>0 else None)
            pb=finite(snap.get('pb')) or (round(close_px/bvps,2) if close_px and bvps and bvps>0 else None)
            prior_high=max((finite(r.get('close')) for r in history[:-1] if finite(r.get('close')) is not None),default=None) if len(history)>=15 else None
            breakout_20=bool(close_px is not None and prior_high is not None and close_px>=prior_high)
            raw_sec=company.get('sector')
            sec_group=macro_sector(company.get('industry'),raw_sec)
            items.append({
                **company,
                **scores.get(ticker,{}),
                'sector':sec_group,
                'sector_detail':raw_sec,
                'market_cap':mcap,
                'eps_ttm':eps,
                'bvps':bvps,
                'roe':finite(snap.get('roe_ttm')),
                'roa':finite(snap.get('roa_ttm')),
                'profit_growth_qoq':finite(snap.get('profit_growth_qoq')),
                'dividend_yield':finite(snap.get('dividend_yield')),
                'pe':pe,
                'pb':pb,
                'breakout_20':breakout_20,
                'date':str(last.get('date',''))[:10] or None,
                'close':close_px,
                'change_pct':finite(last.get('return_1d')),
                'volume':finite(last.get('volume')),
                'trading_value':finite(last.get('trading_value')),
                'price_source':last.get('source'),
                'sparkline':[{'date':str(r['date'])[:10],'close':finite(r['close'])} for r in history],
            })
        latest=max((r['date'] for r in items if r['date']),default=None)
        current=[r for r in items if r['date']==latest and r['change_pct'] is not None]
        sectors=defaultdict(list)
        for row in current:sectors[row.get('sector') or 'Hóa chất & Sản xuất'].append(row)
        sector_rows=[]
        for name,group in sectors.items():
            total_cap=sum((r.get('market_cap') or 0) for r in group)
            eq_ret=sum(r['change_pct'] for r in group)/len(group)
            cap_ret=(sum(r['change_pct']*(r.get('market_cap') or 0) for r in group)/total_cap) if total_cap>0 else eq_ret
            sector_rows.append({
                'name':name,
                'return_pct':cap_ret,
                'equal_return_pct':eq_ret,
                'count':len(group),
                'advancing':sum(r['change_pct']>0 for r in group),
                'declining':sum(r['change_pct']<0 for r in group),
                'unchanged':sum(r['change_pct']==0 for r in group),
                'trading_value':sum(r['trading_value'] or 0 for r in group),
                'market_cap':total_cap,
                'method':'cap_weighted_current_session' if total_cap>0 else 'equal_weight_observed_current_session',
            })
        sector_rows.sort(key=lambda s:s['trading_value'],reverse=True)
        result={'as_of':latest,'mode':'EOD','items':items,'count':len(items),'current_session_count':len(current),
                'breadth':{'advancing':sum(r['change_pct']>0 for r in current),'declining':sum(r['change_pct']<0 for r in current),'unchanged':sum(r['change_pct']==0 for r in current)},
                'sectors':sector_rows,
                'provenance':'Kho lịch sử X10; cập nhật thị trường mới qua SSI. Mỗi mã giữ ngày và nguồn giá riêng.'}
        _cache.clear();_cache[key]=result
        return result


def market_pro_snapshot(discovery_data, quotes=None, indices=None, exchange_breadth=None, daily_indices=None):
    items = (discovery_data or {}).get('items') or []
    as_of = str((discovery_data or {}).get('as_of') or '')[:10]
    q_by_sym = {q.get('ticker'): q for q in (quotes or []) if q.get('ticker') and q.get('exchange') != 'DER'}

    vnindex_ref = None
    for row in (indices or []):
        if row.get('ticker') == 'VNINDEX' and finite(row.get('price')) and float(row['price']) > 0:
            vnindex_ref = float(row['price'])
            break
    if vnindex_ref is None:
        for row in (daily_indices or []):
            if row.get('ticker') == 'VNINDEX' and finite(row.get('index_value')) and float(row['index_value']) > 0:
                vnindex_ref = float(row['index_value'])
                break
    if vnindex_ref is None:
        vnindex_ref = 1650.0

    merged_rows = []
    live_count = 0
    latest_live_as_of = None
    for item in items:
        sym = item.get('ticker')
        q = q_by_sym.get(sym)
        q_day = str((q or {}).get('price_as_of') or (q or {}).get('display_price_date') or '')[:10]
        use_live = bool(q and q.get('price') is not None and finite(q.get('price')) and float(q['price']) > 0 and q_day and (not as_of or q_day >= as_of))
        px = float(q['price']) if use_live else finite(item.get('close'))
        chg = finite(q.get('change_pct')) if (use_live and finite(q.get('change_pct')) is not None) else (finite(item.get('change_pct')) if item.get('date') == as_of else None)
        val = finite(q.get('total_value')) if (use_live and finite(q.get('total_value')) and float(q['total_value']) > 0) else (finite(item.get('trading_value')) if item.get('date') == as_of else None)
        mcap = finite(item.get('market_cap'))
        if use_live:
            live_count += 1
            pao = q.get('price_as_of') or q.get('as_of')
            if pao and (latest_live_as_of is None or str(pao) > str(latest_live_as_of)):
                latest_live_as_of = pao
        merged_rows.append({
            'ticker': sym,
            'company_name': item.get('company_name') or '',
            'exchange': str(item.get('exchange') or '').upper(),
            'sector': item.get('sector') or 'Hóa chất & Sản xuất',
            'price': px,
            'change_pct': chg,
            'trading_value': val,
            'market_cap': mcap,
            'live': use_live,
            'date': q_day if use_live else item.get('date'),
        })

    hose_with_cap = [r for r in merged_rows if r['exchange'] == 'HOSE' and r['market_cap'] and r['market_cap'] > 0]
    total_hose_cap = sum(r['market_cap'] for r in hose_with_cap)
    impacts = []
    if total_hose_cap > 0:
        for r in hose_with_cap:
            if r['change_pct'] is None:
                continue
            pts = vnindex_ref * (r['market_cap'] * r['change_pct']) / total_hose_cap
            impacts.append({
                'ticker': r['ticker'],
                'company_name': r['company_name'],
                'sector': r['sector'],
                'price': r['price'],
                'change_pct': r['change_pct'],
                'impact_points': round(pts, 4),
                'market_cap': r['market_cap'],
                'live': r['live'],
            })
    impact_gainers = sorted([x for x in impacts if x['impact_points'] > 0], key=lambda x: x['impact_points'], reverse=True)[:8]
    impact_losers = sorted([x for x in impacts if x['impact_points'] < 0], key=lambda x: x['impact_points'])[:8]

    sec_buckets = defaultdict(list)
    for r in merged_rows:
        if r['change_pct'] is not None:
            sec_buckets[r['sector']].append(r)
    sector_leaders = []
    for name, grp in sec_buckets.items():
        total_cap = sum((r['market_cap'] or 0) for r in grp)
        eq_ret = sum(r['change_pct'] for r in grp) / len(grp)
        cap_ret = (sum(r['change_pct'] * (r['market_cap'] or 0) for r in grp) / total_cap) if total_cap > 0 else eq_ret
        sector_leaders.append({
            'name': name,
            'return_pct': cap_ret,
            'equal_return_pct': eq_ret,
            'trading_value': sum((r['trading_value'] or 0) for r in grp),
            'market_cap': total_cap,
            'count': len(grp),
            'advancing': sum(r['change_pct'] > 0 for r in grp),
            'declining': sum(r['change_pct'] < 0 for r in grp),
            'unchanged': sum(r['change_pct'] == 0 for r in grp),
            'live_count': sum(1 for r in grp if r['live']),
        })
    sector_leaders.sort(key=lambda s: s['return_pct'], reverse=True)

    foreign_rows = []
    total_f_buy = 0.0
    total_f_sell = 0.0
    f_as_of = None
    for q in (quotes or []):
        if q.get('exchange') == 'DER':
            continue
        fb = finite(q.get('foreign_buy_value'))
        fs = finite(q.get('foreign_sell_value'))
        fn = finite(q.get('foreign_net_value'))
        if fb is None and fs is None and fn is None:
            continue
        buy_v = fb or 0.0
        sell_v = fs or 0.0
        net_v = fn if fn is not None else (buy_v - sell_v)
        total_f_buy += buy_v
        total_f_sell += sell_v
        if q.get('foreign_as_of') and (f_as_of is None or str(q['foreign_as_of']) > str(f_as_of)):
            f_as_of = q['foreign_as_of']
        foreign_rows.append({
            'ticker': q.get('ticker'),
            'buy_value': buy_v,
            'sell_value': sell_v,
            'net_value': net_v,
            'change_pct': finite(q.get('change_pct')),
            'price': finite(q.get('price')),
        })
    foreign_buy_top = sorted([r for r in foreign_rows if r['net_value'] > 0], key=lambda r: r['net_value'], reverse=True)[:8]
    foreign_sell_top = sorted([r for r in foreign_rows if r['net_value'] < 0], key=lambda r: r['net_value'])[:8]

    live_pool = [r for r in merged_rows if r['live'] and r['change_pct'] is not None]
    pool = live_pool if len(live_pool) >= 5 else [r for r in merged_rows if r['date'] == as_of and r['change_pct'] is not None]
    movers = {
        'source': 'SSI_LIVE' if len(live_pool) >= 5 else 'EOD',
        'as_of': latest_live_as_of if len(live_pool) >= 5 else as_of,
        'active': sorted([r for r in pool if (r['trading_value'] or 0) > 0], key=lambda r: r['trading_value'], reverse=True)[:6],
        'gainers': sorted(pool, key=lambda r: r['change_pct'], reverse=True)[:6],
        'losers': sorted(pool, key=lambda r: r['change_pct'])[:6],
    }

    vn_breadth = next((b for b in (exchange_breadth or []) if b.get('index') == 'VNINDEX'), None)
    if vn_breadth:
        live_breadth = {
            'source': 'SSI_INDEX',
            'as_of': vn_breadth.get('as_of'),
            'advancing': int(vn_breadth.get('advancing') or 0),
            'declining': int(vn_breadth.get('declining') or 0),
            'unchanged': int(vn_breadth.get('unchanged') or 0),
        }
    else:
        eod_b = (discovery_data or {}).get('breadth') or {}
        live_breadth = {
            'source': 'EOD',
            'as_of': as_of,
            'advancing': int(eod_b.get('advancing') or 0),
            'declining': int(eod_b.get('declining') or 0),
            'unchanged': int(eod_b.get('unchanged') or 0),
        }

    return {
        'as_of': latest_live_as_of or as_of,
        'eod_as_of': as_of,
        'live_quotes_count': live_count,
        'vnindex_impact': {
            'vnindex_ref': round(vnindex_ref, 2),
            'total_hose_cap': total_hose_cap,
            'live_count': sum(1 for x in impacts if x['live']),
            'gainers': impact_gainers,
            'losers': impact_losers,
        },
        'sector_leaders': sector_leaders,
        'foreign_top': {
            'net_buy': foreign_buy_top,
            'net_sell': foreign_sell_top,
            'total_buy': total_f_buy,
            'total_sell': total_f_sell,
            'total_net': total_f_buy - total_f_sell,
            'as_of': f_as_of,
        },
        'movers': movers,
        'live_breadth': live_breadth,
    }


def trade_tape(store, ticker, limit=60):
    ticker = symbol(ticker)
    events = store.history('quote', ticker, 400)
    best_bid = None
    best_ask = None
    prev_price = None
    prev_cum_vol = None
    prev_side = 'NEUTRAL'
    trades = []
    buy_vol = sell_vol = neutral_vol = 0.0
    buy_val = sell_val = 0.0

    for ev in events:
        bids = ev.get('bids') or []
        asks = ev.get('asks') or []
        if bids:
            b0 = finite(bids[0].get('price')) if isinstance(bids[0], dict) else None
            if b0 is not None and b0 > 0:
                best_bid = b0
        if asks:
            a0 = finite(asks[0].get('price')) if isinstance(asks[0], dict) else None
            if a0 is not None and a0 > 0:
                best_ask = a0

        px = finite(ev.get('price'))
        pao = ev.get('price_as_of')
        if px is None or px <= 0 or not pao:
            continue

        cum_vol = finite(ev.get('volume'))
        qty = finite(ev.get('last_qty'))
        if (qty is None or qty <= 0) and cum_vol is not None and prev_cum_vol is not None and cum_vol >= prev_cum_vol:
            qty = cum_vol - prev_cum_vol
        if cum_vol is not None:
            prev_cum_vol = cum_vol
        qty = float(qty) if (qty is not None and qty > 0) else 0.0

        if best_ask is not None and px >= best_ask:
            side = 'BUY'
        elif best_bid is not None and px <= best_bid:
            side = 'SELL'
        elif prev_price is not None:
            side = 'BUY' if px > prev_price else ('SELL' if px < prev_price else prev_side)
        else:
            side = 'NEUTRAL'

        if qty > 0:
            if side == 'BUY':
                buy_vol += qty
                buy_val += qty * px
            elif side == 'SELL':
                sell_vol += qty
                sell_val += qty * px
            else:
                neutral_vol += qty

        trades.append({
            'time': pao,
            'price': px,
            'quantity': qty,
            'total_volume': cum_vol,
            'side': side,
            'change_pct': finite(ev.get('change_pct')),
        })
        prev_price = px
        prev_side = side

    total_classified = buy_vol + sell_vol
    return {
        'ticker': ticker,
        'status': 'OK' if trades else 'UNAVAILABLE',
        'as_of': trades[-1]['time'] if trades else None,
        'best_bid': best_bid,
        'best_ask': best_ask,
        'active_buy_vol': buy_vol,
        'active_sell_vol': sell_vol,
        'neutral_vol': neutral_vol,
        'active_buy_val': buy_val,
        'active_sell_val': sell_val,
        'buy_ratio': (buy_vol / total_classified) if total_classified > 0 else None,
        'trades': list(reversed(trades[-limit:])),
    }


_INDEX_CODES = {'VNINDEX', 'VN30', 'VN100', 'HNXINDEX', 'HNX30', 'HNXUPCOMINDEX'}


def _aggregate_period_bars(daily_bars, interval):
    grouped = {}
    for bar in daily_bars:
        day = str(bar.get('date') or bar.get('time') or '')[:10]
        if len(day) != 10:
            continue
        o = finite(bar.get('open'))
        h = finite(bar.get('high'))
        l = finite(bar.get('low'))
        c = finite(bar.get('close'))
        if None in (o, h, l, c) or min(o, h, l, c) <= 0:
            continue
        vol = finite(bar.get('volume')) or 0.0
        if interval == '1w':
            dt = datetime.fromisoformat(day).date()
            key = (dt - timedelta(days=dt.weekday())).isoformat()
        elif interval == '1M':
            key = f'{day[:7]}-01'
        else:
            key = day
        bucket = grouped.get(key)
        if bucket is None:
            grouped[key] = {
                'date': key,
                'time': key,
                'open': o,
                'high': h,
                'low': l,
                'close': c,
                'volume': vol,
                'source': bar.get('source'),
                'provisional': bool(bar.get('provisional')),
            }
        else:
            bucket['high'] = max(bucket['high'], h)
            bucket['low'] = min(bucket['low'], l)
            bucket['close'] = c
            bucket['volume'] += vol
            if bar.get('provisional'):
                bucket['provisional'] = True
                if bar.get('source'):
                    bucket['source'] = bar.get('source')
    return [grouped[k] for k in sorted(grouped)]


def chart_data(store,database,ticker,interval):
    from . import ssi_catalog
    from .ssi_v3 import history_rows
    ticker=symbol(ticker)
    if interval not in {'1m','3m','5m','15m','30m','1h','1d','1w','1M'}:raise ValueError('Khung nến không hỗ trợ')
    kind = 'index' if ticker in _INDEX_CODES else 'quote'
    if interval in {'1d', '1w', '1M'}:
        db_path = Path(database)
        rows = []
        if db_path.exists():
            with closing(sqlite3.connect(db_path)) as db:
                db.row_factory=sqlite3.Row
                if ticker=='VNINDEX':
                    rows=[dict(r) for r in db.execute('SELECT date,open,high,low,close,volume,source FROM benchmark_daily WHERE analysis_ready=1 ORDER BY date DESC LIMIT 2500')]
                else:
                    rows=[dict(r) for r in db.execute('SELECT date,open,high,low,close,volume,source FROM price_daily WHERE ticker=? AND ohlc_valid=1 ORDER BY date DESC LIMIT 2500',(ticker,))]
        if rows:
            rows = list(reversed(rows))
            source_label = 'DEMO' if store.source == 'DEMO' else 'X10_EOD'
        else:
            rows = history_rows(store, ticker, 2500)
            source_label = 'DEMO' if store.source == 'DEMO' else 'SSI'
        by_day = {}
        for r in rows:
            day = str(r.get('date') or '')[:10]
            if not day:
                continue
            c = finite(r.get('close'))
            if c is None or c <= 0:
                continue
            by_day[day] = {**r, 'time': day}
        snaps = store.latest(kind, ticker)
        snap = snaps[0] if snaps else {}
        last_eod = max(by_day) if by_day else ''
        ohlcv = snap.get('session_ohlcv')
        if isinstance(ohlcv, dict) and ohlcv.get('date') and str(ohlcv['date'])[:10] >= last_eod:
            if all(finite(ohlcv.get(k)) is not None and float(ohlcv[k]) > 0 for k in ('open', 'high', 'low', 'close')):
                day = str(ohlcv['date'])[:10]
                by_day[day] = {
                    'date': day, 'time': day,
                    'open': float(ohlcv['open']), 'high': float(ohlcv['high']),
                    'low': float(ohlcv['low']), 'close': float(ohlcv['close']),
                    'volume': finite(ohlcv.get('volume')) or 0.0,
                    'source': store.source, 'provisional': True,
                }
        elif finite(snap.get('price')) is not None and float(snap['price']) > 0 and snap.get('price_as_of'):
            day = str(snap['price_as_of'])[:10]
            if day >= last_eod:
                live_px = float(snap['price'])
                all_px = []
                for b in ssi_catalog.intraday(store, ticker):
                    if str(b.get('time', ''))[:10] == day:
                        for k in ('open', 'high', 'low', 'close'):
                            v = finite(b.get(k))
                            if v is not None and v > 0:
                                all_px.append(v)
                for ev in store.price_history(kind, ticker, 2000):
                    if str(ev.get('price_as_of', ''))[:10] == day:
                        v = finite(ev.get('price'))
                        if v is not None and v > 0:
                            all_px.append(v)
                all_px.append(live_px)
                by_day[day] = {
                    'date': day, 'time': day,
                    'open': all_px[0], 'high': max(all_px), 'low': min(all_px), 'close': live_px,
                    'volume': finite(snap.get('volume')) or 0.0,
                    'source': store.source, 'provisional': True,
                }
        bars = [by_day[d] for d in sorted(by_day)]
        if interval in {'1w', '1M'}:
            bars = _aggregate_period_bars(bars, interval)
        return {'ticker':ticker,'interval':interval,'bars':bars,'source':source_label,'price_basis':'RAW_OHLC','as_of':bars[-1]['time'] if bars else None}
    ssi_catalog.request_summary(store,ticker)
    minutes={'1m':1,'3m':3,'5m':5,'15m':15,'30m':30,'1h':60}[interval]
    grouped={}
    last_catalog_ts = 0
    for bar in ssi_catalog.intraday(store,ticker):
        dt=datetime.fromisoformat(bar['time'])
        bar_ts = int(dt.timestamp())
        if bar_ts > last_catalog_ts:
            last_catalog_ts = bar_ts
        bucket=dt.replace(minute=0,second=0,microsecond=0).timestamp()+(dt.minute//minutes)*minutes*60 if minutes<=60 else dt.timestamp()
        key=int(bucket)
        if key not in grouped:grouped[key]={'time':key,'open':bar['open'],'high':bar['high'],'low':bar['low'],'close':bar['close'],'volume':bar['volume']}
        else:
            row=grouped[key];row['high']=max(row['high'],bar['high']);row['low']=min(row['low'],bar['low']);row['close']=bar['close'];row['volume']+=bar['volume']
    prev_cum_vol_by_day = {}
    for ev in store.price_history(kind, ticker, 2000):
        px = finite(ev.get('price'))
        ts_str = ev.get('price_as_of')
        if px is None or px <= 0 or not ts_str:
            continue
        dt = datetime.fromisoformat(ts_str)
        ev_ts = int(dt.timestamp())
        day = dt.date().isoformat()
        cum_vol = finite(ev.get('volume'))
        prev_cum = prev_cum_vol_by_day.get(day)
        vol_delta = max(0.0, cum_vol - prev_cum) if (cum_vol is not None and prev_cum is not None) else 0.0
        if cum_vol is not None:
            prev_cum_vol_by_day[day] = max(prev_cum or 0.0, cum_vol)
        if last_catalog_ts and ev_ts < last_catalog_ts:
            continue
        key = int(dt.replace(minute=0, second=0, microsecond=0).timestamp() + (dt.minute // minutes) * minutes * 60)
        add_vol = vol_delta if (not last_catalog_ts or ev_ts >= last_catalog_ts + 60) else 0.0
        if key not in grouped:
            grouped[key] = {'time': key, 'open': px, 'high': px, 'low': px, 'close': px, 'volume': add_vol}
        else:
            row = grouped[key]
            row['high'] = max(row['high'], px)
            row['low'] = min(row['low'], px)
            row['close'] = px
            row['volume'] += add_vol
    bars=[grouped[k] for k in sorted(grouped)]
    return {'ticker':ticker,'interval':interval,'bars':bars,'source':store.source,'price_basis':'RAW_OHLC','as_of':bars[-1]['time'] if bars else None}
