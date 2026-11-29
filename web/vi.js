'use strict';
(() => {
  const words={
    'Overview':'Nhịp thị trường','Stock Analysis':'Phân tích cổ phiếu','Market Intelligence':'Bộ lọc cổ phiếu','Liquidity & Order Flow':'Thanh khoản và sổ lệnh',
    'Portfolio':'Sức khỏe danh mục','Trading Lab':'Giao dịch mô phỏng','Strategy Lab':'Xếp hạng và kiểm thử chiến lược','Derivatives':'Chênh lệch phái sinh','Alerts':'Cảnh báo thông minh','AI Research':'Trợ lý giải thích thị trường',
    'INVESTMENT LAB':'NGHIÊN CỨU ĐẦU TƯ','Research · Risk · Discipline':'Phân tích · Rủi ro · Kỷ luật','WORKSPACE':'KHÔNG GIAN LÀM VIỆC','PAPER ONLY':'GIAO DỊCH MÔ PHỎNG','X10 WEB PLATFORM':'NỀN TẢNG ĐẦU TƯ X10',
    'X10 ORIGINAL ENGINE':'BỘ MÁY X10','VN30 Futures Basis Monitor':'Theo dõi chênh lệch phái sinh – cơ sở','Market Pulse':'Độ rộng và thanh khoản thị trường','Foreign Flow Radar':'Dòng tiền nước ngoài',
    'Anomaly Radar':'Phát hiện bất thường','Smart Alert Center':'Trung tâm cảnh báo','Portfolio Risk Monitor':'Theo dõi rủi ro danh mục','Pre-Trade Check':'Kiểm tra trước giao dịch',
    'Liquidity & Order Flow':'Thanh khoản và sổ lệnh','Notification Center':'Trung tâm thông báo','Watchlist':'Danh sách theo dõi','watchlist':'danh sách theo dõi',
    'Unified Score':'Điểm tổng hợp','Unified':'Điểm tổng hợp','Strategy CAGR':'Tăng trưởng năm của chiến lược','VN-Index CAGR':'Tăng trưởng năm của VN-Index','Alpha CAGR':'Mức vượt VN-Index mỗi năm',
    'Max Drawdown':'Sụt giảm lớn nhất','Max DD':'Sụt giảm lớn nhất','Annualized':'Quy đổi năm','Train 2019–2024':'Xây dựng 2019–2024','Validation 2025':'Đánh giá 2025','Stress 2026':'Giai đoạn áp lực 2026',
    'SCREEN_BUY':'Đạt bộ lọc mua','DATA_REVIEW':'Chưa đủ lịch sử (< 252P)','MARKET_DEFENSIVE':'Thị trường thận trọng','BULL_ABOVE_REGIME_MA':'Xu hướng tăng','DEFENSIVE_BELOW_REGIME_MA':'Xu hướng phòng thủ',
    'SCORE_BELOW_ENTRY':'Điểm chưa đạt ngưỡng mua','FA_HARD_REJECT':'Chưa qua điều kiện cơ bản','MISSING_TA':'Chưa đủ 200–252 phiên khớp lệnh (mã mới niêm yết / giao dịch thưa)','STALE_PRICE':'Chưa cập nhật cùng phiên','ILLIQUID':'Thanh khoản thấp',
    'BUY':'Mua','SELL':'Bán','HOLD':'Nắm giữ','WATCH':'Theo dõi','EXIT':'Thoát vị thế','UNAVAILABLE':'Chưa đủ dữ liệu tính toán','STALE':'Giá từ phiên gần nhất',
    'EOD_COMPARISON':'So sánh giá đóng cửa','LAST_MATCHED':'Gần nhất','LIVE':'Trong phiên','EXPIRED':'Đã đáo hạn','OK':'Đạt','READY':'Sẵn sàng','EMPTY':'Chưa có vị thế','UNKNOWN':'Chưa xác định',
    'NO_FILL':'Chưa có khối lượng phù hợp','PARTIAL':'Có thể thực hiện một phần','INSUFFICIENT_DATA':'Chưa đủ dữ liệu','INSUFFICIENT_HISTORY':'Đang tích lũy lịch sử',
    'TIMESTAMP_MISMATCH':'Hai thời điểm không khớp','UNIT_OR_SOURCE_MISMATCH':'Nguồn hoặc đơn vị chưa khớp','UNDERLYING_MISMATCH':'Lệch chỉ số cơ sở','MISSING_TIMESTAMP':'Chưa ghi nhận giờ khớp','MISSING_VERIFIED_EXPIRY':'Chưa có ngày đáo hạn xác thực',
    'PREMIUM':'Cao hơn cơ sở (Premium)','DISCOUNT':'Thấp hơn cơ sở (Discount)','PAR':'Ngang cơ sở','CONVERGING':'Hội tụ','DIVERGING':'Phân kỳ','STABLE':'Ổn định',
    'FAILED':'Lỗi kết nối','RETRY_LIMIT_REACHED':'Hết lượt tự nối lại','DISCONNECTED':'Mất kết nối','MISSING_CREDENTIALS':'Thiếu khóa SSI','MISSING_OFFICIAL_CLIENT':'Thiếu SSI SDK',
    'DEMO_EOD':'Giá mô phỏng cuối ngày','SSI_REALTIME':'Giá khớp SSI','EOD_FALLBACK':'Giá cuối phiên','SSI_RAW_EOD':'Giá cuối phiên SSI','SSI_LIVE_ADJUSTED_ESTIMATE':'Giá SSI quy về cơ sở danh mục',
    'warning':'Cần chú ý','critical':'Quan trọng','info':'Thông tin','price_above':'Giá vượt ngưỡng','price_below':'Giá dưới ngưỡng','relative_spread_above':'Chênh lệch giá vượt ngưỡng','obi_above':'OBI lớn hơn','obi_below':'OBI nhỏ hơn','basis_abs_pct_above':'Biên độ chênh lệch phái sinh vượt ngưỡng',
    'signal':'Tín hiệu','daily_digest':'Bản tin hằng ngày','risk':'Rủi ro','basis':'Chênh lệch giá','basis_anomaly':'Chênh lệch bất thường','anomaly':'Bất thường',
    'Technology':'Công nghệ','Finance':'Tài chính','Banking':'Ngân hàng','index_points':'Điểm chỉ số','points':'Điểm','shares':'Cổ phiếu','contracts':'Hợp đồng',
    'realtime':'thời gian thực','intraday':'trong phiên','backtest':'kiểm thử quá khứ','Backtesting':'Kiểm thử quá khứ','Backtest':'Kiểm thử quá khứ','EOD':'cuối ngày',
    'futures':'hợp đồng tương lai','Basis':'Chênh lệch giá','basis':'chênh lệch giá','Annualized Volatility':'Biến động quy đổi năm','Stress Testing':'Thử sức chịu đựng','Stress':'Kịch bản biến động',
    'RS6M':'Sức mạnh tương đối 6 tháng','Momentum':'Động lượng','Breakout':'Vượt đỉnh','breakout':'vượt đỉnh','Sharpe':'Hệ số Sharpe','CAGR':'Tăng trưởng kép năm','Alpha':'Phần vượt thị trường',
    'NEXT_CLOSE':'Giá đóng cửa phiên tiếp theo','PROVISIONAL':'Tạm tính','SIMULATED':'Mô phỏng','SOURCE_ADJUSTED':'Giá điều chỉnh từ nguồn','ANNUAL_ONLY_ASSUMED_REPORTING_LAG':'Báo cáo năm có giả định độ trễ công bố',
    'DEMO':'MÔ PHỎNG','True':'Có','False':'Không','benchmark':'Lịch phiên VN-Index','observed_union':'Các phiên có quan sát',
    'Technology and Information':'Công nghệ và thông tin','coverage':'độ phủ','price_volume':'điểm giá và khối lượng','unified':'điểm tổng hợp','entry':'ngưỡng mua','exit':'ngưỡng thoát','top':'nhóm đầu','liquid':'thanh khoản đạt','reason':'lý do',
    'PRICE_BELOW_MA':'Giá dưới đường trung bình','TRAILING_STOP_60D':'Chạm ngưỡng dừng lỗ theo đỉnh 60 phiên','SCORE_BELOW_EXIT':'Điểm dưới ngưỡng thoát','MARKET_REGIME':'Điều kiện thị trường','MISSING_BENCHMARK_SESSION_CALENDAR':'Chưa đủ lịch phiên chỉ số','MISSING_VERIFIED_ADJUSTED_HISTORY':'Cần lịch sử giá điều chỉnh',
    'Aligned adjusted-price returns and current constant weights; cash has zero return; no fill-forward or square-root scaling':'Lợi suất giá điều chỉnh theo các phiên liền kề, tỷ trọng hiện tại không đổi; tiền mặt có lợi suất bằng 0; không điền giá thiếu hoặc quy đổi căn bậc hai thời gian.',
    'Visible three-level depth only; no queue priority, hidden liquidity, impact or guaranteed fill':'Ước tính trên ba mức giá công khai; chưa xét thứ tự chờ, thanh khoản ẩn và tác động thị trường; không bảo đảm thực hiện đủ khối lượng.',
    'Futures minus matched VN30 spot; excludes dividends/funding, not an arbitrage recommendation':'Giá hợp đồng trừ VN30 tại thời điểm tương ứng; chưa điều chỉnh cổ tức và chi phí vốn, không phải khuyến nghị kinh doanh chênh lệch.',
    'Failed to fetch':'Chưa kết nối được máy chủ. Vui lòng thử lại.','NetworkError when attempting to fetch resource.':'Kết nối bị gián đoạn. Vui lòng thử lại.',
    'net income':'lợi nhuận ròng','Net income':'Lợi nhuận ròng','Bollinger':'Dải Bollinger',
    'DEMO_LIVE_ESTIMATE':'Giá mô phỏng trong phiên','Stress Test':'Thử sức chịu đựng','Historical VaR':'Giá trị rủi ro lịch sử',
    'SSI market data':'Dữ liệu thị trường SSI','Python research engine':'Bộ máy phân tích Python','Investment Lab':'Nghiên cứu đầu tư','P&L':'Lãi/lỗ',
    'WebSocket đã kết nối':'Dữ liệu đã kết nối','WebSocket đang kết nối':'Đang kết nối dữ liệu','WebSocket ngắt · có thể tải lại':'Kết nối gián đoạn · có thể tải lại',
    'ASSUMED_90D_REPORTING_LAG':'Giả định báo cáo được biết sau 90 ngày','CURRENT_LISTED_UNIVERSE_ONLY':'Chỉ gồm doanh nghiệp đang niêm yết hiện tại',
    'Signal after close t; fill at close t+1; first price return t+1 to t+2. Fractional adjusted units, cash divided among vacant slots; existing holdings not rebalanced.':'Tính tín hiệu sau đóng cửa phiên t, thực hiện theo giá đóng cửa phiên t+1; bắt đầu ghi lợi suất từ t+1 tới t+2. Dùng đơn vị giá điều chỉnh; chia tiền mặt cho các vị trí còn trống, không tái cân bằng vị thế đang giữ.',
    'Signals use close t and fill at close t+1. No entry-day price return. Annual FA uses the configured reporting lag; current snapshots are excluded.':'Tín hiệu dùng đóng cửa phiên t, thực hiện ở đóng cửa t+1; không ghi lợi suất ngày vào lệnh. Báo cáo cơ bản áp dụng độ trễ công bố đã cấu hình, không dùng ảnh chụp số liệu hiện tại để tính lại quá khứ.',
  };
  Object.assign(words,{
    balance_sheet:'Bảng cân đối kế toán',cash_flow:'Lưu chuyển tiền tệ',income_statement:'Kết quả kinh doanh',
    ACCOUNTS_PAYABLE:'Phải trả người bán',SHORT_TERM_ASSETS:'Tài sản ngắn hạn',OWNERS_EQUITY:'Vốn chủ sở hữu',CASH_FLOW:'Dòng tiền hoạt động',GROSS_PROFIT:'Lợi nhuận gộp',PROFIT_AFTER_TAX_PARENT_COMPANY:'Lợi nhuận sau thuế công ty mẹ',PROFIT_BEFORE_TAX:'Lợi nhuận trước thuế',
    accounts_payable:'Phải trả người bán',current_assets:'Tài sản ngắn hạn',operating_cash_flow:'Dòng tiền hoạt động',gross_profit:'Lợi nhuận gộp',profit_before_tax:'Lợi nhuận trước thuế',
    bonus_shares:'Cổ phiếu thưởng',capital_increase:'Tăng vốn',cash_dividend:'Cổ tức tiền mặt',
    TOTAL_ASSETS:'Tổng tài sản',
    income:'Kết quả kinh doanh',net_income:'Lợi nhuận ròng',
    'Thị trường Bull':'Thị trường tăng','Signal':'Tín hiệu','score':'điểm',
  });
  const labels={
    ticker:'Mã',company_name:'Doanh nghiệp',exchange:'Sàn',industry:'Ngành',sector:'Lĩnh vực',status:'Trạng thái',reason:'Diễn giải',source:'Nguồn',date:'Ngày',as_of:'Ghi nhận',
    price:'Giá',close:'Giá đóng cửa',open:'Giá mở cửa',high:'Giá cao nhất',low:'Giá thấp nhất',volume:'Khối lượng',adjusted_close:'Giá điều chỉnh',trading_value:'Giá trị giao dịch',
    signal_date:'Ngày tín hiệu',final_action:'Hành động',screen_action:'Kết quả bộ lọc',decision_reason:'Giải thích tín hiệu',watch_reason:'Lý do theo dõi',unified_score:'Điểm tổng hợp',unified_rank:'Thứ hạng',
    fa_score:'Điểm cơ bản',ta_score:'Điểm kỹ thuật',effective_fa:'Điểm cơ bản hiệu dụng',fa_coverage:'Độ phủ cơ bản',fa_status:'Trạng thái cơ bản',ta_status:'Trạng thái kỹ thuật',
    quality_score:'Chất lượng',growth_score:'Tăng trưởng',value_score:'Định giá',safety_score:'An toàn',roe:'Lợi nhuận trên vốn',roa:'Lợi nhuận trên tài sản',pe:'Giá trên lợi nhuận',pb:'Giá trên sổ sách',
    profit_margin:'Biên lợi nhuận',profit_growth:'Tăng trưởng lợi nhuận',revenue_cagr_3y:'Tăng trưởng doanh thu 3 năm',debt_equity:'Nợ trên vốn chủ',current_ratio:'Thanh toán ngắn hạn',
    price_fresh:'Giá cập nhật cùng phiên',momentum_pass:'Động lượng',trend_pass:'Xu hướng',rs_pass:'Sức mạnh tương đối',breakout_pass:'Vượt đỉnh',volume_pass:'Điều kiện khối lượng',market_bull:'Bộ lọc thị trường tăng',
    ma20:'Trung bình 20 phiên',ma50:'Trung bình 50 phiên',ma200:'Trung bình 200 phiên',avg_vol20:'Khối lượng bình quân 20 phiên',volume_ratio:'Tỷ lệ khối lượng',return_3m:'Hiệu suất 3 tháng',return_6m:'Hiệu suất 6 tháng',return_12m:'Hiệu suất 12 tháng',
    high_close20:'Đỉnh đóng cửa 20 phiên',high_close60:'Đỉnh đóng cửa 60 phiên',avg_trading_value_20d:'Giá trị bình quân 20 phiên',missing_data_reason:'Phạm vi dữ liệu',
    VaR95_VND:'Giá trị rủi ro 95% (VND)',CVaR95_VND:'Tổn thất trung bình ở đuôi 5% (VND)',Annualized_Volatility:'Biến động quy đổi năm',samples:'Số quan sát',required:'Số quan sát yêu cầu',HHI:'Mức tập trung',largest_weight:'Tỷ trọng lớn nhất',method:'Phương pháp',
    weights:'Tỷ trọng theo mã',sectors:'Tỷ trọng theo ngành',sector_weights:'Tỷ trọng theo ngành',cash:'Tiền mặt',cash_weight:'Tỷ trọng tiền mặt',historical_var:'Giá trị rủi ro lịch sử',expected_shortfall_95:'Tổn thất trung bình ở đuôi 5%',annualized_volatility:'Biến động quy đổi năm',
    total_value:'Tổng giá trị',total_pnl:'Tổng lãi lỗ',equity:'Tổng tài sản',initial_cash:'Vốn ban đầu',realized_pnl:'Lãi lỗ đã thực hiện',unrealized_pnl:'Lãi lỗ chưa thực hiện',total_return:'Tỷ suất lợi nhuận',market_value:'Giá trị thị trường',
    side:'Chiều giao dịch',capital:'Vốn kiểm tra',target_quantity:'Khối lượng mục tiêu',filled_quantity:'Khối lượng đáp ứng',unfilled_quantity:'Khối lượng còn lại',quantity:'Số lượng',gross:'Giá trị trước phí',fee:'Phí',cash_effect:'Thay đổi tiền mặt',
    estimated_price:'Giá ước tính',slippage_vs_midpoint:'Chênh lệch so với giá giữa',simulated:'Giao dịch mô phỏng',fills:'Phân bổ theo mức giá',cash_sufficient:'Tiền mặt đáp ứng',portfolio_equity:'Tổng tài sản danh mục',estimated_notional_weight:'Tỷ trọng giao dịch dự tính',
    portfolio_impact:'Ảnh hưởng danh mục',execution_note:'Cách khớp lệnh',before_weight:'Tỷ trọng trước',after_weight:'Tỷ trọng sau',before_cash:'Tiền mặt trước',after_cash:'Tiền mặt sau',before_hhi:'Tập trung trước',after_hhi:'Tập trung sau',
    position_quantity_before:'Số lượng đang giữ',position_quantity_after:'Số lượng dự kiến',warnings:'Điểm cần chú ý',id:'Số lệnh',price_source:'Nguồn giá',trade_time:'Giờ khớp',market_date:'Ngày giao dịch',signal_action:'Tín hiệu mô hình',
    pnl:'Lãi lỗ kịch bản',shocks:'Mức biến động giả định',cagr:'Tăng trưởng kép năm',sharpe:'Hệ số Sharpe',maximum_drawdown:'Sụt giảm lớn nhất',trade_count:'Số giao dịch',winning_trade_rate:'Tỷ lệ giao dịch lãi',
    strategy_metrics:'Kết quả chiến lược',vnindex_metrics:'Kết quả VN-Index',alpha_cagr:'Mức vượt thị trường mỗi năm',data_latest_date:'Ngày dữ liệu',report_stale:'Cần cập nhật kết quả',research_evaluation:'Đánh giá theo giai đoạn',
    train_2019_2024:'Huấn luyện 2019–2024',train_benchmark:'VN-Index giai đoạn huấn luyện',validation_2025:'Kiểm chứng 2025',validation_2025_benchmark:'VN-Index năm 2025',stress_2026:'Kiểm tra 2026',stress_2026_benchmark:'VN-Index năm 2026',
    simulation_version:'Phiên bản mô phỏng',positions:'Vị thế',pending_orders:'Lệnh chờ',model:'Danh mục mô hình',market:'Thị trường',regime:'Xu hướng thị trường',summary_text:'Nhận định định lượng',
    benchmark_date:'Ngày chỉ số',market_bull:'Xu hướng tăng',market_context:'Bối cảnh thị trường',notes:'Ghi chú',note:'Ghi chú',description:'Mô tả',
    expiry:'Ngày đáo hạn',days_to_expiry:'Số ngày tới đáo hạn',basis:'Chênh lệch giá (điểm)',basis_pct:'Chênh lệch giá (%)',annualized_simple_basis:'Chênh lệch quy đổi năm',spot:'Chỉ số cơ sở',future:'Giá hợp đồng',timestamp_skew_seconds:'Độ lệch thời điểm (giây)',underlying_index:'Chỉ số cơ sở',market_state:'Trạng thái giá',calendar_spread_vs_front:'Chênh kỳ gần',
    observations:'Số quan sát',confidence:'Mức tin cậy',horizon_sessions:'Số phiên',concentration_hhi:'Chỉ số tập trung',liquidity:'Thanh khoản',stress:'Kịch bản biến động',return_session_pairs:'Các cặp phiên',calendar_source:'Lịch phiên',
    start_date:'Ngày bắt đầu',end_date:'Ngày kết thúc',total_trades:'Số giao dịch',total_fees:'Tổng phí',final_equity:'Tài sản cuối kỳ',total_return_pct:'Tổng lợi nhuận (%)',
    warning:'Cần chú ý',critical:'Quan trọng',info:'Thông tin',cash_effect:'Tác động tiền mặt',fee_rate:'Tỷ lệ phí',lot_size:'Lô giao dịch',execution_price:'Giá thực hiện',
    execution:'Cách thực hiện mô phỏng',lookahead_control:'Kiểm soát dữ liệu tương lai',fa_backtest_status:'Giả định dữ liệu cơ bản',survivorship_bias_status:'Phạm vi doanh nghiệp',research_valid:'Đã xác nhận mô hình nghiên cứu',research_scope:'Giới hạn nghiên cứu',generated_at_utc:'Thời điểm tạo báo cáo',
  };
  const phrases=Object.keys(words).filter(k=>k.length>3&&!words[k].includes(k)).sort((a,b)=>b.length-a.length);
  function tr(value){
    if(value==null)return 'Chưa có công bố';if(typeof value==='boolean')return value?'Có':'Không';if(typeof value!=='string')return String(value);
    if(words[value])return words[value];if(labels[value])return labels[value];
    let result=value.replace(/\b([a-z][a-z_0-9]*)=/g,(all,key)=>(labels[key]||words[key]||key)+'=');for(const key of phrases)if(result.includes(key))result=result.split(key).join(words[key]);
    result=result.replace(/\b(\d{4})[-/](\d{2})[-/](\d{2})(?: 00:00:00)?(?=\s|$|[",])/g,'$3/$2/$1');
    return result;
  }
  function localize(value,parent=''){
    if(value==null)return 'Chưa có công bố';if(typeof value==='boolean')return value?'Có':'Không';
    if(typeof value==='number')return new Intl.NumberFormat('vi-VN',{maximumFractionDigits:6,style:/weight|coverage|confidence|slippage|volatility|return|cagr|margin|cash_weight/.test(parent)?'percent':'decimal'}).format(value);
    if(Array.isArray(value))return value.map(v=>localize(v,parent));
    if(typeof value==='object'){const out={};for(const [key,v] of Object.entries(value)){if(v==null||key==='ticket')continue;const name=labels[key]||words[key]||(/^[A-Z0-9-]{1,24}$/.test(key)?key:null);if(name)out[name]=localize(v,/weights|sectors/.test(parent)?'weight':key);}return out;}
    return tr(value);
  }
  function skipEl(el){return !el||['SCRIPT','STYLE'].includes(el.tagName)||Boolean(el.closest('code,pre,[data-no-vi],#api-portal-root'));}
  function tree(root){
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);const nodes=[];while(walker.nextNode())nodes.push(walker.currentNode);
    for(const node of nodes){if(skipEl(node.parentElement))continue;const next=tr(node.nodeValue);if(next!==node.nodeValue)node.nodeValue=next;}
  }
  const api={tr,key:key=>labels[key]||words[key]||null,localize,pretty:value=>JSON.stringify(localize(value),null,2),tree};
  if(typeof module!=='undefined')module.exports=api;
  if(typeof window!=='undefined'){window.X10VI=api;document.addEventListener('DOMContentLoaded',()=>{tree(document.body);new MutationObserver(records=>{for(const record of records){if(record.type==='characterData'){const node=record.target;if(skipEl(node.parentElement))continue;const next=tr(node.nodeValue);if(next!==node.nodeValue)node.nodeValue=next;}else for(const node of record.addedNodes)if(node.nodeType===Node.ELEMENT_NODE&&!skipEl(node))tree(node);else if(node.nodeType===Node.TEXT_NODE&&!skipEl(node.parentElement)){const next=tr(node.nodeValue);if(next!==node.nodeValue)node.nodeValue=next;}}}).observe(document.body,{childList:true,subtree:true,characterData:true});});}
})();
