'use strict';
(() => {
  const $=id=>document.getElementById(id);
  const node=(tag,text,cls)=>{const value=document.createElement(tag);if(text!=null)value.textContent=text;if(cls)value.className=cls;return value;};
  const number=(value,digits=2)=>Number.isFinite(Number(value))?Number(value).toLocaleString('vi-VN',{maximumFractionDigits:digits}):'—';
  const percent=value=>Number.isFinite(Number(value))?`${number(Number(value)*100,2)}%`:'—';
  const safe=value=>String(value??'').replace(/[&<>'"]/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[char]));
  let catalog=new Map(),watchlist=[];

  function arrangeOverview(){
    const intro=document.querySelector('#overview .research-intro'),workflow=document.querySelector('#overview .research-workflow');
    if(intro&&!intro.closest('.overview-guide')){
      const details=node('details',null,'overview-guide'),summary=node('summary','Cách đọc bảng điều khiển và quy trình nghiên cứu');
      details.open=false;
      intro.before(details);details.append(summary,intro);if(workflow)details.append(workflow);
    }
    const strip=document.querySelector('#overview .research-data-strip');
    if(strip&&!strip.closest('.overview-provenance')){
      const details=node('details',null,'overview-provenance'),summary=node('summary','Nguồn dữ liệu và độ phủ');
      strip.before(details);details.append(summary,strip);
    }
  }

  function renderGate(view){
    const section=$(view);if(!section)return;
    section.querySelector('.login-workspace-gate')?.remove();
    const loggedIn=Boolean(window.X10App?.identity?.());section.classList.toggle('auth-gated',!loggedIn);
    if(loggedIn)return;
    const titles={portfolio:'Mở không gian danh mục của bạn',trading:'Mở sổ giao dịch mô phỏng',alerts:'Mở trung tâm cảnh báo cá nhân'};
    const gate=node('article',null,'panel login-workspace-gate');
    gate.append(node('h2',titles[view]||'Đăng nhập để tiếp tục'),node('p','Dữ liệu ở khu vực này được tách riêng theo tài khoản. X10 chỉ ghi lệnh mô phỏng, không gửi lệnh tiền thật.'));
    const button=node('button','Đăng nhập / Tạo tài khoản');button.type='button';button.onclick=()=>document.getElementById('account')?.click();gate.append(button);section.prepend(gate);
  }

  function renderWatchlist(){
    const host=$('watchlist');if(!host||!watchlist.length)return;
    host.querySelectorAll('.watch-item').forEach(row=>{
      const ticker=row.querySelector('button')?.textContent?.trim(),data=catalog.get(ticker);if(!data||row.querySelector('.watch-extra'))return;
      const extra=node('span',null,'watch-extra');
      const price=node('strong',number(data.price_vnd??data.close,0));
      const change=node('span',percent(data.change_pct));change.className=Number(data.change_pct)>=0?'positive':'negative';
      extra.append(price,change,node('small',data.final_action||data.signal||'Theo dõi'));row.insertBefore(extra,row.lastElementChild);
    });
  }

  function renderDepth(data){
    const host=$('book-table');if(!host)return;
    const bids=data.bids||[],asks=data.asks||[],levels=Math.max(bids.length,asks.length,3),max=Math.max(1,...bids.map(x=>Number(x.quantity)||0),...asks.map(x=>Number(x.quantity)||0));
    const table=node('table',null,'depth-pair');table.innerHTML='<thead><tr><th>KL mua</th><th>Giá mua</th><th>Giá bán</th><th>KL bán</th></tr></thead>';
    const body=node('tbody');
    for(let i=0;i<levels;i++){
      const bid=bids[i]||{},ask=asks[i]||{},row=node('tr');
      for(const value of [number(bid.quantity,0),number(bid.price,0),number(ask.price,0),number(ask.quantity,0)])row.append(node('td',value));body.append(row);
    }
    table.append(body);host.replaceChildren(table,node('p',data.as_of?`Ảnh chụp sổ lệnh: ${new Date(data.as_of).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'})}`:'Chưa ghi nhận thời điểm sổ lệnh.','depth-stamp'));
    const chart=$('obi-chart');if(!chart)return;
    chart.hidden=true;let visual=chart.parentElement.querySelector('.depth-visual');if(!visual){visual=node('div',null,'depth-visual');chart.before(visual);}
    visual.replaceChildren(...Array.from({length:levels},(_,i)=>{const bid=bids[i]||{},ask=asks[i]||{},line=node('div',null,'depth-level');line.style.setProperty('--bid',`${(Number(bid.quantity)||0)/max*100}%`);line.style.setProperty('--ask',`${(Number(ask.quantity)||0)/max*100}%`);line.innerHTML=`<span style="--depth:${(Number(bid.quantity)||0)/max*100}%">${number(bid.quantity,0)}</span><b>Mức ${i+1}</b><span style="--depth:${(Number(ask.quantity)||0)/max*100}%">${number(ask.quantity,0)}</span>`;return line;}));
    const obi=Math.max(-1,Math.min(1,Number(data.obi)||0)),meter=node('div',null,'obi-meter');meter.style.setProperty('--obi',`${(obi+1)*50}%`);meter.innerHTML=`<div class="obi-scale"><i></i></div><div class="obi-labels"><span>Áp lực bán</span><strong>OBI ${number(obi,3)}</strong><span>Áp lực mua</span></div>`;visual.append(meter,node('p','Mức cân bằng được tính từ tổng khối lượng ba mức mua và bán đang hiển thị; không phải dự báo hướng giá.','depth-note'));
  }

  function renderContracts(rows, viewState){
    const panel=$('derivatives')?.querySelector('.panel'),filter=$('basis-underlying-filter')?.parentElement;if(!panel||!filter)return;
    let cards=panel.querySelector('.contract-cards');if(!cards){cards=node('div',null,'contract-cards');filter.before(cards);}
    const sourceRows=viewState?.filtered||rows||[];
    const reasons={STALE:'Giá đã cũ',UNIT_OR_SOURCE_MISMATCH:'Khác đơn vị hoặc nguồn',TIMESTAMP_MISMATCH:'Lệch thời điểm',MISSING_VERIFIED_EXPIRY:'Thiếu ngày đáo hạn xác thực'};
    const pick=(list,n)=>[...list.filter(i=>i.status==='OK'&&i.display_pair),...list.filter(i=>i.status!=='OK'&&i.display_pair),...list.filter(i=>!i.display_pair)].slice(0,n);
    const candidates=viewState?.underlying?pick(sourceRows,4):[...pick(sourceRows.filter(r=>r.underlying_index==='VN30'),2),...pick(sourceRows.filter(r=>r.underlying_index==='VN100'),2)];
    const shown=candidates.length?candidates:pick(sourceRows,4);
    const activeTicker=viewState?.selected||$('basis-contract-select')?.value||'';
    const trText=window.X10VI?.tr||(x=>x);
    cards.replaceChildren(...shown.map(item=>{const pair=item.display_pair||{},valid=Boolean(item.display_pair&&Number.isFinite(Number(pair.basis))),button=node('button',null,'contract-card');button.type='button';button.setAttribute('aria-pressed',String(activeTicker===item.ticker));const bNum=Number(pair.basis),bCls=!valid?'':Number.isFinite(bNum)&&bNum!==0?(bNum>0?'is-positive':'is-negative'):'';const tagText=valid?[trText(pair.display_status||''),pair.market_state?trText(pair.market_state):''].filter(Boolean).join(' · '):(reasons[item.reason]||'Chưa đủ điều kiện');button.innerHTML=`<span class="contract-title"><b>${safe(item.ticker)}</b><em>${safe(item.underlying_index||'')}</em></span><strong class="${bCls}">${valid?`${number(pair.basis,2)} điểm`:'Chưa có basis'}</strong><small>${valid?`${percent(pair.basis_pct)} · `:''}đáo hạn ${safe(item.expiry||'—')}</small><span class="contract-tag">${safe(tagText)}</span>`;button.disabled=!valid;button.onclick=()=>{const select=$('basis-contract-select');if(select&&valid){select.value=item.ticker;select.dispatchEvent(new Event('change',{bubbles:true}));}};return button;}));
    let fold=panel.querySelector('.basis-detail-fold');if(!fold){fold=node('details',null,'basis-detail-fold');fold.open=true;fold.append(node('summary','Xem bảng chi tiết tất cả hợp đồng'));const table=$('basis-table');table.before(fold);fold.append(table);}
  }

  function label(key){return ({report_stale:'Trạng thái đồng bộ',data_latest_date:'Ngày dữ liệu mới nhất',alpha_cagr:'Alpha CAGR',strategy_metrics:'Chỉ số chiến lược',vnindex_metrics:'Chỉ số VN-Index',research_evaluation:'Đánh giá theo giai đoạn',assumptions:'Giả định kiểm thử',limitations:'Giới hạn nghiên cứu',status:'Trạng thái',cash:'Tiền mặt',positions:'Vị thế',pending_orders:'Lệnh chờ'})[key]||String(key).replaceAll('_',' ');}
  function scalar(value,key){if(value==null)return '—';if(typeof value==='boolean')return value?'Có':'Không';if(typeof value==='number'){if(/cagr|rate|drawdown|return|weight|alpha/i.test(key))return percent(value);return number(value,4);}return String(value);}
  function reportTree(value,depth=0){
    const host=node('div',null,'typed-report-tree');if(depth>3){host.textContent='Xem dữ liệu trong báo cáo kiểm thử.';return host;}
    if(!value||typeof value!=='object'){host.textContent=String(value??'—');return host;}
    const entries=Array.isArray(value)?value.map((item,index)=>[String(index+1),item]):Object.entries(value);
    const scalars=entries.filter(([,item])=>item==null||typeof item!=='object').slice(0,18),objects=entries.filter(([,item])=>item&&typeof item==='object').slice(0,12);
    if(scalars.length){const grid=node('div',null,'typed-report-grid');for(const [key,item] of scalars){const card=node('div',null,'typed-report-item');card.append(node('span',label(key)),node('strong',scalar(item,key)));grid.append(card);}host.append(grid);}
    for(const [key,item] of objects){const details=node('details',null,'typed-report-disclosure');details.append(node('summary',`${label(key)} (${Array.isArray(item)?item.length:Object.keys(item).length})`),reportTree(item,depth+1));host.append(details);}return host;
  }
  function renderStrategy(data){
    const report=$('backtest-report');if(report){const replacement=node('div');replacement.id='backtest-report';replacement.append(reportTree(data.backtest||{}));report.replaceWith(replacement);}
    const original=$('model-original');if(original){const replacement=node('div');replacement.id='model-original';replacement.append(reportTree({model:data.model,market:data.market}));original.replaceWith(replacement);}
    const panel=$('strategy')?.querySelector('.panel');if(panel&&!panel.querySelector('.backtest-guide')){const guide=node('div',null,'backtest-guide');guide.innerHTML='<div><strong>1. Đọc hiệu suất</strong><p>So sánh X10 với VN-Index trên cùng thời kỳ.</p></div><div><strong>2. Kiểm tra rủi ro</strong><p>Ưu tiên Sharpe và sụt giảm lớn nhất, không chỉ CAGR.</p></div><div><strong>3. Đọc giới hạn</strong><p>Đối chiếu giả định, độ trễ và thiên lệch dữ liệu trước kết luận.</p></div>';panel.querySelector('#backtest-metrics')?.before(guide);}
  }

  window.addEventListener('x10:view',event=>{arrangeOverview();if(['portfolio','trading','alerts'].includes(event.detail?.view))renderGate(event.detail.view);});
  window.addEventListener('x10:identity',()=>{const view=location.hash.slice(1);if(['portfolio','trading','alerts'].includes(view))renderGate(view);});
  window.addEventListener('x10:discovery-catalog',event=>{catalog=new Map((event.detail||[]).map(item=>[item.ticker,item]));renderWatchlist();});
  window.addEventListener('x10:watchlist',event=>{watchlist=event.detail||[];renderWatchlist();});
  window.addEventListener('x10:liquidity-data',event=>renderDepth(event.detail||{}));
  window.addEventListener('x10:derivatives-data',event=>renderContracts(event.detail||[]));
  window.addEventListener('x10:derivatives-view',event=>renderContracts(event.detail?.all||[],event.detail));
  window.addEventListener('x10:strategy-data',event=>renderStrategy(event.detail||{}));
  arrangeOverview();
})();
