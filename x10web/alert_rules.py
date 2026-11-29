"""User-scoped alert rule management; existing thresholds remain API fractions."""
from .analytics import number
from .store import symbol

KINDS = {'price_above', 'price_below', 'relative_spread_above', 'obi_above', 'obi_below', 'basis_abs_pct_above'}


def prepare(store):
    with store.db() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS alert_rule_state(
            user_id INTEGER NOT NULL,ticker TEXT NOT NULL,kind TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
            PRIMARY KEY(user_id,ticker,kind))''')


def list_rules(store, user_id):
    prepare(store)
    with store.db() as db:
        rows = db.execute('''SELECT r.ticker,r.kind,r.threshold,COALESCE(s.enabled,1) AS enabled,
            CASE WHEN r.kind='basis_abs_pct_above' OR EXISTS(
              SELECT 1 FROM watchlist w WHERE w.user_id=r.user_id AND w.ticker=r.ticker
            ) THEN 1 ELSE 0 END AS watchlist_ready
            FROM alert_rules r LEFT JOIN alert_rule_state s
              ON s.user_id=r.user_id AND s.ticker=r.ticker AND s.kind=r.kind
            WHERE r.user_id=? ORDER BY r.ticker,r.kind''', (user_id,))
        return [{**dict(row), 'enabled': bool(row['enabled']), 'watchlist_ready': bool(row['watchlist_ready'])} for row in rows]


def save_rule(store, user_id, ticker, kind, threshold, *, enabled=None):
    ticker = symbol(ticker)
    if kind not in KINDS:
        raise ValueError('Loại điều kiện cảnh báo không được hỗ trợ.')
    obi = kind in {'obi_above','obi_below'}
    threshold = number(threshold, 'Ngưỡng cảnh báo', minimum=-1 if obi else 0)
    if obi and threshold > 1:
        raise ValueError('Ngưỡng OBI phải nằm trong [-1, 1].')
    if enabled is not None and not isinstance(enabled, bool):
        raise ValueError('Trạng thái điều kiện phải là bật hoặc tạm dừng.')
    prepare(store)
    with store.db() as db:
        if kind != 'basis_abs_pct_above' and not db.execute(
            'SELECT 1 FROM watchlist WHERE user_id=? AND ticker=?', (user_id,ticker)
        ).fetchone():
            raise ValueError('Thêm mã vào danh sách theo dõi trước khi lưu cảnh báo cổ phiếu.')
        db.execute('''INSERT INTO alert_rules(user_id,ticker,kind,threshold) VALUES(?,?,?,?)
            ON CONFLICT(user_id,ticker,kind) DO UPDATE SET threshold=excluded.threshold''',
            (user_id,ticker,kind,threshold))
        if enabled is not None:
            db.execute('''INSERT INTO alert_rule_state VALUES(?,?,?,?)
                ON CONFLICT(user_id,ticker,kind) DO UPDATE SET enabled=excluded.enabled''',
                (user_id,ticker,kind,int(enabled)))
    return True


def set_enabled(store, user_id, ticker, kind, enabled):
    if not isinstance(enabled, bool):
        raise ValueError('Trạng thái điều kiện phải là bật hoặc tạm dừng.')
    ticker = symbol(ticker)
    prepare(store)
    with store.db() as db:
        if not db.execute('SELECT 1 FROM alert_rules WHERE user_id=? AND ticker=? AND kind=?',
                          (user_id,ticker,kind)).fetchone():
            return False
        if enabled and kind != 'basis_abs_pct_above' and not db.execute(
            'SELECT 1 FROM watchlist WHERE user_id=? AND ticker=?', (user_id,ticker)
        ).fetchone():
            raise ValueError('Thêm mã vào danh sách theo dõi trước khi bật cảnh báo cổ phiếu.')
        db.execute('''INSERT INTO alert_rule_state VALUES(?,?,?,?)
            ON CONFLICT(user_id,ticker,kind) DO UPDATE SET enabled=excluded.enabled''',
            (user_id,ticker,kind,int(enabled)))
        return True


def delete_rule(store, user_id, ticker, kind):
    ticker = symbol(ticker)
    prepare(store)
    with store.db() as db:
        changed = db.execute('DELETE FROM alert_rules WHERE user_id=? AND ticker=? AND kind=?',
                             (user_id,ticker,kind)).rowcount > 0
        db.execute('DELETE FROM alert_rule_state WHERE user_id=? AND ticker=? AND kind=?',
                   (user_id,ticker,kind))
        return changed


def active_rules(store):
    """Only enabled rules; stock watchlist gates remain identical to notification_tick."""
    prepare(store)
    with store.db() as db:
        rows = db.execute('''SELECT r.* FROM alert_rules r LEFT JOIN alert_rule_state s
            ON s.user_id=r.user_id AND s.ticker=r.ticker AND s.kind=r.kind
            WHERE COALESCE(s.enabled,1)=1 AND (r.kind='basis_abs_pct_above' OR EXISTS(
              SELECT 1 FROM watchlist w WHERE w.user_id=r.user_id AND w.ticker=r.ticker))''')
        return [dict(row) for row in rows]
