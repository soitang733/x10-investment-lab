"""Static product-language and workspace integration contracts."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent


class ProductContractTests(unittest.TestCase):
    def test_ai_is_explicitly_grounded_by_x10(self):
        index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        assistant = (ROOT / "web" / "assistant-workspace.js").read_text(encoding="utf-8")
        orb = (ROOT / "web" / "macos-ai-orb.js").read_text(encoding="utf-8")
        self.assertIn("Trợ lý AI X10", index)
        self.assertIn("Gemini chỉ diễn giải", index)
        self.assertIn("AI chỉ diễn giải", assistant)
        self.assertIn("Dữ kiện · X10", orb)
        self.assertNotIn("theo dõi hoặc mua cổ phiếu nào", orb)

    def test_portfolio_and_paper_trading_are_one_workspace(self):
        source = (ROOT / "web" / "portfolio-workspace.js").read_text(encoding="utf-8")
        self.assertIn("Danh mục mô phỏng", source)
        for label in ("Tổng quan", "Giao dịch", "Rủi ro", "Lịch sử"):
            self.assertIn(label, source)
        self.assertIn("location.replace('#portfolio')", source)
        self.assertIn("a[href=\"#trading\"]", source)


if __name__ == "__main__":
    unittest.main()
