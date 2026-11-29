"""Server-side SSI FCData adapter using SSI's own streaming client.

References: SSI python-fcdata and FCData streaming documentation.
No FastConnect Trading client or real-order endpoint is imported.
"""
from __future__ import annotations
from datetime import datetime
import json
import logging
import os
import threading
import time
from types import SimpleNamespace
from .analytics import number, order_book
from .store import Store, VN, timestamp

LOG = logging.getLogger(__name__)


def normalize(message: dict) -> tuple[str, str, str, dict]:
    if not isinstance(message, dict):
        raise ValueError("SSI message must be an object")
    row = message.get("Content", message)
    if isinstance(row, str):
        row = json.loads(row)
    if not isinstance(row, dict):
        raise ValueError("SSI content must be an object")
    row = {str(k).lower(): v for k, v in row.items()}
    kind = str(row.get("rtype") or message.get("DataType") or "").upper()
    day = datetime.strptime(str(row["tradingdate"]), "%d/%m/%Y").date()
    clock = datetime.strptime(str(row["time"]), "%H:%M:%S").time()
    as_of = timestamp(datetime.combine(day, clock, VN).isoformat())
    ticker = str(row.get("symbol") or row.get("indexid") or "")
    exchange = row.get("exchange") or row.get("marketid")
    payload = {"session": row.get("tradingsession"), "exchange": exchange,
               "price_unit": "index_points" if kind == "MI" else "points" if exchange == "DER" else "VND",
               "quantity_unit": "contracts" if exchange == "DER" else "shares"}
    mapping = {"LastPrice": "price", "RatioChange": "change_pct", "TotalVol": "volume", "TotalVal": "total_value", "RefPrice": "reference"}
    if kind in {"X", "X-QUOTE"}:
        for prefix, name in (("Bid", "bids"), ("Ask", "asks")):
            payload[name] = [{"price": number(row.get(f"{prefix.lower()}price{i}", 0), "price", minimum=0),
                              "quantity": number(row.get(f"{prefix.lower()}vol{i}", 0), "quantity", minimum=0)} for i in range(1, 4)]
        order_book(payload)  # Reject crossed/invalid books before storage.
        payload["book_as_of"] = as_of
    if kind == "R":
        mapping = {"FBuyVal": "foreign_buy_value", "FSellVal": "foreign_sell_value", "TotalRoom": "foreign_room_total", "CurrentRoom": "foreign_room_remaining"}
        for alternate, name in (("buyval", "foreign_buy_value"), ("sellval", "foreign_sell_value")):
            if row.get(alternate) is not None:
                payload[name] = number(row[alternate], alternate, minimum=0)
        payload["foreign_as_of"] = as_of
    elif kind == "MI":
        mapping = {"IndexValue": "price", "RatioChange": "change_pct", "TotalValue": "total_value", "TotalQtty": "volume", "Advances": "advancing", "Declines": "declining", "NoChanges": "unchanged"}
    elif kind not in {"X", "X-QUOTE", "X-TRADE"}:
        raise ValueError("unsupported SSI message type")
    for key, name in mapping.items():
        if row.get(key.lower()) is not None:
            payload[name] = number(row[key.lower()], key, minimum=None if name == "change_pct" else 0)
    if kind in {"X", "X-TRADE", "MI"}:
        if "price" in payload:
            payload["price_as_of"] = as_of
    # SSI publishes RatioChange in percentage points, not fractional returns.
    if "change_pct" in payload:
        payload["change_pct"] /= 100
    if kind == "X" and all(row.get(k) is not None for k in ("open","high","low","lastprice","totalvol")):
        candle = {k: number(row[k], k, minimum=0) for k in ("open","high","low")}
        candle.update(close=number(row["lastprice"],"lastprice",minimum=0),volume=number(row["totalvol"],"totalvol",minimum=0),date=day.isoformat(),provisional=True)
        if min(candle[k] for k in ("open","high","low","close")) > 0 and candle["high"] >= max(candle["open"],candle["close"]) and candle["low"] <= min(candle["open"],candle["close"]):
            payload.update(session_ohlcv=candle,candle_as_of=as_of)
    return "index" if kind == "MI" else "quote", ticker, as_of, payload


class SSIIngestor:
    def __init__(self, store: Store):
        self.store = store
        self.lock = threading.Lock()

    def receive(self, message: dict) -> tuple[int, bool]:
        kind, ticker, as_of, patch = normalize(message)
        with self.lock:
            return self.store.ingest("SSI", kind, ticker, as_of, patch)


class TokenClient:
    """The small interface required by SSI's stream, with bounded token HTTP."""
    def __init__(self, consumer_id: str, secret: str):
        self.consumer_id, self.secret = consumer_id, secret
        self.token, self.until = None, 0.

    def _get_access_token(self):
        import requests
        if self.token and time.monotonic() < self.until:
            return self.token
        response = requests.post("https://fc-data.ssi.com.vn/api/v2/Market/AccessToken",
                                 json={"consumerID": self.consumer_id, "consumerSecret": self.secret}, timeout=(5, 15), allow_redirects=False)
        try:
            if response.status_code != 200:
                raise RuntimeError(f"SSI authentication HTTP {response.status_code}")
            result = response.json()
            data = result.get("data") or {}
            token = data.get("accessToken")
            if result.get("status") != 200 or not isinstance(token, str) or not token:
                raise RuntimeError("SSI authentication denied")
            self.token, self.until = token, time.monotonic() + 300
            return token
        finally:
            response.close()


def start_ssi(store: Store, stopped: threading.Event) -> threading.Thread | None:
    from importlib.util import find_spec
    consumer, secret = os.getenv("SSI_CONSUMER_ID", ""), os.getenv("SSI_CONSUMER_SECRET", "")
    if not consumer or not secret:
        store.collector_status = "MISSING_CREDENTIALS"
        return None
    if find_spec("ssi_fc_data") is None:
        store.collector_status = "MISSING_OFFICIAL_CLIENT"
        return None
    # Explicit channels; credentials and access tokens never reach the web client.
    channels = os.getenv("SSI_CHANNELS", "X:ALL;R:ALL;MI:VNINDEX-VN30")
    if len(channels) > 1000 or not all(part.split(":")[0] in {"X", "X-QUOTE", "X-TRADE", "R", "MI"} for part in channels.split(";")):
        raise ValueError("Only market-data subscriptions are allowed")

    def run():
        from ssi_fc_data.fc_md_stream import MarketDataStream
        config = SimpleNamespace(auth_type="Bearer", url="https://fc-data.ssi.com.vn/", stream_url="https://fc-datahub.ssi.com.vn/")
        ingestor = SSIIngestor(store)
        delay = 2
        attempts = 0
        while not stopped.is_set() and attempts < 6:
            attempts += 1
            store.collector_status = "CONNECTING"
            disconnected = threading.Event()
            stream = None
            try:
                def receive(message):
                    try:
                        ingestor.receive(message)
                        store.collector_status = "RECEIVING"
                    except (ValueError, KeyError, TypeError):
                        LOG.warning("Discarded malformed SSI market message")
                def error(_error):
                    LOG.warning("SSI stream disconnected; bounded reconnect scheduled")
                    disconnected.set()
                stream = MarketDataStream(config, TokenClient(consumer, secret), on_close=disconnected.set)
                stream.start(receive, error, channels)
                while not stopped.wait(1) and not disconnected.is_set():
                    pass
            except Exception as exc:
                # Never log provider response bodies or exception strings containing tokens.
                LOG.warning("SSI collector unavailable (%s)", type(exc).__name__)
                store.collector_status = "DISCONNECTED"
            finally:
                if stream is not None and hasattr(stream, "connection"):
                    try:
                        stream.connection.close()
                    except Exception:
                        pass
            if stopped.wait(delay):
                return
            delay = min(60, delay * 2)
        store.collector_status = "STOPPED" if stopped.is_set() else "RETRY_LIMIT_REACHED"
    thread = threading.Thread(target=run, name="ssi-market-data", daemon=True)
    thread.start()
    return thread
