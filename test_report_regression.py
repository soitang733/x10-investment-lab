"""Run unchanged original report assertions against controlled, frozen inputs.

The original test_stock_report reads today's mutable analysis_data. Its old P/E
assertions are snapshot assertions, not a price-update regression. This adapter
reuses those exact assertions and original rendering with a named fixture API.
"""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import test_stock_report as original
import stock_report

FIXTURES = Path(__file__).resolve().parent / 'tests' / 'fixtures' / 'report_contexts.json'


class FrozenReportTests(original.StockReportTests):
    __unittest_skip__ = False

    def setUp(self):
        self.contexts = json.loads(FIXTURES.read_text(encoding='utf-8'))['contexts']
        mapping = {'/v1/signal':'signal','/v1/latest':'price','/v1/snapshot':'snapshot',
                   '/v1/benchmark':'benchmark','/v1/actions':'actions','/v1/industry-valuation':'industry_valuation'}
        def api(path, params=None):
            params = params or {}
            context = self.contexts[params.get('ticker') or 'HHP']
            key = ('annual' if params.get('period')=='annual' else 'quarterly') if path=='/v1/financials' else mapping[path]
            return {'data':copy.deepcopy(context.get(key))}
        self.addCleanup(patch.stopall)
        patch.object(original, 'local_api', api).start()

    def test_price_change_revalues_display_without_mutating_rule_signal(self):
        context = copy.deepcopy(self.contexts['VPI'])
        before = copy.deepcopy(context['signal'])
        first = stock_report.display_valuation(context)
        context['price']['close'] *= 1.1
        after = stock_report.display_valuation(context)
        self.assertAlmostEqual(after['pe_ttm'],first['pe_ttm']*1.1)
        self.assertEqual(context['signal'],before)
        self.assertTrue(after['display_only_not_used_in_fa_signal_or_backtest'])

    def test_zero_or_missing_eps_is_unavailable_not_zero_pe(self):
        context = copy.deepcopy(self.contexts['VPI'])
        for eps in (0,None):
            context['snapshot']['eps_ttm'] = eps
            value = stock_report.display_valuation(context)
            self.assertIsNone(value['pe_ttm'])
            self.assertEqual(value['source'],'unavailable')


if __name__ == '__main__':
    unittest.main()
