import tempfile
from datetime import datetime
from pathlib import Path
import unittest

from x10web.ssi_iboard_poller import (
    _safe_as_of,
    normalize_iboard_derivative,
    normalize_iboard_index,
    normalize_iboard_stock,
    poll_once,
)
from x10web.store import Store, VN


SAMPLE_VCB = {
    "stockSymbol": "VCB",
    "stockType": "s",
    "exchange": "hose",
    "refPrice": 50000,
    "ceiling": 53500,
    "floor": 46500,
    "matchedPrice": 49550,
    "matchedVolume": 100,
    "priceChangePercent": -0.9,
    "nmTotalTradedQty": 1732300,
    "nmTotalTradedValue": 86017140000,
    "openPrice": 49750,
    "highest": 49950,
    "lowest": 49550,
    "tradingDate": "20261126",
    "expectedLastUpdate": 1795659299342,
    "best1Bid": 49500,
    "best1BidVol": 278700,
    "best1Offer": 49550,
    "best1OfferVol": 1400,
    "best2Bid": 49450,
    "best2BidVol": 74600,
    "best2Offer": 49600,
    "best2OfferVol": 43600,
    "remainForeignQtty": 865058590,
    "buyForeignValue": 3413705000,
    "sellForeignValue": 6800089900,
}


class TestIboardPoller(unittest.TestCase):
    def test_normalize_stock_and_index_ingest_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "web.sqlite", source="SSI")
            now_dt = datetime.now(VN)
            stock_parsed = normalize_iboard_stock(SAMPLE_VCB, "hose", now_dt=now_dt)
            self.assertIsNotNone(stock_parsed)
            tk, as_of, patch, fp = stock_parsed
            self.assertEqual(tk, "VCB")
            self.assertEqual(patch["price"], 49550)
            self.assertEqual(len(patch["bids"]), 2)
            self.assertEqual(patch["session_ohlcv"]["date"], "2026-11-26")
            self.assertEqual(patch["price_as_of"], as_of)
            self.assertEqual(patch["book_as_of"], as_of)
            self.assertEqual(patch["foreign_as_of"], as_of)

            # Future timestamp guard must clamp without failing Store._prepare_event
            future_as_of = _safe_as_of(9999999999999, now_dt=now_dt)
            self.assertLessEqual(future_as_of[:19], now_dt.isoformat()[:19])

            idx_parsed = normalize_iboard_index(
                {
                    "indexId": "HNXIndex",
                    "exchange": "hnx",
                    "exchangeLabel": "HNX",
                    "indexValue": 228.66,
                    "changePercent": 0.53,
                    "advances": 21,
                    "declines": 18,
                    "nochanges": 12,
                    "allQty": 26202975,
                    "allValue": 345238211800,
                    "time": 1795659299342,
                },
                "HNXINDEX",
                now_dt=now_dt,
            )
            self.assertIsNotNone(idx_parsed)
            itk, ias_of, ipatch, _ = idx_parsed
            self.assertEqual(itk, "HNXINDEX")
            self.assertEqual(ipatch["advancing"], 21)

            res = store.ingest_batch([
                ("SSI", "quote", tk, as_of, patch),
                ("SSI", "index", itk, ias_of, ipatch),
            ])
            self.assertEqual([ok for _, ok in res], [True, True])
            latest = store.latest("quote", "VCB")
            self.assertEqual(len(latest), 1)
            self.assertEqual(latest[0]["price"], 49550)

    def test_poll_once_deduplicates_unchanged_rows(self):
        class FakeResp:
            def __init__(self, data):
                self._data = data
            def raise_for_status(self):
                return None
            def json(self):
                return {"data": self._data}

        class FakeSess:
            def __init__(self, row):
                self.row = row
            def get(self, url, timeout=10.0):
                return FakeResp([self.row])

        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "web.sqlite", source="SSI")
            fp_cache = {}
            sess = FakeSess(dict(SAMPLE_VCB))
            sent1, ins1 = poll_once(store, sess, fp_cache, boards=("hose",), include_indices=False, include_derivatives=False)
            self.assertEqual((sent1, ins1), (1, 1))
            # Unchanged poll skips DB write completely
            sent2, ins2 = poll_once(store, sess, fp_cache, boards=("hose",), include_indices=False, include_derivatives=False)
            self.assertEqual((sent2, ins2), (0, 0))
            # Changed price triggers write cleanly
            sess.row["matchedPrice"] = 49600
            sent3, ins3 = poll_once(store, sess, fp_cache, boards=("hose",), include_indices=False, include_derivatives=False)
            self.assertEqual((sent3, ins3), (1, 1))
            self.assertEqual(store.latest("quote", "VCB")[0]["price"], 49600)

    def test_normalize_derivative_filters_bonds_and_syncs_index_clock(self):
        vn30_f = {
            "stockSymbol": "41I1GC000",
            "stockType": "f",
            "matchedPrice": 1733.5,
            "refPrice": 1769.9,
            "priceChangePercent": -2.06,
            "nmTotalTradedQty": 250000,
            "openInterest": 38017,
            "maturityDate": "17/12/2026",
            "best1Bid": 1733.4, "best1BidVol": 100,
            "best1Offer": 1733.6, "best1OfferVol": 50,
            "underlyingSymbol": "VN30",
        }
        bond_f = {
            "stockSymbol": "41B5GC000",
            "stockType": "f",
            "refPrice": 102893,
            "maturityDate": "17/12/2026",
        }
        now_dt = datetime.now(VN)
        sync_iso = now_dt.isoformat()
        parsed = normalize_iboard_derivative(vn30_f, now_dt=now_dt, sync_as_of=sync_iso)
        self.assertIsNotNone(parsed)
        tk, as_of, patch, _fp, meta = parsed
        self.assertEqual(tk, "41I1GC000")
        self.assertEqual(as_of, sync_iso)
        self.assertEqual(patch["exchange"], "DER")
        self.assertEqual(patch["price_unit"], "points")
        self.assertEqual(patch["price"], 1733.5)
        self.assertEqual(patch["open_interest"], 38017)
        self.assertEqual(meta["maturity_date"], "2026-12-17")
        self.assertIsNone(normalize_iboard_derivative(bond_f, now_dt=now_dt))


if __name__ == "__main__":
    unittest.main()
