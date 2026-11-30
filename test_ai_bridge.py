"""Offline checks for the X10 Gemini/Tavily bridge. No network, no real keys."""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from x10web import research
from x10web.store import Store, timestamp
from web_platform import Handler
from stock_report import analysis_context

ENV = ('GEMINI_API_KEY', 'GEMINI_FALLBACK_API_KEYS', 'TAVILY_API_KEY', 'X10_AI_RELAY_URL', 'X10_AI_RELAY_SECRET')


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in ENV}
    env.update(extra)
    return patch.dict(os.environ, env, clear=True)


class AdapterTests(unittest.TestCase):
    def test_missing_or_placeholder_keys_leave_provider_disabled(self):
        with clean_env():
            adapter = research.existing_adapter()
            self.assertIsNone(adapter.provider)
            self.assertEqual(research.status(adapter)['status'], 'MISSING_GEMINI_CREDENTIALS')
        with clean_env(GEMINI_API_KEY='replace_me', TAVILY_API_KEY='your_key'):
            self.assertIsNone(research.existing_adapter().provider)
            self.assertFalse(research.status(research.existing_adapter())['news_configured'])

    def test_configured_status_never_exposes_values(self):
        with clean_env(GEMINI_API_KEY='unit-test-secret', TAVILY_API_KEY='unit-test-news'):
            adapter = research.existing_adapter()
            self.assertIsNotNone(adapter.provider)
            state = research.status(adapter)
            self.assertEqual(state['status'], 'CONFIGURED')
            self.assertTrue(state['news_configured'])
            self.assertNotIn('unit-test-secret', repr(state))
            self.assertNotIn('unit-test-news', repr(state))

    def test_fallback_key_alone_enables_provider(self):
        with clean_env(GEMINI_FALLBACK_API_KEYS='unit-test-fallback'):
            self.assertIsNotNone(research.existing_adapter().provider)

    def test_provider_adds_ssi_contract_and_forwards_to_original_research(self):
        seen = []
        with patch('stock_research._sources',return_value=[]),patch('stock_ai_reply.generate_content',side_effect=lambda prompt,**kw:(seen.append(prompt) or ('ok',[]))),patch('stock_research.investment_research',side_effect=AssertionError('Legacy DNSE prompt must not be used')),patch('stock_ai_reply.latest_trade',side_effect=AssertionError('DNSE must not be queried')):
            result = research.existing_provider({'ticker':'FPT','dnse_trade_price_unit':'thousand_vnd','latest_trade_raw':{'matchPrice':45}},'why?')
        self.assertEqual(result,('ok',[]))
        self.assertIn('why?',seen[0])
        self.assertIn('VND_per_share',seen[0])
        self.assertNotIn('thousand_vnd',seen[0])
        self.assertNotIn('matchPrice',seen[0])
        self.assertIn('CHỈ diễn giải', seen[0])
        self.assertIn('X10 sẽ tự chèn khối số liệu định lượng', seen[0])

    def test_stock_answer_always_includes_deterministic_fa_ta_evidence(self):
        context = {
            'signal_from_rule_engine': {
                'ticker': 'ACV', 'company_name': 'Cảng Hàng không Việt Nam', 'exchange': 'UPCOM',
                'industry': 'Vận tải', 'signal_date': '2026-11-27', 'close': 35300,
                'volume': 383300, 'volume_ratio': 0.65295, 'return_3m': -0.1635,
                'return_6m': -0.1959, 'return_12m': -0.33396, 'fa_score': 64.1025,
                'fa_coverage': 0.45416, 'quality_score': 75, 'growth_score': 46.666,
                'roe': 0.192, 'roa': 0.1482, 'profit_margin': 0.4813,
                'profit_growth': 0.06754, 'revenue_cagr_3y': 0.2333, 'ta_score': 0,
                'ma20': 38310, 'ma50': 39628, 'ma100': 40152, 'ma200': 43287.5,
                'trend_pass': 0, 'momentum_pass': 0, 'rs_6m': -0.07825, 'rs_pass': 0,
                'breakout_pass': 0, 'volume_pass': 0, 'unified_score': 11.281,
                'final_action': 'WATCH', 'market_bull': 0, 'price_fresh': 1,
            },
            'latest_daily_price': {'date': '2026-11-27', 'high': 35900, 'low': 34800, 'volume': 383300},
        }
        block = research._stock_evidence_block(context)
        self.assertIn('KẾT QUẢ ĐỊNH LƯỢNG X10', block)
        self.assertIn('Điểm FA: 64,1/100', block)
        self.assertIn('Độ phủ dữ liệu: 45,4%', block)
        self.assertIn('Điểm TA: 0,0/100', block)
        self.assertIn('MA200: 43.288 đồng/cp · Giá dưới MA200', block)
        self.assertIn('Hiệu suất 3/6/12 tháng theo phiên tín hiệu: -16,4% · -19,6% · -33,4%', block)
        self.assertIn('Điểm tổng hợp: 11,3/100', block)

        with patch('stock_research._sources', return_value=[]), patch(
            'stock_ai_reply.generate_content', return_value=('AI DIỄN GIẢI\nCác chỉ báo cho thấy xu hướng yếu.', [])
        ):
            answer, _ = research.existing_provider(context, 'Phân tích ACV')
        self.assertTrue(answer.startswith('KẾT QUẢ ĐỊNH LƯỢNG X10'))
        self.assertIn('AI DIỄN GIẢI', answer)

    def test_stock_evidence_keeps_price_sessions_separate_and_unknowns_explicit(self):
        signal = {
            'ticker': 'ACV', 'signal_date': '2026-11-27', 'close': 35300,
            'ma20': 36000, 'ta_status': 'DATA_REVIEW', 'ta_score': 0,
            'unified_score': 10, 'trend_pass': 0, 'volume_ratio': 0.65,
        }
        price = {'date': '2026-11-30 00:00:00', 'close': 36800, 'high': 37000, 'low': 36100, 'volume': 432100}
        context = {'signal_from_rule_engine': signal, 'latest_daily_price': price}
        block = research._stock_evidence_block(context)
        self.assertIn('Phiên tín hiệu: 2026-11-27', block)
        self.assertIn('Phiên giá đóng cửa gần nhất: 2026-11-30', block)
        self.assertIn('Đóng cửa: 36.800 đồng/cp · Cao: 37.000 đồng/cp', block)
        self.assertIn('Giá dùng cho TA 35.300 đồng/cp', block)
        self.assertIn('Giá dưới MA20', block)
        self.assertIn('Điểm TA: Chưa có dữ liệu · Xu hướng: Chưa đủ dữ liệu', block)
        self.assertIn('Điểm tổng hợp: Chưa có dữ liệu', block)
        self.assertIn('Điều kiện thị trường: Chưa đủ dữ liệu', block)
        signal.update(ta_status='READY', market_bull=0)
        ready = research._stock_evidence_block(context)
        self.assertIn('Điểm TA: 0,0/100 · Xu hướng: Chưa đạt', ready)
        self.assertIn('Điều kiện thị trường: Phòng thủ', ready)

    def test_provider_output_never_leaks_internal_context_labels(self):
        raw = 'live_market_ssi: null; market_summary DATA_REVIEW MISSING_TA user_portfolio'
        clean = research._humanize_output(raw)
        for internal in ('live_market_ssi', 'market_summary', 'DATA_REVIEW', 'MISSING_TA', 'user_portfolio', 'null'):
            self.assertNotIn(internal, clean)
        self.assertIn('dữ liệu SSI trong phiên', clean)
        self.assertIn('danh mục mô phỏng', clean)

    def test_relay_mode_forwards_prompt_and_secret_without_exposing_secret(self):
        captured = {}
        class FakeResp:
            ok = True
            status_code = 200
            def json(self):
                return {'answer': 'Phan tich arbitrage VN30 ok', 'model': 'gemini-3.1-flash-lite', 'region': 'sin1'}

        def fake_post(url, headers=None, json=None, timeout=None):
            captured['url'] = url
            captured['headers'] = headers
            captured['json'] = json
            return FakeResp()

        with clean_env(X10_AI_RELAY_URL='https://x10.example.com/api/gemini-ai', X10_AI_RELAY_SECRET='relay-secret-xyz'):
            adapter = research.existing_adapter()
            self.assertIsNotNone(adapter.provider)
            self.assertTrue(research.status(adapter)['relay'])
            with patch('stock_research._sources', return_value=[]), patch('requests.post', side_effect=fake_post), patch('stock_ai_reply.generate_content', side_effect=AssertionError('direct generate_content must not run when relay active')):
                ans, srcs = research.existing_provider({'ticker': 'FPT'}, 'co arbitrage ko?')
        self.assertEqual(ans, 'Phan tich arbitrage VN30 ok')
        self.assertEqual(srcs, [])
        self.assertEqual(captured['url'], 'https://x10.example.com/api/gemini-ai')
        self.assertEqual(captured['headers']['X-X10-Relay-Secret'], 'relay-secret-xyz')
        self.assertIn('co arbitrage ko?', captured['json']['prompt'])


class MissingDataContextTests(unittest.TestCase):
    def test_analysis_context_keeps_decision_grade_fa_ta_fields(self):
        signal = {
            'ticker': 'ACV', 'ma100': 40152, 'rs_6m': -0.078, 'rs_pass': 0,
            'market_bull': 0, 'effective_fa': 56.4, 'unified_score': 11.3,
            'unified_rank': None, 'entry_eligible': 0, 'price_fresh': 1,
            'exit_reason_code': 'PRICE_BELOW_MA|SCORE_BELOW_EXIT',
        }
        result = analysis_context({'signal': signal})['signal_from_rule_engine']
        for key in ('ma100', 'rs_6m', 'rs_pass', 'market_bull', 'effective_fa',
                    'unified_score', 'unified_rank', 'entry_eligible', 'price_fresh',
                    'exit_reason_code'):
            self.assertIn(key, result)
            self.assertEqual(result[key], signal[key])

    def test_context_without_rule_engine_data_marks_sections_unavailable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root / 'market.sqlite')
            now = timestamp()
            store.ingest('SSI', 'quote', 'FPT', now, {'price': 106, 'price_as_of': now, 'exchange': 'HOSE'})
            handler = object.__new__(Handler)
            handler.store = store
            handler.database_path = root / 'absent.sqlite'
            handler.signals_database_path = root / 'absent-signals.sqlite'
            context = handler.research_context('FPT')
        self.assertIsNone(context['signal_from_rule_engine']['final_action'])
        self.assertEqual(context['signal_from_rule_engine']['ticker'], 'FPT')
        self.assertEqual(set(context['unavailable_sections']),
                         {'rule_engine_signals', 'adjusted_history', 'financial_reports'})
        self.assertIsNone(context['latest_daily_price'])
        self.assertIsNotNone(context['ssi_market_snapshot'])


    def test_market_research_context_includes_both_vn30_vn100_live_ssi_and_liquid_leaders(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root / 'market.sqlite')
            now = timestamp()
            store.ingest('SSI', 'index', 'VNINDEX', now, {'price': 1628.37, 'change_pct': -0.035, 'price_as_of': now})
            store.ingest('SSI', 'index', 'VN30', now, {'price': 1726.51, 'change_pct': -0.029, 'price_as_of': now})
            store.ingest('SSI', 'quote', 'FPT', now, {
                'price': 45150, 'change_pct': -0.0195, 'price_as_of': now,
                'exchange': 'HOSE', 'foreign_buy_value': 2e10, 'foreign_sell_value': 1e10, 'foreign_as_of': now,
            })
            handler = object.__new__(Handler)
            handler.store = store
            handler.database_path = root / 'absent.sqlite'
            handler.signals_database_path = root / 'absent-signals.sqlite'
            handler.analysis_dir = root
            handler.derivative_basis = lambda: [
                {'ticker': '41I2GC000', 'underlying_index': 'VN100', 'status': 'UNAVAILABLE', 'expiry': '2026-12-17', 'days_to_expiry': 21, 'display_pair': {'spot': 1707.45, 'future': 1705.6, 'basis': -1.85, 'market_state': 'DISCOUNT'}, 'basis_trend': {'state': 'STABLE'}, 'basis_anomaly': None},
                {'ticker': '41I1GC000', 'underlying_index': 'VN30', 'status': 'UNAVAILABLE', 'expiry': '2026-12-17', 'days_to_expiry': 21, 'display_pair': {'spot': 1778.58, 'future': 1769.9, 'basis': -8.68, 'market_state': 'DISCOUNT'}, 'basis_trend': {'state': 'STABLE'}, 'basis_anomaly': None},
            ]
            fake_items = [
                {'ticker': 'VGR', 'exchange': 'UPCOM', 'unified_score': 92, 'trading_value': 5e7, 'final_action': 'WATCH'},
                {'ticker': 'FPT', 'exchange': 'HOSE', 'unified_score': 70, 'trading_value': 5e11, 'final_action': 'WATCH'},
            ]
            with patch('web_platform.discover', return_value={'as_of': '2026-11-25', 'count': 2, 'breadth': {}, 'sectors': [], 'items': fake_items}), patch.object(Handler, 'market_summary', return_value={'status': 'OK'}):
                ctx = handler.market_research_context(types.SimpleNamespace(user_id=1), 'Phái sinh VN30 & VN100 thế nào?')
        self.assertEqual([r['ticker'] for r in ctx['derivatives_by_index']['VN30']], ['41I1GC000'])
        self.assertEqual([r['ticker'] for r in ctx['derivatives_by_index']['VN100']], ['41I2GC000'])
        self.assertEqual([r['ticker'] for r in ctx['derivatives_front']], ['41I1GC000', '41I2GC000'])
        self.assertEqual([r['ticker'] for r in ctx['discover_overview']['top_unified_leaders']], ['FPT'])
        self.assertEqual(len(ctx['live_market_ssi']['indices']), 2)
        self.assertEqual(ctx['live_market_ssi']['foreign_flow']['net_value'], 1e10)


if __name__ == '__main__':
    unittest.main()
