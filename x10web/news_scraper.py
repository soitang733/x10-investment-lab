"""Multi-source Vietnamese financial news scraper & aggregator for X10 Investment Lab."""
from __future__ import annotations

import concurrent.futures
from datetime import datetime
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
import html
import ipaddress
import json
import logging
import re
import threading
import unicodedata
from urllib.parse import quote, urljoin, urlparse
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .store import VN, symbol, timestamp

LOG = logging.getLogger("x10web.news")

ALLOWED_NEWS_HOSTS = frozenset({
    "cafef.vn",
    "www.cafef.vn",
    "tinnhanhchungkhoan.vn",
    "www.tinnhanhchungkhoan.vn",
    "vneconomy.vn",
    "www.vneconomy.vn",
    "vnexpress.net",
    "timkiem.vnexpress.net",
    "vietstock.vn",
    "www.vietstock.vn",
    "news.google.com",
})

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}

MARKET_RSS_FEEDS = (
    ("CafeF", "https://cafef.vn/thi-truong-chung-khoan.rss"),
    ("Vietstock", "https://vietstock.vn/830/chung-khoan/co-phieu.rss"),
    ("VnEconomy", "https://vneconomy.vn/chung-khoan.rss"),
    ("VnExpress", "https://vnexpress.net/rss/kinh-doanh.rss"),
)

_SOURCE_PRIORITY = {
    "CafeF": 1,
    "TinNhanhCK": 2,
    "Vietstock": 3,
    "VnEconomy": 4,
    "VnExpress": 5,
    "Google News": 6,
}

_BRAND_MAP = {
    "FPT": ("FPT", "FPT Retail", "FPT Telecom", "FPT Software"),
    "VCB": ("Vietcombank", "Ngoại thương"),
    "BID": ("BIDV",),
    "CTG": ("VietinBank", "Công Thương"),
    "TCB": ("Techcombank", "Kỹ Thương"),
    "MBB": ("MBBank", "Quân Đội"),
    "VPB": ("VPBank", "Việt Nam Thịnh Vượng"),
    "ACB": ("ACB", "Á Châu"),
    "HPG": ("Hòa Phát",),
    "VNM": ("Vinamilk", "Sữa Việt Nam"),
    "MWG": ("Thế Giới Di Động", "Thế giới Di động", "Bách Hóa Xanh", "Điện Máy Xanh"),
    "VIC": ("Vingroup",),
    "VHM": ("Vinhomes",),
    "VRE": ("Vincom Retail",),
    "MSN": ("Masan",),
    "SSI": ("Chứng khoán SSI",),
    "VND": ("VNDirect",),
    "VCI": ("Vietcap",),
    "GAS": ("PV GAS", "Khí Việt Nam"),
    "PLX": ("Petrolimex",),
    "PNJ": ("PNJ", "Vàng bạc Đá quý Phú Nhuận"),
    "REE": ("Cơ điện lạnh REE", "REE"),
    "STB": ("Sacombank",),
    "HDB": ("HDBank",),
    "LPB": ("LPBank",),
    "SHB": ("SHB",),
    "VIB": ("VIB",),
    "TPB": ("TPBank",),
}

_NOISE_URL_PARTS = (
    "/the-thao/", "/giai-tri/", "/giao-duc/", "/suc-khoe/", "/doi-song/",
    "/du-lich/", "/video/", "/podcast/", "/anh/", "/oto-xe-may/",
)
_NOISE_TITLE_WORDS = (
    "bán kết", "tứ kết", "chung kết", "học sinh", "sinh viên", "fpt school",
    "fpt play", "tuyển sinh", "bóng đá", "hoa hậu", "ca sĩ", "phim ", "gameshow",
    "esports", "giải chạy", "trường học",
)
_FIN_KEEP_WORDS = (
    "cổ phiếu", "chứng khoán", "doanh thu", "lợi nhuận", "cổ tức", "vn-index",
    "vn30", "vốn hóa", "thanh khoản", "khối ngoại", "bctc", "quý ", "hose", "hnx",
    "upcom", "trái phiếu", "hđqt", "đhđcđ", "phát hành", "niêm yết", "mua ròng",
    "bán ròng", "tăng trưởng", "kế hoạch kinh doanh", "thị giá",
)

_POS_KEYWORDS = (
    "tăng trưởng", "tăng trưởng xanh", "lập kỷ lục", "kỷ lục", "bứt phá", "lạc quan", "tăng mạnh",
    "mua ròng", "vượt kế hoạch", "vượt đỉnh", "khởi sắc", "hưởng lợi", "mở rộng",
    "chia cổ tức", "cổ tức tiền mặt", "cổ phiếu thưởng", "nâng hạng", "lãi lớn",
    "lãi ròng tăng", "lãi trước thuế", "tích cực", "tăng trần", "thu hút", "hồi phục", "sinh lời",
    "đạt kỳ vọng", "triển vọng sáng", "nâng khuyến nghị", "thu hẹp đà giảm",
    "hỗ trợ thị trường", "nâng đỡ", "dẫn dắt đà tăng", "vinh danh", "hợp tác",
)
_NEG_KEYWORDS = (
    "sụt giảm", "thua lỗ", "lỗ ròng", "nằm sàn", "bán ròng", "bán tháo",
    "lao dốc", "giảm sâu", "giảm mạnh", "tiêu cực", "kém tích cực", "khẩn cấp", "cảnh báo",
    "rủi ro", "vi phạm", "xử phạt", "đình chỉ", "hủy niêm yết", "nợ xấu",
    "khó khăn", "áp lực", "áp lực bán", "rút ròng", "chìm trong sắc đỏ", "bốc hơi", "thoái vốn",
    "giảm sàn", "thu hẹp biên lợi nhuận", "thu hẹp quy mô", "lạm phát nóng", "thủng đáy",
)

_SESSION_LOCK = threading.Lock()
_SHARED_SESSION: requests.Session | None = None


def _get_session() -> requests.Session:
    global _SHARED_SESSION
    with _SESSION_LOCK:
        if _SHARED_SESSION is None:
            session = requests.Session()
            retry = Retry(total=0, status_forcelist=[500, 502, 503, 504])
            adapter = HTTPAdapter(pool_connections=20, pool_maxsize=30, max_retries=retry)
            session.mount("https://", adapter)
            session.mount("http://", adapter)
            _SHARED_SESSION = session
        return _SHARED_SESSION


def validate_news_url(url: str) -> str:
    """Validate that an outbound URL targets only trusted allowlisted news hosts."""
    text = str(url or "").strip()
    if not text:
        raise ValueError("Empty URL")
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme}")
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}:
        raise ValueError(f"Blocked local host: {host}")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError(f"Blocked IP literal URL: {host}")
    if host not in ALLOWED_NEWS_HOSTS:
        raise ValueError(f"Host not in news allowlist: {host}")
    return text


def _safe_get(url: str, *, timeout: float = 4.0) -> requests.Response:
    safe_url = validate_news_url(url)
    session = _get_session()
    try:
        return session.get(safe_url, headers=DEFAULT_HEADERS, timeout=timeout)
    except requests.exceptions.SSLError:
        return session.get(safe_url, headers=DEFAULT_HEADERS, timeout=timeout, verify=False)


def _clean_text(value: str | None) -> str:
    raw = html.unescape(str(value or ""))
    raw = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()


def _strip_source_suffix(title: str) -> str:
    return re.sub(
        r"\s*[-|–—]\s*(?:CafeF|CafeBiz|Tin nhanh chứng khoán|VnEconomy|VnExpress|Vietstock|Báo Đầu tư|VietnamNet|Dân trí|.*?\.(?:vn|com|net)).*$",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip()


def _fold_vn(text: str) -> str:
    norm = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).replace("đ", "d").replace("Đ", "D").lower().strip()


def _parse_pub_date(raw_date: str | None, url: str = "") -> str:
    txt = str(raw_date or "").strip()
    if txt:
        # RFC 2822 / RSS pubDate
        try:
            dt = parsedate_to_datetime(txt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=VN)
            return dt.astimezone(VN).strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
        # ISO date
        try:
            dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=VN)
            return dt.astimezone(VN).strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
        # DD/MM/YYYY [HH:MM]
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\s*[-,]*\s*(\d{1,2}):(\d{2}))?", txt)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            hh = int(m.group(4) or 0)
            mm = int(m.group(5) or 0)
            try:
                return datetime(y, mo, d, hh, mm, tzinfo=VN).strftime("%Y-%m-%d %H:%M")
            except ValueError:
                pass
    # CafeF URL embedded timestamp e.g. ...-188261124205750774.chn -> 2026-11-24 20:57
    m_cf = re.search(r"-188(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\d+\.chn", url)
    if m_cf:
        yy, mo, dd, hh, mm = (int(g) for g in m_cf.groups())
        try:
            return datetime(2000 + yy, mo, dd, hh, mm, tzinfo=VN).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            pass
    return ""


def _canonical_url(url: str) -> str:
    parsed = urlparse(str(url or "").strip())
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{parsed.path}".rstrip("/")


def classify_article(title: str, summary: str = "") -> dict[str, str]:
    """Classify Vietnamese financial article sentiment and category deterministically."""
    text = f"{title} {summary}".lower()
    pos_hits = sum(1 for kw in _POS_KEYWORDS if kw in text)
    neg_hits = sum(1 for kw in _NEG_KEYWORDS if kw in text)
    if pos_hits > neg_hits and pos_hits >= 1:
        sentiment, sentiment_label = "positive", "Tích cực"
    elif neg_hits > pos_hits and neg_hits >= 1:
        sentiment, sentiment_label = "negative", "Tiêu cực"
    else:
        sentiment, sentiment_label = "neutral", "Trung tính"

    if any(k in text for k in ("kết quả kinh doanh", "lợi nhuận", "doanh thu", "lãi ròng", "bctc", "quý ", "eps", "lãi trước thuế")):
        category = "KQKD"
    elif any(k in text for k in ("cổ tức", "chốt quyền", "đhđcđ", "phát hành", "thưởng", "tăng vốn", "niêm yết", "hđqt")):
        category = "Cổ tức & Sự kiện"
    elif any(k in text for k in ("khối ngoại", "mua ròng", "bán ròng", "thanh khoản", "dòng tiền", "tự doanh", "etf")):
        category = "Khối ngoại & Dòng tiền"
    elif any(k in text for k in ("vn-index", "vn30", "lãi suất", "tỷ giá", "vĩ mô", "fed", "ngân hàng nhà nước", "trái phiếu")):
        category = "Vĩ mô & Thị trường"
    else:
        category = "Doanh nghiệp"

    return {
        "sentiment": sentiment,
        "sentiment_label": sentiment_label,
        "category": category,
    }


def extract_company_brand_tokens(ticker: str, company_name: str = "") -> tuple[str, list[str]]:
    t = symbol(ticker)
    name = str(company_name or "").strip()
    clean_name = re.sub(
        r"^(?:công ty|ctcp|ngân hàng|tập đoàn|tổng công ty)\s+(?:cổ phần|thương mại cổ phần|tmcp|tnhh)?\s*",
        "",
        name,
        flags=re.IGNORECASE,
    ).strip()
    clean_name = re.sub(r"^(?:cổ phần|tmcp)\s+", "", clean_name, flags=re.IGNORECASE).strip()
    if clean_name.upper() == t:
        clean_name = ""

    tokens: set[str] = set(_BRAND_MAP.get(t, ()))
    if clean_name and len(clean_name) >= 3:
        tokens.add(clean_name)
    for tok in _BRAND_MAP.get(t, ()):
        tokens.add(tok)
    return clean_name, sorted(tokens, key=len, reverse=True)


def is_company_confirmed(item: dict, ticker: str, company_name: str = "") -> bool:
    t = symbol(ticker)
    title = str(item.get("title") or "")
    summary = str(item.get("summary") or "")
    url = str(item.get("url") or "")
    primary = f"{title}\n{url}"
    primary_lower = primary.lower()
    summary_lower = summary.lower()

    ticker_pats = (
        rf"\({re.escape(t)}\)",
        rf"\({re.escape(t)}[:/]",
        rf"\b(?:mã|cổ phiếu|ck|hose|hnx|upcom)\s*[:\-]?\s*{re.escape(t)}\b",
        rf"\b{re.escape(t)}\b",
    )
    for pat in ticker_pats:
        if re.search(pat, primary, flags=re.IGNORECASE):
            return True

    clean_name, tokens = extract_company_brand_tokens(t, company_name)
    if company_name and len(company_name) > 5 and company_name.lower() in primary_lower:
        return True
    if clean_name and len(clean_name) >= 4 and clean_name.lower() in primary_lower:
        return True
    for tok in tokens:
        if len(tok) >= 3 and tok.lower() in primary_lower:
            return True

    # Allow summary-only match only when ticker/brand is repeated >= 2 times so side mentions don't leak.
    hits = len(re.findall(rf"\b{re.escape(t)}\b", summary, flags=re.IGNORECASE))
    if clean_name and len(clean_name) >= 4:
        hits += summary_lower.count(clean_name.lower())
    for tok in tokens:
        if len(tok) >= 4:
            hits += summary_lower.count(tok.lower())
    return hits >= 2


def is_financial_relevant(item: dict) -> bool:
    url_l = str(item.get("url") or "").lower()
    if any(p in url_l for p in _NOISE_URL_PARTS):
        return False
    title_l = str(item.get("title") or "").lower()
    summary_l = str(item.get("summary") or "").lower()
    both = f"{title_l} {summary_l}"
    if any(nw in title_l for nw in _NOISE_TITLE_WORDS):
        if not any(fw in both for fw in _FIN_KEEP_WORDS):
            return False
    return len(str(item.get("title") or "").strip()) >= 14


def _make_item(*, title: str, url: str, source: str, published_at: str = "", summary: str = "", publisher: str = "") -> dict | None:
    clean_title = _strip_source_suffix(_clean_text(title))
    clean_summary = _clean_text(summary)
    if len(clean_title) < 14 or not url:
        return None
    if len(clean_summary) > 260:
        clean_summary = clean_summary[:257].rstrip() + "..."
    parsed_date = _parse_pub_date(published_at, url)
    meta = classify_article(clean_title, clean_summary)
    return {
        "title": clean_title,
        "url": url.strip(),
        "source": publisher or source,
        "feed_source": source,
        "published_at": parsed_date,
        "summary": clean_summary if clean_summary.lower() != clean_title.lower() else "",
        **meta,
    }


def _extract_adjacent_context(anchor) -> tuple[str, str]:
    parent = anchor.find_parent(["article", "li", "div"])
    if not parent:
        return "", ""
    summary = ""
    for sel in ("p.sapo", "p.description", ".sapo", ".description", "p"):
        el = parent.select_one(sel)
        if el:
            txt = _clean_text(el.get_text(" ", strip=True))
            if txt and len(txt) >= 20:
                summary = txt
                break
    pub = ""
    for sel in ("time", ".time", ".date", "span.time-ago", "span.time"):
        el = parent.select_one(sel)
        if el:
            pub = el.get("datetime") or _clean_text(el.get_text(" ", strip=True))
            if pub:
                break
    return summary, pub


def _parse_cafef(ticker: str, max_items: int = 12) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    urls = (
        f"https://cafef.vn/{ticker.lower()}.html",
        f"https://cafef.vn/tim-kiem.chn?keywords={quote(ticker)}&page=1",
    )
    for page_url in urls:
        try:
            resp = _safe_get(page_url, timeout=6.0)
            if resp.status_code != 200:
                continue
            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a["href"].strip()
                if not re.search(r"-\d+\.chn$", href):
                    continue
                full_url = href if href.startswith("http") else urljoin("https://cafef.vn", href)
                canon = _canonical_url(full_url)
                if canon in seen:
                    continue
                title = _clean_text(a.get("title") or a.get_text(" ", strip=True))
                if len(title) < 18:
                    continue
                summary, pub = _extract_adjacent_context(a)
                art = _make_item(title=title, url=full_url, source="CafeF", published_at=pub, summary=summary)
                if art:
                    seen.add(canon)
                    items.append(art)
                    if len(items) >= max_items:
                        return items
        except Exception as exc:
            LOG.debug("CafeF scrape error for %s: %s", ticker, exc)
    return items


def _parse_tinnhanhck(ticker: str, max_items: int = 10) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    url = f"https://www.tinnhanhchungkhoan.vn/tim-kiem/{quote(ticker)}.html"
    try:
        resp = _safe_get(url, timeout=6.0)
        if resp.status_code != 200:
            return items
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not (re.search(r"-post\d+\.html$", href) or re.search(r"-\d+\.html$", href)):
                continue
            full_url = href if href.startswith("http") else urljoin("https://www.tinnhanhchungkhoan.vn", href)
            canon = _canonical_url(full_url)
            if canon in seen:
                continue
            title = _clean_text(a.get("title") or a.get_text(" ", strip=True))
            if len(title) < 18:
                continue
            summary, pub = _extract_adjacent_context(a)
            art = _make_item(title=title, url=full_url, source="TinNhanhCK", published_at=pub, summary=summary)
            if art:
                seen.add(canon)
                items.append(art)
                if len(items) >= max_items:
                    break
    except Exception as exc:
        LOG.debug("TinNhanhCK scrape error for %s: %s", ticker, exc)
    return items


def _parse_vneconomy(ticker: str, max_items: int = 10) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    url = f"https://vneconomy.vn/tim-kiem.html?Text={quote(ticker)}&SortBy=newest&page=1"
    try:
        resp = _safe_get(url, timeout=6.5)
        if resp.status_code != 200:
            return items
        soup = BeautifulSoup(resp.text, "html.parser")
        anchors = []
        for art_el in soup.select("div.layout-article-feed article, article.story, .story__title a"):
            a = art_el if art_el.name == "a" else art_el.find("a", href=True)
            if a and a.get("href"):
                anchors.append(a)
        if not anchors:
            anchors = [a for a in soup.find_all("a", href=True) if re.search(r"\.htm[l]?$", a["href"].strip())]
        for a in anchors:
            href = a["href"].strip()
            full_url = href if href.startswith("http") else urljoin("https://vneconomy.vn", href)
            if "tim-kiem" in full_url:
                continue
            canon = _canonical_url(full_url)
            if canon in seen:
                continue
            title = _clean_text(a.get("title") or a.get_text(" ", strip=True))
            if len(title) < 18:
                continue
            summary, pub = _extract_adjacent_context(a)
            art = _make_item(title=title, url=full_url, source="VnEconomy", published_at=pub, summary=summary)
            if art:
                seen.add(canon)
                items.append(art)
                if len(items) >= max_items:
                    break
    except Exception as exc:
        LOG.debug("VnEconomy scrape error for %s: %s", ticker, exc)
    return items


def _parse_vnexpress(ticker: str, max_items: int = 10) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    url = f"https://timkiem.vnexpress.net/?q={quote(ticker)}&cate_code=kinh-doanh"
    try:
        resp = _safe_get(url, timeout=6.0)
        if resp.status_code != 200:
            return items
        soup = BeautifulSoup(resp.text, "html.parser")
        for node in soup.select("article.item-news, .item-news"):
            a = node.select_one("h3.title-news a, h2.title-news a, a[href]")
            if not a or not a.get("href"):
                continue
            href = a["href"].strip()
            if not re.search(r"-\d+\.html$", href):
                continue
            full_url = href if href.startswith("http") else urljoin("https://vnexpress.net", href)
            canon = _canonical_url(full_url)
            if canon in seen:
                continue
            title = _clean_text(a.get("title") or a.get_text(" ", strip=True))
            desc_el = node.select_one("p.description")
            summary = _clean_text(desc_el.get_text(" ", strip=True)) if desc_el else ""
            pub_el = node.select_one("span.time-count, time, .date")
            pub = _clean_text(pub_el.get_text(" ", strip=True)) if pub_el else ""
            art = _make_item(title=title, url=full_url, source="VnExpress", published_at=pub, summary=summary)
            if art:
                seen.add(canon)
                items.append(art)
                if len(items) >= max_items:
                    break
    except Exception as exc:
        LOG.debug("VnExpress scrape error for %s: %s", ticker, exc)
    return items


def _parse_rss_feed(url: str, source_name: str, *, max_items: int = 25, is_google: bool = False) -> list[dict]:
    items: list[dict] = []
    try:
        resp = _safe_get(url, timeout=6.0)
        if resp.status_code != 200:
            return items
        root = ET.fromstring(resp.content)
        for el in root.findall(".//item"):
            title = el.findtext("title") or ""
            link = el.findtext("link") or ""
            pub = el.findtext("pubDate") or ""
            desc = el.findtext("description") or ""
            src_node = el.find("source")
            publisher = _clean_text(src_node.text) if is_google and src_node is not None and src_node.text else source_name
            summary = "" if is_google else _clean_text(desc)
            art = _make_item(
                title=title,
                url=link,
                source=source_name,
                published_at=pub,
                summary=summary,
                publisher=publisher,
            )
            if art:
                items.append(art)
                if len(items) >= max_items:
                    break
    except Exception as exc:
        LOG.debug("RSS scrape error %s (%s): %s", source_name, url, exc)
    return items


def _parse_google_news(ticker: str, max_items: int = 12) -> list[dict]:
    q = quote(f"{ticker} cổ phiếu OR chứng khoán")
    url = f"https://news.google.com/rss/search?q={q}&hl=vi&gl=VN&ceid=VN:vi"
    return _parse_rss_feed(url, "Google News", max_items=max_items, is_google=True)


def deduplicate_articles(articles: list[dict], *, limit: int = 20) -> list[dict]:
    """Deduplicate by canonical URL and fuzzy Vietnamese title similarity."""
    sorted_items = sorted(
        articles,
        key=lambda a: (
            0 if a.get("published_at") else 1,
            "" if not a.get("published_at") else a["published_at"],
        ),
        reverse=False,
    )
    # Sort dated items newest-first while preserving priority among ties.
    dated = sorted(
        [a for a in articles if a.get("published_at")],
        key=lambda a: (a["published_at"], -_SOURCE_PRIORITY.get(a.get("feed_source", ""), 9)),
        reverse=True,
    )
    undated = sorted(
        [a for a in articles if not a.get("published_at")],
        key=lambda a: _SOURCE_PRIORITY.get(a.get("feed_source", ""), 9),
    )
    ordered = dated + undated

    unique: list[dict] = []
    seen_urls: set[str] = set()
    seen_titles: list[str] = []

    for art in ordered:
        canon = _canonical_url(art.get("url", ""))
        if not canon or canon in seen_urls:
            continue
        norm_title = _fold_vn(art.get("title", ""))
        if not norm_title:
            continue
        dup = False
        for existing in seen_titles:
            if SequenceMatcher(None, norm_title, existing).ratio() >= 0.78:
                dup = True
                break
        if dup:
            continue
        seen_urls.add(canon)
        seen_titles.append(norm_title)
        unique.append(art)
        if len(unique) >= limit:
            break
    return unique


def _summarize_articles(items: list[dict]) -> tuple[dict[str, int], dict[str, int]]:
    sent = {"positive": 0, "neutral": 0, "negative": 0}
    sources: dict[str, int] = {}
    for item in items:
        s = item.get("sentiment", "neutral")
        if s in sent:
            sent[s] += 1
        src = item.get("source") or item.get("feed_source") or "Khác"
        sources[src] = sources.get(src, 0) + 1
    return sent, sources


def scrape_ticker_news(ticker: str, company_name: str = "", limit: int = 20) -> list[dict]:
    """Scrape recent verified financial news for a specific VN stock ticker."""
    t = symbol(ticker)
    tasks = [
        lambda: _parse_cafef(t, max_items=12),
        lambda: _parse_tinnhanhck(t, max_items=10),
        lambda: _parse_vneconomy(t, max_items=10),
        lambda: _parse_vnexpress(t, max_items=10),
        lambda: _parse_google_news(t, max_items=12),
    ]
    raw: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(fn) for fn in tasks]
        for fut in concurrent.futures.as_completed(futures):
            try:
                raw.extend(fut.result())
            except Exception:
                pass
    filtered = [
        art for art in raw
        if is_financial_relevant(art) and is_company_confirmed(art, t, company_name)
    ]
    return deduplicate_articles(filtered, limit=max(1, min(50, int(limit))))


def scrape_market_news(limit: int = 25) -> list[dict]:
    """Scrape latest Vietnamese stock market news across major RSS portals."""
    raw: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(_parse_rss_feed, url, src, max_items=20)
            for src, url in MARKET_RSS_FEEDS
        ]
        for fut in concurrent.futures.as_completed(futures):
            try:
                raw.extend(fut.result())
            except Exception:
                pass
    filtered = [art for art in raw if is_financial_relevant(art)]
    return deduplicate_articles(filtered, limit=max(1, min(50, int(limit))))


_THEME_DEFS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("macro", "Vĩ mô & Lãi suất", ("lai suat", "ty gia", "fed", "lam phat", "gdp", "nhnn", "ngan hang nha nuoc", "trai phieu", "vi mo", "chinh sach")),
    ("banking", "Ngân hàng & Tín dụng", ("ngan hang", "tin dung", "no xau", "nim", "vietcombank", "bidv", "vietinbank", "techcombank", "mbbank", "vpbank", "acb", "sacombank", "hdbank", "vib", "tpbank")),
    ("market_flow", "Chứng khoán & Khối ngoại", ("vn-index", "vn30", "thanh khoan", "khoi ngoai", "mua rong", "ban rong", "nang hang", "phai sinh", "hose", "hnx", "upcom")),
    ("realestate", "Bất động sản & Hạ tầng", ("bat dong san", "khu cong nghiep", "nha o", "chung cu", "dat dai", "vinhomes", "novaland", "ha tang", "xay dung")),
    ("earnings", "KQKD & Cổ tức", ("loi nhuan", "doanh thu", "bctc", "co tuc", "ke hoach", "dhdcd", "phat hanh", "tang von", "quy ")),
    ("tech_prod", "Công nghệ & Sản xuất", ("cong nghe", "ban dan", "thep", "hoa phat", "xuat khau", "dau khi", "nang luong", "ban le", "fpt", "the gioi di dong")),
)

_NON_TICKER_ACRONYMS = frozenset({
    "USD", "EUR", "JPY", "GBP", "CNY", "VND", "FED", "GDP", "CPI", "PPI", "PMI", "FDI", "ODA",
    "ETF", "API", "CEO", "CFO", "COO", "CTO", "ESG", "IPO", "ROA", "ROE", "EPS", "NIM", "CAR",
    "LDR", "NPL", "TOP", "NEW", "PRO", "HOT", "ALL", "PDF", "RSS", "URL", "THE", "AND", "FOR",
    "BTC", "ETH", "WTO", "IMF", "ADB", "TTT", "X10", "KCN", "BOT", "PPP", "VSD", "VAT", "HOSE",
    "HNX", "HSX",
})


def _article_themes(art: dict) -> list[str]:
    blob = _fold_vn(f"{art.get('title', '')} {art.get('summary', '')}")
    matched = []
    for key, _lbl, kws in _THEME_DEFS:
        if any(kw in blob for kw in kws):
            matched.append(key)
    return matched


def _parse_dt_vn(pub: str | None) -> datetime | None:
    txt = str(pub or "").strip()
    if not txt:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(txt[:len(fmt) + 2 if fmt == "%Y-%m-%d %H:%M" else 10], fmt).replace(tzinfo=VN)
        except ValueError:
            continue
    return None


def _article_age_days(art: dict, now: datetime | None = None) -> int | None:
    dt = _parse_dt_vn(art.get("published_at"))
    if dt is None:
        return None
    ref = now or datetime.now(VN)
    return max(0, (ref.date() - dt.date()).days)


def _fmt_short_date(pub: str | None) -> str:
    dt = _parse_dt_vn(pub)
    return dt.strftime("%d/%m/%Y") if dt is not None else "Mới cập nhật"


def _strip_md_plain(text: str | None) -> str:
    txt = re.sub(r"[*`#]+", "", str(text or ""))
    return re.sub(r"\s+", " ", txt).strip()


def _clean_fact_text(art: dict) -> str:
    title = _strip_md_plain(art.get("title") or "").rstrip(".")
    summary = _strip_md_plain(art.get("summary") or "")
    if not summary:
        return title
    first_sent = re.split(r"(?<=[.!?])\s+", summary, maxsplit=1)[0].strip().rstrip(".")
    if not first_sent:
        return title
    title_f = _fold_vn(title)
    sent_f = _fold_vn(first_sent)
    if len(sent_f) >= 24 and title_f not in sent_f and sent_f not in title_f and SequenceMatcher(None, title_f, sent_f).ratio() < 0.55:
        combined = f"{title}. {first_sent}"
        if len(combined) <= 165:
            return combined
    return title


def _synthesize_digest_ai(
    articles: list[dict],
    *,
    scope: str,
    ticker: str = "",
    company_name: str = "",
    freshness_note: str = "",
) -> dict | None:
    if not articles:
        return None
    try:
        from .research import _generate_via_relay, _relay_configured, configured
    except Exception:
        return None

    has_relay = _relay_configured()
    has_direct = configured("GEMINI_API_KEY") or configured("GEMINI_FALLBACK_API_KEYS")
    if not (has_relay or has_direct):
        return None

    pool = articles[:12]
    lines: list[str] = []
    for idx, art in enumerate(pool, 1):
        dt_short = _fmt_short_date(art.get("published_at"))
        src = _strip_md_plain(art.get("source") or art.get("feed_source") or "Báo tài chính")
        sent = _strip_md_plain(art.get("sentiment_label") or "Trung tính")
        title = _strip_md_plain(art.get("title") or "")
        summ = _strip_md_plain(art.get("summary") or "")[:180]
        entry = f"[{idx}] {dt_short} | {src} | {sent} | {title}"
        if summ and _fold_vn(summ) != _fold_vn(title):
            entry += f" — {summ}"
        lines.append(entry)

    target_desc = (
        f"cổ phiếu {ticker}" + (f" ({company_name})" if company_name else "")
        if scope == "stock" and ticker
        else "thị trường chứng khoán & vĩ mô Việt Nam"
    )
    prompt = (
        "Bạn là biên tập viên cao cấp phụ trách bản tin sáng (Morning Brief) cho nhà đầu tư tại X10 Investment Lab. "
        f"Dựa CHỈ trên danh sách tin dưới đây về {target_desc}, hãy tổng hợp NỘI DUNG CỐT LÕI để nhà đầu tư đọc 15 giây là nắm được chuyện gì đang thực sự xảy ra.\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. TUYỆT ĐỐI KHÔNG viết kiểu thống kê máy móc như 'Tổng hợp X tin từ...', 'sắc thái chung Y tích cực Z trung tính', 'tâm điểm xoay quanh nhóm chủ đề...'.\n"
        "2. Chỉ nêu sự kiện, số liệu, động lực, rủi ro thực sự có trong tin; không suy diễn, không khuyến nghị mua/bán, không dùng Markdown (`**`, `#`, `` ` ``).\n"
        + (f"3. Lưu ý độ mới: {freshness_note}\n" if freshness_note else "")
        + '4. Trả về DUY NHẤT một JSON hợp lệ (không bọc ```json) đúng cấu trúc:\n'
        '{"headline": "Tiêu đề tóm tắt bản chất câu chuyện chính (<=15 từ)", '
        '"executive_summary": "2-3 câu súc tích giải thích diễn biến chính, nguyên nhân/con số và bối cảnh vĩ mô/doanh nghiệp", '
        '"takeaways": [{"tag": "Diễn biến chính|KQKD|Vĩ mô|Động lực|Rủi ro|Dòng tiền|Doanh nghiệp", "tone": "positive|negative|neutral", "text": "1 ý đúc kết cụ thể <=30 từ", "article_idx": 1}], '
        '"watch_point": "1 câu trung tính nêu yếu tố nhà đầu tư nên theo dõi tiếp"}\n'
        "Giới hạn 3 đến 4 takeaways quan trọng nhất.\n"
        "Danh sách bài báo:\n"
        + "\n".join(lines)
    )

    try:
        if has_relay:
            raw = _generate_via_relay(prompt, max_tokens=850)
        else:
            from stock_ai_reply import generate_content
            raw, _ = generate_content(prompt, search=False, max_tokens=850)
    except Exception as exc:
        LOG.warning("News digest AI synthesis skipped: %s", exc)
        return None

    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(raw or "").strip(), flags=re.IGNORECASE)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(cleaned[start:end + 1])
    except Exception as exc:
        LOG.warning("Failed to parse news digest JSON: %s", exc)
        return None
    if not isinstance(parsed, dict):
        return None

    headline = _strip_md_plain(parsed.get("headline"))[:140]
    exec_sum = _strip_md_plain(parsed.get("executive_summary"))
    watch_point = _strip_md_plain(parsed.get("watch_point"))[:240]
    raw_takeaways = parsed.get("takeaways") if isinstance(parsed.get("takeaways"), list) else []

    takeaways: list[dict] = []
    seen_texts: set[str] = set()
    for item in raw_takeaways:
        if not isinstance(item, dict):
            continue
        text = _strip_md_plain(item.get("text"))[:220]
        if not text:
            continue
        folded_t = _fold_vn(text)
        if folded_t in seen_texts:
            continue
        seen_texts.add(folded_t)
        tone = str(item.get("tone") or "neutral").strip().lower()
        if tone not in {"positive", "negative", "neutral"}:
            tone = "neutral"
        tag = _strip_md_plain(item.get("tag"))[:28] or "Diễn biến chính"
        try:
            idx = int(item.get("article_idx"))
        except (TypeError, ValueError):
            idx = 1
        art = pool[idx - 1] if 1 <= idx <= len(pool) else pool[0]
        takeaways.append({
            "tag": tag,
            "tone": tone,
            "text": text,
            "source": art.get("source") or art.get("feed_source") or "Báo tài chính",
            "published_at": art.get("published_at") or "Mới cập nhật",
            "date_short": _fmt_short_date(art.get("published_at")),
            "url": art.get("url") or "",
        })
        if len(takeaways) >= 4:
            break

    if not exec_sum or len(takeaways) < 2:
        return None

    return {
        "headline": headline or (takeaways[0]["text"][:90]),
        "executive_summary": exec_sum,
        "takeaways": takeaways,
        "watch_point": watch_point,
    }


def build_news_digest(
    items: list[dict],
    *,
    scope: str = "market",
    ticker: str = "",
    company_name: str = "",
    use_ai: bool = True,
) -> dict:
    """Synthesize scraped articles into an investor-grade brief with AI + grounded extractive fallback."""
    total = len(items)
    if total == 0:
        target = f"mã {ticker}" if ticker else "thị trường chứng khoán Việt Nam"
        return {
            "tone_code": "neutral",
            "tone_label": "Chưa có dữ liệu mới",
            "positive_pct": 0.0,
            "neutral_pct": 0.0,
            "negative_pct": 0.0,
            "headline": f"Chưa ghi nhận bản tin mới cho {target}",
            "executive_summary": f"Hiện chưa quét được bài viết mới phù hợp cho {target}. Bạn có thể bấm Quét tin mới để thử lại.",
            "takeaways": [],
            "watch_point": "",
            "freshness_note": "",
            "synthesis_mode": "extractive",
            "themes": [],
            "mentioned_tickers": [],
            "highlights": [],
        }

    pos_n = sum(1 for a in items if a.get("sentiment") == "positive")
    neg_n = sum(1 for a in items if a.get("sentiment") == "negative")
    pos_pct = round(pos_n * 100.0 / total, 1)
    neg_pct = round(neg_n * 100.0 / total, 1)
    neu_pct = round(max(0.0, 100.0 - pos_pct - neg_pct), 1)

    if pos_n >= max(2, int(neg_n * 1.25)):
        tone_code, tone_label = "positive", "Tích cực chiếm ưu thế"
    elif neg_n >= max(2, int(pos_n * 1.25)):
        tone_code, tone_label = "negative", "Thận trọng – Áp lực điều chỉnh"
    else:
        tone_code, tone_label = "neutral", "Phân hóa – Trung tính"

    theme_stats: dict[str, dict] = {
        key: {"key": key, "label": label, "count": 0, "pos": 0, "neg": 0}
        for key, label, _ in _THEME_DEFS
    }
    ticker_counts: dict[str, int] = {}
    fold_brand_pairs = [
        (tk, tuple(_fold_vn(alias) for alias in aliases))
        for tk, aliases in _BRAND_MAP.items()
    ]

    for art in items:
        t_keys = _article_themes(art)
        art["themes"] = t_keys
        s = art.get("sentiment", "neutral")
        for tk_key in t_keys:
            st = theme_stats[tk_key]
            st["count"] += 1
            if s == "positive":
                st["pos"] += 1
            elif s == "negative":
                st["neg"] += 1

        raw_blob = f"{art.get('title', '')} {art.get('summary', '')}"
        folded_blob = _fold_vn(raw_blob)
        seen_in_art: set[str] = set()
        for tok in re.findall(r"\b[A-Z]{3}\b", raw_blob):
            if tok not in _NON_TICKER_ACRONYMS and tok != ticker:
                seen_in_art.add(tok)
        for tk_sym, aliases in fold_brand_pairs:
            if tk_sym != ticker and any(al in folded_blob for al in aliases):
                seen_in_art.add(tk_sym)
        for tk_sym in seen_in_art:
            ticker_counts[tk_sym] = ticker_counts.get(tk_sym, 0) + 1

    themes = [
        {
            "key": st["key"],
            "label": st["label"],
            "count": st["count"],
            "sentiment": "positive" if st["pos"] > st["neg"] else ("negative" if st["neg"] > st["pos"] else "neutral"),
        }
        for st in sorted(theme_stats.values(), key=lambda x: x["count"], reverse=True)
        if st["count"] > 0
    ][:6]

    mentioned_tickers = [
        {"ticker": k, "mentions": v}
        for k, v in sorted(ticker_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        if v >= 1
    ][:8]

    now_vn = datetime.now(VN)
    age_pairs = [(art, _article_age_days(art, now_vn)) for art in items]
    dated_recent = [art for art, age in age_pairs if age is not None and age <= 180]
    stale_years = tuple(str(y) for y in range(2020, now_vn.year - 1))
    if len(dated_recent) >= 3:
        recent_pool = [
            art for art, age in age_pairs
            if (age is not None and age <= 180)
            or (
                age is None
                and not any(yr in f"{art.get('title', '')} {art.get('summary', '')}" for yr in stale_years)
            )
        ]
    else:
        recent_pool = [art for art, age in age_pairs if age is None or age <= 180]
    if len(recent_pool) < 2:
        recent_pool = list(items[:8])

    recent_pool_sorted = sorted(
        recent_pool,
        key=lambda a: (1 if a.get("published_at") else 0, a.get("published_at") or ""),
        reverse=True,
    )

    freshness_note = ""
    dated_entries = [(age, art) for art, age in age_pairs if age is not None]
    if ticker and dated_entries:
        min_age, newest_art = min(dated_entries, key=lambda x: x[0])
        if min_age > 30:
            freshness_note = (
                f"Tin doanh nghiệp mới nhất cách đây {min_age} ngày "
                f"({_fmt_short_date(newest_art.get('published_at'))}) — chưa ghi nhận diễn biến truyền thông mới trong 30 ngày qua."
            )

    # Extractive investor-grade brief fallback (never emits scraper-count clichés)
    takeaways: list[dict] = []
    used_urls: set[str] = set()
    used_titles: list[str] = []
    pick_specs = (
        ("Diễn biến chính", lambda _a: True),
        ("Động lực tích cực", lambda a: a.get("sentiment") == "positive"),
        ("Rủi ro cần lưu ý", lambda a: a.get("sentiment") == "negative"),
        ("Điểm đáng chú ý", lambda _a: True),
    )
    for tag, pred in pick_specs:
        cand = None
        for a in recent_pool_sorted:
            if not pred(a):
                continue
            url = a.get("url") or ""
            norm_t = _fold_vn(a.get("title") or "")
            if url and url in used_urls:
                continue
            if any(SequenceMatcher(None, norm_t, prev).ratio() >= 0.72 for prev in used_titles):
                continue
            cand = a
            break
        if cand:
            if cand.get("url"):
                used_urls.add(cand["url"])
            used_titles.append(_fold_vn(cand.get("title") or ""))
            takeaways.append({
                "tag": tag,
                "tone": cand.get("sentiment") or "neutral",
                "text": _clean_fact_text(cand),
                "source": cand.get("source") or cand.get("feed_source") or "Báo tài chính",
                "published_at": cand.get("published_at") or "Mới cập nhật",
                "date_short": _fmt_short_date(cand.get("published_at")),
                "url": cand.get("url") or "",
            })

    lead_title = _strip_md_plain(recent_pool_sorted[0].get("title")) if recent_pool_sorted else ""
    headline = (lead_title[:92].rstrip() + "…") if len(lead_title) > 95 else lead_title
    headline = headline or (f"Điểm tin cốt lõi {ticker}" if ticker else "Điểm tin cốt lõi thị trường")

    exec_sentences: list[str] = []
    if takeaways:
        lead_txt = takeaways[0]["text"].rstrip(".")
        if scope == "stock" and ticker:
            exec_sentences.append(f"Thông tin đáng chú ý gần nhất về {ticker}: {lead_txt}.")
        else:
            exec_sentences.append(f"Tâm điểm thị trường hiện tại: {lead_txt}.")
        if len(takeaways) >= 2:
            second_txt = takeaways[1]["text"].rstrip(".")
            prefix = "Bên cạnh đó, " if takeaways[1]["tone"] != "negative" else "Ở chiều thận trọng, "
            exec_sentences.append(f"{prefix}{second_txt[0].lower() + second_txt[1:] if second_txt else second_txt}.")
        pos_tw = next((t for t in takeaways[1:] if t["tone"] == "positive"), None)
        neg_tw = next((t for t in takeaways[1:] if t["tone"] == "negative"), None)
        if neg_tw and neg_tw not in takeaways[:2]:
            neg_txt = neg_tw["text"].rstrip(".")
            exec_sentences.append(f"Rủi ro cần lưu ý: {neg_txt}.")
        elif pos_tw and pos_tw not in takeaways[:2]:
            pos_txt = pos_tw["text"].rstrip(".")
            exec_sentences.append(f"Điểm tựa hỗ trợ: {pos_txt}.")
    if freshness_note:
        exec_sentences.append(freshness_note)

    executive_summary = " ".join(exec_sentences)
    if scope == "stock" and ticker:
        watch_point = (
            f"Theo dõi cập nhật KQKD quý tới, dòng tiền khớp lệnh tại {ticker} và công bố thông tin mới từ doanh nghiệp."
        )
    else:
        top_theme_lbl = themes[0]["label"].lower() if themes else "dòng tiền và vĩ mô"
        watch_point = (
            f"Theo dõi diễn biến thanh khoản, giao dịch khối ngoại và nhóm tin {top_theme_lbl} trong các phiên tới."
        )

    synthesis_mode = "extractive"
    if use_ai:
        ai_res = _synthesize_digest_ai(
            recent_pool_sorted,
            scope=scope,
            ticker=ticker,
            company_name=company_name,
            freshness_note=freshness_note,
        )
        if ai_res:
            headline = ai_res["headline"]
            executive_summary = ai_res["executive_summary"]
            takeaways = ai_res["takeaways"]
            if ai_res.get("watch_point"):
                watch_point = ai_res["watch_point"]
            synthesis_mode = "ai"

    highlights = [
        {
            "tag": tw["tag"],
            "title": tw["text"],
            "source": tw["source"],
            "published_at": tw["published_at"] or "Mới cập nhật",
            "url": tw["url"],
            "sentiment": tw["tone"],
        }
        for tw in takeaways[:3]
    ]

    return {
        "tone_code": tone_code,
        "tone_label": tone_label,
        "positive_pct": pos_pct,
        "neutral_pct": neu_pct,
        "negative_pct": neg_pct,
        "headline": headline,
        "executive_summary": executive_summary,
        "takeaways": takeaways,
        "watch_point": watch_point,
        "freshness_note": freshness_note,
        "synthesis_mode": synthesis_mode,
        "themes": themes,
        "mentioned_tickers": mentioned_tickers,
        "highlights": highlights,
    }


def get_news(
    store,
    *,
    scope: str = "market",
    ticker: str = "",
    company_name: str = "",
    limit: int = 20,
    refresh: bool = False,
    sentiment: str = "",
    ttl_seconds: int = 900,
) -> dict:
    """Return cached or freshly scraped news with sentiment breakdown & provenance."""
    scope_clean = "stock" if scope == "stock" or ticker else "market"
    t = symbol(ticker) if scope_clean == "stock" else "MARKET"
    cache_key = f"{scope_clean}:{t}"

    payload = None if refresh or store is None else store.get_news_cache(cache_key)
    if payload is None:
        if scope_clean == "stock":
            items = scrape_ticker_news(t, company_name=company_name, limit=40)
            sources_used = ["CafeF", "TinNhanhCK", "VnEconomy", "VnExpress", "Google News"]
        else:
            items = scrape_market_news(limit=40)
            sources_used = [src for src, _ in MARKET_RSS_FEEDS]
        sent_summary, src_counts = _summarize_articles(items)
        digest = build_news_digest(
            items,
            scope=scope_clean,
            ticker=t if scope_clean == "stock" else "",
            company_name=company_name,
        )
        payload = {
            "scope": scope_clean,
            "ticker": t if scope_clean == "stock" else None,
            "fetched_at": timestamp(),
            "cached": False,
            "sources_used": sources_used,
            "sentiment_summary": sent_summary,
            "source_counts": src_counts,
            "total": len(items),
            "digest": digest,
            "items": items,
        }
        if store is not None:
            try:
                store.set_news_cache(cache_key, scope_clean, payload, ttl_seconds=ttl_seconds)
            except Exception as exc:
                LOG.warning("Failed to cache news %s: %s", cache_key, exc)

    items = list(payload.get("items") or [])
    digest = payload.get("digest")
    if not isinstance(digest, dict) or "takeaways" not in digest or "synthesis_mode" not in digest:
        digest = build_news_digest(
            items,
            scope=scope_clean,
            ticker=t if scope_clean == "stock" else "",
            company_name=company_name,
        )
        payload = {**payload, "digest": digest}
        if store is not None:
            try:
                store.set_news_cache(cache_key, scope_clean, payload, ttl_seconds=ttl_seconds)
            except Exception as exc:
                LOG.warning("Failed to refresh digest cache %s: %s", cache_key, exc)

    sent_filter = str(sentiment or "").strip().lower()
    if sent_filter in {"positive", "neutral", "negative"}:
        items = [a for a in items if a.get("sentiment") == sent_filter]

    cap = max(1, min(50, int(limit or 20)))
    return {
        **payload,
        "digest": digest,
        "count": min(len(items), cap),
        "items": items[:cap],
    }


def enrich_ai_news_sources(store, *, ticker: str = "", company_name: str = "", limit: int = 5) -> list[dict]:
    """Provide scraped VN news formatted like Tavily snippets for AI citations."""
    data = get_news(
        store,
        scope="stock" if ticker else "market",
        ticker=ticker,
        company_name=company_name,
        limit=limit,
    )
    snippets: list[dict] = []
    for item in data.get("items") or []:
        when = item.get("published_at") or ""
        body = item.get("summary") or item.get("title") or ""
        snippets.append({
            "category": "company" if ticker else "market",
            "title": item.get("title") or "",
            "published_date": when,
            "url": item.get("url") or "",
            "content": f"{item.get('source', '')} ({when or 'Mới cập nhật'}) · [{item.get('sentiment_label', 'Trung tính')}]: {body}",
        })
    return snippets
