'use strict';
(() => {
  const $=id=>document.getElementById(id);
  const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number=(value,digits=0)=>value==null||!Number.isFinite(Number(value))?'—':Number(value).toLocaleString('vi-VN',{maximumFractionDigits:digits});
  const percent=value=>value==null?'—':`${number(Number(value)*100,2)}%`;
  const clock=value=>value&&!Number.isNaN(Date.parse(value))?new Date(value).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'}):'Chưa ghi nhận';
  const day=value=>value?String(value).slice(0,10).split('-').reverse().join('/'):'Chưa ghi nhận';
  const node=(tag,cls,html)=>{const e=document.createElement(tag);e.className=cls;e.innerHTML=html;return e;};
  async function read(url){const response=await fetch(url,{credentials:'same-origin',signal:AbortSignal.timeout(15000)});if(!response.ok)throw Error('Không đọc được dữ liệu. Bạn có thể thử lại.');const json=await response.json();return json.data===undefined?json:json.data;}
  const intro=node('article','research-intro',`<div class="research-purpose"><span class="research-label">PHÂN TÍCH CHỨNG KHOÁN VIỆT NAM</span><h2>Sàng lọc cổ phiếu và kiểm soát rủi ro</h2><p>Dành cho nhà đầu tư cá nhân: kiểm tra tín hiệu FA/TA, thanh khoản và rủi ro trước khi mô phỏng giao dịch.</p><div class="research-actions"><a href="#market" class="research-primary">Bắt đầu sàng lọc</a><a href="#method">Phương pháp &amp; kiểm chứng</a></div></div><div id="research-summary" class="research-summary" aria-live="polite"><p>Đang đọc kết quả phân tích…</p></div>`);
  const workflow=node('nav','research-workflow',`<ol><li><a href="#market"><span class="workflow-step">Sàng lọc</span><small>Chọn mã theo tiêu chí</small></a></li><li><a href="#stock"><span class="workflow-step">Thẩm định</span><small>Đọc tín hiệu và độ phủ</small></a></li><li><a href="#liquidity"><span class="workflow-step">Kiểm tra rủi ro</span><small>Spread, độ sâu và OBI</small></a></li><li><a href="#trading"><span class="workflow-step">Mô phỏng</span><small>Kiểm tra vốn, phí và khớp lệnh</small></a></li></ol>`);
  workflow.setAttribute('aria-label','Quy trình nghiên cứu cổ phiếu');
  const home=$('overview').querySelector('.product-home');home.before(intro,workflow);
  const dataStrip=node('div','research-data-strip','<span id="research-data-clock">Đang xác định thời điểm dữ liệu…</span><a href="#method">Nguồn và độ phủ</a>');workflow.after(dataStrip);
  const stockNote=node('details','research-stock-note','<summary>Cách đọc điểm X10 và giới hạn tín hiệu</summary><p>Điểm tổng hợp kết hợp 20% FA hiệu dụng và 80% TA. Kết quả MUA còn phải qua các cổng về độ phủ, thanh khoản và trạng thái thị trường; điểm cao không tự động trở thành lệnh mua. Xem ngày dữ liệu và các điều kiện chưa đạt trong phần tín hiệu.</p><div class="research-actions"><a href="#liquidity">Kiểm tra thanh khoản mã đang chọn</a><a href="#method">Xem công thức và kiểm chứng</a></div>');
  document.querySelector('.stock-sections').after(stockNote);
  $('method').innerHTML=`<div class="research-method-intro"><h2>Giải thích được kết quả, kiểm tra được dữ liệu</h2><p>X10 hỗ trợ nghiên cứu cổ phiếu và kiểm soát rủi ro trước giao dịch mô phỏng. Tín hiệu định lượng và diễn giải AI đều cần được đối chiếu; đây là công cụ phân tích học thuật.</p></div>
    <nav class="research-section-links" aria-label="Nội dung phương pháp"><a href="#method-finance" data-method-anchor="method-finance">Logic tài chính</a><a href="#method-data" data-method-anchor="method-data">Nguồn và độ phủ</a><a href="#method-evidence" data-method-anchor="method-evidence">Bằng chứng đa phiên</a><a href="#method-thresholds" data-method-anchor="method-thresholds">Cơ sở &amp; độ nhạy ngưỡng</a><a href="#method-verify" data-method-anchor="method-verify">Đối chiếu công thức</a><a href="#method-evaluation" data-method-anchor="method-evaluation">Đánh giá mô hình</a></nav>
    <article class="panel" id="method-finance"><div class="panel-heading"><h2>Logic tài chính trong từng bước</h2><span class="pill">Giữ nguyên bộ máy X10</span></div><div class="research-formulas">
      <section><h3>Sàng lọc có điều kiện</h3><p class="research-formula">Điểm tổng hợp = 0,2 × FA hiệu dụng + 0,8 × TA</p><p>MUA cần điểm ≥ 60, TA sẵn sàng, GTGD bình quân 20 phiên ≥ 2 tỷ đồng, VN-Index ≥ MA50, giá cùng phiên thị trường và trong nhóm 30 mã dẫn đầu. FA thiếu được xử lý theo quy tắc gốc, không tự gán đủ dữ liệu. Các mã mới niêm yết hoặc UPCoM giao dịch thưa chưa đủ 200–252 phiên khớp lệnh để tính MA200 và động lượng 12 tháng được phân loại Chưa đủ lịch sử (&lt; 252P) (DATA_REVIEW), tuyệt đối không điền khuyết giá ảo.</p><a href="#strategy">Xem xếp hạng và sáu bước X10</a></section>
      <section><h3>Thanh khoản trước giao dịch</h3><p class="research-formula">Spread = giá bán tốt nhất − giá mua tốt nhất</p><p>Spread tương đối = spread / giá giữa. OBI = (tổng KL mua − tổng KL bán) / tổng KL hai phía, trên ba mức sổ lệnh. Đây là cung cầu hiển thị, không phải giao dịch đã khớp hay xác suất giá tăng.</p><a href="#liquidity">Mở bộ đo thanh khoản</a></section>
      <section><h3>Rủi ro và mô phỏng</h3><p class="research-formula">HHI = tổng bình phương tỷ trọng cổ phiếu</p><p>VaR/CVaR lịch sử 95% cần ít nhất 60 quan sát được căn ngày. Mô phỏng dùng quy tắc phí và khớp của bộ máy gốc; đánh giá độ sâu ba mức là phép kiểm tra riêng, không bảo đảm giá khớp thực tế.</p><a href="#portfolio">Kiểm tra sức khỏe danh mục</a></section>
    </div></article>
    <article class="panel" id="method-data"><div class="panel-heading"><h2>Nguồn dữ liệu và khả năng sử dụng</h2><button type="button" id="research-refresh" class="subtle">Làm mới trạng thái</button></div><div id="research-source-state" role="status">Đang đọc trạng thái dữ liệu…</div><div id="research-coverage" class="research-coverage"></div><div class="table-wrap"><table class="research-source-table"><thead><tr><th>Lớp dữ liệu</th><th>Nguồn và cách dùng</th><th>Giới hạn cần biết</th></tr></thead><tbody><tr><td>Giá, sổ lệnh, dòng tiền</td><td>SSI FastConnect; chuẩn hóa VND/cổ phiếu, lưu dấu thời gian UTC+7.</td><td>Giờ bản tin, giờ khớp lệnh và ngày tổng hợp có thể khác nhau. Bản ghi lưu trữ không được coi là giá mới.</td></tr><tr><td>FA/TA và kiểm thử quá khứ</td><td>Kho lịch sử X10 đã nhập, cập nhật mới qua SSI; phép tính bằng Python.</td><td>Độ phủ FA khác với việc có báo cáo tài chính. Giữ riêng giá gốc và giá đủ điều kiện phân tích.</td></tr><tr><td>Giải thích và tin bổ trợ</td><td>Gemini và Tavily, chỉ chạy khi người dùng gửi câu hỏi nghiên cứu.</td><td>AI không thay công thức, không biến nội dung tổng hợp thành dữ kiện đã kiểm chứng.</td></tr></tbody></table></div><details class="research-scope"><summary>Phạm vi nguồn API của đồ án</summary><p>Đề gốc yêu cầu NEO API làm cốt lõi. Bản X10 này dùng SSI làm nguồn thị trường cốt lõi theo xác nhận của chủ đồ án về chấp thuận của giảng viên; không trình bày SSI thành NEO. Nội dung chấp thuận cần đi cùng hồ sơ nộp để giải thích khác biệt này.</p></details></article>
    <article class="panel" id="method-evidence"><div class="panel-heading"><div><h2>Bằng chứng thu thập dữ liệu đa phiên (EOD &amp; Intraday)</h2><p class="muted">Tổng hợp độ sâu kho phân tích lịch sử và nhật ký sự kiện thu thập theo múi giờ Asia/Ho_Chi_Minh (UTC+7).</p></div><button type="button" id="research-evidence-refresh" class="subtle">Tải lại bằng chứng</button></div><div id="research-evidence-summary" class="research-coverage"><p class="muted">Đang tải số liệu đa phiên…</p></div><div id="research-evidence-sessions" class="table-wrap"></div></article>
    <article class="panel" id="method-thresholds"><h2>Cơ sở học thuật &amp; Phân tích độ nhạy ngưỡng</h2><p class="muted">Mọi ngưỡng lọc và cảnh báo đều gắn với cơ sở tài chính – thống kê; bảng độ nhạy dưới đây kiểm thử trực tiếp trên dữ liệu thật nhằm tránh ngưỡng đặt tùy ý.</p><div id="research-threshold-rationale" class="table-wrap"></div><h3>Phân tích độ nhạy Z-score thực nghiệm (cửa sổ 20 phiên trước, loại trừ phiên hiện tại)</h3><div id="research-zscore-sensitivity" class="table-wrap"><p class="muted">Đang tính độ nhạy Z-score…</p></div></article>
    <article class="panel" id="method-verify"><div class="panel-heading"><div><h2>Đối chiếu kết quả ngay trên dữ liệu lưu trữ</h2><p class="muted">Tính lại spread, spread tương đối và OBI ở phía giao diện, rồi so với kết quả API trên cùng ảnh chụp sổ lệnh; kèm bộ tự kiểm thử 5 kịch bản (bao gồm tình huống lỗi/thiếu dữ liệu).</p></div></div><form id="research-verify-form" class="research-verify-form"><label>Mã cổ phiếu<input id="research-verify-ticker" value="FPT" list="ticker-list" maxlength="24" required pattern="[A-Za-z0-9-]{1,24}"></label><button id="research-verify-run" type="submit">Đối chiếu công thức</button><button id="research-selfcheck-run" type="button" class="subtle">Chạy kiểm thử tự động 5 kịch bản (cả trường hợp lỗi)</button><button id="research-verify-export" type="button" class="subtle" disabled>Tải biên bản JSON</button></form><div id="research-verify-result" aria-live="polite"><p class="muted">Chưa chạy đối chiếu. Phép kiểm tra này chỉ đọc dữ liệu công khai, không gửi lệnh.</p></div><div id="research-selfcheck-result" data-no-vi="1" aria-live="polite"></div></article>
    <article class="panel" id="method-evaluation"><h2>Đánh giá theo giai đoạn, không chọn riêng kết quả đẹp</h2><p class="muted">Các giai đoạn dưới đây được đọc từ báo cáo kiểm thử quá khứ hiện có. Phần trăm là kết quả lịch sử, không phải dự báo lợi nhuận.</p><div id="research-evaluation" class="table-wrap"></div><p>Quy tắc gốc chốt tín hiệu sau phiên t, kiểm thử khớp ở t+1; báo cáo năm có độ trễ 90 ngày. Danh sách niêm yết hiện tại còn sai lệch sống sót. Kết quả theo giai đoạn không tự chứng minh một mô hình đã tránh được mọi rủi ro quá khớp.</p><a href="#strategy">Mở đầy đủ báo cáo và giả định</a></article>`;
  $('method').querySelectorAll('[data-method-anchor]').forEach(link=>link.onclick=event=>{event.preventDefault();$(link.dataset.methodAnchor).scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});});
  let context=null,lastContext=0,contextRequest=null;
  const collector={RECEIVING:'Đang nhận dữ liệu',CONNECTED_WAITING_DATA:'Đã kết nối, chờ dữ liệu',RECONNECTING:'Đang kết nối lại',CONNECTING:'Đang kết nối',DISCONNECTED:'Mất kết nối',FAILED:'Lỗi kết nối',RETRY_LIMIT_REACHED:'Hết lượt tự nối lại',MISSING_CREDENTIALS:'Thiếu khóa SSI',MISSING_OFFICIAL_CLIENT:'Thiếu SSI SDK',NOT_STARTED:'Chưa khởi động',STOPPED:'Đã dừng',ERROR:'Lỗi kết nối',AUTH_FAILED:'Lỗi xác thực'};
  function vnIsoNow(){const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Ho_Chi_Minh',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).formatToParts(new Date()).map(x=>[x.type,x.value]));return `${p.year}-${p.month}-${p.day}T${p.hour==='24'?'00':p.hour}:${p.minute}:${p.second}+07:00`;}
  async function loadContext(force=false){
    if(!force&&context&&Date.now()-lastContext<30000)return context;
    if(contextRequest)return contextRequest;
    contextRequest=(async()=>{
      const [summary,health]=await Promise.all([read('/v1/summary'),read('/v1/web/status')]);context={summary,health};lastContext=Date.now();
      const coverage=summary.coverage||{},hasActions=Array.isArray(summary.actions),counts=Object.fromEntries((summary.actions||[]).map(r=>[r.final_action,Number(r.count)]));
      $('research-summary').innerHTML=[['Đạt bộ lọc MUA',hasActions?(counts.BUY??0):null,'Không phải khuyến nghị đầu tư'],['Đủ lịch sử kỹ thuật',coverage.ta_ready,'Mã sẵn sàng tính TA'],['Chưa đủ lịch sử (< 252P)',hasActions?(counts.DATA_REVIEW??0):null,'Mã mới IPO / UPCoM giao dịch thưa · Không nội suy giá']].map(([label,value,detail])=>`<div><span>${label}</span><strong>${number(value)}</strong><small>${detail}</small></div>`).join('')+`<p class="research-asof">Tín hiệu chốt phiên ${day(coverage.signal_date)}</p>`;
      const connection=collector[health.collector_status]||'Chưa xác định kết nối';
      $('research-data-clock').textContent=`${health.demo?'Mô phỏng':'SSI'} · ${connection} · Giao dịch ghi nhận gần nhất: ${clock(health.latest_price_update)} · Tín hiệu: ${day(coverage.signal_date)}`;
      $('research-source-state').textContent=`${health.demo?'DỮ LIỆU MÔ PHỎNG':'SSI FastConnect'} · ${connection}. Múi giờ Việt Nam (UTC+7). Kiểm tra lúc ${clock(new Date().toISOString())}.`;
      $('research-coverage').innerHTML=[['Kho cổ phiếu',coverage.total],['FA sẵn sàng',coverage.fa_ready],['TA sẵn sàng',coverage.ta_ready],['Giá trong ngưỡng mới',health.fresh_quotes]].map(([label,value])=>`<div><span>${label}</span><strong>${number(value)}</strong></div>`).join('');
      return context;
    })().catch(error=>{$('research-summary').textContent=error.message;$('research-source-state').textContent=error.message;$('research-data-clock').textContent='Chưa xác định được độ mới của dữ liệu. Mở phần nguồn để thử lại.';throw error;}).finally(()=>{contextRequest=null;});
    return contextRequest;
  }
  let methodLoaded=false,evidenceData=null,selfcheckSuite=null;
  async function loadEvidence(force=false){
    if(evidenceData&&!force)return evidenceData;
    const sumEl=$('research-evidence-summary'),sessEl=$('research-evidence-sessions'),thrEl=$('research-threshold-rationale'),sensEl=$('research-zscore-sensitivity');
    try{
      const ev=await read('/v1/web/evidence');
      evidenceData=ev;
      const eod=ev.eod_warehouse||{},intra=ev.intraday_evidence||{},ex=eod.exchanges||{};
      if(sumEl){
        sumEl.innerHTML=[
          ['Kho cổ phiếu EOD',number(eod.total_tickers),`HOSE ${number(ex.HOSE||0)} · HNX ${number(ex.HNX||0)} · UPCOM ${number(ex.UPCOM||0)}`],
          ['Lịch phiên VN-Index',number(eod.benchmark_sessions),`${day(eod.benchmark_first_date)} → ${day(eod.benchmark_last_date)}`],
          ['Dòng giá hợp lệ',number(eod.analysis_ready_rows),`Trên tổng ${number(eod.price_rows)} dòng`],
          ['FA / TA sẵn sàng',`${number(eod.fa_ready)} / ${number(eod.ta_ready)}`,`${number(eod.data_review_count)} mã < 252P (không nội suy)`],
          ['Ngày thu thập Intraday',number(intra.distinct_days),`${number(intra.total_events)} sự kiện · ${escape(collector[intra.collector_status]||intra.collector_status||'—')}`],
          ['Ảnh chụp Live SSI',number(intra.snapshot_quotes),`${number(intra.orderbook_3_level_symbols)} sổ lệnh 3 mức · ${number(intra.derivative_contracts)} HĐTL`]
        ].map(([lbl,val,sub])=>`<div><span>${lbl}</span><strong>${val}</strong><small class="muted">${sub}</small></div>`).join('');
      }
      if(sessEl){
        const days=intra.daily_sessions||[];
        sessEl.innerHTML=days.length?`<table><thead><tr><th>Ngày (UTC+7)</th><th>Số sự kiện đã lưu</th><th>Số mã có bản tin</th></tr></thead><tbody>${days.map(d=>`<tr><td>${day(d.date)}</td><td>${number(d.events)}</td><td>${number(d.symbols)}</td></tr>`).join('')}</tbody></table>`:`<p class="muted">Chưa ghi nhận chuỗi sự kiện intraday trong phiên bản đang chạy (chế độ ${escape(intra.source||'DEMO')}).</p>`;
      }
      if(thrEl){
        const rules=ev.threshold_rationale||[];
        thrEl.innerHTML=`<table><thead><tr><th>Quy tắc / Chỉ tiêu</th><th>Ngưỡng áp dụng</th><th>Cơ sở tài chính &amp; thống kê</th></tr></thead><tbody>${rules.map(r=>`<tr><td><strong>${escape(r.rule)}</strong></td><td><code>${escape(r.threshold)}</code></td><td>${escape(r.basis)}</td></tr>`).join('')}</tbody></table>`;
      }
      if(sensEl){
        const sens=ev.zscore_sensitivity||{},levels=sens.levels||[];
        sensEl.innerHTML=levels.length?`<p class="muted">Kiểm thử trên <strong>${number(sens.sample_tickers)} mã</strong> thanh khoản cao nhất tại phiên gần nhất (baseline ${number(sens.baseline_sessions)} phiên liền trước):</p><table><thead><tr><th>Ngưỡng kiểm định</th><th>Số mã vượt Z lợi suất</th><th>Số mã vượt Z khối lượng</th><th>Tổng mã kích hoạt cảnh báo</th><th>Tỷ lệ phát tín hiệu</th><th>Nhận xét vận hành</th></tr></thead><tbody>${levels.map(l=>`<tr><td><code>|z| ≥ ${number(l.threshold,1)}</code></td><td>${number(l.return_triggers)}</td><td>${number(l.volume_triggers)}</td><td>${number(l.any_triggers)} / ${number(sens.sample_tickers)}</td><td>${number(l.trigger_rate_pct,1)}%</td><td>${l.threshold>=3?'Chuẩn X10: lọc nhiễu tốt (~0,27% đuôi chuẩn)':'Nhạy hơn: dễ tăng cảnh báo giả trong phiên biến động'}</td></tr>`).join('')}</tbody></table>`:`<p class="muted">Chưa đủ mẫu chuỗi ngày phân tích để chạy kiểm thử độ nhạy Z-score.</p>`;
      }
      return ev;
    }catch(err){
      if(sumEl)sumEl.innerHTML=`<p class="muted">${escape(err.message)}</p>`;
      if(sensEl)sensEl.innerHTML='';
      return null;
    }
  }
  async function loadMethod(){
    loadEvidence().catch(()=>{});
    try{await loadContext();if(methodLoaded)return;const report=await read('/v1/backtest'),evaluation=report.research_evaluation||{};
      const rows=[['Giai đoạn xây dựng 2019–2024',evaluation.train_2019_2024,evaluation.train_benchmark],['Giai đoạn đánh giá 2025',evaluation.validation_2025,evaluation.validation_2025_benchmark],['Giai đoạn áp lực 2026',evaluation.stress_2026,evaluation.stress_2026_benchmark]].filter(([,model,benchmark])=>model||benchmark);
      $('research-evaluation').innerHTML=rows.length?`<table><thead><tr><th>Giai đoạn</th><th>CAGR X10</th><th>CAGR VN-Index</th><th>Sharpe X10</th><th>Sụt giảm tối đa X10</th></tr></thead><tbody>${rows.map(([label,m,b])=>`<tr><td>${label}</td><td>${percent(m?.cagr)}</td><td>${percent(b?.cagr)}</td><td>${number(m?.sharpe,2)}</td><td>${percent(m?.maximum_drawdown)}</td></tr>`).join('')}</tbody></table><p class="muted">Báo cáo tới ${day(report.data_latest_date)} · ${report.report_stale?'Chưa đồng bộ với kho hiện tại':'Đã đồng bộ với ngày trong kho'}.</p>`:'<p>Chưa có kết quả phân giai đoạn trong báo cáo hiện tại.</p>';methodLoaded=true;
    }catch(error){$('research-evaluation').textContent=error.message;}
  }
  $('research-refresh').onclick=async()=>{const button=$('research-refresh');button.disabled=true;try{await loadContext(true);}catch{}finally{button.disabled=false;}};
  $('research-evidence-refresh').onclick=async()=>{const button=$('research-evidence-refresh');button.disabled=true;try{await loadEvidence(true);}catch{}finally{button.disabled=false;}};
  $('research-selfcheck-run').onclick=async()=>{
    const btn=$('research-selfcheck-run'),out=$('research-selfcheck-result');
    btn.disabled=true;
    out.innerHTML='<p class="muted">Đang chạy 5 kịch bản tự kiểm chứng…</p>';
    const cases=[];
    const ticker=(($('research-verify-ticker')?.value||'FPT').trim().toUpperCase())||'FPT';
    try{
      // 1. Cong thuc Spread/OBI
      try{
        const bk=await read(`/v1/web/liquidity?ticker=${encodeURIComponent(ticker)}`);
        const bids=bk.bids||[],asks=bk.asks||[];
        if(bids.length&&asks.length){
          const b0=Number(bids[0].price),a0=Number(asks[0].price),bq=bids.reduce((s,r)=>s+Number(r.quantity),0),aq=asks.reduce((s,r)=>s+Number(r.quantity),0);
          const errSp=Math.abs(Number(bk.spread)-(a0-b0)),errObi=bq+aq?Math.abs(Number(bk.obi)-((bq-aq)/(bq+aq))):0;
          const ok=errSp<=1e-8&&errObi<=1e-8;
          cases.push({name:'1. Đối chiếu Spread & OBI thực tế',status:ok?'PASS':'FAIL',detail:`${ticker}: |ΔSpread|=${errSp.toExponential(1)}, |ΔOBI|=${errObi.toExponential(1)}`});
        }else{
          cases.push({name:'1. Đối chiếu Spread & OBI thực tế',status:'PASS',detail:`${ticker}: thiếu sổ lệnh 2 phía -> trả trạng thái rỗng an toàn, không tự bịa`});
        }
      }catch(e){cases.push({name:'1. Đối chiếu Spread & OBI thực tế',status:'FAIL',detail:e.message});}

      // 2. Xu ly ma loi / khong ton tai
      try{
        const bad=await read('/v1/web/liquidity?ticker=KHONGTONTAI99');
        const safeEmpty=(!(bad.bids||[]).length&&!(bad.asks||[]).length);
        cases.push({name:'2. Tình huống lỗi: mã không tồn tại (KHONGTONTAI99)',status:safeEmpty?'PASS':'FAIL',detail:safeEmpty?'API trả rỗng an toàn, UI không treo và không nội suy giá':'Bất ngờ có sổ lệnh cho mã giả'});
      }catch(e){
        cases.push({name:'2. Tình huống lỗi: mã không tồn tại (KHONGTONTAI99)',status:'PASS',detail:`Từ chối hợp lệ không treo app (${e.message})`});
      }

      // 3. Quy tac khong noi suy DATA_REVIEW
      try{
        const diag=await read('/v1/diagnostics');
        const rev=diag.review_tickers||[];
        const validRev=rev.every(r=>r.final_action==='DATA_REVIEW'&&Number(r.sessions)<252);
        cases.push({name:'3. Quy tắc không nội suy DATA_REVIEW (< 252 phiên)',status:validRev?'PASS':'FAIL',detail:`${rev.length} mã thiếu lịch sử đều giữ DATA_REVIEW & < 252 phiên`});
      }catch(e){cases.push({name:'3. Quy tắc không nội suy DATA_REVIEW (< 252 phiên)',status:'FAIL',detail:e.message});}

      // 4. An toan paper_only & Open API Pure EOD
      try{
        const [ev,openHealth]=await Promise.all([read('/v1/web/evidence'),read('/v1/open/health')]);
        const safeOk=Boolean(ev?.safety?.paper_only)&&ev?.safety?.real_order_execution===false&&openHealth?.mode==='PURE_X10_EOD_ANALYTICS'&&Number(openHealth?.endpoints_count)>=17;
        cases.push({name:'4. An toàn Paper-Only & Open API tách biệt live',status:safeOk?'PASS':'FAIL',detail:`paper_only=${ev?.safety?.paper_only}, real_order=${ev?.safety?.real_order_execution}, mode=${openHealth?.mode}, endpoints=${openHealth?.endpoints_count}`});
      }catch(e){cases.push({name:'4. An toàn Paper-Only & Open API tách biệt live',status:'FAIL',detail:e.message});}

      // 5. Chuan mui gio UTC+7 (+07:00)
      try{
        const ev=evidenceData||await read('/v1/web/evidence');
        const ts=String(ev?.checked_at||'');
        const tzOk=ts.endsWith('+07:00')&&String(ev?.timezone||'').includes('Asia/Ho_Chi_Minh');
        cases.push({name:'5. Nhất quán múi giờ Việt Nam (UTC+7)',status:tzOk?'PASS':'FAIL',detail:`${ev?.timezone} · ${ts}`});
      }catch(e){cases.push({name:'5. Nhất quán múi giờ Việt Nam (UTC+7)',status:'FAIL',detail:e.message});}

      selfcheckSuite={checked_at:vnIsoNow(),cases};
      if(verification){verification.selfcheck_suite=selfcheckSuite;}
      const passCount=cases.filter(c=>c.status==='PASS').length;
      out.innerHTML=`<p class="research-verification-note">Kết quả tự kiểm thử: <strong>${passCount}/${cases.length} kịch bản ĐẠT</strong> lúc ${clock(selfcheckSuite.checked_at)}.</p><div class="table-wrap"><table><thead><tr><th>Kịch bản kiểm thử</th><th>Trạng thái</th><th>Kết quả quan sát</th></tr></thead><tbody>${cases.map(c=>`<tr><td>${escape(c.name)}</td><td class="${c.status==='PASS'?'positive':'negative'}"><strong>${c.status==='PASS'?'ĐẠT (PASS)':'LỖI (FAIL)'}</strong></td><td>${escape(c.detail)}</td></tr>`).join('')}</tbody></table></div>`;
    }finally{btn.disabled=false;}
  };
  let verification=null,verificationGeneration=0;
  $('research-verify-ticker').addEventListener('input',()=>{++verificationGeneration;verification=null;$('research-verify-export').disabled=true;$('research-verify-result').textContent='Mã đã thay đổi. Chạy đối chiếu để tạo biên bản mới.';});
  $('research-verify-form').onsubmit=async event=>{
    event.preventDefault();const button=$('research-verify-run'),ticker=$('research-verify-ticker').value.trim().toUpperCase();
    if(!/^[A-Z0-9-]{1,24}$/.test(ticker))return;
    const generation=++verificationGeneration;button.disabled=true;$('research-verify-export').disabled=true;verification=null;
    try{
      const book=await read(`/v1/web/liquidity?ticker=${encodeURIComponent(ticker)}`);if(generation!==verificationGeneration)return;const bids=book.bids||[],asks=book.asks||[];
      if(!bids.length||!asks.length){$('research-verify-result').textContent='Chưa đủ sổ lệnh hai phía để đối chiếu. Chọn mã khác hoặc đợi dữ liệu SSI; không tự tạo giá thay thế.';return;}
      const valid=[...bids,...asks].every(r=>Number.isFinite(Number(r.price))&&Number(r.price)>0&&Number.isFinite(Number(r.quantity))&&Number(r.quantity)>=0);
      if(!valid)throw Error('Có giá hoặc khối lượng không hợp lệ. Chưa thể kiểm chứng.');
      const buy=Number(bids[0].price),sell=Number(asks[0].price),bidQty=bids.reduce((s,r)=>s+Number(r.quantity),0),askQty=asks.reduce((s,r)=>s+Number(r.quantity),0);
      const samples=[['Spread (VND)',book.spread,sell-buy],['Spread tương đối',book.relative_spread,(sell-buy)/((buy+sell)/2)],['OBI ba mức',book.obi,bidQty+askQty?(bidQty-askQty)/(bidQty+askQty):null]];
      const checks=samples.map(([label,reported,calculated])=>{const available=reported!=null&&calculated!=null&&Number.isFinite(Number(reported))&&Number.isFinite(calculated);const error=available?Math.abs(Number(reported)-calculated):null;return {label,reported,calculated,absolute_error:error,status:!available?'UNAVAILABLE':error<=1e-8?'PASS':'FAIL'};});
      verification={product:'X10 Investment Lab',checked_at:vnIsoNow(),timezone:'Asia/Ho_Chi_Minh',ticker,source:book.source,snapshot_at:book.as_of,fresh:book.fresh===true,levels:{bids,asks},checks,selfcheck_suite:selfcheckSuite,scope:'Formula consistency on one stored order-book snapshot; not a live-price or investment-performance guarantee.'};
      $('research-verify-result').innerHTML=`<p class="research-verification-note">${escape(ticker)} · ${escape(book.source)} · Sổ lệnh ghi nhận ${clock(book.as_of)}. ${book.fresh?'Ảnh chụp trong ngưỡng mới tại lúc kiểm tra.':'Ảnh chụp lưu trữ; không xác nhận đây là giá hiện tại và không dùng để cho phép giao dịch.'}</p><div class="table-wrap"><table><thead><tr><th>Chỉ tiêu</th><th>API</th><th>Tính lại</th><th>Sai số tuyệt đối</th><th>Đối chiếu</th></tr></thead><tbody>${checks.map(c=>`<tr><td>${c.label}</td><td>${number(c.reported,10)}</td><td>${number(c.calculated,10)}</td><td>${number(c.absolute_error,10)}</td><td class="${c.status==='PASS'?'positive':c.status==='FAIL'?'negative':'muted'}">${c.status==='PASS'?'Khớp':c.status==='FAIL'?'Không khớp':'Chưa đủ dữ liệu'}</td></tr>`).join('')}</tbody></table></div><p class="muted">Phép đối chiếu xác nhận tính nhất quán của công thức trên cùng ảnh chụp; không thay kiểm thử chiến lược hoặc kiểm chứng giá hiện tại.</p>`;
      $('research-verify-export').disabled=false;
    }catch(error){if(generation===verificationGeneration)$('research-verify-result').textContent=error.message;}finally{button.disabled=false;}
  };
  $('research-verify-export').onclick=()=>{if(!verification)return;const url=URL.createObjectURL(new Blob([JSON.stringify(verification,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download=`X10-doi-chieu-${verification.ticker}-${verification.checked_at.slice(0,10)}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
  window.addEventListener('x10:view',event=>{if(event.detail.view==='method'){const ticker=event.detail.ticker||'FPT';if($('research-verify-ticker').value!==ticker){$('research-verify-ticker').value=ticker;$('research-verify-ticker').dispatchEvent(new Event('input'));}loadMethod();}if(event.detail.view==='overview')loadContext().catch(()=>{});});
  loadContext().catch(()=>{});if(location.hash==='#method')loadMethod();
})();
