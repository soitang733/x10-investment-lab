"""Bridge to X10's existing Gemini/Tavily research, without Telegram or DNSE."""
import os
import re


def configured(name):
    value = os.getenv(name, '').strip()
    return bool(value and not value.lower().startswith(('replace_', 'your_')))


def _relay_configured():
    return configured('X10_AI_RELAY_URL') and configured('X10_AI_RELAY_SECRET')


_OUTPUT_LABELS = {
    "live_market_ssi": "dữ liệu SSI trong phiên",
    "market_summary": "dữ liệu phiên hoàn tất và kết quả X10",
    "derivatives_by_index": "dữ liệu phái sinh theo chỉ số",
    "derivatives_front": "hợp đồng phái sinh kỳ gần",
    "discover_overview": "bộ lọc thị trường X10",
    "top_unified_leaders": "các mã có điểm X10 nổi bật",
    "top_volume_surge": "các mã có khối lượng tăng mạnh",
    "top_liquidity": "các mã có thanh khoản nổi bật",
    "user_portfolio": "danh mục mô phỏng",
    "signal_from_rule_engine": "tín hiệu do bộ máy X10 tính",
    "latest_daily_price": "giá phiên hoàn tất gần nhất",
    "ssi_market_snapshot": "ảnh chụp thị trường SSI",
    "DATA_REVIEW": "chưa đủ lịch sử kỹ thuật",
    "MISSING_TA": "thiếu dữ liệu để tính một số chỉ báo kỹ thuật",
    "INSUFFICIENT_DATA": "chưa đủ dữ liệu",
}


def _humanize_output(answer: str) -> str:
    """Keep provider prose user-facing and prevent internal context keys leaking."""
    text = str(answer or "")
    for raw, label in _OUTPUT_LABELS.items():
        text = re.sub(rf"(?<![\w]){re.escape(raw)}(?![\w])", label, text, flags=re.IGNORECASE)
    text = re.sub(r"(?<![\w])null(?![\w])", "chưa có dữ liệu", text, flags=re.IGNORECASE)
    return text.strip()


def _generate_via_relay(prompt: str, max_tokens: int = 1900) -> str:
    import requests
    from stock_ai_reply import AIServiceError

    url = os.getenv('X10_AI_RELAY_URL', '').strip()
    secret = os.getenv('X10_AI_RELAY_SECRET', '').strip()
    resp = requests.post(
        url,
        headers={'X-X10-Relay-Secret': secret, 'Content-Type': 'application/json'},
        json={'prompt': prompt, 'max_tokens': max_tokens},
        timeout=45,
    )
    if not resp.ok:
        try:
            err_body = resp.json()
        except Exception:
            err_body = {}
        status_code = int(err_body.get('status_code') or resp.status_code or 502)
        provider_status = str(err_body.get('provider_status') or '')
        raise AIServiceError(status_code, provider_status[:40])
    data = resp.json()
    answer = str(data.get('answer') or '').strip()
    if not answer:
        raise AIServiceError(502, 'EMPTY_RELAY_RESPONSE')
    return answer


def status(adapter):
    return {'status':'CONFIGURED' if adapter.provider is not None else 'MISSING_GEMINI_CREDENTIALS',
            'provider':'GEMINI', 'news_provider':'TAVILY',
            'news_configured':configured('TAVILY_API_KEY'),
            'relay':_relay_configured()}


def existing_provider(context, question):
    import json
    from stock_ai_reply import generate_content
    from stock_research import _sources,_evidence,_cited_sources,_plain_text,STRATEGY_EXPLANATION
    context = {k:v for k,v in context.items() if not k.startswith('dnse_') and k not in {'latest_trade_raw','latest_trade_price_vnd'}}
    context = {**context, 'market_data_contract':{
        'source':'SSI', 'stock_price_unit':'VND_per_share',
        'dnse_data_included':False, 'raw_history_is_adjusted':False,
        'missing_signal_means':'Unavailable, never infer BUY/HOLD/EXIT'}}
    is_market = context.get('research_scope') == 'MARKET_OVERVIEW'
    signal=context.get('signal_from_rule_engine') or {}
    q_lower = str(question or "").lower()
    wants_news = any(k in q_lower for k in ("tin", "news", "vĩ mô", "vi mo", "sự kiện", "su kien", "chính sách", "lãi suất", "tỷ giá", "ảnh hưởng", "vì sao"))
    try:
        if is_market:
            sources=_sources('VN-Index','thị trường chứng khoán Việt Nam VN30','Chứng khoán Việt Nam') if wants_news or not _relay_configured() else []
        else:
            sources=_sources(signal.get('ticker',''),signal.get('company_name',''),signal.get('industry',''))
    except Exception:sources=[]
    if not sources and wants_news and (is_market or signal.get('ticker')) and (_relay_configured() or configured('GEMINI_API_KEY') or configured('GEMINI_FALLBACK_API_KEYS')):
        try:
            from .news_scraper import enrich_ai_news_sources
            sources = enrich_ai_news_sources(
                None,
                ticker='' if is_market else (signal.get('ticker') or ''),
                company_name=signal.get('company_name') or '',
                limit=3,
            )
        except Exception:
            sources = []
    scope_guide = (
        "Người dùng đang hỏi tổng quan thị trường / sàng lọc cơ hội / so sánh cổ phiếu / phái sinh / danh mục. "
        "QUY TẮC TRỌNG TÂM: Trả lời trực diện ĐÚNG câu hỏi của người dùng, KHÔNG lan man sang nội dung không liên quan: "
        "- Nếu hỏi về phái sinh / VN30 / VN100 / basis / arbitrage: phân tích ĐỦ CẢ HAI rổ `derivatives_by_index.VN30` (41I1*) và `derivatives_by_index.VN100` (41I2*), nêu giá cơ sở, giá HĐTL, chênh lệch (điểm và %), trạng thái chiết khấu/cao hơn cơ sở (`Discount`/`Premium`), ngày đáo hạn, xu hướng `basis_trend`, và phân biệt rõ đây là cặp khớp đồng bộ gần nhất (`LAST_MATCHED` ngày nào) với chỉ số live SSI hiện tại (`live_market_ssi`). Không khuyến nghị kinh doanh chênh lệch giá (arbitrage), chỉ phân tích chi phí nắm giữ (cost of carry) và rủi ro kỹ thuật. Không tự ý liệt kê cổ phiếu rời rạc khi người dùng không hỏi lọc mã. "
        "- Nếu hỏi về dòng tiền / khối ngoại / độ rộng / diễn biến hôm nay: ưu tiên số liệu từ `live_market_ssi` (chỉ số live, số mã tăng/giảm/đứng, mua/bán ròng khối ngoại & top mã) và ghi rõ giờ cập nhật UTC+7, tách biệt với bộ tín hiệu chốt phiên EOD (`market_summary`). "
        "- Chỉ liệt kê top mã (`top_unified_leaders`, `top_volume_surge`, `top_liquidity`) khi người dùng hỏi tìm cổ phiếu / cơ hội / trạng thái bộ lọc X10; khi liệt kê phải kèm điểm X10 / GTGD tỷ đồng để người đọc đánh giá thanh khoản. "
        if is_market else ""
    )
    prompt=("Bạn là Trợ lý AI X10. Bộ máy X10 cung cấp dữ kiện và tín hiệu; bạn CHỈ diễn giải, không tự tính lại điểm, không tạo tín hiệu mới và không thay đổi kết quả X10. "
            "Trả lời bằng tiếng Việt chuyên nghiệp, súc tích, chia đoạn hoặc gạch đầu dòng `- ` gọn gàng, KHÔNG dùng ký tự Markdown (`**`, `#`, `` ` ``) và KHÔNG lặp ngoặc kép dịch máy như `Thấp hơn cơ sở (Discount)` (chỉ viết `chiết khấu (Discount)` hoặc `cao hơn cơ sở (Premium)`). "
            "Không được để lộ tên trường dữ liệu, tên biến, JSON, snake_case hoặc trạng thái nội bộ như live_market_ssi, market_summary, DATA_REVIEW, MISSING_TA, READY, null. Hãy chuyển chúng thành tiếng Việt tự nhiên. "
            "Cấu trúc câu trả lời theo đúng thứ tự: KẾT QUẢ X10; AI DIỄN GIẢI; MỐC CẦN THEO DÕI; NGUỒN VÀ GIỚI HẠN. Phần KẾT QUẢ X10 chỉ nhắc lại dữ kiện có trong ngữ cảnh. Phần AI DIỄN GIẢI phải ghi rõ đây là diễn giải, không phải tín hiệu mới. "
            "Nếu người dùng hỏi nên mua/bán mã nào, không đưa khuyến nghị cá nhân; chỉ nêu mã đang đạt bộ lọc X10, điều kiện, dữ liệu còn thiếu và rủi ro. Nếu không có trích đoạn tin, ghi rõ câu trả lời chỉ dùng dữ liệu X10 và không dùng tin bên ngoài. "
            + scope_guide
            + "Dữ liệu giá, sổ lệnh, chỉ số và phái sinh chỉ từ SSI. Giá cổ phiếu SSI đã là VND/cổ phiếu, "
            "không nhân 1000; chỉ số và hợp đồng tương lai dùng điểm. Không có dữ liệu DNSE trong luồng này. "
            "Các tín hiệu do quy tắc X10 tính sẵn, không tự đổi hoặc bịa số FA/TA. Null là chưa có dữ liệu, không phải 0. "
            "Luôn tách bạch 3 mốc dữ liệu: (1) Giá/chỉ số live SSI trong phiên (`live_market_ssi`), (2) Dữ liệu chốt phiên EOD & mô hình X10 (`market_summary`), (3) Cặp khớp phái sinh đồng bộ (`LIVE` hoặc `LAST_MATCHED`). "
            "Chỉ dùng trích đoạn tin có đánh số để nói về tin tức và gắn `[n]` ngay sau nhận định; nếu không có trích đoạn tin thì tuyệt đối không bịa thêm tin bên ngoài. "
            "Đây là phân tích học thuật, không phải khuyến nghị mua/bán đầu tư.\n"
            +json.dumps({'question':question[:1000],'context':context,'strategy':STRATEGY_EXPLANATION},ensure_ascii=False,default=str)
            + ('\nTrích đoạn tin: '+_evidence(sources) if sources else '\nKhông đính kèm tin tức ngoài; chỉ phân tích trực tiếp số liệu thị trường và định lượng hiện có.'))
    if _relay_configured():
        answer = _generate_via_relay(prompt, max_tokens=1900)
    else:
        answer, _ = generate_content(prompt, search=False, max_tokens=1900)
    return _humanize_output(_plain_text(answer)),_cited_sources(answer,sources)


def existing_adapter():
    from .legacy import ResearchAdapter
    enabled = _relay_configured() or configured('GEMINI_API_KEY') or configured('GEMINI_FALLBACK_API_KEYS')
    return ResearchAdapter(existing_provider if enabled else None)
