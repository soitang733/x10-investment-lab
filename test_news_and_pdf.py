"""Unit and HTTP integration tests for web news scraping and A4 PDF report generation."""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import pymupdf

from web_platform import Handler, WebHTTPServer
from x10web import news_scraper, pdf_report, report_commentary
from x10web.store import Store


class NewsScraperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "store.sqlite", source="SSI")

    def test_url_allowlist_blocks_ssrf_and_untrusted_hosts(self):
        for bad in (
            "",
            "file:///etc/passwd",
            "ftp://cafef.vn/rss",
            "http://127.0.0.1:8870/health",
            "http://localhost/admin",
            "https://169.254.169.254/latest/meta-data",
            "https://evil.example.com/cafef.vn",
        ):
            with self.assertRaises(ValueError):
                news_scraper.validate_news_url(bad)

        self.assertEqual(
            news_scraper.validate_news_url("https://cafef.vn/fpt.html"),
            "https://cafef.vn/fpt.html",
        )

    def test_brand_confirm_noise_filter_sentiment_and_dedup(self):
        self.assertTrue(
            news_scraper.is_company_confirmed(
                {"title": "Lợi nhuận quý 4 của Tập đoàn FPT tăng kỷ lục", "summary": "", "url": "https://cafef.vn/a.chn"},
                "FPT",
                "Công ty Cổ phần FPT",
            )
        )
        self.assertFalse(
            news_scraper.is_company_confirmed(
                {"title": "VN-Index giữ vững sắc xanh phiên chiều", "summary": "Nhóm ngân hàng hút tiền", "url": "https://cafef.vn/b.chn"},
                "FPT",
                "Công ty Cổ phần FPT",
            )
        )
        self.assertFalse(
            news_scraper.is_financial_relevant(
                {"title": "Học sinh FPT School Cần Thơ tham dự giải bóng đá học đường", "summary": "", "url": "https://vnexpress.net/the-thao/a-123.html"}
            )
        )
        self.assertTrue(
            news_scraper.is_financial_relevant(
                {"title": "FPT lập kỷ lục doanh thu phần mềm và chia cổ tức tiền mặt", "summary": "Cổ phiếu tăng mạnh", "url": "https://cafef.vn/fpt-188261124205750774.chn"}
            )
        )

        pos = news_scraper.classify_article("FPT lập kỷ lục doanh thu, khối ngoại mua ròng mạnh")
        neg = news_scraper.classify_article("Cảnh báo rủi ro nợ xấu tăng và cổ phiếu nằm sàn")
        self.assertEqual(pos["sentiment"], "positive")
        self.assertEqual(neg["sentiment"], "negative")

        # Deduplication prefers CafeF over Google News for near-identical headline
        articles = [
            news_scraper._make_item(
                title="FPT lập kỷ lục doanh thu quý 4 năm nay - Google News",
                url="https://news.google.com/rss/articles/abc",
                source="Google News",
                published_at="2026-11-25 10:00",
            ),
            news_scraper._make_item(
                title="FPT lập kỷ lục doanh thu quý 4 năm nay",
                url="https://cafef.vn/fpt-lap-ky-luc-188261125100000111.chn",
                source="CafeF",
                published_at="",
            ),
        ]
        deduped = news_scraper.deduplicate_articles([a for a in articles if a])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["feed_source"], "CafeF")
        self.assertEqual(deduped[0]["published_at"], "2026-11-25 10:00")

    def test_news_cache_and_refresh_bypass(self):
        sample = [
            {
                "title": "FPT đạt tăng trưởng lợi nhuận ấn tượng trong năm tài chính",
                "url": "https://cafef.vn/fpt-188261125090000001.chn",
                "source": "CafeF",
                "feed_source": "CafeF",
                "published_at": "2026-11-25 09:00",
                "summary": "Lợi nhuận tăng 18%",
                "sentiment": "positive",
                "sentiment_label": "Tích cực",
                "category": "KQKD",
            }
        ]
        calls = []

        def fake_scrape(ticker, company_name="", limit=20):
            calls.append(ticker)
            return sample

        with patch.object(news_scraper, "scrape_ticker_news", side_effect=fake_scrape):
            res1 = news_scraper.get_news(self.store, scope="stock", ticker="FPT")
            self.assertFalse(res1["cached"])
            self.assertEqual(res1["count"], 1)
            res2 = news_scraper.get_news(self.store, scope="stock", ticker="FPT")
            self.assertTrue(res2["cached"])
            self.assertEqual(len(calls), 1)
            res3 = news_scraper.get_news(self.store, scope="stock", ticker="FPT", refresh=True)
            self.assertFalse(res3["cached"])
            self.assertEqual(len(calls), 2)

    def test_sentiment_thu_hep_da_giam_and_investor_digest_brief(self):
        vjc_bounce = news_scraper.classify_article(
            "Hai mã VJC và VIC hỗ trợ, VN-Index thu hẹp đà giảm trong phiên chiều 25/11"
        )
        self.assertEqual(vjc_bounce["sentiment"], "positive")

        articles = [
            {
                "title": "Vietjet (VJC) mở rộng mạng bay quốc tế, doanh thu 6 tháng tăng 18%",
                "summary": "Lượng khách quốc tế phục hồi giúp biên lợi nhuận cải thiện.",
                "url": "https://cafef.vn/vjc-1.chn",
                "source": "CafeF",
                "published_at": "2026-09-07 07:21",
                "sentiment": "positive",
                "sentiment_label": "Tích cực",
            },
            {
                "title": "VJC công bố kế hoạch tăng đội tàu bay thân rộng năm 2027",
                "summary": "Doanh nghiệp kỳ vọng đón sóng du lịch Đông Bắc Á.",
                "url": "https://vneconomy.vn/vjc-2.htm",
                "source": "VnEconomy",
                "published_at": "2026-08-20 10:15",
                "sentiment": "neutral",
                "sentiment_label": "Trung tính",
            },
            {
                "title": "Cổ phiếu VJC biến động mạnh cuối năm ngoái",
                "summary": "Áp lực tỷ giá ngắn hạn.",
                "url": "https://cafef.vn/vjc-old.chn",
                "source": "CafeF",
                "published_at": "2025-11-25 15:35",
                "sentiment": "negative",
                "sentiment_label": "Tiêu cực",
            },
        ]
        digest = news_scraper.build_news_digest(articles, scope="stock", ticker="VJC", use_ai=False)
        self.assertEqual(digest["synthesis_mode"], "extractive")
        self.assertNotIn("Tổng hợp 3 tin mới về", digest["executive_summary"])
        self.assertIn("2026", digest["headline"] + digest["executive_summary"] + digest["freshness_note"])
        self.assertGreaterEqual(len(digest["takeaways"]), 2)
        self.assertTrue(all("2025-11-25" not in tw["published_at"] for tw in digest["takeaways"]))
        self.assertTrue(digest["freshness_note"])
        self.assertTrue(digest["watch_point"])

        mocked_json = json.dumps({
            "headline": "Vietjet hưởng lợi mở rộng mạng bay quốc tế",
            "executive_summary": "Vietjet ghi nhận doanh thu bán niên tăng 18% nhờ mạng bay quốc tế phục hồi.",
            "takeaways": [
                {"tag": "KQKD", "tone": "positive", "text": "Doanh thu nửa đầu năm tăng 18% nhờ khách quốc tế.", "article_idx": 1},
                {"tag": "Động lực", "tone": "neutral", "text": "Kế hoạch mở rộng đội tàu bay thân rộng giai đoạn 2027.", "article_idx": 2},
            ],
            "watch_point": "Theo dõi biên lợi nhuận trước biến động tỷ giá và giá nhiên liệu.",
        }, ensure_ascii=False)
        from x10web import research as web_research
        with (
            patch.object(web_research, "_relay_configured", return_value=True),
            patch.object(web_research, "_generate_via_relay", return_value=mocked_json),
        ):
            ai_digest = news_scraper.build_news_digest(articles, scope="stock", ticker="VJC", use_ai=True)
        self.assertEqual(ai_digest["synthesis_mode"], "ai")
        self.assertEqual(ai_digest["headline"], "Vietjet hưởng lợi mở rộng mạng bay quốc tế")
        self.assertEqual(ai_digest["takeaways"][0]["url"], "https://cafef.vn/vjc-1.chn")
        self.assertEqual(ai_digest["takeaways"][1]["source"], "VnEconomy")


class PdfReportTests(unittest.TestCase):
    def _sample_stock_bundle(self):
        dates = [f"2026-{m:02d}-{d:02d}" for m in (9, 10, 11) for d in range(1, 21)][:40]
        prices = [
            {
                "date": dt,
                "open": 130000 + i * 200,
                "high": 131500 + i * 200,
                "low": 129500 + i * 200,
                "close": 131000 + i * 200,
                "adjusted_close": 131000 + i * 200,
                "volume": 3_200_000 + i * 25_000,
                "return_1d": 0.005,
            }
            for i, dt in enumerate(dates)
        ]
        benchmark = [{"date": dt, "close": 1650 + i * 1.5, "adjusted_close": 1650 + i * 1.5} for i, dt in enumerate(dates)]
        return {
            "ticker": "FPT",
            "company": {
                "ticker": "FPT",
                "company_name": "CTCP FPT",
                "exchange": "HOSE",
                "sector": "Công nghệ & Viễn thông",
                "industry": "Phần mềm",
                "market_cap": 195_000_000_000_000,
            },
            "signal": {
                "final_action": "WATCH",
                "unified_score": 68.4,
                "fa_score": 74.0,
                "effective_fa": 71.2,
                "fa_coverage": 0.92,
                "ta_score": 67.7,
                "ta_status": "READY",
                "signal_date": dates[-1],
                "decision_reason": "Đạt điểm tổng hợp; chờ VN-Index vượt MA50.",
                "avg_trading_value_20d": 450_000_000_000,
                "volume_ratio": 1.15,
                "market_bull": 0,
                "trend_pass": 1,
                "rs_pass": 1,
                "momentum_pass": 1,
                "breakout_pass": 0,
                "volume_pass": 1,
                "quality_score": 82.0,
                "quality_coverage": 1.0,
                "growth_score": 75.0,
                "growth_coverage": 1.0,
                "value_score": 55.0,
                "value_coverage": 0.9,
                "safety_score": 78.0,
                "safety_coverage": 0.85,
                "r_3m": 0.08,
                "r_6m": 0.16,
                "r_12m": 0.34,
                "rs_6m": 1.12,
                "ma50": 134000,
                "ma200": 122000,
                "high_close20": 139000,
            },
            "snapshot": {"pe": 22.5, "pb": 5.1, "roe_ttm": 0.27, "roa_ttm": 0.12, "debt_equity_ratio": 0.55},
            "prices": prices,
            "benchmark": benchmark,
            "annual": [
                {"report_period": "2023", "period_end": "2023-12-31", "item_code": "revenue", "value": 52_618_000_000_000, "row_valid": 1},
                {"report_period": "2023", "period_end": "2023-12-31", "item_code": "net_income", "value": 7_788_000_000_000, "row_valid": 1},
                {"report_period": "2024", "period_end": "2024-12-31", "item_code": "revenue", "value": 62_849_000_000_000, "row_valid": 1},
                {"report_period": "2024", "period_end": "2024-12-31", "item_code": "net_income", "value": 9_420_000_000_000, "row_valid": 1},
            ],
            "quarterly": [],
            "actions": [{"ex_date": "2026-06-15", "action_type": "CASH_DIVIDEND", "cash_dividend": 1000, "stock_ratio": None}],
            "industry_valuation": {"industry": "Phần mềm", "median_pe": 19.8, "median_pb": 3.4, "median_roe": 0.21},
            "quote": {"price": 138800, "change_pct": 0.012, "price_as_of": "2026-11-25T14:30:00+07:00", "bids": [{"price": 138700, "quantity": 5000}], "asks": [{"price": 138900, "quantity": 4000}]},
            "ssi": {"events": [{"publicDate": "2026-11-20", "eventName": "Nghị quyết HĐQT tạm ứng cổ tức"}]},
            "foreign": [{"date": "2026-11-24", "net_value": 120_000_000_000}, {"date": "2026-11-25", "net_value": 85_000_000_000}],
            "report_text": "KẾT LUẬN\nFPT giữ điểm cơ bản tích cực.\nĐịnh giá cao hơn trung vị ngành.",
            "news": [
                {
                    "title": "FPT lập kỷ lục doanh thu phần mềm",
                    "source": "CafeF",
                    "published_at": "2026-11-25 10:00",
                    "sentiment": "positive",
                    "sentiment_label": "Tích cực",
                    "category": "KQKD",
                    "summary": "Động lực từ thị trường Nhật Bản và AI.",
                    "url": "https://cafef.vn/fpt-1.chn",
                }
            ],
            "news_meta": {"sentiment_summary": {"positive": 1, "neutral": 0, "negative": 0}},
            "generated_at": "2026-11-25 14:40",
        }

    def test_stock_html_and_pdf_generation(self):
        bundle = self._sample_stock_bundle()
        comm = report_commentary.build_stock_commentary(bundle, use_ai=False)
        self.assertEqual(comm["mode"], "quant")
        self.assertIn("FPT", comm["executive_summary"])
        self.assertIn("MA50", comm["technical_commentary"])
        self.assertIn("22,5", comm["valuation_flow_commentary"])
        self.assertGreaterEqual(len(comm["highlights"]), 3)
        self.assertGreaterEqual(len(comm["risks_and_watch"]), 2)

        html_full = pdf_report.render_stock_html(bundle, depth="full", include_news=True)
        self.assertIn("CTCP FPT", html_full)
        self.assertIn("FPT lập kỷ lục doanh thu phần mềm", html_full)
        self.assertIn("Nhận định tổng quan & Luận điểm phân tích", html_full)
        self.assertIn("<svg ", html_full)
        self.assertNotIn("Nguyên văn phân tích", html_full)
        self.assertNotIn("stock_report", html_full)
        self.assertIn("minh bạch dữ liệu", html_full)

        pdf_full = pdf_report.html_to_pdf_bytes(html_full)
        self.assertTrue(pdf_full.startswith(b"%PDF-"))
        with pymupdf.open(stream=pdf_full, filetype="pdf") as doc:
            self.assertEqual(len(doc), 6)
            self.assertIn("CTCP FPT", doc[0].get_text())
            self.assertIn("NHẬN ĐỊNH TỔNG QUAN", doc[0].get_text().upper())
            self.assertIn("NHẬN XÉT KỸ THUẬT", doc[1].get_text().upper())
            self.assertIn("CafeF", doc[4].get_text())
            self.assertNotIn("NGUYÊN VĂN PHÂN TÍCH", "\n".join(page.get_text().upper() for page in doc))

        html_compact = pdf_report.render_stock_html(bundle, depth="compact", include_news=False)
        pdf_compact = pdf_report.html_to_pdf_bytes(html_compact)
        with pymupdf.open(stream=pdf_compact, filetype="pdf") as doc:
            self.assertEqual(len(doc), 3)

    def test_market_html_and_pdf_generation(self):
        bundle = {
            "market_summary": {"date": "2026-11-25", "close": 1694.5, "return_1d": 0.004, "volume": 650_000_000, "ma50": 1670.0, "regime": "BULL_ABOVE_REGIME_MA"},
            "discover": {
                "as_of": "2026-11-25",
                "breadth": {"advancing": 210, "declining": 140, "unchanged": 40},
                "sectors": [{"name": "Ngân hàng", "return_pct": 0.011}, {"name": "Công nghệ & Viễn thông", "return_pct": 0.018}],
                "items": [{"ticker": "FPT", "sector": "Công nghệ & Viễn thông", "close": 138800, "change_pct": 0.012, "unified_score": 68.4, "ta_score": 67.7, "trading_value": 450_000_000_000, "final_action": "WATCH"}],
            },
            "market_pro": {
                "vnindex_impact": {"gainers": [{"ticker": "FPT", "impact_points": 1.2}], "losers": [{"ticker": "VHM", "impact_points": -0.5}]},
                "foreign_top": {"total_buy": 900e9, "total_sell": 700e9, "total_net": 200e9, "net_buy": [{"ticker": "FPT", "net_value": 150e9}], "net_sell": [{"ticker": "VHM", "net_value": -80e9}]},
            },
            "news": [
                {"title": "VN-Index khởi sắc nhờ nhóm công nghệ", "source": "Vietstock", "published_at": "2026-11-25 14:10", "sentiment": "positive", "sentiment_label": "Tích cực", "category": "Vĩ mô & Thị trường", "url": "https://vietstock.vn/a.htm"}
            ],
            "news_meta": {"sentiment_summary": {"positive": 1, "neutral": 0, "negative": 0}},
            "generated_at": "2026-11-25 14:40",
        }
        mcomm = report_commentary.build_market_commentary(bundle, use_ai=False)
        self.assertEqual(mcomm["mode"], "quant")
        self.assertIn("VN-Index", mcomm["session_sector_commentary"])
        self.assertIn("200", mcomm["flow_leadership_commentary"])

        markup = pdf_report.render_market_html(bundle, include_news=True)
        pdf_bytes = pdf_report.html_to_pdf_bytes(markup)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            self.assertEqual(len(doc), 3)
            self.assertIn("Bản tin Thị trường X10", doc[0].get_text())
            self.assertIn("NHẬN ĐỊNH PHIÊN GIAO DỊCH", doc[0].get_text().upper())
            self.assertIn("NHẬN XÉT DÒNG TIỀN KHỐI NGOẠI", doc[1].get_text().upper())


class HttpNewsAndPdfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.root = Path(cls.temp.name)
        cls.handler = type("NewsPdfTestHandler", (Handler,), {})
        h = cls.handler
        h.store = Store(cls.root / "web.sqlite", source="DEMO")
        h.analysis_dir = cls.root
        h.database_path = cls.root / "stocks_analysis.sqlite"
        h.signals_database_path = cls.root / "signals.sqlite"
        h.paper_database_path = cls.root / "unused.sqlite"
        from x10web.demo import seed_demo
        seed_demo(cls.root, h.store)
        cls.server = WebHTTPServer(("127.0.0.1", 0), h)
        cls.port = cls.server.server_port
        h.origins = [f"http://127.0.0.1:{cls.port}"]
        h.ws_port = 0
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(3)
        cls.temp.cleanup()

    def _get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("GET", path, headers={"Host": f"127.0.0.1:{self.port}"})
        resp = conn.getresponse()
        body = resp.read()
        headers = dict(resp.getheaders())
        conn.close()
        return resp.status, headers, body

    def test_http_news_and_pdf_endpoints(self):
        fake_items = [
            {
                "title": "FPT báo lãi tăng trưởng mạnh trong quý mới",
                "url": "https://cafef.vn/fpt-123.chn",
                "source": "CafeF",
                "feed_source": "CafeF",
                "published_at": "2026-11-25 11:00",
                "summary": "Biên lợi nhuận cải thiện.",
                "sentiment": "positive",
                "sentiment_label": "Tích cực",
                "category": "KQKD",
            }
        ]
        with patch.object(news_scraper, "scrape_ticker_news", return_value=fake_items):
            status, _, raw = self._get("/v1/web/news?scope=stock&ticker=FPT&refresh=1")
            self.assertEqual(status, 200)
            payload = json.loads(raw)["data"]
            self.assertEqual(payload["ticker"], "FPT")
            self.assertEqual(payload["count"], 1)

        with patch.object(news_scraper, "scrape_market_news", return_value=fake_items):
            status, headers, raw = self._get("/v1/web/report-pdf?scope=market&include_news=1&format=html")
            self.assertEqual(status, 200)
            self.assertIn("text/html", headers.get("Content-Type", ""))
            self.assertIn("Bản tin Thị trường X10", raw.decode("utf-8"))

            status_pdf, headers_pdf, raw_pdf = self._get("/v1/web/report-pdf?scope=market&include_news=1")
            self.assertEqual(status_pdf, 200)
            self.assertEqual(headers_pdf.get("Content-Type"), "application/pdf")
            self.assertIn("X10_BaoCao_ThiTruongVN", headers_pdf.get("Content-Disposition", ""))
            self.assertTrue(raw_pdf.startswith(b"%PDF-"))

        with patch.object(news_scraper, "scrape_ticker_news", return_value=fake_items):
            st_c, _, raw_c = self._get("/v1/web/report-commentary?ticker=FPT")
            self.assertEqual(st_c, 200)
            comm = json.loads(raw_c)["data"]
            self.assertEqual(comm["ticker"], "FPT")
            self.assertTrue(comm["executive_summary"])
            self.assertTrue(comm["technical_commentary"])
            self.assertTrue(comm["financial_commentary"])
            self.assertTrue(comm["valuation_flow_commentary"])
            self.assertGreaterEqual(len(comm["highlights"]), 3)


if __name__ == "__main__":
    unittest.main()
