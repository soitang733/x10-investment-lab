'use strict';
(function(global){
  const finite=value=>value===null||value===undefined||value===''?null:(Number.isFinite(Number(value))?Number(value):null);
  const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number=(value,digits=0)=>finite(value)===null?'—':Number(value).toLocaleString('vi-VN',{maximumFractionDigits:digits});
  const day=value=>/^\d{4}-\d{2}-\d{2}/.test(String(value||''))?String(value).slice(0,10).split('-').reverse().join('/'):'Chưa ghi nhận';
  const metricNames={revenue:'Doanh thu',net_revenue:'Doanh thu thuần',net_income:'Lợi nhuận sau thuế',gross_profit:'Lợi nhuận gộp',profit_before_tax:'Lợi nhuận trước thuế',operating_cash_flow:'Dòng tiền kinh doanh',equity:'Vốn chủ sở hữu',current_assets:'Tài sản ngắn hạn',accounts_payable:'Phải trả người bán',total_assets:'Tổng tài sản',total_liabilities:'Tổng nợ phải trả'};
  function financialModel(rows){
    const clean=(rows||[]).filter(r=>r&&r.row_valid!==0&&finite(r.value)!==null&&r.report_period);
    const ends=new Map();clean.forEach(r=>ends.set(String(r.report_period),String(r.period_end||r.report_period)));
    const periods=[...ends.keys()].sort((a,b)=>ends.get(b).localeCompare(ends.get(a))).slice(0,6);
    const items=new Map();
    for(const row of clean){
      if(!periods.includes(String(row.report_period)))continue;
      const key=String(row.item_code||row.item_name||'')+'|'+String(row.unit||'');
      if(!items.has(key))items.set(key,{code:row.item_code,name:metricNames[row.item_code]||row.item_name||row.item_code,unit:row.unit||'',values:{},sources:new Set()});
      const item=items.get(key);item.sources.add(row.source||'Kho X10');
      // Do not average duplicates or mix units. The endpoint supplies valid rows.
      if(item.values[row.report_period]===undefined)item.values[row.report_period]=Number(row.value);
    }
    return {periods,items:[...items.values()]};
  }
  function quoteModel(signal={},ssi={},prices=[],quote=null,now=Date.now(),marketLive=false){
    const summary=ssi.summary||{},latest=(prices||[]).at(-1)||{};
    const rawSignalDay=String(signal.signal_date||'').slice(0,10),latestDay=String(latest.date||'').slice(0,10);
    const signalDay=rawSignalDay>latestDay?rawSignalDay:latestDay;
    const summaryDay=String(summary.data_date||'').slice(0,10);
    const useSSI=finite(summary.close)!==null&&summaryDay&&summaryDay>=signalDay;
    let value=useSSI?finite(summary.close):finite(latestDay>rawSignalDay?latest.close:(signal.close??latest.close));
    let date=useSSI?summaryDay:signalDay;
    let source=useSSI?'SSI · Giá đóng cửa':'Kho X10 · Giá đóng cửa';
    let change=null,changePct=null;
    if(useSSI){change=finite(summary.priceChange);if(change!==null&&value-change>0)changePct=change/(value-change);}
    else if(finite(latest.return_1d)!==null){changePct=Number(latest.return_1d);if(changePct!==-1&&value!==null)change=value-value/(1+changePct);}
    const quoteDay=String(quote?.price_as_of||'').slice(0,10);
    if(finite(quote?.price)!==null&&quoteDay&&(!date||quoteDay>=date)){
      const age=(now-Date.parse(quote.price_as_of))/1000;
      value=Number(quote.price);date=quote.price_as_of;
      source=marketLive&&age>=-5&&age<=30?'SSI · Giá khớp trong phiên':'SSI · Giá gần nhất';
      changePct=finite(quote.change_pct);change=finite(quote.change);
    }
    return {value,date,source,change,changePct};
  }
  function reportSections(text){
    const lines=String(text||'').split(/\r?\n/).map(s=>s.trim()).filter(Boolean),sections=[];
    for(const line of lines){
      const letters=line.replace(/[^\p{L}]/gu,'');
      const heading=letters.length>3&&line.length<100&&letters===letters.toLocaleUpperCase('vi-VN')&&!/^[•✓✅❌×]/u.test(line);
      if(heading||!sections.length)sections.push({title:heading?line.replace(/^[^\p{L}\p{N}]+/u,''):'Kết luận nghiên cứu',lines:heading?[]:[line]});
      else sections.at(-1).lines.push(line.replace(/^•\s*/,''));
    }
    return sections.filter(s=>s.lines.length);
  }
  function reportLine(text){
    return String(text).replace(/❌/gu,'Chưa đạt ·').replace(/✅/gu,'Đạt ·').replace(/[\p{Extended_Pictographic}\uFE0F]/gu,'').replace(/\b(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+)\b/g,value=>number(Number(value.replace(/,/g,'')),Math.min(6,(value.split('.')[1]||'').length))).replace(/\s{2,}/g,' ').trim();
  }
  const utils={finite,financialModel,quoteModel,reportSections,reportLine};
  if(typeof module!=='undefined'&&module.exports)module.exports=utils;
  if(!global.document)return;
  const $=id=>document.getElementById(id);
  if(!$('stock')||!$('stock-metrics'))return;
  const state={ticker:'',signal:{},ssi:{},prices:[],quote:null,period:'annual',marketLive:Boolean(global.X10MarketStatus?.market_live)};
  const make=(tag,cls,html='')=>{const n=document.createElement(tag);n.className=cls;n.innerHTML=html;return n;};
  const identity=make('article','stock-identity');identity.id='stock-identity';identity.setAttribute('aria-live','polite');$('stock-metrics').before(identity);
  const coverage=make('div','stock-score-context');coverage.id='stock-score-context';$('stock-metrics').after(coverage);
  const pickerHub=make('section','stock-picker-hub');pickerHub.id='stock-picker-hub';pickerHub.setAttribute('data-no-vi','1');$('stock').prepend(pickerHub);
  let discoverCache=null;
  const POPULAR_TICKERS=['VCB','HPG','SSI','FPT','TCB','MBB','MWG','VIC','ACB','VNM'];
  const compactBil=v=>{const n=finite(v);return n===null?'—':`${number(n/1e9,1)} tỷ`;};
  async function loadPickerHub(){
    const symNow=String($('ticker')?.value||'').trim().toUpperCase();
    $('stock')?.classList.toggle('stock-empty-mode',!symNow);
    if(symNow)return;
    if(!discoverCache){
      try{
        const r=await fetch('/v1/web/discover',{credentials:'same-origin'});
        const b=await r.json();
        discoverCache=b?.data?.items||[];
      }catch{discoverCache=[];}
    }
    const items=discoverCache||[];
    const topScore=items.filter(x=>x.ta_status==='READY'&&x.exchange==='HOSE'&&finite(x.unified_score)!==null).sort((a,b)=>Number(b.unified_score)-Number(a.unified_score)).slice(0,6);
    const topLiq=items.filter(x=>finite(x.trading_value)>0).sort((a,b)=>Number(b.trading_value)-Number(a.trading_value)).slice(0,6);
    const cardHtml=row=>`<button type="button" class="stock-pick-card" data-pick-ticker="${escape(row.ticker)}"><div class="stock-pick-left"><div class="stock-pick-sym"><span>${escape(row.ticker)}</span><span class="stock-pick-exch">${escape(row.exchange||'')}</span></div><div class="stock-pick-name">${escape(row.company_name||row.industry||'')}</div></div><div class="stock-pick-right"><div class="stock-pick-score">${finite(row.unified_score)!==null?`${number(row.unified_score,1)} đ`:'—'}</div><div class="stock-pick-adv">GTGD: ${compactBil(row.trading_value)}</div></div></button>`;
    pickerHub.innerHTML=`
      <article class="stock-hub-hero">
        <div class="stock-hub-head">
          <div>
            <h2>Chọn mã cổ phiếu để phân tích chuyên sâu</h2>
            <p>Nhập bất kỳ mã trên sàn HOSE, HNX hoặc UPCoM — dữ liệu giữ trống mặc định cho đến khi bạn chọn mã.</p>
          </div>
          <span class="chip">${items.length?`${number(items.length)} mã X10`:'Sẵn sàng tra cứu'}</span>
        </div>
        <form class="stock-hub-form" id="stock-hub-form">
          <input id="stock-hub-input" list="ticker-list" value="" placeholder="Nhập mã cổ phiếu (VD: VCB, HPG, SSI...)" maxlength="24" autocomplete="off" aria-label="Nhập mã cổ phiếu phân tích">
          <button type="submit">Phân tích ngay</button>
        </form>
        <div class="stock-hub-chips">
          <span>Gợi ý nhanh:</span>
          ${POPULAR_TICKERS.map(tk=>`<button type="button" class="stock-hub-chip" data-pick-ticker="${tk}">${tk}</button>`).join('')}
        </div>
      </article>
      <div class="stock-hub-groups">
        <article class="panel">
          <div class="panel-heading"><h2>Top điểm tổng hợp X10 (HOSE)</h2><span class="chip">FA + TA</span></div>
          <div class="stock-pick-list">${topScore.length?topScore.map(cardHtml).join(''):'<p class="muted">Đang tải danh sách xếp hạng...</p>'}</div>
        </article>
        <article class="panel">
          <div class="panel-heading"><h2>Thanh khoản dẫn đầu thị trường</h2><span class="chip">GTGD phiên</span></div>
          <div class="stock-pick-list">${topLiq.length?topLiq.map(cardHtml).join(''):'<p class="muted">Không có dữ liệu thanh khoản.</p>'}</div>
        </article>
      </div>`;
    $('stock-hub-form')?.addEventListener('submit',e=>{e.preventDefault();const raw=($('stock-hub-input')?.value||'').trim().toUpperCase();if(!raw){$('stock-hub-input')?.focus();return;}global.X10App?.openTicker?.(raw);});
    pickerHub.querySelectorAll('[data-pick-ticker]').forEach(btn=>{btn.onclick=()=>global.X10App?.openTicker?.(btn.dataset.pickTicker||'');});
  }
  const rangePicker=make('div','stock-range-picker','<span>Khoảng xem</span>'+[['21','1T'],['63','3T'],['126','6T'],['253','1N'],['all','Tất cả']].map(([value,label])=>`<button type="button" data-stock-range="${value}" class="${value==='253'?'selected':''}" aria-pressed="${value==='253'}">${label}</button>`).join(''));
  document.querySelector('.native-intervals')?.after(rangePicker);
  function selectRange(value){rangePicker.querySelectorAll('button').forEach(button=>{const on=button.dataset.stockRange===value;button.classList.toggle('selected',on);button.setAttribute('aria-pressed',String(on));});}
  rangePicker.querySelectorAll('button').forEach(button=>button.onclick=()=>{const raw=button.dataset.stockRange;if(global.X10App?.setNativeRange?.(raw==='all'?'all':Number(raw))!==false)selectRange(raw);});
  document.querySelectorAll('[data-interval]').forEach(button=>button.addEventListener('click',()=>{rangePicker.hidden=button.dataset.interval!=='1d';if(!rangePicker.hidden)selectRange('253');}));
  const financialHost=make('div','stock-financial-workspace');financialHost.id='stock-financial-workspace';$('financials-table').before(financialHost);
  const originalFinancials=make('details','stock-financial-raw','<summary>Xem các dòng báo cáo gốc</summary>');originalFinancials.open=true;$('financials-table').before(originalFinancials);originalFinancials.append($('financials-table'));
  const reportHost=make('div','stock-report-workspace');reportHost.id='stock-report-workspace';$('original-report').before(reportHost);
  const reportRaw=make('div','stock-report-raw');reportRaw.hidden=true;reportRaw.setAttribute('aria-hidden','true');$('original-report').before(reportRaw);reportRaw.append($('original-report'));
  function current(detail){
    const ticker=String(detail?.ticker||'').toUpperCase(),selected=String($('ticker').value||'').trim().toUpperCase();
    if(!ticker||ticker!==selected)return false;
    if(state.ticker!==ticker){state.ticker=ticker;state.signal={};state.ssi={};state.prices=[];state.quote=null;financialHost.replaceChildren();reportHost.replaceChildren();coverage.replaceChildren();}
    return true;
  }
  function renderIdentity(){
    const info=state.ssi.instrument||{},s=state.signal,q=quoteModel(s,state.ssi,state.prices,state.quote,Date.now(),state.marketLive),name=info.symbol_name_vi||s.company_name||'Đang đọc hồ sơ doanh nghiệp';
    const board=String(info.board||s.exchange||'').replace('Board.','');
    const positive=q.changePct!==null?q.changePct>=0:q.change!==null?q.change>=0:null,cls=positive===null?'':positive?'up':'down';
    const delta=q.changePct===null?'':`${q.changePct>0?'+':''}${number(q.changePct*100,2)}%`;
    const change=q.change===null?'':`${q.change>0?'+':''}${number(q.change)} đ`;
    const timestamped=String(q.date||'').includes('T');
    const when=timestamped?new Date(q.date).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',hour:'2-digit',minute:'2-digit',second:'2-digit',day:'2-digit',month:'2-digit',year:'numeric'}):day(q.date);
    identity.innerHTML=`<div class="stock-company"><div class="stock-symbol-line"><strong>${escape(state.ticker||$('ticker').value)}</strong>${board?`<span>${escape(board)}</span>`:''}</div><h2>${escape(name)}</h2><p>${escape(info.icb_name||s.sector||s.industry||'')}</p></div><div class="stock-quote"><div class="stock-price ${cls}">${number(q.value)} <small>VND</small></div><div class="stock-change ${cls}">${escape(change)}${change&&delta?' · ':''}${escape(delta)}</div><small>${escape(q.source)} · ${escape(when)}</small></div><div class="stock-next-actions"><button type="button" id="stock-check-liquidity">Kiểm tra thanh khoản <span aria-hidden="true">↗</span></button></div>`;
    $('stock-check-liquidity').onclick=()=>{location.hash='liquidity';};
  }
  function renderScores(){
    const s=state.signal,ready=s.fa_status==='READY',value=finite(s.fa_coverage),effective=finite(s.effective_fa);
    const metrics=$('stock-metrics').querySelectorAll('.metric');
    [0,2,3].forEach(i=>{const strong=metrics[i]?.querySelector('strong');if(strong&&!strong.querySelector('.stock-score-scale'))strong.append(make('small','stock-score-scale',' /100'));});
    if(metrics[2]){const previous=metrics[2].querySelector('.stock-fa-coverage');previous?.remove();const label=make('span',`stock-fa-coverage ${ready?'ready':'partial'}`,`Độ phủ ${value===null?'chưa xác định':number(value*100,2)+'%'}`);metrics[2].append(label);}
    const displayedQuote=quoteModel(s,state.ssi,state.prices,state.quote,Date.now(),state.marketLive);
    const quoteDay=String(displayedQuote.date||'').slice(0,10),signalDay=String(s.signal_date||'').slice(0,10);
    const timingNote=quoteDay&&signalDay&&quoteDay>signalDay?`<p class="stock-freshness-note"><strong>Dữ liệu trong phiên:</strong> Giá SSI ghi nhận ${escape(day(quoteDay))}; điểm và tín hiệu X10 dùng phiên hoàn tất ${escape(day(signalDay))} và tự động cập nhật sau khi SSI chốt phiên.</p>`:'';
    coverage.innerHTML=`<span class="stock-coverage-dot ${ready?'ready':''}"></span><span>${ready?'FA đủ dữ liệu theo tiêu chí X10':'FA chưa đủ dữ liệu lịch sử'}${effective!==null?` · Điểm FA hiệu dụng ${number(effective,2)}/100`:''}</span><span>Tín hiệu chốt phiên ${escape(day(s.signal_date))}</span><details><summary>Cách tính điểm</summary><p>Điểm tổng hợp dùng 20% FA hiệu dụng và 80% TA. FA hiệu dụng do bộ máy X10 trả về, có thể khác điểm FA gốc khi dữ liệu chưa đủ. Điểm cao vẫn phải qua các điều kiện thanh khoản, kỹ thuật và thị trường.</p></details>${timingNote}`;
  }
  function compactValue(value,unit){return finite(value)===null?'—':unit==='VND'?number(Number(value)/1e9,2):number(value,2);}
  function barChart(item,periods){
    const chronological=[...periods].reverse(),points=chronological.map(p=>({period:p,value:finite(item.values[p])}));
    const values=points.filter(p=>p.value!==null).map(p=>p.value),max=Math.max(0,...values),min=Math.min(0,...values),range=max-min||1;
    const top=18,bottom=130,height=bottom-top,zero=top+max/range*height,width=300,slot=(width-20)/Math.max(1,points.length);
    const bars=points.map((p,i)=>{const x=12+i*slot+slot*.15,w=slot*.7;if(p.value===null)return `<text x="${x+w/2}" y="${zero-5}" text-anchor="middle" class="fin-gap">—</text>`;const y=top+(max-p.value)/range*height,h=Math.max(1,Math.abs(p.value)/range*height);return `<rect x="${x}" y="${p.value>=0?y:zero}" width="${w}" height="${h}" rx="3" fill="${p.value>=0?'#08776E':'#d94d62'}"><title>${escape(p.period)}: ${number(p.value)} ${escape(item.unit)}</title></rect>`;}).join('');
    const labels=points.map((p,i)=>`<text x="${12+i*slot+slot*.5}" y="151" text-anchor="middle">${escape(p.period)}</text>`).join('');
    return `<svg viewBox="0 0 300 164" role="img" aria-label="${escape(item.name)} theo kỳ; số liệu chi tiết trong bảng bên dưới"><line x1="8" x2="295" y1="${zero}" y2="${zero}" stroke="var(--line,#dce6ea)"/>${bars}${labels}</svg>`;
  }
  function renderFinancials(rows){
    const model=financialModel(rows),periods=model.periods;
    if(!periods.length){financialHost.innerHTML='<p class="stock-empty-inline">Chưa có báo cáo tài chính hợp lệ cho kỳ đang chọn. Bạn có thể đổi Năm/Quý hoặc chọn mã khác.</p>';return;}
    const trendCodes=['revenue','net_revenue','net_income','operating_cash_flow','equity'];
    const trends=trendCodes.map(code=>model.items.find(r=>r.code===code&&r.unit==='VND')).filter(Boolean).slice(0,3);
    const sources=[...new Set(model.items.flatMap(r=>[...r.sources]))];
    financialHost.innerHTML=`<div class="stock-financial-heading"><div><h3>Xu hướng qua các kỳ</h3><p>${state.period==='quarterly'?'Báo cáo quý':'Báo cáo năm'} · ${periods.length} kỳ gần nhất có trong dữ liệu</p></div><span>Đơn vị tiền: tỷ đồng</span></div>${trends.length?`<div class="stock-financial-trends">${trends.map(item=>{const latest=periods.find(p=>item.values[p]!==undefined);return `<article><h4>${escape(item.name)}</h4><strong>${compactValue(item.values[latest],item.unit)} <small>tỷ</small></strong><span>${escape(latest)}</span>${barChart(item,periods)}</article>`;}).join('')}</div>`:''}<div class="stock-financial-pivot table-wrap"><table><caption>Đối chiếu chỉ tiêu theo kỳ · ô — là dữ liệu chưa có</caption><thead><tr><th scope="col">Chỉ tiêu</th>${periods.map(p=>`<th scope="col">${escape(p)}</th>`).join('')}</tr></thead><tbody>${model.items.map(item=>`<tr><th scope="row">${escape(global.X10VI?.tr(item.name)||item.name)}<small>${item.unit==='VND'?'Tỷ đồng':escape(item.unit)}</small></th>${periods.map(p=>`<td>${compactValue(item.values[p],item.unit)}</td>`).join('')}</tr>`).join('')}</tbody></table></div><p class="stock-financial-source">Nguồn lưu trong kho X10: ${sources.map(escape).join(', ')}. Đây là báo cáo đã nhập theo kỳ; dữ liệu thiếu được giữ trống, không phải số 0. Ngày công bố và các dòng gốc xem bên dưới.</p>`;
  }
  function renderReport(text){
    const sections=reportSections(text);
    reportHost.innerHTML=sections.length?`<div class="stock-report-intro"><span>BÁO CÁO ĐỊNH LƯỢNG</span><h3>${escape(state.ticker)} · Luận điểm và rủi ro</h3><p>Giữ nguyên kết quả bộ máy X10; các mục dưới đây tổ chức lại báo cáo để dễ đối chiếu.</p></div><div class="stock-report-sections">${sections.map((s,i)=>`<section class="${i===0?'report-conclusion':''}"><h4>${escape(s.title)}</h4><ul>${s.lines.map(line=>`<li>${escape(reportLine(line))}</li>`).join('')}</ul></section>`).join('')}</div>`:'<p class="stock-empty-inline">Chưa có báo cáo cho mã đang chọn.</p>';
  }
  global.addEventListener('x10:stock-summary',event=>{if(!current(event.detail))return;$('stock')?.classList.remove('stock-empty-mode');state.signal=event.detail.signal||{};state.prices=event.detail.prices||[];renderIdentity();renderScores();});
  global.addEventListener('x10:stock-ssi',event=>{if(!current(event.detail))return;state.ssi=event.detail.data||{};renderIdentity();});
  global.addEventListener('x10:stock-quote',event=>{if(!current(event.detail))return;state.quote=event.detail.quote||null;renderIdentity();});
  global.addEventListener('x10:status',event=>{state.marketLive=Boolean(event.detail?.market_live);renderIdentity();renderScores();});
  global.addEventListener('x10:stock-financials',event=>{if(!current(event.detail))return;state.period=event.detail.period||'annual';renderFinancials(event.detail.rows||[]);});
  global.addEventListener('x10:stock-report',event=>{if(!current(event.detail))return;renderReport(event.detail.text||'');});
  global.addEventListener('x10:stock-empty',()=>{loadPickerHub();});
  global.addEventListener('x10:view',event=>{if(event.detail.view!=='stock')return;rangePicker.hidden=false;selectRange('253');if(!current(event.detail)){loadPickerHub();return;}renderIdentity();});
  current({ticker:$('ticker').value});renderIdentity();loadPickerHub();
})(typeof window!=='undefined'?window:globalThis);
