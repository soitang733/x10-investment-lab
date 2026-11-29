"""Low-overhead SSI iBoard intraday market collector for cloud deployments.

Uses strictly official public SSI iBoard query endpoints:
- https://iboard-query.ssi.com.vn/stock/exchange/{hose,hnx,upcom}?boardId=MAIN
- https://iboard-query.ssi.com.vn/exchange-index/{indexId}

Never touches analysis_data/stocks_analysis.sqlite or EOD research engines; only writes
deduplicated intraday quote & index events into Store (web_platform.sqlite).
"""
from __future__ import annotations

from datetime import datetime
import logging
import math
import threading
import time
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .analytics import number, order_book
from .store import VN, symbol, timestamp

LOG = logging.getLogger("x10web.iboard_poller")

IBOARD_BASE = "https://iboard-query.ssi.com.vn"
IBOARD_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Origin": "https://iboard.ssi.com.vn",
    "Referer": "https://iboard.ssi.com.vn/",
}

INDEX_SPECS: tuple[tuple[str, str], ...] = (
    ("VNINDEX", "VNINDEX"),
    ("VN30", "VN30"),
    ("VN100", "VN100"),
    ("HNXIndex", "HNXINDEX"),
    ("HNX30", "HNX30"),
    ("HNXUpcomIndex", "HNXUPCOMINDEX"),
)


def _fin(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _safe_as_of(ms_epoch: Any, now_dt: datetime | None = None) -> str:
    cur = now_dt or datetime.now(VN)
    raw_ms = _fin(ms_epoch)
    if raw_ms is not None and raw_ms > 1_000_000_000_000:
        try:
            ev = datetime.fromtimestamp(raw_ms / 1000.0, tz=VN)
            # Clamp slightly ahead remote clocks so Store._prepare_event never rejects.
            if ev > cur:
                ev = cur
            return timestamp(ev.isoformat())
        except (OSError, OverflowError, ValueError):
            pass
    return timestamp(cur.isoformat())


def _trading_day(raw_date: Any, fallback_as_of: str) -> str:
    txt = str(raw_date or "").strip()
    if len(txt) == 8 and txt.isdigit():
        return f"{txt[:4]}-{txt[4:6]}-{txt[6:8]}"
    return fallback_as_of[:10]


def normalize_iboard_stock(
    row: dict[str, Any],
    board: str,
    *,
    now_dt: datetime | None = None,
) -> tuple[str, dict[str, Any], tuple[Any, ...]] | None:
    """Normalize one SSI iBoard stock row into (as_of, Store payload, fingerprint)."""
    if not isinstance(row, dict):
        return None
    if str(row.get("stockType") or "").strip().lower() != "s":
        return None
    raw_sym = str(row.get("stockSymbol") or "").strip().upper()
    if not raw_sym or len(raw_sym) > 12:
        return None
    try:
        ticker = symbol(raw_sym)
    except ValueError:
        return None

    # Avoid expectedLastUpdate (frozen at ATO/ATC expected match, e.g. 09:14:59).
    as_of = _safe_as_of(row.get("lastUpdated"), now_dt=now_dt)
    exch_up = str(row.get("exchange") or board or "").strip().upper()
    exchange = "HOSE" if exch_up in {"HSX", "HOSE"} else ("HNX" if exch_up == "HNX" else "UPCOM")

    patch: dict[str, Any] = {
        "exchange": exchange,
        "price_unit": "VND",
        "quantity_unit": "shares",
    }

    ref_px = _fin(row.get("refPrice")) or _fin(row.get("priorClosePrice"))
    ceil_px = _fin(row.get("ceiling"))
    floor_px = _fin(row.get("floor"))
    if ref_px is not None and ref_px > 0:
        patch["reference"] = number(ref_px, "reference", minimum=0)
    if ceil_px is not None and ceil_px > 0:
        patch["ceiling"] = number(ceil_px, "ceiling", minimum=0)
    if floor_px is not None and floor_px > 0:
        patch["floor"] = number(floor_px, "floor", minimum=0)
    if any(k in patch for k in ("reference", "ceiling", "floor")):
        patch["market_as_of"] = as_of

    matched_px = _fin(row.get("matchedPrice"))
    nm_qty = _fin(row.get("nmTotalTradedQty"))
    nm_val = _fin(row.get("nmTotalTradedValue"))
    last_qty = _fin(row.get("matchedVolume"))
    chg_pct = _fin(row.get("priceChangePercent"))

    if matched_px is not None and matched_px > 0:
        price_val = number(matched_px, "price", minimum=0.000001)
        patch["price"] = price_val
        patch["price_as_of"] = as_of
        if chg_pct is not None:
            patch["change_pct"] = number(chg_pct / 100.0, "change_pct", minimum=None)
        elif ref_px and ref_px > 0:
            patch["change_pct"] = number(price_val / ref_px - 1.0, "change_pct", minimum=None)
        if nm_qty is not None and nm_qty >= 0:
            patch["volume"] = number(nm_qty, "volume", minimum=0)
        if nm_val is not None and nm_val >= 0:
            patch["total_value"] = number(nm_val, "total_value", minimum=0)
        if last_qty is not None and last_qty >= 0:
            patch["last_qty"] = number(last_qty, "last_qty", minimum=0)

        op = _fin(row.get("openPrice"))
        hi = _fin(row.get("highest"))
        lo = _fin(row.get("lowest"))
        if op and hi and lo and min(op, hi, lo) > 0 and lo <= min(op, price_val) <= max(op, price_val) <= hi:
            patch["session_ohlcv"] = {
                "date": _trading_day(row.get("tradingDate"), as_of),
                "open": number(op, "open", minimum=0.000001),
                "high": number(hi, "high", minimum=0.000001),
                "low": number(lo, "low", minimum=0.000001),
                "close": price_val,
                "volume": patch.get("volume", 0.0),
                "provisional": True,
            }
            patch["candle_as_of"] = as_of

    bids = []
    asks = []
    for lvl in (1, 2, 3):
        bp = _fin(row.get(f"best{lvl}Bid"))
        bv = _fin(row.get(f"best{lvl}BidVol"))
        if bp is not None and bv is not None and bp > 0 and bv > 0:
            bids.append({"price": number(bp, "price", minimum=0), "quantity": number(bv, "quantity", minimum=0)})
        ap = _fin(row.get(f"best{lvl}Offer"))
        av = _fin(row.get(f"best{lvl}OfferVol"))
        if ap is not None and av is not None and ap > 0 and av > 0:
            asks.append({"price": number(ap, "price", minimum=0), "quantity": number(av, "quantity", minimum=0)})
    if bids or asks:
        patch["bids"] = bids
        patch["asks"] = asks
        order_book(patch)
        patch["book_as_of"] = as_of

    rem_room = _fin(row.get("remainForeignQtty"))
    buy_fval = _fin(row.get("buyForeignValue"))
    sell_fval = _fin(row.get("sellForeignValue"))
    if rem_room is not None and rem_room >= 0:
        patch["foreign_room_remaining"] = number(rem_room, "foreign_room_remaining", minimum=0)
    if buy_fval is not None and buy_fval >= 0:
        patch["foreign_buy_value"] = number(buy_fval, "foreign_buy_value", minimum=0)
    if sell_fval is not None and sell_fval >= 0:
        patch["foreign_sell_value"] = number(sell_fval, "foreign_sell_value", minimum=0)
    if any(k in patch for k in ("foreign_room_remaining", "foreign_buy_value", "foreign_sell_value")):
        patch["foreign_as_of"] = as_of

    if len(patch) <= 3:
        return None

    fingerprint = (
        as_of[:10],
        patch.get("price"),
        patch.get("volume"),
        patch.get("total_value"),
        tuple((b["price"], b["quantity"]) for b in bids),
        tuple((a["price"], a["quantity"]) for a in asks),
        patch.get("foreign_buy_value"),
        patch.get("foreign_sell_value"),
        patch.get("foreign_room_remaining"),
        patch.get("reference"),
    )
    return ticker, as_of, patch, fingerprint


def normalize_iboard_index(
    raw: dict[str, Any],
    canonical_code: str,
    *,
    now_dt: datetime | None = None,
) -> tuple[str, str, dict[str, Any], tuple[Any, ...]] | None:
    """Normalize one SSI iBoard exchange-index payload into Store index event."""
    if not isinstance(raw, dict):
        return None
    idx_val = _fin(raw.get("indexValue"))
    if idx_val is None or idx_val <= 0:
        return None

    as_of = _safe_as_of(raw.get("time") or raw.get("timeMaker"), now_dt=now_dt)
    exch = str(raw.get("exchangeLabel") or raw.get("exchange") or "").strip().upper()
    patch: dict[str, Any] = {
        "price": number(idx_val, "index", minimum=0),
        "price_as_of": as_of,
        "exchange": exch or None,
        "price_unit": "index_points",
        "quantity_unit": "shares",
    }
    chg_pct = _fin(raw.get("changePercent"))
    if chg_pct is not None:
        patch["change_pct"] = number(chg_pct / 100.0, "change_pct", minimum=None)
    for src_k, dst_k in (("advances", "advancing"), ("declines", "declining"), ("nochanges", "unchanged")):
        v = _fin(raw.get(src_k))
        if v is not None and v >= 0:
            patch[dst_k] = int(v)
    vol = _fin(raw.get("allQty"))
    val = _fin(raw.get("allValue"))
    if vol is not None and vol >= 0:
        patch["volume"] = number(vol, "volume", minimum=0)
    if val is not None and val >= 0:
        patch["total_value"] = number(val, "total_value", minimum=0)

    ticker = symbol(canonical_code)
    fingerprint = (
        as_of[:10],
        patch["price"],
        patch.get("volume"),
        patch.get("total_value"),
        patch.get("advancing"),
        patch.get("declining"),
        patch.get("unchanged"),
    )
    return ticker, as_of, patch, fingerprint


def _in_trading_window(now_dt: datetime | None = None) -> bool:
    cur = now_dt or datetime.now(VN)
    if cur.weekday() >= 5:
        return False
    hhmm = cur.hour * 100 + cur.minute
    return (858 <= hhmm <= 1132) or (1258 <= hhmm <= 1502)


def _http_session() -> requests.Session:
    sess = requests.Session()
    retry = Retry(total=2, backoff_factor=0.3, status_forcelist=[500, 502, 503, 504], allowed_methods=["GET"])
    adapter = HTTPAdapter(pool_connections=4, pool_maxsize=8, max_retries=retry)
    sess.mount("https://", adapter)
    sess.headers.update(IBOARD_HEADERS)
    return sess


def _parse_iso_date(raw: Any) -> str | None:
    txt = str(raw or "").strip()
    if not txt:
        return None
    if len(txt) >= 10 and txt[4:5] in {"-", "/"} and txt[7:8] in {"-", "/"}:
        return txt[:10].replace("/", "-")
    if len(txt) >= 10 and txt[2:3] == "/" and txt[5:6] == "/":
        dd, mm, yyyy = txt[:2], txt[3:5], txt[6:10]
        if dd.isdigit() and mm.isdigit() and yyyy.isdigit():
            return f"{yyyy}-{mm}-{dd}"
    return None


def normalize_iboard_derivative(
    row: dict[str, Any],
    *,
    now_dt: datetime | None = None,
    sync_as_of: str | None = None,
) -> tuple[str, str, dict[str, Any], tuple[Any, ...], dict[str, Any]] | None:
    """Normalize one SSI iBoard index futures row into (ticker, as_of, Store patch, fingerprint, meta)."""
    if not isinstance(row, dict):
        return None
    if str(row.get("stockType") or "").strip().lower() != "f":
        return None
    raw_sym = str(row.get("stockSymbol") or "").strip().upper()
    if not (raw_sym.startswith("41I1") or raw_sym.startswith("41I2")):
        return None
    try:
        ticker = symbol(raw_sym)
    except ValueError:
        return None

    matched_px = _fin(row.get("matchedPrice"))
    ref_px = _fin(row.get("refPrice")) or _fin(row.get("priorClosePrice"))
    if (matched_px is None or matched_px <= 0) and (ref_px is None or ref_px <= 0):
        return None

    has_remote_clock = _fin(row.get("lastUpdated")) is not None
    if has_remote_clock:
        as_of = _safe_as_of(row.get("lastUpdated"), now_dt=now_dt)
    elif sync_as_of:
        as_of = sync_as_of
    else:
        as_of = _safe_as_of(None, now_dt=now_dt)

    patch: dict[str, Any] = {
        "exchange": "DER",
        "price_unit": "points",
        "quantity_unit": "contracts",
    }
    ceil_px = _fin(row.get("ceiling"))
    floor_px = _fin(row.get("floor"))
    if ref_px is not None and ref_px > 0:
        patch["reference"] = number(ref_px, "reference", minimum=0)
    if ceil_px is not None and ceil_px > 0:
        patch["ceiling"] = number(ceil_px, "ceiling", minimum=0)
    if floor_px is not None and floor_px > 0:
        patch["floor"] = number(floor_px, "floor", minimum=0)
    if any(k in patch for k in ("reference", "ceiling", "floor")):
        patch["market_as_of"] = as_of

    nm_qty = _fin(row.get("nmTotalTradedQty"))
    nm_val = _fin(row.get("nmTotalTradedValue"))
    last_qty = _fin(row.get("matchedVolume"))
    chg_pct = _fin(row.get("priceChangePercent"))
    oi = _fin(row.get("openInterest"))

    if matched_px is not None and matched_px > 0:
        price_val = number(matched_px, "price", minimum=0.000001)
        patch["price"] = price_val
        patch["price_as_of"] = as_of
        if chg_pct is not None:
            patch["change_pct"] = number(chg_pct / 100.0, "change_pct", minimum=None)
        elif ref_px and ref_px > 0:
            patch["change_pct"] = number(price_val / ref_px - 1.0, "change_pct", minimum=None)
        if nm_qty is not None and nm_qty >= 0:
            patch["volume"] = number(nm_qty, "volume", minimum=0)
        if nm_val is not None and nm_val >= 0:
            patch["total_value"] = number(nm_val, "total_value", minimum=0)
        if last_qty is not None and last_qty >= 0:
            patch["last_qty"] = number(last_qty, "last_qty", minimum=0)
    if oi is not None and oi >= 0:
        patch["open_interest"] = int(oi)

    bids = []
    asks = []
    for lvl in (1, 2, 3):
        bp = _fin(row.get(f"best{lvl}Bid"))
        bv = _fin(row.get(f"best{lvl}BidVol"))
        if bp is not None and bv is not None and bp > 0 and bv > 0:
            bids.append({"price": number(bp, "price", minimum=0), "quantity": number(bv, "quantity", minimum=0)})
        ap = _fin(row.get(f"best{lvl}Offer"))
        av = _fin(row.get(f"best{lvl}OfferVol"))
        if ap is not None and av is not None and ap > 0 and av > 0:
            asks.append({"price": number(ap, "price", minimum=0), "quantity": number(av, "quantity", minimum=0)})
    if bids or asks:
        patch["bids"] = bids
        patch["asks"] = asks
        order_book(patch)
        patch["book_as_of"] = as_of

    buy_fval = _fin(row.get("buyForeignValue"))
    sell_fval = _fin(row.get("sellForeignValue"))
    if buy_fval is not None and buy_fval >= 0:
        patch["foreign_buy_value"] = number(buy_fval, "foreign_buy_value", minimum=0)
    if sell_fval is not None and sell_fval >= 0:
        patch["foreign_sell_value"] = number(sell_fval, "foreign_sell_value", minimum=0)
    if any(k in patch for k in ("foreign_buy_value", "foreign_sell_value")):
        patch["foreign_as_of"] = as_of

    maturity = _parse_iso_date(row.get("maturityDate") or row.get("lastTradingDate"))
    meta = {
        "ticker": ticker,
        "maturity_date": maturity,
        "last_trading_date": maturity,
        "underlying_symbol": str(row.get("underlyingSymbol") or ("VN30" if ticker.startswith("41I1") else "VN100")).upper(),
        "symbol_name_vi": row.get("companyNameVi") or row.get("companyNameEn") or ticker,
    }
    fingerprint = (
        as_of[:10],
        patch.get("price"),
        patch.get("volume"),
        patch.get("open_interest"),
        tuple((b["price"], b["quantity"]) for b in bids),
        tuple((a["price"], a["quantity"]) for a in asks),
        patch.get("reference"),
    )
    return ticker, as_of, patch, fingerprint, meta


def poll_once(
    store,
    sess: requests.Session,
    fingerprints: dict[tuple[str, str], tuple[Any, ...]],
    *,
    boards: tuple[str, ...] = ("hose", "hnx", "upcom"),
    include_indices: bool = True,
    include_derivatives: bool = True,
) -> tuple[int, int]:
    """Fetch selected SSI iBoard endpoints, deduplicate unchanged snapshots, and ingest in bulk."""
    import json

    events: list[tuple[str, str, str, str, dict[str, Any]]] = []
    now_dt = datetime.now(VN)
    today_iso = now_dt.strftime("%Y-%m-%d")
    index_clocks: dict[str, str] = {}

    if include_indices:
        for ssi_code, canonical in INDEX_SPECS:
            resp = sess.get(f"{IBOARD_BASE}/exchange-index/{ssi_code}", timeout=8.0)
            resp.raise_for_status()
            raw = (resp.json() or {}).get("data")
            parsed = normalize_iboard_index(raw, canonical, now_dt=now_dt) if isinstance(raw, dict) else None
            if parsed is None:
                continue
            tk, as_of, patch, fp = parsed
            index_clocks[tk] = as_of
            key = ("index", tk)
            if fingerprints.get(key) == fp:
                continue
            fingerprints[key] = fp
            events.append((store.source, "index", tk, as_of, patch))

    for board in boards:
        resp = sess.get(f"{IBOARD_BASE}/stock/exchange/{board}?boardId=MAIN", timeout=12.0)
        resp.raise_for_status()
        rows = (resp.json() or {}).get("data") or []
        for row in rows:
            parsed = normalize_iboard_stock(row, board, now_dt=now_dt)
            if parsed is None:
                continue
            tk, as_of, patch, fp = parsed
            key = ("quote", tk)
            if fingerprints.get(key) == fp:
                continue
            fingerprints[key] = fp
            events.append((store.source, "quote", tk, as_of, patch))

    if include_derivatives:
        try:
            resp = sess.get(f"{IBOARD_BASE}/stock/exchange/fu", timeout=10.0)
            resp.raise_for_status()
            fu_rows = (resp.json() or {}).get("data") or []
            der_metas: list[tuple[str, str]] = []
            for row in fu_rows:
                raw_sym = str((row or {}).get("stockSymbol") or "").strip().upper()
                underlying = "VN30" if raw_sym.startswith("41I1") else ("VN100" if raw_sym.startswith("41I2") else "")
                spot_clock = index_clocks.get(underlying)
                sync_clock = spot_clock if (spot_clock and spot_clock[:10] == today_iso) else None
                parsed_der = normalize_iboard_derivative(row, now_dt=now_dt, sync_as_of=sync_clock)
                if parsed_der is None:
                    continue
                tk, as_of, patch, fp, meta = parsed_der
                if meta.get("maturity_date"):
                    der_metas.append((tk, json.dumps(meta, ensure_ascii=False)))
                key = ("quote", tk)
                if fingerprints.get(key) == fp:
                    continue
                fingerprints[key] = fp
                events.append((store.source, "quote", tk, as_of, patch))
            if der_metas:
                with store.db() as db:
                    db.execute("CREATE TABLE IF NOT EXISTS ssi_instruments(ticker TEXT PRIMARY KEY,payload TEXT)")
                    db.executemany("INSERT OR REPLACE INTO ssi_instruments(ticker,payload) VALUES(?,?)", der_metas)
        except Exception as exc:
            LOG.warning("SSI iBoard futures poll skipped (%s)", type(exc).__name__)

    if not events:
        return 0, 0
    res = store.ingest_batch(events)
    inserted = sum(1 for _, ok in res if ok)
    return len(events), inserted


def start_iboard_poller(
    store,
    stopped: threading.Event,
    *,
    fast_interval: float = 8.0,
    slow_mult: int = 3,
    off_hours_interval: float = 300.0,
) -> threading.Thread:
    """Start adaptive background SSI iBoard collector (never blocks server startup)."""
    fast_sec = max(5.0, float(fast_interval))
    slow_every = max(1, int(slow_mult))
    idle_sec = max(30.0, float(off_hours_interval))

    def run():
        sess = _http_session()
        fingerprints: dict[tuple[str, str], tuple[Any, ...]] = {}
        cycle = 0
        failures = 0
        store.collector_status = "CONNECTING"
        try:
            while not stopped.is_set():
                in_session = _in_trading_window()
                do_all = (cycle == 0) or (cycle % slow_every == 0)
                boards = ("hose", "hnx", "upcom") if do_all else ("hose",)
                try:
                    sent, inserted = poll_once(store, sess, fingerprints, boards=boards, include_indices=True)
                    failures = 0
                    store.collector_status = "RECEIVING" if (inserted > 0 or sent > 0 or bool(fingerprints)) else "CONNECTED_WAITING_DATA"
                except Exception as exc:
                    failures += 1
                    LOG.warning("SSI iBoard poll error (%s); backing off", type(exc).__name__)
                    store.collector_status = "RECONNECTING"
                    delay = min(120.0, 30.0 * (2 ** min(failures - 1, 2)))
                    if stopped.wait(delay):
                        break
                    continue

                cycle += 1
                wait_sec = fast_sec if in_session else idle_sec
                if stopped.wait(wait_sec):
                    break
        finally:
            sess.close()
            if stopped.is_set():
                store.collector_status = "STOPPED"

    thread = threading.Thread(target=run, daemon=True, name="ssi-iboard-poller")
    thread.start()
    return thread
