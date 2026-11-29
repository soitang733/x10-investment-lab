"""Screen-clock regression: metadata refresh is not a new execution price."""
from datetime import datetime
import unittest
from x10web.market_status import quote_clock
from x10web.store import VN


class MarketClockTests(unittest.TestCase):
    def test_metadata_does_not_refresh_the_last_price_clock(self):
        rows=[{'price':45000,'price_as_of':'2026-11-20T14:45:00+07:00','as_of':'2026-11-20T15:33:00+07:00'}]
        result=quote_clock(rows,datetime(2026,11,20,15,39,tzinfo=VN))
        self.assertEqual(result['quote_window'],'OUTSIDE_STANDARD_WINDOW')
        self.assertEqual(result['latest_price_update'],rows[0]['price_as_of'])
        self.assertEqual(result['quote_freshness_seconds'],30)

    def test_standard_window_and_break_are_different(self):
        for hour,minute,expected in [(9,0,True),(11,29,True),(11,30,False),(12,0,False),(13,0,True),(15,0,False)]:
            result=quote_clock([],datetime(2026,11,20,hour,minute,tzinfo=VN))
            self.assertEqual(result['quote_window']=='STANDARD_WINDOW',expected)

    def test_weekend_is_outside_window_and_missing_price_remains_missing(self):
        result=quote_clock([{'as_of':'2026-11-21T10:00:00+07:00'}],datetime(2026,11,21,10,tzinfo=VN))
        self.assertEqual(result['quote_window'],'OUTSIDE_STANDARD_WINDOW')
        self.assertIsNone(result['latest_price_update'])


if __name__=='__main__':unittest.main()
