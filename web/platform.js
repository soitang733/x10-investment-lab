'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const VI=window.X10VI;
  const views = [
    ['overview','Nhịp thị trường','Độ rộng, thanh khoản và bối cảnh thị trường cho quy trình nghiên cứu cổ phiếu.'],
    ['stock','Phân tích cổ phiếu','Thẩm định điểm cơ bản, kỹ thuật và điều kiện hình thành tín hiệu X10.'],
    ['market','Bộ lọc cổ phiếu','Lọc, xếp hạng, so sánh và chọn mã để nghiên cứu sâu hơn.'],
    ['foreign','Phân tích khối ngoại','Dòng tiền khối ngoại toàn 3 sàn, 12 ngành, phân kỳ giá–khối ngoại 60 phiên và biến động room từ SSI.','Khối ngoại'],
    ['liquidity','Thanh khoản và sổ lệnh','Đo chênh lệch mua–bán, độ sâu ba mức và mất cân bằng sổ lệnh (OBI).','Thanh khoản & sổ lệnh'],
    ['portfolio','Danh mục mô phỏng','Tổng quan tài sản, giao dịch, rủi ro và lịch sử trong một không gian thống nhất.'],
    ['trading','Danh mục mô phỏng','Mở thẳng công cụ giao dịch trong không gian danh mục mô phỏng.'],
    ['strategy','Xếp hạng và kiểm thử chiến lược','Xếp hạng theo điểm X10, đọc quy tắc và đối chiếu kết quả kiểm thử quá khứ.','Xếp hạng & kiểm thử'],
    ['derivatives','Chênh lệch phái sinh – cơ sở','Theo dõi chênh lệch giữa hợp đồng tương lai chỉ số (VN30, VN100) và chỉ số cơ sở trên cặp giá đối chiếu thời điểm.','Chênh lệch phái sinh'],
    ['alerts','Cảnh báo thông minh','Thiết lập ngưỡng, lọc sự kiện và theo dõi cảnh báo riêng theo tài khoản.'],
    ['ai','Trợ lý AI X10','Gemini diễn giải dữ kiện SSI và kết quả X10; không tự tạo hoặc thay đổi tín hiệu.','Trợ lý AI X10'],
    ['api','Cổng API Mở X10','Tài liệu OpenAPI, quản lý API Key và trình thử gọi 17 endpoint thuần X10 cho tích hợp hệ thống.','Cổng API Mở'],
    ['profile','Tài khoản & Bảo mật','Đăng nhập bằng Google hoặc tài khoản X10, quản lý hồ sơ và phiên đăng nhập.','Tài khoản'],
    ['method','Phương pháp & kiểm chứng','Công thức, nguồn dữ liệu và đối chiếu kết quả tài chính.']
  ];
  const methodSection=document.createElement('section');methodSection.id='method';methodSection.className='view';methodSection.hidden=true;document.querySelector('main').append(methodSection);
  const state = {user:null, identityKey:null, identityEpoch:0, alertBaseline:false, view:'overview', ticker:'', positions:[], socket:null, attempts:0, alertsSeen:new Set(), basis:[], basisUnderlying:'', basisContract:'', pretrade:null, pretradeRevision:0, generation:0, refreshAt:0, faPeriod:'annual', reportSection:'stock', universeLoaded:false};
  let originalChart=null;

  const fmt = (v, digits=0) => v == null ? '—' : typeof v==='number' ? (Number.isFinite(v) ? v.toLocaleString('vi-VN',{maximumFractionDigits:digits}) : '—') : String(v);
  const moneyCompact=v=>v==null?'—':Math.abs(v)>=1e12?`${fmt(v/1e12,2)} nghìn tỷ`:Math.abs(v)>=1e9?`${fmt(v/1e9,2)} tỷ`:Math.abs(v)>=1e6?`${fmt(v/1e6,2)} triệu`:fmt(v);
  function dateTime(value){if(!value)return 'Chưa nhận dữ liệu';const date=new Date(value);return Number.isNaN(date.valueOf())?'Thời gian không hợp lệ':`${new Intl.DateTimeFormat('vi-VN',{dateStyle:'short',timeStyle:'medium',timeZone:'Asia/Ho_Chi_Minh'}).format(date)} UTC+7`;}
  const pct = v => v == null ? '—' : `${fmt(v*100,2)}%`;
  const text = (id,value) => {if(!$(id))return;if(typeof value==='string'&&/^[\s]*[\[{]/.test(value)){try{value=VI.pretty(JSON.parse(value));}catch{}}$(id).textContent=id==='data-time'&&/^\d{4}-\d{2}-\d{2}T/.test(value)?dateTime(value):VI.tr(value);};
  function element(tag, value, cls) { const e=document.createElement(tag); if(value!=null)e.textContent=VI.tr(value); if(cls)e.className=cls; return e; }
  function notice(message) { text('notice',message); $('notice').hidden=!message; }
  const marketStatus=element('div',null,'notice');marketStatus.id='market-status';marketStatus.setAttribute('role','status');marketStatus.hidden=true;$('notice').before(marketStatus);
  function empty(id,message) { if(!$(id))return;const defaults={'overview-buy':'Chưa có mã đạt điều kiện mua ở phiên này.','overview-exit':'Chưa phát sinh tín hiệu thoát vị thế.','model-pos-wrap':'Danh mục mô hình chưa mở vị thế.','model-pend-wrap':'Chưa có lệnh mô hình đang chờ.','positions':'Danh mục hiện đang giữ tiền mặt.','trades':'Chưa phát sinh giao dịch mô phỏng.','rankings':'Không có mã phù hợp bộ lọc đã chọn.','anomalies':'Đang tổng hợp các quan sát để so sánh.','financials-table':'Chưa có báo cáo trong kỳ đang chọn.'};const e=element('p',message||defaults[id]||'Không có bản ghi trong phạm vi đã chọn.','empty'); $(id).replaceChildren(e); }
  function table(id, columns, rows) {
    if(!$(id)) return;
    if(!rows?.length) return empty(id);
    columns=columns.filter(([,key])=>typeof key==='function'||rows.some(r=>r[key]!=null&&r[key]!==''));
    const t=element('table'), head=element('tr'), body=element('tbody'), thead=element('thead');
    columns.forEach(([name])=>head.append(element('th',name))); thead.append(head); t.append(thead,body);
    rows.forEach(row=>{const tr=element('tr'); columns.forEach(([,key,format])=>{
      const val = typeof key==='function' ? key(row) : row[key];
      const td = element('td');
      if(val instanceof Node) td.append(val); else td.textContent = VI.tr((format||fmt)(val));
      tr.append(td);
    });
      if(row.ticker && !row._noNav){tr.dataset.ticker=row.ticker; tr.tabIndex=0; const select=()=>{setTicker(row.ticker);location.hash='stock';};tr.onclick=e=>{if(e.target.closest('button'))return;select();};tr.onkeydown=e=>{if(e.key==='Enter')select();};}
      body.append(tr);});
    $(id).replaceChildren(t);
  }
  function metrics(id, rows) { if(!$(id))return; $(id).replaceChildren(...rows.filter(([,value])=>value!=null&&value!=='—').map(([label,value,detail])=>{const e=element('div',null,'metric');e.append(element('small',label),element('strong',value));if(detail)e.append(element('div',detail,'detail'));return e;})); }
  function details(id,obj){if(!$(id))return;$(id).classList.add('table-wrap','key-values');table(id,[['Chỉ tiêu','key'],['Giá trị','value']],Object.entries(obj||{}).filter(([key,value])=>key!=='ticket'&&value!=null&&VI.key(key)).map(([key,value])=>({key:VI.key(key),value:typeof value==='object'?VI.pretty({[key]:value}):typeof value==='number'?(/weight|slippage|coverage|confidence|Volatility/.test(key)?pct(value):fmt(value,/cash|fee|capital|gross|price|pnl|VaR|CVaR/.test(key)?0:6)):VI.tr(value)})));}

  async function api(path,payload) {
    const epoch=state.identityEpoch;
    const accessToken=await window.X10Supabase?.accessToken?.()||'';
    const headers=payload===undefined?{}:{'Content-Type':'application/json','X-CSRF-Token':state.user?.csrf||''};
    if(accessToken)headers.Authorization=`Bearer ${accessToken}`;
    const r=await fetch(path,{method:payload===undefined?'GET':'POST',credentials:'same-origin',headers,body:payload===undefined?undefined:JSON.stringify(payload),signal:AbortSignal.timeout(path.includes('/ai')?60000:15000)});
    const data=await r.json();
    if(epoch!==state.identityEpoch)throw new DOMException('Tài khoản đã thay đổi; bỏ qua phản hồi cũ.','AbortError');
    if(!r.ok){if(r.status===401){state.user=null;account();} throw Error(data.error||`Không thể đọc dữ liệu (${r.status})`);} return data.data===undefined?data:data.data;
  }
  async function safe(fn) {try{return await fn();}catch(e){if(e.name==='AbortError')return;notice(e.name==='TimeoutError'?'Yêu cầu quá thời gian; hãy thử lại khi dữ liệu sẵn sàng.':e.message);}}
  function bind(id,fn,type='click') {$(id)?.addEventListener(type,e=>{if(type==='submit')e.preventDefault();safe(()=>fn(e));});}
  async function confirmBrowserSession(expectedUser, attempts=6){
    for(let attempt=0;attempt<attempts;attempt++){
      if(attempt)await new Promise(resolve=>setTimeout(resolve,120*(attempt+1)));
      const response=await fetch(`/v1/web/session?confirm=${Date.now()}`,{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(5000)});
      const body=await response.json().catch(()=>({}));
      const session=body?.data;
      if(response.ok&&session?.authenticated&&session.user?.user_id===expectedUser?.user_id)return session.user;
    }
    throw Error('Phiên đăng nhập chưa được trình duyệt lưu. Hãy cho phép cookie cho trang X10 rồi thử lại.');
  }

  function account(){
    const key=state.user?.user_id??null;
    if(key!==state.identityKey){
      state.identityKey=key;state.identityEpoch++;state.positions=[];state.alertsSeen.clear();state.alertBaseline=false;invalidatePretrade();
      window.dispatchEvent(new CustomEvent('x10:identity'));
      const socket=state.socket;state.socket=null;socket?.close();
      for(const id of ['watchlist','alert-list','alert-rules','portfolio-metrics','positions','allocation','risk-summary','correlation','liquidity-risk','trades','stress-result','pretrade-result','order-result','absorb-result'])$(id)?.replaceChildren();
      if($('risk-warnings')) $('risk-warnings').hidden=true;
      text('badge','0');if($('daily-digest'))$('daily-digest').checked=false;if($('place-order'))$('place-order').disabled=true;
    }
    text('account',state.user?(state.user.display_name||state.user.username):'Đăng nhập');
    if(!state.user){invalidatePretrade();}
  }
  function requireUser(){if(!state.user){$('auth-dialog').showModal();throw Error('Đăng nhập tài khoản web để tiếp tục.');}}
  function invalidatePretrade(){state.pretrade=null;state.pretradeRevision++;if($('place-order'))$('place-order').disabled=true;window.dispatchEvent(new CustomEvent('x10:pretrade-invalidated'));}
  function setTicker(value){value=value.trim().toUpperCase();if(!/^[A-Z0-9-]{1,24}$/.test(value))throw Error('Mã không hợp lệ.');if(value!==state.ticker)state.exchange=null;state.ticker=value;['ticker','order-ticker','rule-ticker'].forEach(id=>{if($(id))$(id).value=value;});invalidatePretrade();}

  const chartPanel=element('article',null,'panel');
  chartPanel.append(element('h2','Biểu đồ nến TradingView Pro · SSI Realtime'));
  const chartContainer=element('div');
  chartContainer.id='original-chart';
  const nativeAttribution=element('p','TradingView Lightweight Charts™ © 2025 TradingView, Inc. · Apache 2.0. Nến live được cập nhật từ SSI FastConnect V3 (tách khỏi backtest).','muted');nativeAttribution.id='native-chart-attribution';
  chartPanel.append(chartContainer,nativeAttribution);$('stock-detail').closest('article').before(chartPanel);
  const ssiPanel=element('article',null,'panel');ssiPanel.id='ssi-profile';const ssiTitle=element('h2','Hồ sơ và giao dịch SSI'),ssiInfo=element('p',null,'muted'),ssiCards=element('div',null,'metrics'),ssiMaster=element('div',null,'metrics'),ssiEvents=element('div',null,'table-wrap');ssiInfo.id='ssi-profile-info';ssiCards.id='ssi-summary-cards';ssiMaster.id='ssi-master-cards';ssiEvents.id='ssi-events';ssiPanel.append(ssiTitle,ssiInfo,ssiMaster,element('h3','Tổng hợp giao dịch theo ngày'),ssiCards,element('h3','Sự kiện quyền từ SSI'),ssiEvents);$('stock').append(ssiPanel);
  const exportButton=element('button','Tải lịch sử giá SSI','subtle');exportButton.onclick=()=>safe(async()=>{exportButton.disabled=true;try{const ticker=state.ticker,r=await fetch(`/v1/web/ssi-export?ticker=${encodeURIComponent(ticker)}`);if(r.status===202){notice((await r.json()).message);return;}if(!r.ok)throw Error('Chưa tải được dữ liệu SSI.');const url=URL.createObjectURL(await r.blob()),a=element('a');a.href=url;a.download=`${ticker}_SSI.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}finally{exportButton.disabled=false;}});ssiPanel.append(exportButton);

  const reportPanel=element('article',null,'panel');
  const repHead=element('div',null,'panel-heading');
  repHead.append(element('h2','Báo cáo và lịch sử tín hiệu gốc'));
  const repTabs=element('div',null,'inline');
  for(const [sec,lbl] of [['stock','Tổng hợp'],['fa','FA'],['ta','TA']]){
    const btn=element('button',lbl,'subtle');
    btn.onclick=()=>safe(async()=>{state.reportSection=sec;const r=await api(`/v1/web/report?ticker=${encodeURIComponent(state.ticker)}&section=${sec}`);text('original-report',r.text);window.dispatchEvent(new CustomEvent('x10:stock-report',{detail:{ticker:state.ticker,text:r.text}}));});
    repTabs.append(btn);
  }
  repHead.append(repTabs);
  const report=element('pre');report.id='original-report';const signalHistory=element('div');signalHistory.id='signal-history';signalHistory.className='table-wrap';
  reportPanel.append(repHead,report,signalHistory);chartPanel.after(reportPanel);

  const technical=$('stock-detail').closest('article'),fold=element('details'),summary=element('summary','Chi tiết FA/TA và báo cáo tài chính');fold.append(summary,$('stock-detail'));technical.replaceChildren(fold);
  const faAvailability=element('p',null,'muted');faAvailability.id='fa-availability';faAvailability.setAttribute('role','status');fold.append(faAvailability);
  // Keep the working chart alongside the signal rather than an empty legacy canvas.
  const primaryChart=$('price-chart').closest('article');primaryChart.replaceChildren(...chartPanel.childNodes);chartPanel.remove();
  primaryChart.querySelector('h2').id='stock-title';
  const priceBasisNote=element('p',null,'muted');priceBasisNote.id='price-basis-note';primaryChart.append(priceBasisNote);
  const signalFold=element('details');signalFold.append(element('summary','Chi tiết tín hiệu'),$('signal-checks'));$('ta-checks').after(signalFold);
  primaryChart.parentElement.classList.add('stock-primary-grid');
  primaryChart.parentElement.after(ssiPanel);
  const archivedActions=$('corporate-actions');archivedActions.hidden=true;
  $('financials-table').before(element('p','Báo cáo tài chính từ kho lịch sử X10 đã nhập; dữ liệu giao dịch và sự kiện quyền hiện tại lấy từ SSI.','muted'));
  const dailyLabel=element('label',null,'daily-digest-toggle'),daily=element('input');daily.id='daily-digest';daily.type='checkbox';daily.style.width='auto';daily.onchange=()=>safe(async()=>{requireUser();await api('/v1/web/preferences',{daily_digest:daily.checked});notice('Đã lưu lựa chọn bản tin web lúc 08:00 (có gửi bù sau khi khởi động lại).');});dailyLabel.append(daily,element('span','Nhận bản tin watchlist web lúc 08:00'));$('alert-rule-form').after(dailyLabel);

  async function ensureUniverse(){
    if(state.universeLoaded) return;
    try{
      const rows=await api('/v1/universe');
      const dl=$('ticker-list');
      if(dl && Array.isArray(rows)){
        dl.replaceChildren(...rows.map(r=>{const o=document.createElement('option');o.value=r.ticker;o.textContent=r.company_name||'';return o;}));
        state.universeLoaded=true;
      }
    }catch{}
  }

  function explainDecision(x){
    if(!x || !x.ticker) return 'Chưa có tín hiệu X10 được tính từ dữ liệu EOD (score/FA/TA).';
    if(x.final_action==='DATA_REVIEW'){
      const miss=x.missing_data_reason?` Chỉ tiêu chưa đủ chuỗi tính: ${x.missing_data_reason}.`:'';
      const faPart=x.fa_coverage!=null?` Độ phủ phân tích cơ bản (FA): ${pct(x.fa_coverage)}.`:'';
      return `CHƯA ĐỦ LỊCH SỬ KỸ THUẬT (< 252 phiên): Mã mới niêm yết hoặc giao dịch thưa nên chưa đủ 200–252 phiên khớp lệnh để tính MA200 / động lượng 12 tháng. Hệ thống X10 không điền khuyết giá ảo để giữ tính chính xác định lượng.${miss}${faPart}`;
    }
    if(x.final_action!=='BUY') return `${VI.tr(x.final_action||'DATA_REVIEW')} · ${VI.tr(x.watch_reason||x.exit_reason_code||'Theo kết quả bộ lọc X10')}. Điểm tổng hợp ${fmt(x.unified_score,1)}/100; điểm kỹ thuật ${fmt(x.ta_score,1)}/100${x.fa_coverage!=null?`; độ phủ phân tích cơ bản ${pct(x.fa_coverage)}`:''}.`;
    const effFa = Number.isFinite(Number(x.effective_fa)) ? fmt(Number(x.effective_fa),1) : '—';
    return [
      `KẾT LUẬN: ${x.ticker} phát tín hiệu BUY tại dữ liệu EOD ${String(x.signal_date||'').slice(0,10)} (score ${fmt(x.unified_score,1)}/100, xếp hạng #${fmt(x.unified_rank)}).`,
      `FA: điểm thô ${fmt(x.fa_score,1)}/100 (độ phủ ${pct(x.fa_coverage)}), FA hiệu dụng ${effFa} (trọng số 20%).`,
      `TA: điểm giá–khối lượng ${fmt(x.ta_score,1)}/100 (trọng số 80%). Động lượng ${x.momentum_pass?'ĐẠT':'CHƯA ĐẠT'}, RS6M ${x.rs_pass?'ĐẠT':'CHƯA ĐẠT'}, Xu hướng ${x.trend_pass?'ĐẠT':'CHƯA ĐẠT'}, Breakout ${x.breakout_pass?'ĐẠT':'CHƯA ĐẠT'}, Khối lượng ${x.volume_pass?'ĐẠT':'CHƯA ĐẠT'}.`
    ].join('\n');
  }

  const chartRegistry=new Map();
  function themeTokens(){
    const cs=getComputedStyle(document.body),g=(k,f)=>cs.getPropertyValue(k).trim()||f;
    return {
      text:g('--text','#0f2537'),muted:g('--muted','#566c7e'),line:g('--line','#dbe4ec'),
      accent:g('--accent','#08776e'),positive:g('--positive','#058a60'),negative:g('--negative','#d63c52'),
      panel:g('--panel','#ffffff')
    };
  }
  function chartTickDate(v){const s=String(v||'');if(s.includes('T')){const d=new Date(s);if(!Number.isNaN(d.valueOf()))return new Intl.DateTimeFormat('vi-VN',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Ho_Chi_Minh'}).format(d);}return VI.tr(s.slice(0,10));}
  function drawMultiSeries(id, seriesList, digits=2, suffix='', opts={}){
    const canvas=$(id);if(!canvas)return;
    chartRegistry.set(id,{seriesList,digits,suffix,opts});
    const ctx=canvas.getContext('2d');if(!ctx)return;
    const width=Math.max(280,Math.floor(canvas.parentElement?.clientWidth||canvas.clientWidth||600)),height=240;
    const dpr=Math.min(2,window.devicePixelRatio||1);
    canvas.width=width*dpr;canvas.height=height*dpr;
    ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,width,height);
    const tk=themeTokens();
    const clean=seriesList.map(s=>({...s,points:(s.points||[]).filter(p=>Number.isFinite(p.value))})).filter(s=>s.points.length>=1);
    if(!clean.length){ctx.font='12px system-ui';ctx.fillStyle=tk.muted;ctx.fillText('Chưa đủ dữ liệu để vẽ biểu đồ.',14,34);return;}
    const primaryTxt=clean.length?`${clean[0].label}: ${fmt(clean[0].points.at(-1).value,digits)}${suffix}`:'';
    ctx.font='600 12px system-ui';const leftW=ctx.measureText(primaryTxt).width;
    ctx.font='500 11px system-ui';const legendW=clean.length>1?clean.reduce((a,s)=>a+ctx.measureText(`● ${s.label}`).width+14,0):0;
    const stackLegend=clean.length>1&&(12+leftW+14+legendW>width-66);
    const padL=12,padR=66,padT=stackLegend?42:34,padB=26,plotW=Math.max(80,width-padL-padR),plotH=Math.max(60,height-padT-padB);
    const allVals=clean.flatMap(s=>s.points.map(p=>p.value));
    let min=Math.min(...allVals),max=Math.max(...allVals);
    if(opts.bars){min=Math.min(0,min);max=Math.max(0,max);}
    const rawSpan=max-min;const padSpan=rawSpan>0?rawSpan*0.08:Math.max(0.5,Math.abs(max)*0.04);
    min-=padSpan;max+=padSpan;const span=max-min||1;
    const yAt=v=>padT+((max-v)/span)*plotH;
    const xAt=(i,len)=>len<=1?padL+plotW/2:padL+(i/(len-1))*plotW;

    const drawFrame=(hoverIdx=null)=>{
      ctx.clearRect(0,0,width,height);
      // Grid & right Y-axis labels
      ctx.font='11px system-ui';ctx.textBaseline='middle';
      for(let g=0;g<=4;g++){
        const frac=g/4,val=max-frac*span,y=padT+frac*plotH;
        ctx.save();ctx.strokeStyle=tk.line;ctx.lineWidth=1;ctx.setLineDash([3,4]);
        ctx.beginPath();ctx.moveTo(padL,y);ctx.lineTo(padL+plotW,y);ctx.stroke();ctx.restore();
        ctx.fillStyle=tk.muted;ctx.textAlign='right';
        ctx.fillText(`${fmt(val,digits)}${suffix}`,width-4,y);
      }
      // Zero reference line when crossing 0
      if(min<0&&max>0){
        const zy=yAt(0);
        ctx.save();ctx.strokeStyle=tk.muted;ctx.globalAlpha=0.55;ctx.lineWidth=1;ctx.setLineDash([5,4]);
        ctx.beginPath();ctx.moveTo(padL,zy);ctx.lineTo(padL+plotW,zy);ctx.stroke();ctx.restore();
      }
      // Header readout & legend
      ctx.textBaseline='alphabetic';ctx.textAlign='left';ctx.font='600 12px system-ui';
      const primary=clean[0].points.at(-1);
      ctx.fillStyle=tk.text;
      ctx.fillText(`${clean[0].label}: ${fmt(primary.value,digits)}${suffix}`,padL,16);
      if(clean.length>1){
        let lx=stackLegend?padL:width-padR;ctx.font='500 11px system-ui';ctx.textAlign=stackLegend?'left':'right';
        const ly=stackLegend?31:16;
        (stackLegend?clean:[...clean].reverse()).forEach(s=>{
          const color=s.color||tk.accent;const txt=`● ${s.label}`;
          ctx.fillStyle=color;ctx.fillText(txt,lx,ly);lx+=stackLegend?(ctx.measureText(txt).width+14):-(ctx.measureText(txt).width+14);
        });
      }
      // Series render
      const colors=[tk.accent,'#3b82f6',tk.negative,'#d99b26'];
      clean.forEach((s,idx)=>{
        const color=s.color||colors[idx%colors.length],pts=s.points;
        if(opts.bars){
          const zy=yAt(0),barW=Math.max(2,Math.min(18,(plotW/Math.max(1,pts.length))*0.68));
          pts.forEach((p,i)=>{
            const x=xAt(i,pts.length)-barW/2,y=yAt(p.value),h=Math.max(1.5,Math.abs(y-zy));
            ctx.fillStyle=p.value>=0?tk.positive:tk.negative;
            ctx.globalAlpha=hoverIdx===i?1:0.86;
            ctx.fillRect(x,p.value>=0?y:zy,barW,h);
          });
          ctx.globalAlpha=1;
        }else if(pts.length>=2){
          if(idx===0){
            ctx.save();
            const grad=ctx.createLinearGradient(0,padT,0,padT+plotH);
            grad.addColorStop(0,color==='#f36b7a'?tk.negative:color);grad.addColorStop(1,'transparent');
            ctx.globalAlpha=0.14;ctx.fillStyle=grad;ctx.beginPath();
            pts.forEach((p,i)=>{const x=xAt(i,pts.length),y=yAt(p.value);i?ctx.lineTo(x,y):ctx.moveTo(x,y);});
            ctx.lineTo(xAt(pts.length-1,pts.length),padT+plotH);ctx.lineTo(xAt(0,pts.length),padT+plotH);ctx.closePath();ctx.fill();ctx.restore();
          }
          ctx.strokeStyle=color;ctx.lineWidth=2.2;ctx.lineJoin='round';ctx.beginPath();
          pts.forEach((p,i)=>{const x=xAt(i,pts.length),y=yAt(p.value);i?ctx.lineTo(x,y):ctx.moveTo(x,y);});
          ctx.stroke();
        }else{
          const x=xAt(0,1),y=yAt(pts[0].value);ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,4,0,Math.PI*2);ctx.fill();
        }
      });
      // X-axis first / last dates
      const ref=clean[0].points;
      ctx.font='11px system-ui';ctx.fillStyle=tk.muted;ctx.textBaseline='alphabetic';
      ctx.textAlign='left';ctx.fillText(chartTickDate(ref[0].date),padL,height-6);
      if(ref.length>1){ctx.textAlign='right';ctx.fillText(chartTickDate(ref.at(-1).date),padL+plotW,height-6);}
      // Hover crosshair + callout
      if(hoverIdx!=null&&ref[hoverIdx]){
        const hx=xAt(hoverIdx,ref.length);
        ctx.save();ctx.strokeStyle=tk.muted;ctx.lineWidth=1;ctx.setLineDash([3,3]);
        ctx.beginPath();ctx.moveTo(hx,padT);ctx.lineTo(hx,padT+plotH);ctx.stroke();ctx.restore();
        clean.forEach((s,idx)=>{
          const pt=s.points[Math.min(hoverIdx,s.points.length-1)];if(!pt)return;
          const color=opts.bars?(pt.value>=0?tk.positive:tk.negative):(s.color||colors[idx%colors.length]);
          ctx.fillStyle=color;ctx.beginPath();ctx.arc(hx,yAt(pt.value),4,0,Math.PI*2);ctx.fill();
          ctx.strokeStyle=tk.panel;ctx.lineWidth=1.5;ctx.stroke();
        });
        const lines=[chartTickDate(ref[hoverIdx].date),...clean.map(s=>`${s.label}: ${fmt(s.points[Math.min(hoverIdx,s.points.length-1)]?.value,digits)}${suffix}`)];
        ctx.font='11px system-ui';const boxW=Math.max(...lines.map(l=>ctx.measureText(l).width))+18,boxH=lines.length*16+10;
        const bx=Math.min(padL+plotW-boxW-4,Math.max(padL+4,hx+10>padL+plotW-boxW?hx-boxW-10:hx+10)),by=padT+6;
        ctx.save();ctx.fillStyle=tk.panel;ctx.strokeStyle=tk.line;ctx.lineWidth=1;
        ctx.beginPath();ctx.roundRect(bx,by,boxW,boxH,6);ctx.fill();ctx.stroke();
        lines.forEach((l,li)=>{ctx.fillStyle=li===0?tk.muted:tk.text;ctx.textAlign='left';ctx.fillText(l,bx+9,by+16+li*16);});
        ctx.restore();
      }
    };
    drawFrame(null);
    const refLen=clean[0].points.length;
    canvas.onmousemove=e=>{
      const rect=canvas.getBoundingClientRect(),rx=(e.clientX-rect.left-padL)/Math.max(1,plotW);
      const idx=Math.round(Math.max(0,Math.min(1,rx))*(refLen-1));
      drawFrame(idx);
      const pt=clean[0].points[idx];if(pt){canvas.title=`${chartTickDate(pt.date)}: ${fmt(pt.value,Math.max(2,digits))}${suffix}`;if(id==='price-chart')text('chart-tooltip',canvas.title);}
    };
    canvas.onmouseleave=()=>drawFrame(null);
  }
  function chart(id, points, label='Giá', digits=2, suffix='', opts={}) { drawMultiSeries(id,[{label,color:themeTokens().accent,points:points||[]}],digits,suffix,opts); }
  function multiLineChart(id, seriesList, digits=2, suffix='', opts={}){ drawMultiSeries(id,seriesList,digits,suffix,opts); }

  async function status(){
    const h=await api('/v1/web/status');
    window.X10MarketStatus=h;
    window.dispatchEvent(new CustomEvent('x10:status',{detail:h}));
    state.wsUrl=h.websocket_url||'';
    text('data-time',h.latest_price_update||h.latest_market_update?dateTime(h.latest_price_update||h.latest_market_update):h.eod?.latest_market_date?`Phiên ${String(h.eod.latest_market_date).slice(0,10)}`:'');
    document.querySelector('.source').firstChild.textContent=h.demo?'DEMO · DỮ LIỆU MÔ PHỎNG ':'SSI FASTCONNECT ';
    let message='',isErrorBanner=false;
    const broken=['DISCONNECTED','FAILED','MISSING_CREDENTIALS','MISSING_OFFICIAL_CLIENT','RETRY_LIMIT_REACHED'].includes(h.collector_status);
    const last=h.latest_price_update?` Giá khớp gần nhất: ${dateTime(h.latest_price_update)}.`:'';
    if(h.demo)message='DEMO: dữ liệu tổng hợp để kiểm thử luồng, không phải dữ liệu SSI thật hoặc hiệu quả chiến lược.';
    else if(broken){message=`Kết nối dữ liệu SSI bị gián đoạn (${VI.tr(h.collector_status)}).${last} Dữ liệu lưu trữ vẫn giữ nguyên để tra cứu.`;isErrorBanner=true;}
    // No persistent after-hours banner when collector is connected/reconnecting normally.
    marketStatus.textContent=(h.demo||isErrorBanner)?message:'';marketStatus.hidden=!(h.demo||isErrorBanner);marketStatus.classList.remove('info');
    if($('pipeline-health')){
      const eod=h.eod||{};
      const age=eod.pipeline_age_hours!=null?`${fmt(eod.pipeline_age_hours,1)} giờ trước`:'—';
      const freshness=eod.data_fresh===false?' · tín hiệu cần đồng bộ lại':'';
      text('pipeline-health', eod.healthy ? `Kho X10 sẵn sàng${freshness} · ${fmt(eod.companies)} mã · ${fmt(eod.price_rows)} dòng giá · ngày ${eod.latest_market_date||'—'} · đồng bộ ${age}` : 'Chưa có kho phân tích EOD (chế độ dữ liệu SSI độc lập).');
    }
    return h;
  }

  async function market(){
    const m=await api('/v1/web/market');
    window.dispatchEvent(new CustomEvent('x10:market',{detail:m}));
    const hose=(m.daily_indices||[]).find(r=>r.ticker==='VNINDEX');
    const liveHose=(m.exchange_breadth||[]).find(r=>r.ticker==='VNINDEX'&&((r.advancing||0)+(r.declining||0)+(r.unchanged||0)>0||r.total_value>0));
    const hoseAdv=liveHose?liveHose.advancing:(hose?.total_advance_stock??m.advancing);
    const hoseDec=liveHose?liveHose.declining:(hose?.total_decline_stock??m.declining);
    const hoseVal=liveHose?.total_value??hose?.total_trade_value??m.total_value;
    const hoseValSub=liveHose?`${window.X10MarketStatus?.market_live?'SSI trong phiên':'SSI gần nhất'} · ${dateTime(liveHose.price_as_of)}`:(hose?`SSI · phiên ${hose.data_date}`:'VND; theo dữ liệu nhận được');
    metrics('overview-metrics', [['Mã đang theo dõi',fmt(m.quotes.filter(r=>r.exchange!=='DER').length),'Danh sách SSI đang nhận dữ liệu'],['HOSE tăng / giảm',`${fmt(hoseAdv)} / ${fmt(hoseDec)}`],['Độ rộng',pct(m.breadth)],['Giá trị giao dịch HOSE',moneyCompact(hoseVal),hoseValSub]]);
    metrics('pulse-detail',[['Tăng',fmt(m.advancing)],['Giảm',fmt(m.declining)],['Đứng giá',fmt(m.unchanged)],['Độ rộng',pct(m.breadth)]]);
    text('coverage',`${m.coverage} mã có biến động giá`);
    table('indices',[['Chỉ số','ticker'],['Điểm','price',v=>fmt(v,2)],['Thay đổi','change_pct',pct],['Cập nhật','price_as_of',dateTime]],m.indices);
    table('market-table',[['Mã','ticker'],['Giá (VND)',r=>r.price??r.display_price],['Biến động',r=>r.change_pct??r.display_change_pct,pct],['Khối lượng',r=>r.volume??r.display_volume],['Nguồn','source'],['Ghi nhận',r=>r.price_as_of?dateTime(r.price_as_of):r.display_price_date?`Phiên ${r.display_price_date}`:'Chưa có giao dịch']],m.quotes.filter(r=>r.exchange!=='DER'));
    table('foreign-table',[['Mã','ticker'],['Mua NN (VND)','buy_value',moneyCompact],['Bán NN (VND)','sell_value',moneyCompact],['Giá trị ròng','net_value',moneyCompact],['Room còn / tổng','remaining_room_ratio',pct],['Cập nhật','as_of',dateTime]],m.foreign_flows);
    table('exchange-breadth',[['Chỉ số','ticker'],['Điểm','price',v=>fmt(v,2)],['Thay đổi','change_pct',pct],['Tăng','advancing'],['Giảm','declining'],['Đứng','unchanged'],['Tổng GTGD','total_value',moneyCompact]],m.exchange_breadth);
    $('breadth-chart').replaceChildren(...[['positive',m.advancing],['negative',m.declining],['muted',m.unchanged]].map(([cls,n])=>{const e=element('span',null,cls);e.style.width=`${(n/Math.max(1,m.coverage))*100}%`;e.style.background=cls==='positive'?'var(--positive)':cls==='negative'?'var(--negative)':'var(--muted)';return e;}));
  }

  async function overviewBoards(){
    ensureUniverse();
    const [buys,exits]=await Promise.allSettled([api('/v1/rankings?action=SCREEN_BUY&limit=50'),api('/v1/rankings?action=EXIT&limit=50')]);
    table('overview-buy',[['Mã','ticker'],['Giá','close'],['Unified','unified_score',v=>fmt(v,1)],['6T','r_6m',pct],['Ngày','signal_date']],buys.status==='fulfilled'?buys.value:[]);
    table('overview-exit',[['Mã','ticker'],['Giá','close'],['Unified','unified_score',v=>fmt(v,1)],['Số phiên','holding_sessions'],['Lý do thoát','exit_reason_code']],exits.status==='fulfilled'?exits.value:[]);
  }

  async function loadMarketSummary(){
    const hasTk=Boolean(state.ticker);
    const [ms,an,fh]=await Promise.allSettled([
      api('/v1/web/market-summary'),
      hasTk?api(`/v1/web/anomalies?ticker=${encodeURIComponent(state.ticker)}`):Promise.resolve(null),
      hasTk?api(`/v1/web/foreign-history?ticker=${encodeURIComponent(state.ticker)}`):Promise.resolve(null)
    ]);
    if(ms.status==='fulfilled' && ms.value?.status==='OK'){
      const d=ms.value;
      text('market-regime-chip',d.regime||'EOD');
      metrics('market-summary-metrics',[['VN-Index EOD',fmt(d.close,2)],['Thay đổi',pct(d.return_1d)],['Biên độ phiên',pct(d.intraday_range)],['Vị trí đóng cửa',pct(d.close_location)]]);
      text('market-summary-text',d.summary_text||'');
    } else {
      empty('market-summary-metrics','Chưa có dữ liệu VN-Index trong kho EOD.');
      text('market-summary-text',ms.status==='fulfilled'?(ms.value?.reason||'Chưa có dữ liệu.'):ms.reason.message);
    }
    if(an.status==='fulfilled'&&an.value){
      const a=an.value;
      const items=[...(a.eod?.items||[]),...(a.foreign?.items||[])];
      table('anomalies',[['Biến','field'],['Z score','z_score',v=>fmt(v,2)],['Mẫu baseline','baseline_count']],items);
      const coverage=element('div',null,'sample-coverage');
      const labels={return_1d:'Biến động giá',volume:'Khối lượng',total_value:'Giá trị giao dịch',foreign_net_value:'Khối ngoại'};
      for(const [key,label] of Object.entries(labels)){
        const count=a.eod?.prior_sample_counts?.[key]??a.foreign?.prior_sample_counts?.[key]??0;
        coverage.append(element('span',`${label}: ${count}/20 phiên`,count>=20?'sample-ready':'sample-missing'));
      }
      $('anomalies').append(coverage,element('p','Cần 20 phiên nền; thiếu dữ liệu không có nghĩa không có bất thường.','muted'));
    } else if(!state.ticker) {
      empty('anomalies','Nhập mã cổ phiếu ở thanh trên rồi bấm Phân tích để kiểm tra bất thường.');
    }
    if(fh.status==='fulfilled' && fh.value?.items?.length){
      const rows=fh.value.items;
      text('foreign-history-note',`${state.ticker} · ${fmt(rows.length)} phiên mua/bán ròng khối ngoại (tỷ VND).`);
      multiLineChart('foreign-history-chart',[{label:'Mua ròng NN',color:'#17ad77',points:rows.map(r=>({date:r.date,value:r.net_value/1e9}))}],2,' tỷ',{bars:true});
    } else {
      text('foreign-history-note',state.ticker?`Chưa có chuỗi nhiều phiên khối ngoại cho ${state.ticker}.`:'Nhập mã cổ phiếu để xem chuỗi mua/bán ròng khối ngoại theo phiên.');
      multiLineChart('foreign-history-chart',[],2);
    }
  }

  async function watchlist(){if(!state.user){empty('watchlist','Đăng nhập để lưu danh sách theo dõi.');window.dispatchEvent(new CustomEvent('x10:watchlist',{detail:[]}));return;}const list=await api('/v1/web/watchlist');$('watchlist').replaceChildren(...list.map(t=>{const r=element('div',null,'watch-item'),b=element('button',t,'subtle'),remove=element('button','Bỏ','subtle');b.onclick=()=>safe(async()=>{setTicker(t);location.hash='stock';await stock();});remove.onclick=()=>safe(async()=>{await api('/v1/web/watchlist',{ticker:t,enabled:false});await watchlist();});r.append(b,remove);return r;}));if(!list.length)empty('watchlist','Danh sách đang trống.');window.dispatchEvent(new CustomEvent('x10:watchlist',{detail:list}));}

  async function loadFinancials(){
    const ticker=state.ticker,period=state.faPeriod;
    const fa=await api(`/v1/financials?ticker=${encodeURIComponent(ticker)}&period=${period}&limit=60`).catch(()=>[]);
    if(ticker!==state.ticker||period!==state.faPeriod)return;
    table('financials-table',[['Kỳ','report_period'],['Loại','statement'],['Chỉ tiêu','item_name'],['Giá trị','value',moneyCompact],['Công bố','published_date']],fa);
    window.dispatchEvent(new CustomEvent('x10:stock-financials',{detail:{ticker,period,rows:fa}}));
  }

  async function stockSummary(){
    const ticker=state.ticker;const q=encodeURIComponent(ticker);text('stock-title',`${ticker} · FA / TA`);
    const results=await Promise.allSettled([api(`/v1/signal?ticker=${q}`),api(`/v1/prices?ticker=${q}&limit=253`),api(`/v1/snapshot?ticker=${q}`),api(`/v1/industry-valuation?ticker=${q}`),api(`/v1/actions?ticker=${q}&limit=30`)]);
    if(ticker!==state.ticker)return;
    const [signal,prices,snap,ind,acts]=results;
    const s=signal.status==='fulfilled'?signal.value:{};
    const sn=snap.status==='fulfilled'&&snap.value?snap.value:{};
    const iv=ind.status==='fulfilled'&&ind.value?ind.value:{};
    metrics('stock-metrics',[['Unified Score',fmt(s.unified_score,2)],['Tín hiệu',s.final_action||'CHƯA CÓ'],['FA',fmt(s.fa_score,2)],['TA',fmt(s.ta_score,2)]]);
    text('fa-availability',s.fa_status==='READY'?'FA đủ dữ liệu theo tiêu chí của bộ máy X10.':`FA chưa đủ dữ liệu lịch sử${s.fa_coverage!=null?` · độ phủ ${pct(s.fa_coverage)}`:''}. Các chỉ tiêu thiếu được giữ trống; điểm và tín hiệu vẫn theo quy tắc X10 gốc.`);
    text('signal-explanation',explainDecision(s));
    if($('signal-explanation')){$('signal-explanation').classList.remove('empty');$('signal-explanation').dataset.action=s.final_action||'WATCH';}
    const taChecks=[['Đà giá (3/6/12T)',s.momentum_pass],['Sức mạnh tương đối 6 tháng',s.rs_pass],['Xu hướng MA50/200',s.trend_pass],['Vượt đỉnh 20 phiên',s.breakout_pass],['Khối lượng',s.volume_pass],['Thị trường tăng',s.market_bull]];
    if($('ta-checks')) $('ta-checks').replaceChildren(...taChecks.map(([n,ok])=>element('div',`${ok==null?'—':ok?'✓':'×'} ${n}${ok==null?' · Chưa có dữ liệu':''}`,`check-pill ${ok==null?'unknown':ok?'yes':'no'}`)));
    details('signal-checks',Object.fromEntries(['signal_date','fa_status','ta_status','price_fresh','screen_action'].filter(k=>s[k]!=null).map(k=>[k,s[k]])));
    const pRows=prices.status==='fulfilled'?prices.value:[];
    window.dispatchEvent(new CustomEvent('x10:stock-summary',{detail:{ticker,signal:s,snapshot:sn,valuation:iv,prices:pRows}}));
    const peVal = sn.pe ?? s.pe ?? (sn.eps_ttm > 0 && s.close > 0 ? s.close / sn.eps_ttm : null);
    text('industry-badge', iv.classification ? `Ngành: ${iv.classification} (P/E trung vị ${fmt(iv.median_pe_ttm,1)} · ${fmt(iv.peer_count)} mã)` : '');
    metrics('fundamental-cards',[['ROE',pct(sn.roe_ttm??s.roe)],['ROA',pct(sn.roa_ttm??s.roa)],['Biên LN',pct(sn.gross_margin_ttm??s.profit_margin)],['Tăng trưởng LN',pct(sn.profit_growth_qoq??s.profit_growth)],['P/E',fmt(peVal,1)],['Nợ / VCSH',fmt((sn.debt_equity_ratio??s.debt_equity)==null?null:Number(sn.debt_equity_ratio??s.debt_equity),2)],['Điểm FA',fmt(s.fa_score,1)],['Độ phủ FA',pct(s.fa_coverage)]]);
    table('corporate-actions',[['Ngày GDKHQ','ex_date'],['Loại','action_type'],['Tiền mặt','cash_dividend'],['Tỷ lệ CP','stock_ratio',pct],['Quyền mua','rights_ratio',pct],['Giá quyền','rights_price'],['Nguồn','source']],acts.status==='fulfilled'?acts.value:[]);
    await loadFinancials();
    if(ticker!==state.ticker)return;
    details('stock-detail',s);
  }

  async function legacyStock(){const ticker=state.ticker;const q=encodeURIComponent(ticker);const result=await Promise.allSettled([api(`/v1/web/chart?ticker=${q}&interval=1d`),api(`/v1/web/report?ticker=${q}&section=${state.reportSection}`),api(`/v1/web/signal-history?ticker=${q}`)]);if(ticker!==state.ticker)return;const [chartRes,report,history]=result;
    originalChart?.destroy();originalChart=null;chartContainer.replaceChildren();
    const bars=chartRes.status==='fulfilled'?(chartRes.value?.bars||[]):[];
    if(bars.length&&window.X10TVProChart){
      let tfReqGen=0;
      originalChart=window.X10TVProChart.mount(chartContainer,{
        ticker,interval:'1d',timeframes:['1d','1w','1M'],bars,digits:0,indicators:{ma20:true,ma50:true},rangeSessions:253,
        onIntervalChange:async(nextTf,inst)=>{
          const gen=++tfReqGen;
          try{
            const d=await api(`/v1/web/chart?ticker=${encodeURIComponent(ticker)}&interval=${nextTf}`);
            if(gen!==tfReqGen||ticker!==state.ticker||originalChart!==inst)return;
            inst.setData(d.bars||[],{ticker,interval:nextTf,digits:0});
            const noteTime=d.as_of?(typeof d.as_of==='number'?dateTime(new Date(d.as_of*1000).toISOString()):VI.tr(String(d.as_of).slice(0,10))):'—';
            text('price-basis-note',`${d.source||'SSI'} · TradingView Pro · ${fmt((d.bars||[]).length)} nến (${noteTime}); nến phiên tạm tính tách khỏi backtest.`);
          }catch(e){notice(e.message);}
        },
      });
      text('price-basis-note','Lịch sử từ kho X10 nối tiếp nến live SSI FastConnect V3. Nến phiên tạm tính không đưa vào backtest.');
    }else if(bars.length&&window.ChartTools){
      originalChart=ChartTools.create(chartContainer,`${state.user?.username||'public'}-${ticker}`,bars,{ma:true},hint=>text('price-basis-note',hint));
    }else chartContainer.append(element('p','Chưa có nến EOD phù hợp.','empty'));
    text('original-report',report.status==='fulfilled'?report.value.text:report.reason.message);
    window.dispatchEvent(new CustomEvent('x10:stock-report',{detail:{ticker,text:report.status==='fulfilled'?report.value.text:report.reason.message}}));
    table('signal-history',[['Ngày','signal_date'],['Mã','ticker'],['Hành động','action'],['Lý do','reason_code'],['Điểm','unified_score']],history.status==='fulfilled'?history.value:[]);
  }
  async function loadSSI(){
    const ticker=state.ticker;
    try{
      const data=await api(`/v1/web/ssi?ticker=${encodeURIComponent(ticker)}`);if(ticker!==state.ticker)return;
      window.dispatchEvent(new CustomEvent('x10:stock-ssi',{detail:{ticker,data}}));
      // Loading data must not override the user's selected stock tab.
      if(data.source!=='SSI')return;
      const info=data.instrument||{},master=data.master||{},s=data.summary||{};
      state.exchange=info.board||null;
      text('ssi-profile-info',[info.symbol_name_vi,info.icb_name,info.board?String(info.board).replace('Board.',''):null].filter(Boolean).join(' · '));
      const num=value=>value==null||value===''?null:Number(value),show=value=>value==null?'—':fmt(value);
      metrics('ssi-master-cards',[['Giá tham chiếu',show(num(master.ref_price))],['Giá trần',show(num(master.ceiling))],['Giá sàn',show(num(master.floor))],['Cổ phiếu niêm yết',show(num(info.listed_shares))],['Lô giao dịch',show(num(info.lot_size))]]);
      metrics('ssi-summary-cards',[['Phiên',s.data_date||'—'],['Giá đóng cửa',show(num(s.close))],['Khối lượng khớp',show(num(s.totalMatch))],['Giá trị khớp',moneyCompact(num(s.totalMatchValue))],['Giá trị thỏa thuận',moneyCompact(num(s.totalDealValue))],['Nước ngoài mua',moneyCompact(num(s.totalForeignBuyValue))],['Nước ngoài bán',moneyCompact(num(s.totalForeignSellValue))],['Room nước ngoài còn',show(num(s.remainForeignRoom))]]);
      table('ssi-events',[['Sự kiện','event_title'],['Ngày không hưởng quyền','exright_date'],['Ngày chốt danh sách','record_date'],['Ngày thực hiện','issue_date']],data.events||[]);
      if(!data.events?.length)empty('ssi-events','Không có sự kiện quyền trong khoảng thời gian đã tra cứu.');
    }catch(error){text('ssi-profile-info','Đang bổ sung hồ sơ từ SSI.');}
  }
  async function stock(){
    ensureUniverse();
    $('stock')?.classList.toggle('stock-empty-mode',!state.ticker);
    if(!state.ticker){
      text('stock-title','Chưa chọn mã cổ phiếu');
      metrics('stock-metrics',[]);
      text('signal-explanation','Hãy nhập mã cổ phiếu vào ô tìm kiếm phía trên rồi bấm Phân tích.');
      empty('stock-detail','Chưa chọn mã cổ phiếu.');
      originalChart?.destroy();originalChart=null;chartContainer.replaceChildren();
      window.dispatchEvent(new CustomEvent('x10:stock-empty'));
      return;
    }
    await Promise.all([stockSummary(),legacyStock(),loadSSI(),api('/v1/web/market').then(m=>applyLiveStockQuote(m.quotes)).catch(()=>{})]);
  }

  async function liquidity(){
    if(!state.ticker){
      metrics('book-metrics',[]);
      empty('book-table','Nhập mã cổ phiếu ở thanh trên rồi bấm Phân tích để xem thanh khoản và sổ lệnh.');
      window.dispatchEvent(new CustomEvent('x10:liquidity-data',{detail:{ticker:''}}));
      return;
    }
    const b=await api(`/v1/web/liquidity?ticker=${encodeURIComponent(state.ticker)}`);
    metrics('book-metrics',[
      ['Chênh lệch mua–bán',b.spread!=null?`${fmt(b.spread,0)} đ`:'—',b.midpoint!=null?`Giá giữa: ${fmt(b.midpoint,0)} đ`:'Chưa đủ hai chiều'],
      ['Chênh lệch tương đối',pct(b.relative_spread),b.relative_spread!=null?(b.relative_spread<=0.002?'Thanh khoản tốt':'Biên độ rộng'):'—'],
      ['Mất cân bằng sổ lệnh (OBI)',fmt(b.obi,3),b.obi!=null?(b.obi>0.15?'Áp lực mua trội':b.obi<-0.15?'Áp lực bán trội':'Cân bằng cung cầu'):'—'],
      ['Trạng thái sổ lệnh',b.fresh?'Trực tuyến':'Ngoài phiên / cũ',b.as_of?dateTime(b.as_of):b.reason]
    ]);
    const bm=$('book-metrics');
    const obiVal=Number(b.obi);
    if(bm&&Number.isFinite(obiVal)&&obiVal!==0){bm.querySelector('.metric:nth-child(3) strong')?.classList.add(obiVal>0?'positive':'negative');}
    bm?.querySelector('.metric:nth-child(4) strong')?.classList.add(b.fresh?'positive':'muted');
    table('book-table',[['Bên','side'],['Giá','price'],['Khối lượng','quantity']],[...(b.bids||[]).map(r=>({...r,side:'MUA'})),...(b.asks||[]).map(r=>({...r,side:'BÁN'}))]);chart('obi-chart',(b.history||[]).filter(r=>r.bids?.length&&r.asks?.length).map(r=>{const bid=r.bids.reduce((s,v)=>s+v.quantity,0),ask=r.asks.reduce((s,v)=>s+v.quantity,0);return {date:r.book_as_of,value:bid+ask?(bid-ask)/(bid+ask):null};}),'OBI');window.dispatchEvent(new CustomEvent('x10:liquidity-data',{detail:{...b,ticker:state.ticker}}));
  }

  async function portfolio(){
    requireUser();
    // MUST request /v1/paper/portfolio first to keep race/session isolation guarantees.
    const p=await api('/v1/paper/portfolio');
    state.positions=p.positions||[];
    const liveRes=await api('/v1/paper/portfolio-live').catch(()=>p);
    const viewP=liveRes?.positions?liveRes:p;
    metrics('portfolio-metrics',[['Tổng tài sản',moneyCompact(viewP.equity)],['Tiền mặt',moneyCompact(viewP.cash)],['Vị thế',fmt(viewP.positions?.length)],['P&L',fmt(viewP.total_pnl??viewP.unrealized_pnl),'Mô phỏng, VND']]);
    const pnlCard=$('portfolio-metrics')?.querySelector('.metric:last-child strong');if(pnlCard){const pv=Number(viewP.total_pnl??viewP.unrealized_pnl);if(Number.isFinite(pv)&&pv!==0)pnlCard.classList.add(pv>0?'positive':'negative');}
    table('positions',[['Mã','ticker'],['SL','quantity'],['Giá vốn','average_cost'],['Giá hiện tại','price'],['Nguồn giá','price_source'],['Giá trị','market_value',moneyCompact],['Lãi/lỗ',pos=>{const v=Number(pos.unrealized_pnl);const s=element('span',fmt(pos.unrealized_pnl),Number.isFinite(v)&&v!==0?(v>0?'positive':'negative'):'');return s;}],['Đánh giá','position_action'],['Thao tác',pos=>{const btn=element('button','Chuẩn bị bán','subtle');btn.onclick=()=>{invalidatePretrade();$('order-ticker').value=pos.ticker;$('order-side').value='SELL';$('order-quantity').value=pos.quantity;$('order-capital').value=Math.max(1000,Math.ceil(pos.quantity*pos.price/1000)*1000);location.hash='trading';};return btn;}]],viewP.positions);
    table('trades',[['Mã','ticker'],['Chiều','side'],['Số lượng','quantity'],['Giá','price'],['Phí','fee'],['Nguồn giá','price_source'],['Thời gian','executed_at_utc',dateTime]],viewP.trades||viewP.recent_trades);
    window.dispatchEvent(new CustomEvent('x10:portfolio-data',{detail:viewP}));
    const r=await api('/v1/web/risk');renderRisk(r);
  }

  function renderRisk(r){
    details('risk-summary',{status:r.status,VaR95_VND:r.historical_var,CVaR95_VND:r.expected_shortfall_95,Annualized_Volatility:r.annualized_volatility,samples:r.observations,required:r.required_observations,HHI:r.concentration_hhi,largest_weight:r.largest_weight,method:r.method});
    details('allocation',{weights:r.weights,sectors:r.sector_weights,cash:r.cash_weight});
    const c=r.correlation||{};table('correlation',[['Mã','ticker'],...Object.keys(c).map(t=>[t,t,v=>fmt(v,3)])],Object.entries(c).map(([ticker,row])=>({ticker,...row})));
    table('liquidity-risk',[['Mã','ticker'],['Ngày bán tại 10% ADV','days_at_10pct_adv']],r.liquidity);
    if($('risk-warnings')){
      const warns=[];
      if((r.largest_weight||0)>0.4) warns.push(`Tập trung cao (${pct(r.largest_weight)} > 40%)`);
      if(r.historical_var!=null && r.total_value && r.historical_var>0.05*r.total_value) warns.push('VaR95 vượt 5% tài sản');
      if((r.liquidity||[]).some(x=>(x.days_at_10pct_adv||0)>5)) warns.push('Có vị thế mất > 5 phiên tại 10% ADV');
      $('risk-warnings').textContent=warns.length?`Cảnh báo rủi ro tham khảo: ${warns.join(' · ')}`:'';
      $('risk-warnings').hidden=!warns.length;
    }
    window.dispatchEvent(new CustomEvent('x10:risk-data',{detail:r}));
  }

  async function strategy(){
    const results=await Promise.allSettled([api('/v1/backtest'),api(`/v1/rankings?limit=100&action=${encodeURIComponent($('ranking-filter').value)}`),api('/v1/model-portfolio'),api('/v1/market-context'),api('/v1/diagnostics'),api('/v1/summary'),api('/v1/web/backtest-equity')]);
    const b=results[0].status==='fulfilled'?results[0].value:null;
    text('backtest-report',b?JSON.stringify(b,null,2):results[0].reason.message);
    const bm=b?.strategy_metrics||{}, vm=b?.vnindex_metrics||{};
    metrics('backtest-metrics',[['Strategy CAGR',pct(bm.cagr)],['VN-Index CAGR',pct(vm.cagr)],['Alpha CAGR',pct(b?.alpha_cagr)],['Sharpe',fmt(bm.sharpe,2)],['Max Drawdown',pct(bm.maximum_drawdown)],['Số giao dịch',fmt(bm.trade_count)],['Tỷ lệ lãi',pct(bm.winning_trade_rate)],['Đồng bộ',b?.data_latest_date?(b.report_stale?'CŨ':'ĐỒNG BỘ'):'CHƯA CÓ']]);
    const eq=results[6].status==='fulfilled'?results[6].value:null;
    const eqItems=eq?.items||[];
    multiLineChart('equity-chart',eqItems.length>=2?[{label:'X10',color:'#4856c8',points:eqItems.map(r=>({date:r.date,value:r.strategy_equity}))},{label:'VN-Index',color:'#94a3b8',points:eqItems.map(r=>({date:r.date,value:r.benchmark_equity}))}]:[],2,'x');
    multiLineChart('drawdown-chart',eqItems.length>=2?[{label:'X10 DD %',color:'#f36b7a',points:eqItems.map(r=>({date:r.date,value:r.strategy_drawdown*100}))},{label:'VN-Index DD %',color:'#94a3b8',points:eqItems.map(r=>({date:r.date,value:r.benchmark_drawdown*100}))}]:[],1,'%');
    const re=b?.research_evaluation||{};
    const periodRows=[
      {label:'Train 2019–2024',s:re.train_2019_2024,v:re.train_benchmark},
      {label:'Validation 2025',s:re.validation_2025,v:re.validation_2025_benchmark},
      {label:'Stress 2026',s:re.stress_2026,v:re.stress_2026_benchmark}
    ].filter(x=>x.s||x.v).map(x=>({period:x.label,strategy_cagr:x.s?.cagr,vnindex_cagr:x.v?.cagr,sharpe:x.s?.sharpe,mdd:x.s?.maximum_drawdown,_noNav:true}));
    table('backtest-periods',[['Giai đoạn','period'],['Strategy CAGR','strategy_cagr',pct],['VN-Index CAGR','vnindex_cagr',pct],['Sharpe','sharpe',v=>fmt(v,2)],['Max DD','mdd',pct]],periodRows);
    const rankings=results[1].status==='fulfilled'?results[1].value:[];
    const actionBadge=act=>{const raw=String(act||'WATCH').toUpperCase();return element('span',VI.tr(raw),`action-pill action-${raw}`);};
    table('rankings',[['Mã','ticker'],['Unified Score','unified_score',v=>fmt(v,1)],['FA','fa_score',v=>fmt(v,1)],['TA','ta_score',v=>fmt(v,1)],['Tín hiệu',r=>actionBadge(r.final_action)],['Giải thích','decision_reason']],rankings);
    if(results[1].status==='rejected')empty('rankings',results[1].reason.message);
    if(!$('model-original')){const panel=element('article',null,'panel');panel.append(element('h2','Danh mục mô hình và bối cảnh VN-Index'));const posWrap=element('div');posWrap.id='model-pos-wrap';posWrap.className='table-wrap';const pendWrap=element('div');pendWrap.id='model-pend-wrap';pendWrap.className='table-wrap';const pre=element('pre');pre.id='model-original';panel.append(posWrap,pendWrap,pre);$('strategy').append(panel);}
    const mp=results[2].status==='fulfilled'?results[2].value:{status:'UNAVAILABLE'};
    table('model-pos-wrap',[['Vị thế mô hình','ticker'],['Ngày vào','entry_date'],['Phiên giữ','holding_sessions'],['Unified','unified_score',v=>fmt(v,1)],['Hành động','final_action']],mp.positions||[]);
    table('model-pend-wrap',[['Lệnh chờ mô hình','ticker'],['Chiều','side'],['Ngày tín hiệu','signal_date'],['Unified','unified_score',v=>fmt(v,1)]],mp.pending_orders||[]);
    text('model-original',JSON.stringify({model:mp,market:results[3].status==='fulfilled'?results[3].value:{status:'UNAVAILABLE'}},null,2));
    const diag=results[4].status==='fulfilled'?results[4].value:null;
    const sum=results[5].status==='fulfilled'?results[5].value:null;
    if(diag?.quality){
      const q=diag.quality;
      metrics('diagnostics-summary',[['Cổ phiếu',fmt(sum?.coverage?.total)],['Dòng giá hợp lệ',`${fmt(q.analysis_ready_rows)} / ${fmt(q.price_rows)}`],['VNINDEX EOD',fmt(q.benchmark_rows)],['BCTC năm / quý',`${fmt(q.annual_financial_rows)} / ${fmt(q.quarterly_financial_rows)}`]]);
      const watchCounts={};rankings.filter(r=>r.final_action==='WATCH').forEach(r=>{const k=r.watch_reason||'OTHER';watchCounts[k]=(watchCounts[k]||0)+1;});
      table('watch-breakdown',[['Lý do WATCH','reason'],['Số mã','count']],Object.entries(watchCounts).map(([reason,count])=>({reason,count,_noNav:true})));
      table('fa-breakdown',[['Trạng thái FA','fa_status'],['Lý do','reason'],['Số mã','count']],(diag.fa_breakdown||[]).map(x=>({...x,reason:(!x.reason||x.reason==='none')?'Không có':x.reason,_noNav:true})));
      const rawMiss=v=>{const s=element('span',v||'Chưa đủ 252 phiên','muted');s.setAttribute('data-no-vi','1');return s;};
      table('review-tickers',[['Mã','ticker'],['Số phiên khớp lệnh','sessions',v=>fmt(v,0)],['Chỉ tiêu chưa đủ chuỗi (< 252P)',r=>rawMiss(r.missing_data_reason)],['Độ phủ FA','fa_coverage_pct',v=>`${fmt(v,0)}%`],['Trạng thái',r=>actionBadge(r.final_action)]],diag.review_tickers||[]);
    }
    window.dispatchEvent(new CustomEvent('x10:strategy-data',{detail:{backtest:b,model:mp,market:results[3].status==='fulfilled'?results[3].value:null}}));
  }

  function renderDerivativesView(){
    const allRows=state.basis||[];
    const rows=state.basisUnderlying?allRows.filter(r=>r.underlying_index===state.basisUnderlying):allRows;
    const todayIso=new Date().toLocaleDateString('en-CA',{timeZone:'Asia/Ho_Chi_Minh'});
    const pickFront=idx=>allRows.find(r=>r.underlying_index===idx&&r.status==='OK'&&r.display_pair&&(!r.expiry||r.expiry>=todayIso))||allRows.find(r=>r.underlying_index===idx&&r.display_pair&&(!r.expiry||r.expiry>=todayIso));
    const frontVN30=pickFront('VN30'),frontVN100=pickFront('VN100');
    metrics('basis-metrics',[
      ['HĐTL VN30 kỳ gần',frontVN30?`${fmt(frontVN30.display_pair.basis,2)} điểm`:'Chưa có cặp giá',frontVN30?`${frontVN30.ticker} · ${VI.tr(frontVN30.display_pair.display_status||'')} · ${VI.tr(frontVN30.display_pair.market_state||'')}`:'Ngoài phiên hoặc thiếu giá cùng nguồn'],
      ['HĐTL VN100 kỳ gần',frontVN100?`${fmt(frontVN100.display_pair.basis,2)} điểm`:'Chưa có cặp giá',frontVN100?`${frontVN100.ticker} · ${VI.tr(frontVN100.display_pair.display_status||'')} · ${VI.tr(frontVN100.display_pair.market_state||'')}`:'Ngoài phiên hoặc thiếu giá cùng nguồn'],
      ['Số HĐTL VN30 / VN100',`${allRows.filter(r=>r.underlying_index==='VN30').length} / ${allRows.filter(r=>r.underlying_index==='VN100').length}`,'Chỉ gồm HĐTL chỉ số'],
      ['Xu hướng kỳ gần',frontVN30?.basis_trend?.state?VI.tr(frontVN30.basis_trend.state):(frontVN100?.basis_trend?.state?VI.tr(frontVN100.basis_trend.state):'Chờ thêm mốc'),frontVN100?.basis_trend?.state?`VN100: ${VI.tr(frontVN100.basis_trend.state)}`:'Cần tối thiểu 6 mốc lịch sử']
    ]);
    const sel=$('basis-contract-select');
    if(sel){
      if(!rows.some(r=>r.ticker===state.basisContract))state.basisContract=(rows.find(r=>r.status==='OK')||rows.find(r=>r.display_pair)||rows[0])?.ticker||'';
      sel.replaceChildren(...rows.map(r=>{const o=document.createElement('option');o.value=r.ticker;o.textContent=`${r.ticker} (${r.underlying_index||'VN30'}) · ${r.expiry||'—'}`;return o;}));
      sel.value=state.basisContract;
    }
    const display=rows.map(r=>r.display_pair?({...r,...(r.display_pair||{}),contract_name:r.contract_name,display_status:r.display_pair?.display_status||(r.status==='OK'?'Đủ điều kiện đối chiếu':(r.reason||r.status)),trend_state:r.basis_trend?.state||null,_noNav:true}):({...r,display_pair:null,spot:null,future:null,basis:null,basis_pct:null,annualized_simple_basis:null,calendar_spread_vs_front:null,display_status:VI.tr(r.reason||r.status||'Chưa ghi nhận cặp giá đồng thời'),trend_state:null,_noNav:true}));
    const basisPill=(val,prefix)=>{if(!val)return '—';const k=String(val).toLowerCase();return element('span',VI.tr(val),`action-pill ${prefix}-${k}`);};
    const signedSpan=(val,textOut)=>{if(val==null)return '—';const n=Number(val);return element('span',textOut,Number.isFinite(n)&&n!==0?(n>0?'positive':'negative'):'');};
    table('basis-table',[['Hợp đồng','ticker'],['Cơ sở','underlying_index'],['Tên hợp đồng','contract_name'],['Trạng thái','display_status'],['Chỉ số cơ sở (điểm)',r=>r.spot,v=>fmt(v,2)],['Giá HĐTL (điểm)',r=>r.future,v=>fmt(v,2)],['Chênh lệch (điểm)',r=>signedSpan(r.basis,fmt(r.basis,2))],['Chênh lệch (%)',r=>signedSpan(r.basis_pct,pct(r.basis_pct))],['Trạng thái giá',r=>basisPill(r.market_state,'basis')],['Xu hướng',r=>basisPill(r.trend_state,'basis')],['Chênh kỳ gần','calendar_spread_vs_front',v=>fmt(v,2)],['Quy đổi năm','annualized_simple_basis',pct],['Ngày đóng cửa','data_date'],['Giờ cặp giá','as_of',dateTime],['Đáo hạn','expiry'],['Còn (ngày)','days_to_expiry']],display);
    const markSelectedRow=()=>{$('basis-table')?.querySelectorAll('tbody tr').forEach((tr,idx)=>tr.classList.toggle('is-selected',display[idx]?.ticker===state.basisContract));};
    $('basis-table')?.querySelectorAll('tbody tr').forEach((tr,idx)=>{const r=display[idx];if(!r)return;tr.style.cursor='pointer';tr.onclick=()=>{state.basisContract=r.ticker;if(sel)sel.value=r.ticker;markSelectedRow();renderBasisChart(rows);window.dispatchEvent(new CustomEvent('x10:derivatives-view',{detail:{all:allRows,filtered:rows,underlying:state.basisUnderlying,selected:state.basisContract}}));};});
    markSelectedRow();
    renderBasisChart(rows);
    window.dispatchEvent(new CustomEvent('x10:derivatives-view',{detail:{all:allRows,filtered:rows,underlying:state.basisUnderlying,selected:state.basisContract}}));
  }
  let basisLw={chart:null,observer:null,detach:null,range:100};
  function destroyBasisLw(){basisLw.detach?.();basisLw.observer?.disconnect();try{basisLw.chart?.remove();}catch{}basisLw={chart:null,observer:null,detach:null,range:basisLw.range};}
  function renderBasisChart(rows){
    const selected=rows.find(r=>r.ticker===state.basisContract)||rows.find(r=>r.status==='OK')||rows[0];
    const uniqueHistory=[...new Map((selected?.history||[]).filter(r=>Number.isFinite(Date.parse(r.as_of))&&Number.isFinite(r.basis)).map(r=>[r.as_of,{date:r.as_of,value:r.basis}])).values()].sort((a,b)=>Date.parse(a.date)-Date.parse(b.date));
    const canvas=$('basis-chart');
    let lwHost=$('basis-lw-chart'), switcher=$('basis-range-switcher');
    if(!lwHost&&canvas){
      switcher=element('div',null,'segment');switcher.id='basis-range-switcher';switcher.hidden=true;
      switcher.innerHTML=[['30','30 mốc'],['100','100 mốc'],['all','Tất cả']].map(([v,lbl])=>`<button type="button" data-brange="${v}" class="${String(basisLw.range)===v?'selected':''}">${lbl}</button>`).join('');
      lwHost=element('div',null,'basis-lw-chart');lwHost.id='basis-lw-chart';lwHost.hidden=true;
      canvas.before(switcher);canvas.after(lwHost);
      switcher.querySelectorAll('button').forEach(btn=>btn.onclick=()=>{
        basisLw.range=btn.dataset.brange==='all'?'all':Number(btn.dataset.brange);
        switcher.querySelectorAll('button').forEach(b=>b.classList.toggle('selected',b===btn));
        renderBasisChart(rows);
      });
    }
    text('basis-history-note',!selected?'Chưa có hợp đồng phái sinh nào trong dữ liệu.':uniqueHistory.length<2?(uniqueHistory.length?`${selected.ticker} (${selected.underlying_index}): hiện có một mốc thời gian chênh lệch đã lưu. Cần thêm mốc khác để vẽ diễn biến.`:`${selected.ticker} (${selected.underlying_index}): chưa có cặp giá được lưu đủ điều kiện để vẽ diễn biến.`):`${selected.ticker} (${selected.underlying_index}) · ${fmt(uniqueHistory.length)} mốc thời gian phân biệt · Xu hướng: ${VI.tr(selected.basis_trend?.state||'INSUFFICIENT_HISTORY')}.`);
    if(uniqueHistory.length<2){
      destroyBasisLw();
      if(canvas)canvas.hidden=true;
      if(lwHost)lwHost.hidden=true;
      if(switcher)switcher.hidden=true;
      return;
    }
    const lib=window.LightweightCharts;
    if(lib?.BaselineSeries&&lwHost){
      destroyBasisLw();
      if(canvas)canvas.hidden=true;
      lwHost.hidden=false;
      if(switcher)switcher.hidden=false;
      const pts=[];let lastTs=-1;
      for(const r of uniqueHistory){
        const ts=Math.floor(Date.parse(r.date)/1000);
        if(!Number.isFinite(ts)||ts<=lastTs)continue;
        lastTs=ts;pts.push({time:ts,value:Number(r.value)});
      }
      if(pts.length>=2){
        const chartObj=lib.createChart(lwHost,{width:Math.max(260,lwHost.clientWidth||600),height:280,timeScale:{timeVisible:true,secondsVisible:true},rightPriceScale:{borderVisible:false},crosshair:{mode:0}});
        const baseline=chartObj.addSeries(lib.BaselineSeries,{baseValue:{type:'price',price:0},topLineColor:'#059669',topFillColor1:'rgba(16, 185, 129, 0.30)',topFillColor2:'rgba(16, 185, 129, 0.03)',bottomLineColor:'#e11d48',bottomFillColor1:'rgba(244, 63, 94, 0.03)',bottomFillColor2:'rgba(244, 63, 94, 0.30)',lineWidth:2,priceFormat:{type:'price',precision:2,minMove:0.01}});
        baseline.setData(pts);
        baseline.createPriceLine({price:0,color:'#64748b',lineWidth:1,lineStyle:2,axisLabelVisible:true,title:'Mốc 0'});
        if(basisLw.range==='all'||pts.length<=Number(basisLw.range))chartObj.timeScale().fitContent();
        else chartObj.timeScale().setVisibleLogicalRange({from:Math.max(0,pts.length-Number(basisLw.range)),to:pts.length+1});
        basisLw.detach=window.X10ChartTooltip?.attach?.(chartObj,lwHost,[{series:baseline,label:`${selected.ticker} − ${selected.underlying_index}`,format:v=>`${v>0?'+':''}${fmt(v,2)} điểm`}],{digits:2,baselineZero:true})||null;
        basisLw.observer=new ResizeObserver(()=>{if(lwHost.clientWidth)chartObj.applyOptions({width:lwHost.clientWidth,height:280});});
        basisLw.observer.observe(lwHost);
        basisLw.chart=chartObj;
        return;
      }
    }
    if(lwHost)lwHost.hidden=true;
    if(switcher)switcher.hidden=true;
    if(canvas){canvas.hidden=false;chart('basis-chart',uniqueHistory,`Chênh lệch ${selected.ticker} − ${selected.underlying_index} (điểm)`);}
  }
  async function derivatives(){
    state.basis=await api('/v1/web/derivatives');
    renderDerivativesView();
    window.dispatchEvent(new CustomEvent('x10:derivatives-data',{detail:state.basis}));
  }

  function renderAlerts(data,notify=false){text('badge',fmt(data.unread));$('alert-list').replaceChildren(...data.items.map(a=>{const e=element('article',null,`alert ${a.severity} ${a.read_at?'read':''}`);e.append(element('strong',`${a.severity} · ${a.title}`),element('p',a.body),element('small',dateTime(a.created_at)));const b=element('button',a.read_at?'Đánh dấu chưa đọc':'Đánh dấu đã đọc','subtle');b.onclick=()=>safe(async()=>{await api('/v1/web/alerts/read',{id:a.id,read:!a.read_at});await alerts();});e.append(b);if(notify&&!a.read_at&&!state.alertsSeen.has(a.id)){window.dispatchEvent(new CustomEvent('x10:alert-triggered',{detail:a}));if('Notification'in window&&Notification.permission==='granted')new Notification(a.title,{body:a.body,tag:`x10-${a.id}`});}state.alertsSeen.add(a.id);return e;}));if(!data.items.length)empty('alert-list','Không có cảnh báo theo bộ lọc này.');}

  async function alerts(){
    requireUser();
    const p=new URLSearchParams({ticker:$('alert-filter-ticker').value.trim().toUpperCase(),kind:$('alert-filter-kind').value});
    const [data, rules]=await Promise.all([api(`/v1/web/alerts?${p}`),api('/v1/web/alert-rules')]);
    renderAlerts(data);
    if(window.X10Alerts)window.X10Alerts.renderRules(rules||[]);
    else table('alert-rules',[['Mã','ticker'],['Điều kiện','kind'],['Ngưỡng','threshold']],(rules||[]).map(r=>({...r,_noNav:true})));
  }

  function applyLiveStockQuote(quotes){
    if(state.view!=='stock'||!Array.isArray(quotes))return;
    const q=quotes.find(r=>r.ticker===state.ticker);
    if(!q)return;
    window.dispatchEvent(new CustomEvent('x10:stock-quote',{detail:{ticker:state.ticker,quote:q}}));
    if(!originalChart)return;
    if(originalChart.updateLiveTick&&q.price!=null){
      originalChart.updateLiveTick(q.price,q.volume,q.price_as_of);
      return;
    }
    const age=(Date.now()-Date.parse(q.price_as_of))/1000;
    originalChart.updateQuote?.({price_vnd:q.price,fresh:age>=-5&&age<=30});
    const candleAge=(Date.now()-Date.parse(q.candle_as_of))/1000;
    if(q.session_ohlcv&&candleAge>=-5&&candleAge<=30){originalChart.updateSessionCandle?.(q.session_ohlcv);text('price-basis-note',`${q.source} · nến phiên tạm tính ${dateTime(q.candle_as_of)}; không ghi vào EOD hay backtest.`);}
  }

  function refreshRealtime(e){try{const payload=JSON.parse(e.data);const key=JSON.stringify(payload.market);if(!key||key===state.marketKey||Date.now()-state.refreshAt<3000)return;state.marketKey=key;state.refreshAt=Date.now();if(['overview','market'].includes(state.view))safe(market);if(state.view==='liquidity')safe(liquidity);if(state.view==='derivatives')safe(derivatives);applyLiveStockQuote(payload.market?.quotes);}catch{notice('Chưa cập nhật được dữ liệu realtime.');}}

  async function connect(){const seq=(state.connectSeq=(state.connectSeq||0)+1);const prev=state.socket;state.socket=null;prev?.close();text('connection','WebSocket đang kết nối');if(!state.wsUrl){try{const st=await api('/v1/web/status');state.wsUrl=st.websocket_url||'';}catch{}}if(seq!==state.connectSeq)return;const baseWsUrl=state.wsUrl||(location.protocol==='https:'?`wss://${location.host}/events`:`ws://${location.hostname}:${state.wsPort}/events`);let wsUrl=baseWsUrl;if(state.user){try{if(new URL(baseWsUrl,location.href).host!==location.host){const res=await api('/v1/web/ws-ticket',{});if(seq!==state.connectSeq)return;wsUrl=`${baseWsUrl}${baseWsUrl.includes('?')?'&':'?'}ticket=${encodeURIComponent(res.ticket)}`;}}catch{text('connection','WebSocket ngắt · đang kết nối lại');if(seq===state.connectSeq){const attempt=++state.attempts;setTimeout(()=>connect(),Math.min(30000,1500*Math.min(attempt,20)));}return;}}else{wsUrl=baseWsUrl.replace(/\/events\/?$/,'/events/public');}const ws=new WebSocket(wsUrl);state.socket=ws;ws.addEventListener('message',e=>{if(state.socket===ws)refreshRealtime(e);});ws.onopen=()=>{if(state.socket===ws){state.attempts=0;text('connection','WebSocket đã kết nối');}};ws.onmessage=e=>{try{const data=JSON.parse(e.data);if(state.socket!==ws)return;if(data.notifications&&state.user){const filtered=$('alert-filter-ticker').value||$('alert-filter-kind').value;if(!filtered)renderAlerts(data.notifications,state.alertBaseline);else text('badge',fmt(data.notifications.unread));state.alertBaseline=true;}if(data.market){const latestTs=data.market.quotes.reduce((a,r)=>r.price_as_of>a?r.price_as_of:a,'');text('data-time',latestTs?dateTime(latestTs):'Chưa nhận dữ liệu');}}catch{notice('Không đọc được thông điệp realtime.');}};ws.onclose=()=>{if(state.socket!==ws)return;text('connection','WebSocket ngắt · đang kết nối lại');const attempt=++state.attempts;setTimeout(()=>{if(state.socket===ws)connect();},Math.min(30000,1500*Math.min(attempt,20)));};ws.onerror=()=>ws.close();}

  async function load(){const generation=++state.generation;const v=views.find(v=>v[0]===location.hash.slice(1))||views[0];state.view=v[0];text('page-title',v[1]);text('page-description',v[2]);views.forEach(([id])=>$(id).hidden=id!==v[0]);document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('active',a.hash===`#${v[0]}`));notice('');window.dispatchEvent(new CustomEvent('x10:view',{detail:{view:v[0],ticker:state.ticker}}));if(['portfolio','trading','alerts'].includes(v[0])&&!state.user)return;const actions={method:async()=>{},api:async()=>{},profile:async()=>{},overview:async()=>{await status();await market();await watchlist();await overviewBoards();},stock,market:async()=>{await status();await market();await loadMarketSummary();},foreign:async()=>{},liquidity,portfolio,trading:portfolio,strategy,derivatives,alerts,ai:async()=>{const c=await api('/v1/web/capabilities');text('ai-answer',c.ai?.status==='CONFIGURED'?'Gemini đã được nối từ X10. Đặt câu hỏi để phân tích dữ liệu hiện có; phần thiếu FA/TA sẽ được nêu rõ.':'X10 dùng Gemini/Tavily; bản web chưa nạp khóa Gemini từ cấu hình đang chạy.');}};await safe(actions[v[0]]);if(generation!==state.generation)return;}

  views.forEach(([id,title,,navLabel])=>{const a=element('a',navLabel||title);a.href=`#${id}`;$('navigation').append(a);});
  for(const [value,label] of [['signal','Tín hiệu X10'],['anomaly','Bất thường thống kê'],['daily','Bản tin danh sách theo dõi'],['risk','Rủi ro danh mục'],['basis','Chênh lệch phái sinh – cơ sở']]){const option=element('option',label);option.value=value;$('alert-filter-kind').append(option);}
  window.addEventListener('hashchange',()=>{if(location.hash==='#alerts'&&state.user)safe(async()=>{daily.checked=(await api('/v1/web/preferences')).daily_digest;});});
  const redrawCharts=()=>requestAnimationFrame(()=>{for(const [cid,cfg] of chartRegistry){const c=$(cid);if(c&&!c.hidden&&c.offsetParent)drawMultiSeries(cid,cfg.seriesList,cfg.digits,cfg.suffix,cfg.opts);}});
  window.addEventListener('resize',redrawCharts);
  bind('theme',()=>{document.body.classList.toggle('light');localStorage.setItem('x10-theme',document.body.classList.contains('light')?'light':'dark');redrawCharts();return;});{const saved=localStorage.getItem('x10-theme');if(saved==='dark')document.body.classList.remove('light');else if(saved==='light')document.body.classList.add('light');}
  bind('search',async()=>{const raw=($('ticker')?.value||'').trim();if(!raw){$('ticker')?.focus();notice('Vui lòng nhập mã cổ phiếu trước khi bấm Phân tích.');return;}notice('');setTicker(raw);if(['#stock','#liquidity','#foreign','#ai'].includes(location.hash))await load();else location.hash='stock';});bind('ticker',e=>{if(e.key==='Enter')$('search').click();},'keydown');
  $('basis-underlying-filter')?.querySelectorAll('button').forEach(btn=>btn.onclick=()=>{state.basisUnderlying=btn.dataset.underlying||'';$('basis-underlying-filter').querySelectorAll('button').forEach(b=>b.classList.toggle('selected',b===btn));renderDerivativesView();});
  bind('basis-contract-select',()=>{state.basisContract=$('basis-contract-select').value;renderDerivativesView();},'change');
  document.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>location.hash=b.dataset.go);bind('bell',()=>location.hash='alerts');
  async function logoutSession(allDevices=false){
    if(state.user?.auth_provider==='supabase'){
      try{await window.X10Supabase?.signOut?.(allDevices);}catch(e){notice(e.message);return;}
    }else{
      try{await api(allDevices?'/v1/web/logout-all':'/v1/web/logout',{});}catch{}
      window.google?.accounts?.id?.disableAutoSelect?.();
    }
    state.user=null;account();state.attempts=0;connect();await load();
  }
  async function setUserSession(user){state.user=user||null;state.alertsSeen.clear();account();state.attempts=0;connect();await load();}
  bind('account',()=>{if(state.user)location.hash='profile';else $('auth-dialog').showModal();});bind('auth-close',()=>$('auth-dialog').close());
  bind('auth-form',async e=>{text('auth-error','');try{const pending=await api(`/v1/web/${e.submitter?.value||'login'}`,{username:$('username').value,password:$('password').value});const u=await confirmBrowserSession(pending);$('password').value='';$('auth-dialog').close();await setUserSession(u);}catch(error){text('auth-error',error.message);}},'submit');
  bind('watch-form',async()=>{requireUser();await api('/v1/web/watchlist',{ticker:$('watch-ticker').value,enabled:true});await watchlist();},'submit');bind('stock-watch',async()=>{requireUser();if(!state.ticker){$('ticker')?.focus();throw Error('Vui lòng nhập mã cổ phiếu trước.');}await api('/v1/web/watchlist',{ticker:state.ticker,enabled:true});notice('Đã thêm vào watchlist.');});
  bind('fa-annual-btn',async()=>{state.faPeriod='annual';if(state.ticker)await loadFinancials();});
  bind('fa-quarterly-btn',async()=>{state.faPeriod='quarterly';if(state.ticker)await loadFinancials();});
  bind('anomaly-check',async()=>{if(!state.ticker){$('ticker')?.focus();notice('Vui lòng nhập mã cổ phiếu trước khi kiểm tra.');return;}const a=await api(`/v1/web/anomalies?ticker=${encodeURIComponent(state.ticker)}`);const items=[...(a.eod.items||[]),...(a.foreign.items||[])];table('anomalies',[['Biến','field'],['Z score','z_score',v=>fmt(v,2)],['Mẫu baseline','baseline_count']],items);const counts=(label,value)=>`${label}: ${Object.entries(value||{}).map(([field,count])=>`${VI.tr(field)} ${fmt(count)} phiên`).join(' · ')||'chưa đủ dữ liệu'}`;$('anomalies').append(element('p',`${counts('Dữ liệu giá',a.eod.prior_sample_counts)}. ${counts('Dòng tiền ngoại',a.foreign.prior_sample_counts)}. Cần 20 phiên cho từng biến; thiếu dữ liệu không có nghĩa là không có bất thường.`,'muted'));});
  bind('absorb-form',async()=>{requireUser();if(!state.ticker){$('ticker')?.focus();throw Error('Vui lòng nhập mã cổ phiếu ở thanh trên trước.');}const res=await api('/v1/web/pre-trade',{ticker:state.ticker,side:$('absorb-side').value,capital:Number($('absorb-capital').value),simulate_only:true});details('absorb-result',res);},'submit');
  const syncShockButtons=()=>{const val=String($('shock')?.value||'');document.querySelectorAll('[data-shock]').forEach(b=>b.classList.toggle('is-active',b.dataset.shock===val));};
  document.querySelectorAll('[data-shock]').forEach(btn=>btn.onclick=()=>{if($('shock'))$('shock').value=btn.dataset.shock;syncShockButtons();});
  bind('shock',syncShockButtons,'input');syncShockButtons();
  bind('stress-form',async()=>{requireUser();const shocks=Object.fromEntries(state.positions.map(p=>[p.ticker,Number($('shock').value)/100]));const r=await api('/v1/web/stress',{shocks});details('stress-result',r.stress);window.dispatchEvent(new CustomEvent('x10:stress-data',{detail:r.stress}));},'submit');
  ['order-ticker','order-side','order-capital','order-quantity'].forEach(id=>{bind(id,invalidatePretrade,'input');bind(id,invalidatePretrade,'change');});
  bind('pretrade-form',async()=>{requireUser();invalidatePretrade();const revision=state.pretradeRevision;const quantity=Number($('order-quantity').value);if(!Number.isInteger(quantity)||quantity<=0||quantity%100)throw Error('Số lượng phải là bội số dương của 100 cổ phiếu.');const request={ticker:$('order-ticker').value.trim().toUpperCase(),side:$('order-side').value,capital:Number($('order-capital').value)};const inputKey=JSON.stringify([request.ticker,request.side,request.capital,quantity]);const estimate=await api('/v1/web/pre-trade',request);if(revision!==state.pretradeRevision||inputKey!==JSON.stringify([$('order-ticker').value.trim().toUpperCase(),$('order-side').value,Number($('order-capital').value),Number($('order-quantity').value)]))return;details('pretrade-result',estimate);const estVal=Number(estimate?.estimated_notional ?? (Number(estimate?.filled_quantity||0)*Number(estimate?.average_price||0)));if(Number.isFinite(estVal)&&estVal>0){const feeRef=Math.round(estVal*0.0015),sellTaxRef=request.side==='SELL'?Math.round(estVal*0.001):0;$('pretrade-result').append(element('p',`Tham chiếu chi phí VN: Phí 0,15% = ${fmt(feeRef)} VND${sellTaxRef?` · Thuế bán 0,10% (tham khảo, chưa khấu trừ trong sổ Paper gốc) = ${fmt(sellTaxRef)} VND`:''} · Chu kỳ T+2,5.`,'muted'));}window.dispatchEvent(new CustomEvent('x10:pretrade-data',{detail:estimate}));if(estimate.ticket&&quantity<=estimate.filled_quantity){state.pretrade={...request,quantity,ticket:estimate.ticket,at:Date.now(),revision};$('place-order').disabled=false;}else notice(estimate.ticket?`Khối lượng yêu cầu vượt mức ${fmt(estimate.filled_quantity)} cổ phiếu đã kiểm tra. Giảm số lượng hoặc điều chỉnh vốn rồi kiểm tra lại.`:'Chưa đủ điều kiện đặt lệnh. Kiểm tra độ sâu, tiền mặt và số cổ phiếu đang giữ.');},'submit');
  bind('order-form',async()=>{requireUser();const p=state.pretrade;if(!p||p.revision!==state.pretradeRevision||Date.now()-p.at>30000)throw Error('Hãy kiểm tra lại trước giao dịch.');invalidatePretrade();const result=await api('/v1/paper/order',{ticker:p.ticker,side:p.side,quantity:p.quantity,ticket:p.ticket});details('order-result',result);window.dispatchEvent(new CustomEvent('x10:order-data',{detail:result}));await portfolio();},'submit');
  bind('reset-paper',async()=>{requireUser();if(!window.confirm('Đặt lại toàn bộ lịch sử lệnh và đưa tiền mặt về 1 tỷ VND?'))return;await api('/v1/paper/reset',{confirm:'RESET'});text('order-result','Đã đặt lại tài khoản Paper Trading.');await portfolio();});
  bind('toggle-methodology',()=>{const el=$('methodology-panel');if(el)el.hidden=!el.hidden;});
  bind('ranking-filter',strategy,'change');bind('filter-alerts',alerts);
  bind('mark-all-read',async()=>{requireUser();await api('/v1/web/alerts/read-all',{});await alerts();});
  bind('alert-rule-form',async()=>{requireUser();const kind=$('rule-kind').value,val=Number($('rule-threshold').value);if(!Number.isFinite(val))throw Error('Ngưỡng không hợp lệ.');if((kind==='obi_above'||kind==='obi_below')&&(val<-1||val>1))throw Error('Ngưỡng OBI phải nằm trong [-1, 1].');if(kind!=='obi_above'&&kind!=='obi_below'&&val<0)throw Error('Ngưỡng phải lớn hơn hoặc bằng 0.');await api('/v1/web/alert-rule',{ticker:$('rule-ticker').value,kind,threshold:val});text('rule-result',kind==='basis_abs_pct_above'?'Đã lưu điều kiện basis hợp đồng phái sinh.':'Đã lưu điều kiện. Mã cổ phiếu cần có trong watchlist.');await alerts();},'submit');
  bind('browser-notifications',async()=>{requireUser();if(!('Notification'in window))throw Error('Trình duyệt không hỗ trợ thông báo.');notice(`Thông báo trình duyệt: ${await Notification.requestPermission()}`);});
  document.querySelectorAll('#ai-chips button').forEach(b=>b.onclick=()=>{if($('ai-question'))$('ai-question').value=b.textContent;});
  bind('ai-form',async()=>{requireUser();if(!state.ticker){$('ticker')?.focus();throw Error('Vui lòng nhập mã cổ phiếu trước khi hỏi trợ lý.');}const ticker=state.ticker,question=$('ai-question').value;$('ask-ai').disabled=true;try{const r=await api('/v1/ai-analysis',{ticker,question});text('ai-answer',r.answer);$('ai-sources').replaceChildren(...(r.sources||[]).map(s=>{const a=element('a',s.title||s.url);try{const url=new URL(s.url);if(!['http:','https:'].includes(url.protocol)||url.username||url.password)return element('span','Nguồn không hợp lệ');a.href=url.href;a.target='_blank';a.rel='noopener noreferrer';}catch{return element('span','Nguồn không hợp lệ');}return a;}));window.dispatchEvent(new CustomEvent('x10:ai-answer',{detail:{ticker,question,answer:r.answer,sources:r.sources||[],id:r.history_id,grounding:r.grounding||null}}));}finally{$('ask-ai').disabled=false;}},'submit');
  window.X10App={request:api,requireUser,refreshAlerts:alerts,identity:()=>state.user?.user_id??null,user:()=>state.user,setSession:setUserSession,logout:logoutSession,openAuth:()=>$('auth-dialog').showModal(),ticker:()=>state.ticker,getWatchlist:()=>state.user?api('/v1/web/watchlist'):Promise.resolve([]),openTicker:ticker=>{setTicker(ticker);if(location.hash==='#stock')return stock();location.hash='stock';},watch:async ticker=>{if(!state.user){$('auth-dialog').showModal();return false;}try{await api('/v1/web/watchlist',{ticker,enabled:true});await watchlist();return true;}catch(e){notice(e.message);return false;}},nativeDaily:()=>legacyStock(),setNativeRange:sessions=>originalChart?.setRangeSessions?.(sessions)??false,clearNative:()=>{originalChart?.destroy();originalChart=null;chartContainer.replaceChildren();}};
  window.X10App.confirmSession=confirmBrowserSession;
  window.addEventListener('x10:supabase-auth',event=>safe(async()=>{
    if(event.detail?.authenticated){
      const sess=await api('/v1/web/session');
      if(sess?.authenticated)await setUserSession(sess.user);
    }else if(state.user?.auth_provider==='supabase'){
      await setUserSession(null);
    }
  }));
  window.addEventListener('hashchange',load);
  let checkingFreshness=false;
  setInterval(async()=>{
    if(document.hidden||checkingFreshness)return;
    checkingFreshness=true;
    try{
      await safe(status);
      if(!state.socket||state.socket.readyState!==WebSocket.OPEN){
        if(['overview','market'].includes(state.view))await safe(market);
        else if(state.view==='liquidity')await safe(liquidity);
        else if(state.view==='derivatives')await safe(derivatives);
        else if(state.view==='stock'){
          await safe(async()=>{const m=await api('/v1/web/market');applyLiveStockQuote(m.quotes);});
        }
      }
    }finally{checkingFreshness=false;}
  },8000);
  safe(async()=>{try{await window.X10Supabase?.ready?.();const sess=await api('/v1/web/session');state.user=sess?.authenticated?sess.user:null;}catch{state.user=null;}account();const h=await status();state.wsPort=h.websocket_port;connect();await load();});
})();
