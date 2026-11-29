'use strict';
(() => {
  const $=id=>document.getElementById(id),form=$('alert-rule-form');
  if(!form)return;
  const labels={price_above:'Giá vượt ngưỡng',price_below:'Giá dưới ngưỡng',relative_spread_above:'Chênh lệch mua–bán vượt ngưỡng',obi_above:'OBI lớn hơn',obi_below:'OBI nhỏ hơn',basis_abs_pct_above:'Biên độ chênh lệch phái sinh vượt ngưỡng'};
  const isPercent=kind=>['relative_spread_above','basis_abs_pct_above'].includes(kind);
  const isObi=kind=>['obi_above','obi_below'].includes(kind);
  const number=(value,digits=2)=>Number(value).toLocaleString('vi-VN',{maximumFractionDigits:digits});
  const displayThreshold=rule=>isPercent(rule.kind)?`${number(rule.threshold*100,4)}%`:isObi(rule.kind)?number(rule.threshold,4):`${number(rule.threshold,0)} đồng`;
  const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;};
  const api=(path,body)=>window.X10App.request(path,body);
  let epoch=0,editing=null;
  const threshold=$('rule-threshold'),ticker=$('rule-ticker'),kind=$('rule-kind'),result=$('rule-result');
  const thresholdLabel=threshold.closest('label');
  // Keep the input itself, replacing only its label text for screen readers too.
  for(const child of [...thresholdLabel.childNodes])if(child.nodeType===Node.TEXT_NODE)child.remove();
  const unitLabel=node('span');threshold.before(unitLabel);
  const hint=node('p',null,'alert-input-hint');hint.id='rule-threshold-help';threshold.setAttribute('aria-describedby',hint.id);threshold.after(hint);
  const eligibility=node('div',null,'alert-eligibility');eligibility.id='rule-eligibility';eligibility.setAttribute('aria-live','polite');form.before(eligibility);
  const submit=form.querySelector('button[type="submit"],button:not([type])');
  const cancel=node('button','Hủy chỉnh sửa','subtle');cancel.type='button';cancel.hidden=true;submit.after(cancel);
  result.setAttribute('role','status');result.setAttribute('aria-live','polite');
  for(const option of kind.options)option.textContent=labels[option.value]||option.textContent;

  function message(text,error=false){result.textContent=text;result.classList.toggle('alert-form-error',error);}
  function updateUnits(){
    const type=kind.value;
    unitLabel.textContent=isPercent(type)?'Ngưỡng (%)':isObi(type)?'Ngưỡng OBI':'Ngưỡng giá (đồng/cổ phiếu)';
    threshold.min=isObi(type)?'-1':'0';threshold.step=isObi(type)?'0.01':isPercent(type)?'0.01':'1';
    if(isObi(type))threshold.max='1';else threshold.removeAttribute('max');
    threshold.placeholder=isPercent(type)?'Ví dụ: 1 = 1%':isObi(type)?'Ví dụ: 0,5':'Ví dụ: 50000';
    hint.textContent=isPercent(type)?'Nhập phần trăm trực tiếp: 1 nghĩa là 1%.':isObi(type)?'OBI từ −1 đến 1; mô tả mất cân bằng ba mức sổ lệnh, không phải xác suất giá tăng.':'Nhập giá theo đồng; ví dụ 50000 là 50.000 đồng/cổ phiếu.';
    eligibility.replaceChildren(node('span',type==='basis_abs_pct_above'?'Áp dụng trực tiếp cho mã hợp đồng VN30/VN100.':'Cảnh báo cổ phiếu chỉ hoạt động với mã trong danh sách theo dõi.'));
  }
  function resetEdit(){editing=null;ticker.disabled=false;kind.disabled=false;cancel.hidden=true;submit.textContent='Lưu điều kiện cảnh báo';}
  cancel.onclick=()=>{resetEdit();message('Đã hủy chỉnh sửa.');};
  kind.addEventListener('change',()=>{threshold.value='';updateUnits();message('');});
  ticker.addEventListener('input',()=>{eligibility.replaceChildren();message('');});

  async function checkWatchlist(symbol,type){
    if(type==='basis_abs_pct_above')return true;
    const list=await window.X10App.getWatchlist();
    if(list.includes(symbol))return true;
    const row=node('div',null,'alert-eligibility-missing');
    row.append(node('span',`${symbol} chưa có trong danh sách theo dõi. Thêm mã trước khi lưu.`));
    const add=node('button',`Theo dõi ${symbol}`,'subtle');add.type='button';
    add.onclick=async()=>{add.disabled=true;try{if(await window.X10App.watch(symbol)){eligibility.replaceChildren(node('span',`${symbol} đã được theo dõi. Bạn có thể lưu điều kiện.`));message('');}}finally{add.disabled=false;}};
    row.append(add);eligibility.replaceChildren(row);return false;
  }
  form.addEventListener('submit',async event=>{
    event.preventDefault();event.stopImmediatePropagation();
    const requestEpoch=epoch;
    try{
      window.X10App.requireUser();
      const symbol=(editing?.ticker||ticker.value).trim().toUpperCase(),type=editing?.kind||kind.value;
      if(!/^[A-Z0-9-]{1,24}$/.test(symbol))throw Error('Mã cổ phiếu hoặc hợp đồng không hợp lệ.');
      const entered=Number(threshold.value);
      if(!threshold.value.trim()||!Number.isFinite(entered))throw Error('Nhập ngưỡng hợp lệ trước khi lưu.');
      if(isObi(type)&&(entered < -1||entered > 1))throw Error('Ngưỡng OBI phải nằm trong [-1, 1].');
      if(!isObi(type)&&entered < 0)throw Error('Ngưỡng phải lớn hơn hoặc bằng 0.');
      if(!await checkWatchlist(symbol,type))return;
      if(requestEpoch!==epoch)return;
      submit.disabled=true;
      await api('/v1/web/alert-rule',{ticker:symbol,kind:type,threshold:isPercent(type)?entered/100:entered});
      if(requestEpoch!==epoch)return;
      resetEdit();message(`Đã lưu điều kiện ${symbol}: ${labels[type].toLowerCase()} ${isPercent(type)?`${number(entered,4)}%`:isObi(type)?number(entered,4):`${number(entered,0)} đồng`}.`);
      await window.X10App.refreshAlerts();
    }catch(error){if(error.name!=='AbortError')message(error.message,true);}
    finally{submit.disabled=false;}
  },true);

  function renderRules(rules){
    const wrap=$('alert-rules');wrap.classList.remove('table-wrap');wrap.classList.add('alert-rule-cards');
    const heading=wrap.previousElementSibling;if(heading?.tagName==='H3')heading.textContent='Điều kiện đã lưu';
    if(!rules?.length){wrap.replaceChildren(node('p','Chưa có điều kiện. Chọn mã, loại cảnh báo và ngưỡng để bắt đầu.','alert-rules-empty'));return;}
    wrap.replaceChildren(...rules.map(rule=>{
      const card=node('article',null,'alert-rule-card');
      const title=node('div',null,'alert-rule-title');title.append(node('strong',rule.ticker),node('span',!rule.watchlist_ready?'Chờ theo dõi mã':rule.enabled?'Đang bật':'Tạm dừng',`alert-rule-state ${rule.enabled&&rule.watchlist_ready?'is-enabled':''}`));
      const label=node('p',labels[rule.kind]||rule.kind);label.append(node('strong',displayThreshold(rule),'alert-rule-threshold'));
      const actions=node('div',null,'alert-rule-actions');
      const edit=node('button','Sửa ngưỡng','subtle');edit.type='button';edit.setAttribute('aria-label',`Sửa ngưỡng ${rule.ticker}`);
      edit.onclick=()=>{editing=rule;ticker.value=rule.ticker;kind.value=rule.kind;updateUnits();threshold.value=isPercent(rule.kind)?String(Number((rule.threshold*100).toPrecision(12))):String(rule.threshold);ticker.disabled=true;kind.disabled=true;cancel.hidden=false;submit.textContent='Lưu ngưỡng mới';threshold.focus();message(`Đang sửa ${rule.ticker}. Trạng thái bật/tạm dừng được giữ nguyên.`);};
      const toggle=node('button',rule.enabled?'Tạm dừng':'Bật lại','subtle');toggle.type='button';toggle.setAttribute('aria-label',`${rule.enabled?'Tạm dừng':'Bật lại'} ${rule.ticker}`);
      toggle.onclick=async()=>{try{toggle.disabled=true;if(!rule.enabled&&!await checkWatchlist(rule.ticker,rule.kind))return;await api('/v1/web/alert-rule/state',{ticker:rule.ticker,kind:rule.kind,enabled:!rule.enabled});await window.X10App.refreshAlerts();message(`${rule.ticker}: ${rule.enabled?'đã tạm dừng':'đã bật lại'} điều kiện.`);}catch(error){if(error.name!=='AbortError')message(error.message,true);}finally{toggle.disabled=false;}};
      const remove=node('button','Xóa','subtle alert-rule-delete');remove.type='button';remove.setAttribute('aria-label',`Xóa điều kiện ${rule.ticker}`);
      remove.onclick=async()=>{try{remove.disabled=true;await api('/v1/web/alert-rule/delete',{ticker:rule.ticker,kind:rule.kind});if(editing?.ticker===rule.ticker&&editing?.kind===rule.kind)resetEdit();await window.X10App.refreshAlerts();message(`Đã xóa điều kiện ${rule.ticker}. Lịch sử thông báo được giữ lại.`);}catch(error){if(error.name!=='AbortError')message(error.message,true);}finally{remove.disabled=false;}};
      actions.append(edit,toggle,remove);card.append(title,label,actions);return card;
    }));
  }
  window.X10Alerts={renderRules};
  window.addEventListener('x10:identity',()=>{epoch++;resetEdit();message('');eligibility.replaceChildren();$('alert-rules').replaceChildren();});
  window.addEventListener('x10:view',event=>{if(event.detail?.view!=='alerts')resetEdit();});
  updateUnits();
})();
