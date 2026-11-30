'use strict';
(() => {
  const $=id=>document.getElementById(id);
  const safe=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const finite=value=>value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value));
  const number=(value,digits=0)=>finite(value)?Number(value).toLocaleString('vi-VN',{maximumFractionDigits:digits}):'—';
  const percent=value=>finite(value)?`${number(Number(value)*100,2)}%`:'—';
  const money=value=>finite(value)?`${number(value)} đ`:'—';
  const tone=value=>!finite(value)||Number(value)===0?'':Number(value)>0?'pw-up':'pw-down';
  const source=value=>window.X10VI?.tr(value)||String(value??'Chưa xác định');
  const colors=['#07877c','#2875b9','#8060b5','#c28a31','#337b8f','#bd5e72','#6e8b42','#7d8496'];
  let expiryTimer=null;
  function clearExpiry(){if(expiryTimer){clearInterval(expiryTimer);expiryTimer=null;}}
  const typed=(id,html)=>{const host=$(id);if(!host)return;host.classList.remove('empty','table-wrap','key-values');host.classList.add('pw-content');host.innerHTML=html;};
  const metric=(label,value,detail='',extra='')=>`<div class="pw-stat ${extra}"><span>${safe(label)}</span><strong>${safe(value)}</strong>${detail?`<small>${safe(detail)}</small>`:''}</div>`;
  const note=text=>`<p class="pw-note">${safe(text)}</p>`;
  const fact=(label,value)=>`<div class="pw-fact"><span>${safe(label)}</span><strong>${safe(value)}</strong></div>`;

  function allocation(r){
    const positions=Object.entries(r.weights||{}).filter(([,v])=>finite(v)&&Number(v)>0).sort((a,b)=>b[1]-a[1]);
    const cash=finite(r.cash_weight)?Number(r.cash_weight):null;
    const parts=[...positions.map(([label,value],i)=>({label,value:Number(value),color:colors[i%colors.length]})),...(cash===null?[]:[{label:'Tiền mặt',value:cash,color:'#a7b6c5'}])];
    const bar=parts.length?`<div class="pw-allocation-bar" role="img" aria-label="${safe(parts.map(x=>`${x.label}: ${percent(x.value)}`).join('; '))}">${parts.map(x=>`<span style="width:${Math.max(0,Math.min(100,x.value*100))}%;background:${x.color}" title="${safe(`${x.label}: ${percent(x.value)}`)}"></span>`).join('')}</div>`:'';
    const legend=parts.map(x=>`<div class="pw-allocation-row"><span><i style="background:${x.color}"></i>${safe(x.label)}</span><strong>${percent(x.value)}</strong></div>`).join('');
    const sectors=Object.entries(r.sector_weights||{}).filter(([,v])=>finite(v)&&Number(v)>0).sort((a,b)=>b[1]-a[1]);
    typed('allocation',`<div class="pw-allocation-heading"><h3>Phân bổ tài sản</h3><span>Tỷ trọng trên tổng tài sản</span></div>${bar}<div class="pw-allocation-legend">${legend||note('Chưa có dữ liệu phân bổ. Tạo vị thế mô phỏng để bắt đầu theo dõi.')}</div>${sectors.length?`<details class="pw-sectors"><summary>Phân bổ ${sectors.length} nhóm ngành</summary>${sectors.map(([label,value])=>`<div class="pw-sector-row"><div><span>${safe(label)}</span><strong>${percent(value)}</strong></div><span class="pw-sector-track"><i style="width:${Math.max(0,Math.min(100,Number(value)*100))}%"></i></span></div>`).join('')}</details>`:''}`);
  }

  function renderRisk(r){
    allocation(r);
    const enough=finite(r.historical_var),allCash=Object.keys(r.weights||{}).length===0;
    typed('risk-summary',`<div class="pw-risk-heading"><h3>Rủi ro một phiên</h3><span class="pw-status ${enough?'':'pw-status-wait'}">${enough?(allCash?'Danh mục tiền mặt':'Đủ dữ liệu lịch sử'):'Chưa đủ lịch sử'}</span></div><div class="pw-risk-grid">${metric('VaR lịch sử 95%',money(r.historical_var),'Không phải mức lỗ tối đa')}${metric('CVaR 95%',money(r.expected_shortfall_95),'Lỗ bình quân trong đuôi 5%')}${metric('Biến động quy đổi năm',percent(r.annualized_volatility))}${metric('Tỷ trọng lớn nhất',percent(r.largest_weight))}</div><div class="pw-risk-footer">${fact('Phiên quan sát',`${number(r.observations)} / ${number(r.required_observations)}`)}${fact('Mức tập trung HHI',number(r.concentration_hhi,4))}</div>${note(allCash?'Chưa có vị thế cổ phiếu. Rủi ro tính trên tiền mặt; không thể suy ra chất lượng lựa chọn cổ phiếu.':enough?'Ước lượng từ lợi suất lịch sử đã căn phiên; không dự báo chắc chắn mức lỗ tương lai.':'Cần đủ các phiên lợi suất chung để ước lượng. Dữ liệu thiếu không được gán bằng 0.')}`);
    const matrix=r.correlation||{},symbols=Object.keys(matrix);
    typed('correlation',symbols.length>1?`<h3>Tương quan lợi suất</h3><div class="pw-matrix-wrap"><table class="pw-matrix"><thead><tr><th scope="col">Mã</th>${symbols.map(t=>`<th scope="col">${safe(t)}</th>`).join('')}</tr></thead><tbody>${symbols.map(a=>`<tr><th scope="row">${safe(a)}</th>${symbols.map(b=>{const v=matrix[a]?.[b],alpha=finite(v)?Math.abs(Number(v))*.21:0;return `<td style="background:${Number(v)<0?`rgba(199,68,100,${alpha})`:`rgba(8,119,110,${alpha})`}">${number(v,2)}</td>`;}).join('')}</tr>`).join('')}</tbody></table></div>${note('Gần +1: thường biến động cùng chiều; gần −1: thường ngược chiều. Tương quan quá khứ có thể thay đổi.')}`:note(symbols.length?'Thêm mã thứ hai vào danh mục mô phỏng để đối chiếu tương quan.':'Chưa có dữ liệu tương quan cho danh mục.'));
    const liquidity=r.liquidity||[];
    typed('liquidity-risk',liquidity.length?`<h3>Thời gian thoát vị thế giả định</h3><div class="pw-liquidity-list">${liquidity.map(x=>`<div>${fact(x.ticker,!finite(x.days_at_10pct_adv)?'Thiếu GTGD bình quân':Number(x.days_at_10pct_adv)>0&&Number(x.days_at_10pct_adv)<.1?'< 0,1 phiên':`${number(x.days_at_10pct_adv,1)} phiên`)}</div>`).join('')}</div>${note('Giả định bán tối đa 10% giá trị giao dịch bình quân mỗi phiên, không bảo đảm khớp thực tế.')}`:note('Chưa có vị thế để đánh giá rủi ro thanh khoản.'));
  }

  function updateSteps(step){
    document.querySelectorAll('.pw-trade-steps li').forEach((li,index)=>{
      li.classList.toggle('is-current',index===step);li.classList.toggle('is-complete',index<step);
      if(index===step)li.setAttribute('aria-current','step');else li.removeAttribute('aria-current');
    });
  }
  function invalidate(){
    clearExpiry();
    typed('pretrade-result',`<div class="pw-recheck"><strong>Kiểm tra lại lệnh đang nhập</strong><p>Thông tin lệnh đã thay đổi. Kết quả trước không còn hiệu lực; bấm Kiểm tra trước giao dịch để tiếp tục.</p></div>`);
    typed('order-result','');
    updateSteps(0);
  }
  function renderPretrade(e){
    clearExpiry();
    const side=e.side==='SELL'?'BÁN':'MUA',ticker=e.portfolio_impact?.ticker||$('order-ticker')?.value||'';
    const impact=e.portfolio_impact||{},fills=Array.isArray(e.fills)?e.fills:[],ok=Boolean(e.ticket)&&e.status==='OK'&&e.cash_sufficient!==false;
    typed('pretrade-result',`<div class="pw-estimate-heading"><div><span class="pw-eyebrow">ƯỚC TÍNH THEO SỔ LỆNH</span><h3>${side} ${safe(ticker)}</h3></div><span class="pw-status ${ok?'':'pw-status-wait'}">${ok?'Đã kiểm tra thanh khoản':safe(source(e.status))}</span></div><div class="pw-estimate-grid">${metric('Giá bình quân ước tính',money(e.estimated_price))}${metric('Khối lượng đáp ứng',`${number(e.filled_quantity)} CP`,`${number(e.unfilled_quantity)} CP chưa đáp ứng`)}${metric('Giá trị trước phí',money(e.gross))}${metric('Phí ước tính',money(e.fee))}</div><div class="pw-estimate-total">${fact('Tác động tiền mặt',money(e.cash_effect))}${fact('Trượt giá so với giá giữa',percent(e.slippage_vs_midpoint))}</div>${fills.length?`<details class="pw-fill-detail"><summary>Phân bổ tại ${fills.length} mức giá</summary><table><thead><tr><th scope="col">Giá</th><th scope="col">Số lượng</th><th scope="col">Giá trị</th></tr></thead><tbody>${fills.map(x=>`<tr><td>${money(x.price)}</td><td>${number(x.quantity)} CP</td><td>${money(Number(x.price)*Number(x.quantity))}</td></tr>`).join('')}</tbody></table></details>`:''}${finite(impact.after_weight)?`<div class="pw-impact"><h4>Danh mục sau giao dịch giả định</h4>${fact('Tỷ trọng mã',`${percent(impact.before_weight)} → ${percent(impact.after_weight)}`)}${fact('Tiền mặt còn lại',money(impact.after_cash))}${fact('Số cổ phiếu',`${number(impact.position_quantity_before)} → ${number(impact.position_quantity_after)}`)}${(impact.warnings||[]).map(w=>`<p class="pw-inline-warning">${safe(source(w))}</p>`).join('')}</div>`:''}${note(e.execution_note||'Ước tính chỉ dựa trên ba mức giá hiển thị; không bảo đảm giá khớp mô phỏng. Giá ghi sổ được xác nhận riêng ở kết quả lệnh.')}${!ok?note(e.cash_sufficient===false?'Tiền mặt không đủ cho giao dịch dự tính. Điều chỉnh vốn rồi kiểm tra lại.':'Chưa đủ điều kiện xác nhận. Kiểm tra vốn, khối lượng, độ sâu và số cổ phiếu đang giữ.'):note('Kiểm tra có hiệu lực tối đa 30 giây; thay đầu vào sẽ cần kiểm tra lại.')}`);
    updateSteps(ok?1:0);
    if(ok){
      const expiry=document.createElement('p');expiry.id='pw-ticket-expiry';expiry.className='pw-ticket-expiry';expiry.setAttribute('role','timer');$('pretrade-result').append(expiry);
      const deadline=Date.now()+30000;
      const tick=()=>{
        const remaining=Math.max(0,Math.ceil((deadline-Date.now())/1000));
        if(remaining){expiry.textContent=`Kết quả kiểm tra còn hiệu lực ${remaining} giây.`;return;}
        clearExpiry();expiry.classList.add('pw-expired');expiry.textContent='Kết quả kiểm tra đã hết hiệu lực. Bấm Kiểm tra trước giao dịch để cập nhật lại.';
        const button=$('place-order');if(button)button.disabled=true;
        updateSteps(0);
      };
      tick();expiryTimer=setInterval(tick,1000);
    }
  }
  function renderOrder(result){
    clearExpiry();
    typed('order-result',`<div class="pw-order-receipt"><span class="pw-eyebrow">ĐÃ GHI SỔ MÔ PHỎNG</span><h3>${result.side==='SELL'?'BÁN':'MUA'} ${safe(result.ticker)} · ${number(result.quantity)} CP</h3>${fact('Giá khớp ghi sổ',money(result.price))}${fact('Phí giao dịch',money(result.fee))}${fact('Giá trị trước phí',money(result.gross_amount))}${fact('Ngày giá khớp',result.market_date||'—')}${fact('Nguồn giá',source(result.price_source))}${note('Lệnh này đã hoàn tất. Xem lịch sử bên dưới hoặc mở Sức khỏe danh mục để xem vị thế mới.')}</div>`);
    updateSteps(2);
  }
  function renderStress(data){
    typed('stress-result',`<div class="pw-stress-output"><span>Tác động theo kịch bản đã chọn</span><strong class="${tone(data.pnl)}">${money(data.pnl)}</strong><div class="pw-stress-shocks">${Object.entries(data.shocks||{}).map(([t,v])=>`<span>${safe(t)} ${percent(v)}</span>`).join('')}</div>${note('Mức thay đổi tài sản giả định trên các vị thế đang giữ; không phải dự báo xác suất.')}</div>`);
  }

  const trading=$('trading');
  if(trading){
    const steps=document.createElement('ol');steps.className='pw-trade-steps';steps.setAttribute('aria-label','Các bước giao dịch mô phỏng');steps.innerHTML='<li aria-current="step"><span>1</span><div><strong>Nhập lệnh</strong><small>Mã, chiều và số lượng</small></div></li><li><span>2</span><div><strong>Kiểm tra</strong><small>Thanh khoản, vốn và phí</small></div></li><li><span>3</span><div><strong>Xác nhận</strong><small>Ghi vào sổ mô phỏng</small></div></li>';trading.querySelector('.grid')?.before(steps);updateSteps(0);
    for(const id of ['order-ticker','order-side','order-capital','order-quantity'])for(const event of ['input','change'])$(id)?.addEventListener(event,invalidate);
    $('pretrade-form')?.addEventListener('submit',()=>{typed('pretrade-result',note('Kết quả mới sẽ xuất hiện sau khi kiểm tra thành công.'));typed('order-result','');updateSteps(0);},true);
    $('order-form')?.addEventListener('submit',()=>{const button=$('place-order');if(button&&!button.disabled)updateSteps(2);},true);
    $('positions')?.addEventListener('click',event=>{if(event.target.closest('button')?.textContent.includes('Chuẩn bị bán'))invalidate();},true);
  }

  function buildUnifiedPortfolio(){
    const portfolio=$('portfolio');
    if(!portfolio||!trading||portfolio.dataset.unified==='1')return;
    portfolio.dataset.unified='1';portfolio.classList.add('pw-unified-workspace');

    const metricsHost=$('portfolio-metrics'),warningHost=$('risk-warnings'),positionsPanel=$('positions')?.closest('article');
    const portfolioGrid=[...portfolio.children].find(el=>el.classList?.contains('grid'));
    const riskPanel=$('correlation')?.closest('article');
    const tradeSteps=trading.querySelector('.pw-trade-steps');
    const tradeGrid=[...trading.children].find(el=>el.classList?.contains('grid'));
    const historyPanel=$('trades')?.closest('article');

    const intro=document.createElement('div');intro.className='pw-unified-intro';intro.innerHTML='<div><span class="pw-eyebrow">KHÔNG GỬI LỆNH THẬT</span><h2>Danh mục mô phỏng</h2><p>Theo dõi tài sản, kiểm tra lệnh, đánh giá rủi ro và xem lịch sử trong một không gian thống nhất.</p></div><span class="pw-paper-badge">MÔ PHỎNG</span>';
    const tabs=document.createElement('div');tabs.className='pw-unified-tabs';tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','Nội dung danh mục mô phỏng');
    const definitions=[['overview','Tổng quan'],['trade','Giao dịch'],['risk','Rủi ro'],['history','Lịch sử']];
    const panels={};
    for(const [key,label] of definitions){
      const button=document.createElement('button');button.type='button';button.dataset.portfolioTab=key;button.setAttribute('role','tab');button.setAttribute('aria-controls',`pw-unified-${key}`);button.textContent=label;tabs.append(button);
      const panel=document.createElement('div');panel.id=`pw-unified-${key}`;panel.className='pw-unified-panel';panel.setAttribute('role','tabpanel');panels[key]=panel;
    }
    for(const node of [metricsHost,warningHost,positionsPanel])if(node)panels.overview.append(node);
    for(const node of [tradeSteps,tradeGrid])if(node)panels.trade.append(node);
    for(const node of [portfolioGrid,riskPanel])if(node)panels.risk.append(node);
    if(historyPanel)panels.history.append(historyPanel);
    portfolio.replaceChildren(intro,tabs,...definitions.map(([key])=>panels[key]));

    let active='overview';
    const select=key=>{
      active=panels[key]?key:'overview';
      for(const [name,panel] of Object.entries(panels))panel.hidden=name!==active;
      for(const button of tabs.querySelectorAll('button')){const chosen=button.dataset.portfolioTab===active;button.classList.toggle('selected',chosen);button.setAttribute('aria-selected',String(chosen));button.tabIndex=chosen?0:-1;}
    };
    tabs.addEventListener('click',event=>{const button=event.target.closest('button[data-portfolio-tab]');if(button)select(button.dataset.portfolioTab);});
    tabs.addEventListener('keydown',event=>{const buttons=[...tabs.querySelectorAll('button')],index=buttons.indexOf(event.target);if(index<0||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const next=event.key==='Home'?0:event.key==='End'?buttons.length-1:(index+(event.key==='ArrowRight'?1:-1)+buttons.length)%buttons.length;select(buttons[next].dataset.portfolioTab);buttons[next].focus();});
    select('overview');
    window.X10PortfolioTabs={select,current:()=>active};

    document.querySelectorAll('a[href="#trading"]').forEach(link=>link.remove());
    document.querySelectorAll('[data-go="trading"]').forEach(button=>{button.dataset.go='portfolio';button.addEventListener('click',()=>select('trade'));});
    const redirectTrading=()=>{if(location.hash==='#trading'){select('trade');location.replace('#portfolio');}};
    window.addEventListener('hashchange',redirectTrading);
    redirectTrading();
  }
  buildUnifiedPortfolio();
  window.addEventListener('x10:risk-data',event=>renderRisk(event.detail));
  window.addEventListener('x10:pretrade-data',event=>renderPretrade(event.detail));
  window.addEventListener('x10:pretrade-invalidated',invalidate);
  window.addEventListener('x10:order-data',event=>renderOrder(event.detail));
  window.addEventListener('x10:stress-data',event=>renderStress(event.detail));
  // Stateless helpers are exposed for isolated UI checks; no account data is retained.
  window.X10PortfolioUI={number,percent,money,renderRisk,renderPretrade,renderOrder,renderStress,invalidate};
})();
