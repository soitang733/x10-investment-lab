"""Explain quote age using the standard weekday window, not an exchange calendar.

SSI stock trading-hours reference:
https://www.ssi.com.vn/khach-hang-ca-nhan/quy-dinh-giao-dich/quy-dinh-giao-dich-co-phieu
This only explains the screen; it never relaxes quote freshness or order checks.
"""
from datetime import datetime
from .store import VN


def quote_clock(rows, now=None):
    now = (now or datetime.now(VN)).astimezone(VN)
    minute = now.hour*60+now.minute
    within = now.weekday()<5 and (540<=minute<690 or 780<=minute<900)
    prices = [r['price_as_of'] for r in rows if r.get('price',0)>0 and r.get('price_as_of')]
    return {'latest_price_update':max(prices,default=None),
            'quote_window':'STANDARD_WINDOW' if within else 'OUTSIDE_STANDARD_WINDOW',
            'window_basis':'Weekday standard stock hours; exchange holidays and exceptional sessions not inferred',
            'quote_freshness_seconds':30}
