'use strict';
(() => {
  const $=id=>document.getElementById(id),section=$('ai');
  if(!section)return;
  const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;};
  const api=(path,body)=>window.X10App.request(path,body);
  const fmtDate=value=>value?new Date(value).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',dateStyle:'short',timeStyle:'short'}):'';
  const currentTicker=()=>String(window.X10App.ticker?.()||$('ticker')?.value||'').trim().toUpperCase();
  let generation=0,answerSeen=false,historyItems=[],selectedId=null;
  const composer=$('ai-form').closest('article');composer.classList.add('assistant-conversation');
  const context=node('div',null,'assistant-context');context.id='assistant-context';
  const contextMark=node('span','TRỢ LÝ AI X10','assistant-context-label'),contextTicker=node('strong',currentTicker()),contextText=node('span','X10 chuẩn bị dữ kiện · Gemini chỉ diễn giải · SSI cung cấp dữ liệu thị trường');context.append(contextMark,contextTicker,contextText);composer.prepend(context);
  const status=node('p','Câu hỏi chỉ được gửi khi bạn bấm “Gửi câu hỏi”.','assistant-status');status.id='assistant-request-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');$('ai-form').after(status);
  const answerHeader=node('div',null,'assistant-answer-header');answerHeader.id='assistant-answer-header';answerHeader.hidden=true;status.after(answerHeader);
  $('ai-answer').classList.add('assistant-answer');$('ai-sources').classList.add('assistant-sources');
  const grid=section.querySelector('.grid');grid.classList.add('assistant-grid');
  const oldAside=[...grid.children].find(n=>n!==composer);
  const history=node('article',null,'panel assistant-history');history.id='assistant-history';
  const historyHeading=node('div',null,'assistant-history-heading'),historyTitle=node('h2','Lịch sử nghiên cứu'),clear=node('button','Xóa lịch sử','subtle');clear.type='button';clear.id='assistant-clear-history';historyHeading.append(historyTitle,clear);
  const historyNote=node('p','Lưu riêng theo tài khoản, tối đa 50 câu trả lời gần nhất.','assistant-history-note'),historyList=node('div',null,'assistant-history-list');historyList.id='assistant-history-list';history.append(historyHeading,historyNote,historyList);grid.append(history);
  if(oldAside){oldAside.classList.add('assistant-responsibility');grid.after(oldAside);}
  const followups=node('div',null,'assistant-followups');followups.id='assistant-followups';followups.hidden=true;followups.append(node('span','Hỏi tiếp về mã đang chọn'));
  for(const label of ['Dữ liệu nào còn thiếu để đánh giá {ticker}?','Điều kiện nào khiến tín hiệu {ticker} thay đổi?','Nguồn nào hỗ trợ nhận định về {ticker}?']){
    const button=node('button',label.replaceAll('{ticker}',currentTicker()),'subtle');button.type='button';button.dataset.template=label;button.onclick=()=>{$('ai-question').value=label.replaceAll('{ticker}',currentTicker());$('ai-question').focus();status.textContent='Đã điền câu hỏi gợi ý. Bấm Gửi câu hỏi khi bạn muốn nghiên cứu tiếp.';};followups.append(button);
  }
  $('ai-sources').after(followups);

  function syncContext(){contextTicker.textContent=currentTicker();for(const b of followups.querySelectorAll('button'))b.textContent=b.dataset.template.replaceAll('{ticker}',currentTicker());}
  function clearAnswer(){answerHeader.hidden=true;answerHeader.replaceChildren();$('ai-answer').textContent='Chọn mã và đặt câu hỏi. AI chỉ diễn giải dữ kiện do hệ thống X10 cung cấp; dữ liệu thiếu sẽ được nêu rõ.';$('ai-sources').replaceChildren();followups.hidden=true;selectedId=null;}
  function renderSources(sources){
    const wrap=$('ai-sources');wrap.replaceChildren(node('h3','Nguồn được trích dẫn'));
    const safe=[];
    for(const [index,source] of (sources||[]).entries()){
      try{const url=new URL(source.url);if(!['http:','https:'].includes(url.protocol)||url.username||url.password)continue;const a=node('a',`[${source.id||index+1}] ${source.title||url.hostname}`);a.href=url.href;a.target='_blank';a.rel='noopener noreferrer';safe.push(a);}catch{}
    }
    if(safe.length)wrap.append(...safe);else wrap.append(node('p','Không dùng tin bên ngoài trong câu trả lời này; phần diễn giải chỉ dựa trên dữ liệu X10 hiện có.','assistant-source-empty'));
  }
  function renderAnswer(entry,{saved=false}={}){
    const grounding=entry.grounding||{};
    selectedId=entry.id??null;answerHeader.hidden=false;answerHeader.replaceChildren(node('span',`${entry.ticker||currentTicker()} · ${saved?'Câu trả lời AI đã lưu':'Câu trả lời AI mới'}${entry.created_at?' · '+fmtDate(entry.created_at):''}`,'assistant-answer-meta'),node('h3',entry.question||'Kết quả diễn giải của AI'));
    const provenance=node('div',null,'assistant-provenance');
    provenance.append(node('span',`AI diễn giải · ${grounding.ai_provider||'Gemini'}`,'assistant-provenance-chip is-ai'),node('span',`Dữ kiện · ${grounding.context_engine||'X10 Investment Lab'}`,'assistant-provenance-chip'),node('span',`Thị trường · ${grounding.market_source||'SSI'}`,'assistant-provenance-chip'));
    provenance.append(node('p',grounding.statement||'Dữ kiện và tín hiệu do X10 cung cấp; AI chỉ diễn giải và không thể thay đổi kết quả X10.'));
    const dates = [
      grounding.signal_date && `Tín hiệu X10: ${grounding.signal_date}`,
      grounding.price_date && `Phiên giá đóng cửa: ${grounding.price_date}`,
      grounding.live_as_of && `Giá SSI ghi nhận: ${fmtDate(grounding.live_as_of)}`,
    ].filter(Boolean);
    if(dates.length)provenance.append(node('small',dates.join(' · ')));
    else if(saved&&!entry.grounding)provenance.append(node('small','Bản lưu cũ chưa có thông tin đối chiếu thời điểm dữ liệu.'));
    answerHeader.append(provenance);
    const answer=$('ai-answer');answer.replaceChildren();
    // Preserve the provider's text; headings are taken only from text it supplied.
    for(const paragraph of String(entry.answer||'').split(/\n\s*\n/)){
      const lines=paragraph.split('\n'),first=lines[0].trim();
      if(lines.length>1&&first.length<100&&/^(?:\d+[.)]\s*)?(?:kết quả(?: định lượng)? x10|sức khỏe doanh nghiệp|xu hướng và dòng tiền|tín hiệu mô hình x10|ai diễn giải|mốc cần theo dõi|kết luận|tóm tắt|dữ kiện|dữ liệu|rủi ro|giới hạn|nguồn|điều kiện|cần theo dõi|nhận định)/i.test(first)){
        const evidence=/^(?:kết quả(?: định lượng)? x10|sức khỏe doanh nghiệp|xu hướng và dòng tiền|tín hiệu mô hình x10)/i.test(first);
        answer.append(node('h3',first,evidence?'assistant-evidence-title':''),node('p',lines.slice(1).join('\n'),evidence?'assistant-evidence-body':''));
      }else answer.append(node('p',paragraph));
    }
    renderSources(entry.sources);followups.hidden=false;
    for(const button of historyList.querySelectorAll('button[data-entry]'))button.classList.toggle('selected',Number(button.dataset.entry)===selectedId);
  }
  function renderHistory(){
    clear.disabled=!historyItems.length;
    if(!window.X10App.identity()){
      const login=node('button','Đăng nhập để lưu nghiên cứu','subtle');login.type='button';login.onclick=()=>{$('account').click();};historyList.replaceChildren(node('p','Câu hỏi và câu trả lời được lưu riêng cho từng tài khoản.','assistant-history-empty'),login);return;
    }
    if(!historyItems.length){historyList.replaceChildren(node('p','Chưa có câu trả lời đã lưu. Gửi câu hỏi đầu tiên để bắt đầu.','assistant-history-empty'));return;}
    historyList.replaceChildren(...historyItems.map(entry=>{const button=node('button',null,'assistant-history-entry');button.type='button';button.dataset.entry=entry.id;button.setAttribute('aria-label',`Xem lại nghiên cứu ${entry.ticker}: ${entry.question}`);button.append(node('span',entry.ticker,'assistant-history-symbol'),node('strong',entry.question),node('small',fmtDate(entry.created_at)));button.onclick=()=>{renderAnswer(entry,{saved:true});status.textContent='Đang xem câu trả lời đã lưu; không gọi lại AI. Mã nghiên cứu mới vẫn là '+currentTicker()+'.';};return button;}));
  }
  async function refreshHistory(){
    const turn=++generation;
    if(!window.X10App.identity()){historyItems=[];renderHistory();return;}
    try{const rows=await api('/v1/web/research-history');if(turn!==generation)return;historyItems=Array.isArray(rows)?rows:[];renderHistory();}
    catch(error){if(turn===generation&&error.name!=='AbortError'){historyList.replaceChildren(node('p','Chưa tải được lịch sử. Bạn có thể mở lại trang Trợ lý để thử lại.','assistant-history-empty'));clear.disabled=true;}}
  }
  clear.onclick=async()=>{
    if(!window.confirm('Xóa toàn bộ lịch sử nghiên cứu của tài khoản này? Các tài khoản khác không bị ảnh hưởng.'))return;
    const turn=++generation;clear.disabled=true;
    try{await api('/v1/web/research-history/clear',{confirm:'CLEAR'});if(turn!==generation)return;historyItems=[];renderHistory();clearAnswer();status.textContent='Đã xóa lịch sử nghiên cứu của tài khoản này.';}
    catch(error){if(turn===generation&&error.name!=='AbortError')status.textContent=error.message;}
  };
  $('ai-form').addEventListener('submit',()=>{answerSeen=false;if(window.X10App.identity()){syncContext();status.textContent='Đang đọc dữ liệu và chuẩn bị câu trả lời. Bạn có thể tiếp tục xem các màn hình khác.';}},true);
  new MutationObserver(()=>{if(!$('ask-ai').disabled&&!answerSeen&&status.textContent.startsWith('Đang đọc dữ liệu'))status.textContent='Yêu cầu chưa hoàn tất. Xem thông báo để biết nguyên nhân và thử lại khi sẵn sàng.';}).observe($('ask-ai'),{attributes:true,attributeFilter:['disabled']});
  window.addEventListener('x10:ai-answer',event=>{answerSeen=true;renderAnswer(event.detail||{});status.textContent='Đã nhận câu trả lời. Kiểm tra ngày dữ liệu, nguồn trích dẫn và các giới hạn trước khi sử dụng.';refreshHistory();});
  window.addEventListener('x10:view',event=>{if(event.detail?.view==='ai'){syncContext();refreshHistory();}});
  window.addEventListener('x10:identity',()=>{generation++;historyItems=[];clearAnswer();renderHistory();status.textContent='Lịch sử được lưu riêng theo tài khoản.';if(location.hash==='#ai')refreshHistory();});
  $('ticker')?.addEventListener('input',syncContext);syncContext();renderHistory();
})();
