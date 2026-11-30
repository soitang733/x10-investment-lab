'use strict';
(() => {
  const $=id=>document.getElementById(id),V=window.X10VI;
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const n=(v,d=0)=>v==null||!Number.isFinite(Number(v))?'—':Number(v).toLocaleString('vi-VN',{maximumFractionDigits:d});
  const pct=v=>v==null?'—':`${v>0?'+':''}${n(v*100,2)}%`;
  const money=v=>v==null?'—':Math.abs(v)>=1e12?`${n(v/1e12,2)} nghìn tỷ`:Math.abs(v)>=1e9?`${n(v/1e9,2)} tỷ`:Math.abs(v)>=1e6?`${n(v/1e6,1)} triệu`:n(v);
  const tone=v=>v==null?'muted':v>0?'positive':v<0?'negative':'flat';
  const date=v=>v?V.tr(String(v).slice(0,10)):'Chưa có phiên';
  const el=(tag,cls,html='')=>{const node=document.createElement(tag);node.className=cls;node.innerHTML=html;return node;};
  const get=async path=>{const r=await fetch(path,{credentials:'same-origin',signal:AbortSignal.timeout(15000)});if(!r.ok)throw Error('Chưa tải được dữ liệu. Vui lòng thử lại.');return (await r.json()).data;};
  let discovery=null,discoveryRequest=null,market=null,marketLive=Boolean(window.X10MarketStatus?.market_live),activeView=location.hash.slice(1)||'overview',activeMoverKind='trading_value';
  const charts=new Map(),selected=new Set(),watching=new Set(),filters={q:'',board:'',sector:'',sort:'trading_value',direction:-1,ready:false,page:0,minScore:0,minValue:0,thesis:'',scoreBand:'',maxPe:null,maxPb:null,minRoe:null,minCap:null,minVolRatio:null,onlyBreakout20:false,onlyForeignBuy:false};
  const pageSize=20;
  let comparisonGeneration=0,comparisonRows=null,comparisonSessions=253;
  const requestDiscovery=()=>discoveryRequest||(discoveryRequest=get('/v1/web/discover').then(d=>{discovery=d;window.dispatchEvent(new CustomEvent('x10:discovery-catalog',{detail:d.items||[]}));return d;}).catch(e=>{discoveryRequest=null;throw e;}));
  const spark=values=>{
    const pts=values.map(v=>Number(v.close)).filter(Number.isFinite);if(pts.length<2)return '<span class="muted">Chưa đủ phiên</span>';
    const low=Math.min(...pts),span=Math.max(...pts)-low||1,points=pts.map((v,i)=>`${2+i/(pts.length-1)*98},${28-(v-low)/span*24}`).join(' ');
    return `<svg class="spark ${tone(pts.at(-1)-pts[0])}" viewBox="0 0 104 32" role="img" aria-label="Diễn biến ${pts.length} phiên thực tế"><polyline points="${points}" fill="none" stroke="currentColor" stroke-width="1.7"/></svg>`;
  };
  function destroy(id){const entry=charts.get(id);if(entry){if(entry.detach)entry.detach();entry.observer.disconnect();entry.chart.remove();charts.delete(id);}}
  const calcSMA=(bars,period)=>{const out=[];let sum=0;for(let i=0;i<bars.length;i++){sum+=Number(bars[i].close);if(i>=period)sum-=Number(bars[i-period].close);if(i>=period-1)out.push({time:bars[i].time,value:sum/period});}return out;};
  const calcEMA=(bars,period)=>{const out=[],k=2/(period+1);let ema=null;for(let i=0;i<bars.length;i++){const c=Number(bars[i].close);ema=ema===null?c:c*k+ema*(1-k);if(i>=period-1)out.push({time:bars[i].time,value:ema});}return out;};
  function fmtBarTime(t,withDate=false){
    if(typeof t==='number'){
      const d=new Date(t*1000);
      return withDate?d.toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',hour:'2-digit',minute:'2-digit',day:'2-digit',month:'2-digit'}):d.toLocaleTimeString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',hour:'2-digit',minute:'2-digit'});
    }
    const s=String(t||'');
    return /^\d{4}-\d{2}-\d{2}$/.test(s)?s.split('-').reverse().join('/'):s;
  }
  function draw(id,series,{candles=false,rangeSessions=null,digits=2,indicators={},intervalSec=null}={}){
    destroy(id);const host=$(id);host.replaceChildren();
    const valid=series.filter(s=>s.data.length>0);if(!valid.length){host.append(el('p','empty','Chưa có đủ nến trong khung đang chọn. Bạn có thể xem nến ngày.'));return;}
    const isLight=document.body.classList.contains('light');
    const isNumeric=typeof valid[0].data[0].time==='number';
    const lib=window.LightweightCharts,chart=lib.createChart(host,{
      width:host.clientWidth,height:host.clientHeight,
      layout:{background:{type:'solid',color:'transparent'},textColor:isLight?'#526071':'#94a3b8'},
      grid:{vertLines:{color:isLight?'rgba(15,23,42,.05)':'rgba(148,163,184,.08)'},horzLines:{color:isLight?'rgba(15,23,42,.05)':'rgba(148,163,184,.08)'}},
      localization:{timeFormatter:t=>fmtBarTime(t,true)},
      timeScale:{timeVisible:isNumeric,secondsVisible:false,borderVisible:false,tickMarkFormatter:t=>fmtBarTime(t,false)},
      rightPriceScale:{borderVisible:false},
      crosshair:{mode:0},
    });
    const tooltipItems=[];
    let mainSeries=null,volSeries=null,lastBar=null,lastCumVol=null,prevClose=null;
    const baseData=valid[0].data.map(b=>({...b}));
    for(const [i,item] of valid.entries()){
      const line=chart.addSeries(candles?lib.CandlestickSeries:valid.length===1?lib.AreaSeries:lib.LineSeries,candles?{upColor:'#20c997',downColor:'#f46b7a',borderVisible:false,wickUpColor:'#20c997',wickDownColor:'#f46b7a',priceFormat:{type:'price',precision:digits,minMove:1/(10**digits)}}:{color:['#4263eb','#00897b','#c17d10','#c6497a','#6b7c90'][i],lineColor:'#08776e',topColor:'rgba(8,119,110,0.26)',bottomColor:'rgba(8,119,110,0.02)',lineWidth:2,priceLineVisible:false,lastValueVisible:valid.length===1,title:item.name});
      line.setData(item.data);
      if(i===0){mainSeries=line;lastBar=baseData.at(-1)?{...baseData.at(-1)}:null;prevClose=baseData.length>=2?baseData.at(-2).close:null;}
      tooltipItems.push({series:line,label:item.name,format:valid.length>1?(v=>`${v>0?'+':''}${n(v,2)}%`):(v=>n(v,digits))});
      if(candles){
        const volume=chart.addSeries(lib.HistogramSeries,{priceScaleId:'volume',priceFormat:{type:'volume'},lastValueVisible:false,priceLineVisible:false});
        volume.setData(item.data.filter(b=>Number.isFinite(b.volume)).map(b=>({time:b.time,value:b.volume,color:b.close>=b.open?'#20c99766':'#f46b7a66'})));
        volume.priceScale().applyOptions({scaleMargins:{top:.82,bottom:0}});
        chart.priceScale('right').applyOptions({scaleMargins:{top:.06,bottom:.22}});
        if(i===0)volSeries=volume;
        const maDefs=[['ma20','#f59e0b',calcSMA(item.data,20)],['ma50','#6366f1',calcSMA(item.data,50)],['ema20','#06b6d4',calcEMA(item.data,20)]];
        for(const [k,color,pts] of maDefs){
          if(indicators?.[k]&&pts.length>=2){
            const s=chart.addSeries(lib.LineSeries,{color,lineWidth:1.6,priceLineVisible:false,lastValueVisible:false});
            s.setData(pts);
          }
        }
      }
    }
    let hud=null;
    const renderHud=(bar)=>{
      if(!hud||!bar)return;
      const o=bar.open??bar.value??bar.close,h=bar.high??bar.close,l=bar.low??bar.close,c=bar.close??bar.value;
      const up=c>=o,chg=o?((c-o)/o):null;
      hud.innerHTML=`<b>${esc(valid[0].name)}</b><span class="tv-hud-o">O <i>${n(o,digits)}</i></span><span class="tv-hud-h">H <i>${n(h,digits)}</i></span><span class="tv-hud-l">L <i>${n(l,digits)}</i></span><span class="tv-hud-c ${up?'positive':'negative'}">C <i>${n(c,digits)}</i>${chg!=null?` (${pct(chg)})`:''}</span>${bar.volume!=null?`<span class="tv-hud-v">KL <i>${money(bar.volume)}</i></span>`:''}`;
    };
    if(candles&&baseData.length){
      host.style.position='relative';
      hud=el('div','tv-ohlc-hud');
      host.append(hud);
      renderHud(lastBar);
      const barMap=new Map(baseData.map(b=>[String(b.time),b]));
      chart.subscribeCrosshairMove(param=>{
        if(!param?.time){renderHud(lastBar);return;}
        const b=barMap.get(String(param.time));
        renderHud(b||lastBar);
      });
    }
    const barCount=valid[0].data.length;
    const setRange=sessions=>{if(!sessions||sessions==='all'||sessions>=barCount){chart.timeScale().fitContent();}else{chart.timeScale().setVisibleLogicalRange({from:Math.max(0,barCount-sessions),to:barCount+1});}};
    setRange(rangeSessions);
    const detach=window.X10ChartTooltip?.attach?.(chart,host,tooltipItems,{digits});
    const observer=new ResizeObserver(()=>{if(host.clientWidth)chart.applyOptions({width:host.clientWidth,height:host.clientHeight});});observer.observe(host);
    const updateLiveTick=(price,cumVol,asOf)=>{
      if(!mainSeries||!lastBar||price==null||!Number.isFinite(Number(price))||Number(price)<=0||!asOf)return;
      const px=Number(price);
      let barTime=null;
      if(typeof lastBar.time==='number'&&intervalSec){
        const sec=Math.floor(Date.parse(asOf)/1000);
        if(!Number.isFinite(sec))return;
        barTime=sec-(sec%intervalSec);
        if(barTime<lastBar.time)return;
      }else if(typeof lastBar.time==='string'){
        barTime=String(asOf).slice(0,10);
        if(barTime<lastBar.time)return;
      }else return;
      const cVol=Number(cumVol);
      const vDelta=Number.isFinite(cVol)&&lastCumVol!=null&&barTime===lastBar.time?Math.max(0,cVol-lastCumVol):0;
      if(Number.isFinite(cVol))lastCumVol=cVol;
      if(barTime===lastBar.time){
        lastBar={...lastBar,high:Math.max(lastBar.high??px,px),low:Math.min(lastBar.low??px,px),close:px,volume:Number.isFinite(lastBar.volume)?lastBar.volume+vDelta:lastBar.volume};
      }else{
        lastBar={time:barTime,open:px,high:px,low:px,close:px,volume:vDelta};
      }
      mainSeries.update(candles?{time:lastBar.time,open:lastBar.open,high:lastBar.high,low:lastBar.low,close:lastBar.close}:{time:lastBar.time,value:lastBar.close});
      if(volSeries&&candles&&Number.isFinite(lastBar.volume)){
        volSeries.update({time:lastBar.time,value:lastBar.volume,color:lastBar.close>=lastBar.open?'#20c99766':'#f46b7a66'});
      }
      renderHud(lastBar);
    };
    charts.set(id,{chart,observer,setRange,detach,updateLiveTick});
  }
  const header=(eyebrow,title,description)=>`<div class="section-heading"><div><span class="section-kicker">${eyebrow}</span><h2>${title}</h2><p>${description}</p></div></div>`;
  const home=el('div','product-home',`<div id="index-ribbon" class="index-ribbon"><div class="skeleton">Đang đọc thị trường…</div></div><div class="market-hero"><article class="panel hero-panel"><div class="panel-heading"><div><span class="section-kicker">TOÀN CẢNH THỊ TRƯỜNG</span><h2 id="hero-name">VN-Index</h2></div><div class="segment" id="hero-symbols"><button data-index="VNINDEX" class="selected">VN-Index</button><button data-index="VN30">VN30</button><button data-index="VN100">VN100</button><button data-index="HNXINDEX">HNX</button><button data-index="HNX30">HNX30</button><button data-index="HNXUPCOMINDEX">UPCoM</button></div></div><div class="hero-quote"><strong id="hero-price">—</strong><span id="hero-change"></span><span class="muted" id="hero-date"></span></div><div id="market-hero-chart" class="market-hero-chart" aria-label="Biểu đồ chỉ số thị trường"></div><div class="chart-bottom"><div class="segment" id="hero-range"><button data-range="21">1 tháng</button><button data-range="63" class="selected">3 tháng</button><button data-range="126">6 tháng</button><button data-range="252">1 năm</button><button data-range="all">Tất cả</button></div><span class="muted" id="hero-source">SSI Realtime · TradingView Chart</span></div></article><aside class="hero-aside"><article class="panel mover-panel"><div class="panel-heading"><h2>Điểm nhấn phiên</h2><span class="pill">Giá cuối phiên</span></div><div class="segment mover-tabs"><button data-mover="trading_value" class="selected">Sôi động</button><button data-mover="change_pct">Tăng mạnh</button><button data-mover="losers">Giảm mạnh</button></div><div id="market-movers" class="movers"></div></article><article class="panel breadth-panel"><h2>Độ rộng thị trường</h2><div id="product-breadth"></div><p class="muted" id="breadth-coverage"></p></article></aside></div><div class="market-discovery-shortcut"><div><span class="section-kicker">TỪ THỊ TRƯỜNG ĐẾN CƠ HỘI</span><h2>Tìm mã theo cách của bạn</h2></div><button id="open-discovery" class="primary-button">Mở bộ lọc cổ phiếu <span aria-hidden="true">↗</span></button></div><article class="panel"><div class="panel-heading"><h2>Nhóm ngành trong phiên</h2><span class="muted">Bình quân đều các mã có quan sát cùng phiên</span></div><div id="sector-map" class="sector-map"></div></article>`);
  $('overview').prepend(home);
  // Group working chart controls above the plot, keeping provenance below it.
  const heroHeading=home.querySelector('.hero-panel .panel-heading');
  heroHeading.classList.add('hero-heading');heroHeading.append(home.querySelector('.hero-quote'));
  const heroToolbar=el('div','hero-toolbar');
  heroToolbar.append($('hero-symbols'),$('hero-range'));$('market-hero-chart').before(heroToolbar);
  heroHeading.append($('hero-date'));
  $('overview-metrics').hidden=true;
  const oldMarket=$('market-table').closest('.grid');oldMarket.classList.add('legacy-market-grid');
  const watchPanel=$('watchlist').closest('article');watchPanel.classList.add('product-watchlist');
  const watchFold=el('details','panel watch-fold','<summary>Danh sách theo dõi của bạn</summary>');watchFold.open=true;watchFold.append(watchPanel);home.append(watchFold);
  const pipeline=$('pipeline-health');pipeline.hidden=true;
  const catalog=el('article','panel discovery-panel',`${header('BỘ LỌC X10','Bộ lọc cổ phiếu','Bảng giá cuối phiên, biến động và tín hiệu trong cùng một nơi.')}<div class="discovery-toolbar"><label class="search-filter"><span>Tìm cổ phiếu</span><input id="discover-search" type="search" placeholder="Mã hoặc tên doanh nghiệp…" autocomplete="off"></label><label><span>Sàn</span><select id="discover-board"><option value="">Tất cả sàn</option><option>HOSE</option><option>HNX</option><option>UPCOM</option></select></label><label><span>Ngành</span><select id="discover-sector"><option value="">Tất cả ngành</option></select></label><label class="ready-filter"><input id="discover-ready" type="checkbox"> Đủ dữ liệu FA</label><button id="clear-discovery" class="subtle">Xóa bộ lọc</button></div><div class="discovery-presets"><button data-sort="trading_value" class="selected">Thanh khoản</button><button data-sort="change_pct">Tăng mạnh</button><button data-sort="unified_score">Điểm X10</button><button data-sort="r_6m">Hiệu suất 6 tháng</button><span id="discover-count" class="muted"></span></div><div id="discover-table" class="table-wrap"><p class="empty">Đang tải danh sách cổ phiếu…</p></div><div class="table-footer"><span id="discover-source" class="muted"></span><div class="inline"><button id="discover-prev" class="subtle">Trước</button><span id="discover-page"></span><button id="discover-next" class="subtle">Tiếp</button></div></div><div id="compare-tray" class="compare-tray" hidden><span id="compare-selection"></span><button id="compare-open">So sánh hiệu suất</button><button id="compare-clear" class="subtle">Bỏ chọn</button></div>`);
  $('market').prepend(catalog);
  const marketDetails=el('details','panel advanced-market','<summary>Dòng tiền, thống kê thị trường và bất thường</summary>');
  for(const child of [...$('market').children])if(child!==catalog)marketDetails.append(child);$('market').append(marketDetails);
  const comparison=el('dialog','comparison-dialog',`<div class="panel-heading"><div><span class="section-kicker">SO SÁNH HIỆU SUẤT</span><h2 id="compare-title">Cùng một điểm xuất phát</h2></div><button id="compare-close" class="subtle" aria-label="Đóng so sánh">Đóng</button></div><p class="muted">Giá điều chỉnh; chỉ dùng ngày có dữ liệu của tất cả mã. Chuẩn hóa 0% tại ngày đầu, không điền giá thiếu.</p><div id="comparison-chart"></div><div id="compare-legend" class="inline"></div><p id="compare-meta" class="muted"></p>`);document.body.append(comparison);
  let heroSymbol='VNINDEX',heroRange=63,heroGeneration=0,heroInterval='1d',heroTvChart=null;
  function selectHeroSymbol(symbol){
    heroSymbol=symbol;
    document.querySelectorAll('#hero-symbols [data-index],#index-ribbon [data-index]').forEach(button=>{const selected=button.dataset.index===symbol;button.classList.toggle('selected',selected);button.setAttribute('aria-pressed',String(selected));});
    renderHero();
  }
  async function renderHero(){
    const generation=++heroGeneration;
    try{
      const tf=heroInterval||'1d',data=await get(`/v1/web/chart?ticker=${heroSymbol}&interval=${tf}`);if(generation!==heroGeneration)return;
      const bars=data.bars||[],last=bars.at(-1),previous=bars.at(-2);
      const labelMap={VNINDEX:'VN-Index',VN30:'VN30',VN100:'VN100',HNXINDEX:'HNX-Index',HNX30:'HNX30',HNXUPCOMINDEX:'UPCoM'};
      const tfMap={'1d':'Ngày','1w':'Tuần','1M':'Tháng'};
      $('hero-name').textContent=`${labelMap[heroSymbol]||heroSymbol} · ${tfMap[tf]||tf}`;
      $('hero-price').textContent=n(last?.close,2);
      $('hero-date').textContent=last?tf==='1M'?`Tháng ${String(last.time).slice(5,7)}/${String(last.time).slice(0,4)}`:tf==='1w'?`Tuần ${date(last.time)}`:`Phiên ${date(last.time)}`:'Đang chuẩn bị dữ liệu';
      const daily=market?.daily_indices?.find(r=>r.ticker===heroSymbol);
      const sameDaily=last&&String(daily?.data_date).slice(0,10)===String(last.time).slice(0,10);
      const change=tf==='1d'&&sameDaily&&daily?.index_change_percent!=null?Number(daily.index_change_percent)/100:last&&previous?last.close/previous.close-1:null;$('hero-change').textContent=change==null?'':pct(change);$('hero-change').className=tone(change);$('hero-price').className=tone(change);
      $('hero-source').textContent=heroSymbol==='VNINDEX'?'TradingView Pro · kho X10 + nến SSI':'TradingView Pro · nến Ngày/Tuần/Tháng từ SSI';
      if(data.source==='DEMO')$('hero-source').textContent='MÔ PHỎNG · dữ liệu tổng hợp để kiểm thử';
      $('hero-range').hidden=tf!=='1d';
      const meta={ticker:heroSymbol,interval:tf,timeframes:['1d','1w','1M'],digits:2,rangeSessions:tf==='1d'?heroRange:'all'};
      if(!heroTvChart&&window.X10TVProChart){
        heroTvChart=window.X10TVProChart.mount($('market-hero-chart'),{
          ...meta,bars,compact:true,
          onIntervalChange:(nextTf)=>{heroInterval=nextTf;renderHero();},
        });
      }else if(heroTvChart){
        heroTvChart.setData(bars,meta);
      }else{
        draw('market-hero-chart',[{name:heroSymbol,data:bars}],{candles:true,rangeSessions:tf==='1d'?heroRange:null});
      }
      syncHeroLiveQuote();
    }catch(e){$('market-hero-chart').replaceChildren(el('p','empty',esc(e.message)));}
  }
  function syncHeroLiveQuote(){
    const liveIdx=market?.indices?.find(x=>x.ticker===heroSymbol&&x.price!=null);
    if(!liveIdx)return;
    $('hero-price').textContent=n(liveIdx.price,2);
    const chg=liveIdx.change_pct==null?null:Number(liveIdx.change_pct);
    $('hero-change').textContent=chg==null?'':pct(chg);
    $('hero-change').className=tone(chg);
    $('hero-price').className=tone(chg);
    if(liveIdx.price_as_of){
      $('hero-date').textContent=`${marketLive?'SSI trong phiên':'SSI gần nhất'} · ${new Date(liveIdx.price_as_of).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'})}`;
      heroTvChart?.updateLiveTick?.(liveIdx.price,liveIdx.volume,liveIdx.price_as_of);
    }
  }
  function renderIndices(){
    const daily=market?.daily_indices||[],live=market?.indices||[];
    const codes=['VNINDEX','VN30','VN100','HNXINDEX','HNX30','HNXUPCOMINDEX'];
    $('index-ribbon').innerHTML=codes.map(code=>{const r=daily.find(x=>x.ticker===code),q=live.find(x=>x.ticker===code),price=q?.price??r?.index_value,change=q?.change_pct??(r?.index_change_percent!=null?Number(r.index_change_percent)/100:null);return `<button class="index-tile" data-index="${code}"><span>${code==='HNXUPCOMINDEX'?'UPCoM':code==='VNINDEX'?'VN-Index':code==='HNXINDEX'?'HNX-Index':code}</span><strong class="${tone(change)}">${n(price,2)}</strong><small class="${tone(change)}">${pct(change)}</small></button>`;}).join('');
    $('index-ribbon').querySelectorAll('[data-index]').forEach(button=>{button.setAttribute('aria-pressed',String(button.dataset.index===heroSymbol));button.onclick=()=>selectHeroSymbol(button.dataset.index);});
  }
  function movers(kind=activeMoverKind){
    activeMoverKind=kind||'trading_value';
    if(!discovery)return;
    const quoteMap=new Map((market?.quotes||[]).filter(q=>q.exchange!=='DER'&&q.price!=null&&q.price_as_of).map(q=>[q.ticker,q]));
    const useLive=quoteMap.size>=5;
    const pool=discovery.items.map(r=>{
      const q=quoteMap.get(r.ticker);
      if(useLive&&q){
        return {...r,change_pct:q.change_pct??r.change_pct,trading_value:q.total_value>0?q.total_value:r.trading_value,_live:true};
      }
      return r.date===discovery.as_of?r:null;
    }).filter(Boolean);
    const pill=document.querySelector('.mover-panel .pill');
    if(pill)pill.textContent=useLive?(marketLive?'SSI trong phiên':'SSI gần nhất'):'Giá cuối phiên';
    const rows=pool.filter(r=>activeMoverKind==='trading_value'?r.trading_value!=null:r.change_pct!=null).sort((a,b)=>activeMoverKind==='losers'?a.change_pct-b.change_pct:(b[activeMoverKind]??-Infinity)-(a[activeMoverKind]??-Infinity)).slice(0,4);
    $('market-movers').innerHTML=rows.map((r,i)=>`<button class="mover-row" data-ticker="${esc(r.ticker)}"><span class="mover-rank">0${i+1}</span><span><b>${esc(r.ticker)}</b><small>${esc(r.company_name)}</small></span><span class="mover-values"><b class="${tone(r.change_pct)}">${pct(r.change_pct)}</b><small>${money(r.trading_value)}</small></span></button>`).join('');bindTickers($('market-movers'));
  }
  function renderBreadth(){
    const vnB=(market?.exchange_breadth||[]).find(x=>x.index==='VNINDEX'&&(Number(x.advancing||0)+Number(x.declining||0)+Number(x.unchanged||0))>0);
    const eodDay=String(discovery.as_of||'').slice(0,10);
    const liveEq=(market?.quotes||[]).filter(q=>q.exchange!=='DER'&&q.price!=null&&q.change_pct!=null&&String(q.price_as_of||'').slice(0,10)>eodDay);
    const useLiveEq=!vnB&&liveEq.length>=20;
    const b=vnB?{advancing:Number(vnB.advancing||0),declining:Number(vnB.declining||0),unchanged:Number(vnB.unchanged||0)}:useLiveEq?{advancing:liveEq.filter(q=>Number(q.change_pct)>0).length,declining:liveEq.filter(q=>Number(q.change_pct)<0).length,unchanged:liveEq.filter(q=>Number(q.change_pct)===0).length}:discovery.breadth;
    const total=b.advancing+b.declining+b.unchanged;
    $('product-breadth').innerHTML=`<div class="breadth-numbers"><span class="positive"><span>Tăng</span><b>${n(b.advancing)}</b></span><span class="flat"><span>Đứng</span><b>${n(b.unchanged)}</b></span><span class="negative"><span>Giảm</span><b>${n(b.declining)}</b></span></div><div class="breadth">${[['positive',b.advancing],['flat',b.unchanged],['negative',b.declining]].map(([c,v])=>`<span class="${c}" style="width:${100*v/(total||1)}%" title="${n(100*v/(total||1),1)}%">${n(100*v/(total||1),1)}%</span>`).join('')}</div>`;
    const latestLiveTs=useLiveEq?liveEq.reduce((a,r)=>r.price_as_of>a?r.price_as_of:a,''):'';
    const ssiLabel=marketLive?'SSI trong phiên':'SSI gần nhất';
    $('breadth-coverage').textContent=vnB?`${ssiLabel} · ${vnB.as_of?new Date(vnB.as_of).toLocaleTimeString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'}):''} · ${n(total)} mã sàn HOSE.`:useLiveEq?`${ssiLabel} · ${latestLiveTs?new Date(latestLiveTs).toLocaleTimeString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh'}):''} · ${n(total)} mã VN100.`:`${n(total)}/${n(discovery.count)} mã có biến động cùng phiên ${date(discovery.as_of)}.`;
    if(window.X10Treemap){window.X10Treemap.render(discovery,market?.quotes);return;}
    const sectors=discovery.sectors.slice().sort((a,b)=>b.trading_value-a.trading_value).slice(0,12);
    $('sector-map').innerHTML=sectors.slice(0,6).map(r=>{const stocks=discovery.items.filter(s=>s.date===discovery.as_of&&(s.sector||'Chưa phân ngành')===r.name&&s.trading_value>0&&s.change_pct!=null).sort((a,b)=>b.trading_value-a.trading_value).slice(0,6);const total=stocks.reduce((sum,s)=>sum+s.trading_value,0);return `<section class="heat-sector"><button class="heat-sector-heading" data-sector="${esc(r.name)}"><b>${esc(r.name)}</b><span class="${tone(r.return_pct)}">${pct(r.return_pct)}</span></button><div class="heat-stocks">${stocks.map(s=>`<button class="heat-stock ${tone(s.change_pct)}" data-ticker="${esc(s.ticker)}" style="flex-grow:${Math.max(.6,s.trading_value/(total||1)*8)}" title="${esc(s.company_name)} · ${money(s.trading_value)}"><b>${esc(s.ticker)}</b><span>${pct(s.change_pct)}</span></button>`).join('')}</div></section>`;}).join('');
    bindTickers($('sector-map'));
    $('sector-map').querySelectorAll('[data-sector]').forEach(button=>button.onclick=()=>{filters.sector=button.dataset.sector;filters.page=0;$('discover-sector').value=filters.sector;location.hash='market';renderTable();});
  }
  function bindTickers(host){host.querySelectorAll('[data-ticker]').forEach(button=>button.onclick=()=>window.X10App.openTicker(button.dataset.ticker));}
  function matchesThesis(r,thesis){
    if(!thesis)return true;
    const vr=Number(r.volume_ratio),tv=Number(r.trading_value),us=Number(r.unified_score),ta=Number(r.ta_score),fa=Number(r.fa_score),r6=Number(r.r_6m),pe=Number(r.pe),roe=Number(r.roe);
    if(thesis==='vol_surge')return Number.isFinite(vr)&&vr>=1.3&&Number.isFinite(tv)&&tv>=1e9;
    if(thesis==='x10_leader')return Number.isFinite(us)&&us>=50;
    if(thesis==='ta_strong')return Number.isFinite(ta)&&ta>=55;
    if(thesis==='fa_solid')return r.fa_status==='READY'&&Number.isFinite(fa)&&fa>=55;
    if(thesis==='outperform_6m')return Number.isFinite(r6)&&r6>0&&Number.isFinite(tv)&&tv>=5e9;
    if(thesis==='liquid_20b')return Number.isFinite(tv)&&tv>=20e9;
    if(thesis==='value_gem')return r.pe!=null&&Number.isFinite(pe)&&pe>0&&pe<=12&&r.roe!=null&&Number.isFinite(roe)&&roe>=0.15&&Number.isFinite(tv)&&tv>=1e9;
    if(thesis==='breakout_20')return Boolean(r.breakout_20)&&Number.isFinite(tv)&&tv>=2e9;
    if(thesis==='x10_buy')return r.final_action==='BUY';
    if(thesis==='foreign_buy'){
      const q=(market?.quotes||[]).find(x=>x.ticker===r.ticker);
      return q&&q.foreign_buy_value!=null&&q.foreign_sell_value!=null&&(Number(q.foreign_buy_value)-Number(q.foreign_sell_value))>0;
    }
    return true;
  }
  function matchesScoreBand(r,band){
    if(!band)return true;
    const s=r.unified_score==null?null:Number(r.unified_score);
    if(s==null||!Number.isFinite(s))return false;
    if(band==='high')return s>=60;
    if(band==='mid')return s>=50&&s<60;
    if(band==='midlow')return s>=35&&s<50;
    if(band==='low')return s<35;
    return true;
  }
  function renderTable(){
    if(!discovery)return;
    const query=filters.q.toLocaleLowerCase('vi-VN');
    const foreignMap=filters.onlyForeignBuy?new Map((market?.quotes||[]).filter(x=>x.foreign_buy_value!=null&&x.foreign_sell_value!=null).map(x=>[x.ticker,Number(x.foreign_buy_value)-Number(x.foreign_sell_value)])):null;
    const rows=discovery.items.filter(r=>(!query||`${r.ticker} ${r.company_name}`.toLocaleLowerCase('vi-VN').includes(query))&&(!filters.board||String(r.exchange).toUpperCase()===filters.board)&&(!filters.sector||r.sector===filters.sector)&&(!filters.ready||r.fa_status==='READY')&&(!filters.minScore||r.unified_score!=null&&Number(r.unified_score)>=filters.minScore)&&(!filters.minValue||r.trading_value!=null&&Number(r.trading_value)>=filters.minValue*1e9)&&(!filters.maxPe||r.pe!=null&&Number(r.pe)>0&&Number(r.pe)<=filters.maxPe)&&(!filters.maxPb||r.pb!=null&&Number(r.pb)>0&&Number(r.pb)<=filters.maxPb)&&(!filters.minRoe||r.roe!=null&&Number(r.roe)*100>=filters.minRoe)&&(!filters.minCap||r.market_cap!=null&&Number(r.market_cap)>=filters.minCap*1e12)&&(!filters.minVolRatio||r.volume_ratio!=null&&Number(r.volume_ratio)>=filters.minVolRatio)&&(!filters.onlyBreakout20||Boolean(r.breakout_20))&&(!foreignMap||(foreignMap.get(r.ticker)||0)>0)&&matchesThesis(r,filters.thesis)&&matchesScoreBand(r,filters.scoreBand)).sort((a,b)=>{if(query){if(a.ticker.toLowerCase()===query&&b.ticker.toLowerCase()!==query)return -1;if(b.ticker.toLowerCase()===query&&a.ticker.toLowerCase()!==query)return 1;}const av=a[filters.sort],bv=b[filters.sort];if(av==null)return 1;if(bv==null)return -1;return typeof av==='string'?filters.direction*av.localeCompare(bv):filters.direction*(av-bv);});
    const pages=Math.max(1,Math.ceil(rows.length/pageSize));filters.page=Math.min(filters.page,pages-1);
    const page=rows.slice(filters.page*pageSize,(filters.page+1)*pageSize);
    const columns=[['Mã cổ phiếu','ticker'],['Giá (VND)','close'],['Biến động','change_pct'],['GTGD (VND)','trading_value'],['P/E','pe'],['ROE','roe'],['6 tháng','r_6m'],['Điểm X10','unified_score']];
    const faTaBar=r=>{const fa=r.fa_score==null?null:Math.max(0,Math.min(100,Number(r.fa_score))),ta=r.ta_score==null?null:Math.max(0,Math.min(100,Number(r.ta_score))),vr=r.volume_ratio==null?null:Number(r.volume_ratio);return `<div class="po-row-fata"><span class="score-dot ${Number(r.unified_score)>=60?'score-high':Number(r.unified_score)>=35?'score-mid':'score-low'}">${n(r.unified_score,1)}</span>${vr!=null&&vr>=1.2?`<span class="po-vol-badge" title="Khối lượng / TB20 phiên">${n(vr,1)}x KL</span>`:''}${r.breakout_20?'<span class="po-vol-badge" title="Vượt đỉnh đóng cửa 20 phiên">VĐ20</span>':''}</div><div class="po-mini-bars" title="FA ${n(fa,0)} (${r.fa_status==='READY'?'đủ':'thiếu'}) · TA ${n(ta,0)}"><span><i style="width:${fa??0}%;background:#0ea5e9"></i></span><span><i style="width:${ta??0}%;background:#10b981"></i></span></div><small class="po-fata-caption">FA ${n(fa,0)} · TA ${n(ta,0)}</small>`;};
    $('discover-table').innerHTML=page.length?`<table class="universe-table"><thead><tr><th><span class="sr-only">Chọn so sánh</span></th><th>#</th>${columns.map(([label,key])=>`<th><button data-column="${key}">${label} ${filters.sort===key?(filters.direction===1?'↑':'↓'):'↕'}</button></th>`).join('')}<th>21 phiên</th><th>Ngày giá</th><th><span class="sr-only">Theo dõi</span></th></tr></thead><tbody>${page.map((r,i)=>`<tr data-row-ticker="${esc(r.ticker)}"><td><input type="checkbox" data-compare="${esc(r.ticker)}" aria-label="So sánh ${esc(r.ticker)}" ${selected.has(r.ticker)?'checked':''}></td><td class="muted">${filters.page*pageSize+i+1}</td><td><button class="symbol-link" data-ticker="${esc(r.ticker)}"><span class="symbol-monogram">${esc(r.ticker.slice(0,1))}</span><span><b>${esc(r.ticker)}</b><small>${esc(r.company_name)}</small></span></button></td><td>${n(r.close)}</td><td class="${tone(r.change_pct)}">${pct(r.change_pct)}</td><td>${money(r.trading_value)}</td><td>${r.pe!=null?n(r.pe,1):'—'}</td><td class="${r.roe!=null&&r.roe>=0.15?'positive':''}">${r.roe!=null?`${n(r.roe*100,1)}%`:'—'}</td><td class="${tone(r.r_6m)}">${pct(r.r_6m)}</td><td>${faTaBar(r)}</td><td>${spark(r.sparkline)}</td><td class="muted">${date(r.date)}</td><td><button class="star-button" data-watch="${esc(r.ticker)}" aria-label="Theo dõi ${esc(r.ticker)}">☆</button></td></tr>`).join('')}</tbody></table>`:'<div class="no-results"><h3>Chưa tìm thấy cổ phiếu phù hợp</h3><p>Thử đổi từ khóa hoặc bỏ bớt bộ lọc.</p><button id="empty-reset">Xóa bộ lọc</button></div>';
    $('discover-count').textContent=`${n(rows.length)} cổ phiếu`;$('discover-page').textContent=`${filters.page+1} / ${pages}`;$('discover-prev').disabled=filters.page===0;$('discover-next').disabled=filters.page>=pages-1;
    const mobile=el('div','mobile-discovery-list',page.map(r=>`<article class="mobile-stock-card" data-row-ticker="${esc(r.ticker)}"><div class="mobile-quote-line"><button class="symbol-link" data-ticker="${esc(r.ticker)}"><span><b>${esc(r.ticker)}</b><small>${esc(r.company_name)}</small></span></button><div><strong>${n(r.close)}</strong><span class="${tone(r.change_pct)}">${pct(r.change_pct)}</span></div></div><div class="mobile-stock-facts"><span>GTGD <b>${money(r.trading_value)}</b></span><span>Điểm X10 <b>${n(r.unified_score,1)}</b> (FA ${n(r.fa_score,0)}/TA ${n(r.ta_score,0)})</span><span>${r.volume_ratio!=null?`KL <b>${n(r.volume_ratio,1)}x</b>`:esc(date(r.date))}</span></div><div class="mobile-stock-actions"><label><input type="checkbox" data-compare="${esc(r.ticker)}" ${selected.has(r.ticker)?'checked':''}> So sánh</label><button class="watch-star" data-watch="${esc(r.ticker)}" aria-label="Theo dõi ${esc(r.ticker)}">☆</button></div></article>`).join(''));
    if(page.length)$('discover-table').append(mobile);
    $('discover-source').textContent=`Giá cuối phiên · cập nhật đến ${date(discovery.as_of)} · lịch sử X10, cập nhật mới qua SSI`;
    if(discovery.store_mode==='DEMO')$('discover-source').textContent=`MÔ PHỎNG · dữ liệu tổng hợp · ${date(discovery.as_of)}`;
    $('empty-reset')?.addEventListener('click',resetFilters);bindTickers($('discover-table'));
    $('discover-table').querySelectorAll('[data-column]').forEach(button=>button.onclick=()=>{filters.direction=filters.sort===button.dataset.column?-filters.direction:-1;filters.sort=button.dataset.column;renderTable();});
    $('discover-table').querySelectorAll('[data-watch]').forEach(button=>{button.textContent=watching.has(button.dataset.watch)?'★':'☆';button.onclick=async()=>{if(await window.X10App.watch(button.dataset.watch)){watching.add(button.dataset.watch);button.textContent='★';button.setAttribute('aria-label',`Đã theo dõi ${button.dataset.watch}`);}};});
    $('discover-table').querySelectorAll('[data-compare]').forEach(input=>input.onchange=()=>{if(input.checked&&selected.size>=4){input.checked=false;$('discover-count').textContent='Chọn tối đa 4 mã để so sánh.';return;}input.checked?selected.add(input.dataset.compare):selected.delete(input.dataset.compare);$('discover-table').querySelectorAll('[data-compare]').forEach(other=>{if(other.dataset.compare===input.dataset.compare)other.checked=input.checked;});renderSelection();});
    renderSelection();
    window.dispatchEvent(new CustomEvent('x10:discovery-table',{detail:{rows:page,matchedRows:rows,totalCount:discovery.items.length,filters:{...filters},as_of:discovery.as_of}}));
  }
  function renderSelection(){$('compare-tray').hidden=selected.size===0;$('compare-selection').textContent=[...selected].join(' · ');$('compare-open').disabled=selected.size<2;}
  function resetFilters(){Object.assign(filters,{q:'',board:'',sector:'',ready:false,page:0,minScore:0,minValue:0,thesis:'',scoreBand:'',maxPe:null,maxPb:null,minRoe:null,minCap:null,minVolRatio:null,onlyBreakout20:false,onlyForeignBuy:false});syncFilterInputs();renderTable();window.dispatchEvent(new CustomEvent('x10:filters-reset'));}
  window.X10Discovery={setThesis(thesis){filters.thesis=filters.thesis===thesis?'':(thesis||'');filters.page=0;renderTable();},setScoreBand(band){filters.scoreBand=filters.scoreBand===band?'':(band||'');filters.page=0;renderTable();},applyPatch(patch){Object.assign(filters,patch||{},{page:0});syncFilterInputs();renderTable();},reset:resetFilters,getCatalog:()=>discovery,getFilters:()=>({...filters}),matchesThesis};
  const savedControls=el('div','saved-filter-bar',`<label>Bộ lọc đã lưu<select id="saved-filter-list"><option value="">Chọn bộ lọc</option></select></label><label>Tên bộ lọc<input id="saved-filter-name" maxlength="48" placeholder="VD: Thanh khoản tốt"></label><button id="save-filter" type="button">Lưu bộ lọc</button><button id="delete-filter" type="button" class="subtle">Xóa bản lưu</button><span id="saved-filter-status" role="status" class="muted"></span>`);
  catalog.querySelector('.discovery-presets').before(savedControls);
  const thresholds=el('div','filter-thresholds','<label>Điểm X10 tối thiểu<input id="discover-score" type="number" min="0" max="100" step="1" value="0"></label><label>GTGD tối thiểu (tỷ đồng)<input id="discover-value" type="number" min="0" step="1" value="0"></label><label>Tìm ngành<input id="sector-search" list="sector-options" placeholder="Gõ tên ngành…"><datalist id="sector-options"></datalist></label>');
  catalog.querySelector('.discovery-toolbar').after(thresholds);
  const filterKey=()=>`x10-saved-filters:${window.X10App.identity()??'guest'}`;
  function readPresets(){try{return JSON.parse(localStorage.getItem(filterKey())||'[]').filter(p=>p&&typeof p.name==='string'&&p.filters).slice(0,10);}catch{return [];}}
  function refreshPresets(){const rows=readPresets();$('saved-filter-list').innerHTML='<option value="">Chọn bộ lọc</option>'+rows.map((p,i)=>`<option value="${i}">${esc(p.name)}</option>`).join('');$('saved-filter-name').value='';$('saved-filter-status').textContent='Lưu riêng trên trình duyệt theo tài khoản.';}
  function syncFilterInputs(){for(const [id,key] of [['discover-search','q'],['discover-board','board'],['discover-sector','sector'],['sector-search','sector'],['discover-score','minScore'],['discover-value','minValue']])$(id).value=filters[key];$('discover-ready').checked=filters.ready;}
  $('save-filter').onclick=()=>{const name=$('saved-filter-name').value.trim();if(!name){$('saved-filter-status').textContent='Nhập tên để lưu bộ lọc.';return;}const rows=readPresets().filter(p=>p.name!==name);rows.push({name,filters:{...filters,page:0}});try{localStorage.setItem(filterKey(),JSON.stringify(rows.slice(-10)));refreshPresets();$('saved-filter-status').textContent=`Đã lưu “${name}”.`;}catch{$('saved-filter-status').textContent='Trình duyệt chưa cho phép lưu bộ lọc.';}};
  $('saved-filter-list').onchange=()=>{const row=readPresets()[Number($('saved-filter-list').value)];if($('saved-filter-list').value===''||!row)return;for(const key of ['q','board','sector','sort'])if(typeof row.filters[key]==='string')filters[key]=row.filters[key];filters.ready=row.filters.ready===true;filters.minScore=Math.max(0,Math.min(100,Number(row.filters.minScore)||0));filters.minValue=Math.max(0,Number(row.filters.minValue)||0);filters.direction=row.filters.direction===1?1:-1;filters.page=0;syncFilterInputs();$('saved-filter-name').value=row.name;renderTable();};
  $('delete-filter').onclick=()=>{const index=$('saved-filter-list').value;if(index==='')return;const rows=readPresets();rows.splice(Number(index),1);try{localStorage.setItem(filterKey(),JSON.stringify(rows));refreshPresets();}catch{$('saved-filter-status').textContent='Không lưu được thay đổi.';}};
  for(const [id,key] of [['discover-score','minScore'],['discover-value','minValue']])$(id).oninput=()=>{filters[key]=Math.max(0,Number($(id).value)||0);filters.page=0;renderTable();};
  $('sector-search').onchange=()=>{const value=$('sector-search').value.trim();if(value&&![...$('discover-sector').options].some(o=>o.value===value)){$('saved-filter-status').textContent='Chọn một ngành có trong danh sách gợi ý.';return;}filters.sector=value;$('discover-sector').value=value;filters.page=0;renderTable();};
  window.addEventListener('x10:identity',()=>{selected.clear();resetFilters();refreshPresets();});refreshPresets();
  async function compare(){
    comparison.showModal();comparisonRows=null;$('comparison-chart').textContent='Đang đối chiếu các phiên có dữ liệu chung…';$('comparison-statistics').replaceChildren();
    const generation=++comparisonGeneration;
    try{
      const names=[...selected];const results=await Promise.all(names.map(t=>get(`/v1/prices?ticker=${encodeURIComponent(t)}&limit=253`)));
      const maps=results.map(rows=>new Map(rows.filter(r=>r.analysis_ready===1&&r.adjusted_close>0).map(r=>[String(r.date).slice(0,10),Number(r.adjusted_close)])));
      const benchmark=await get('/v1/web/chart?ticker=VNINDEX&interval=1d').catch(()=>null);
      if(generation!==comparisonGeneration)return;
      if(benchmark?.bars?.length){names.push('VN-Index');maps.push(new Map(benchmark.bars.filter(r=>r.close>0).map(r=>[String(r.time).slice(0,10),Number(r.close)])));}
      comparisonRows={names,maps};renderComparison();
    }catch(e){$('comparison-chart').textContent=e.message;}
  }
  function renderComparison(){
    if(!comparisonRows)return;
    const {names,maps}=comparisonRows;
    const days=[...maps[0].keys()].filter(day=>maps.every(m=>m.has(day))).sort().slice(-comparisonSessions);
    const series=maps.map((m,i)=>({name:names[i],data:days.map(day=>({time:day,value:(m.get(day)/m.get(days[0])-1)*100}))}));
    draw('comparison-chart',series);$('compare-title').textContent=names.join(' / ');
    $('compare-meta').textContent=days.length?`${days.length} phiên chung · ${date(days[0])} — ${date(days.at(-1))} · cổ phiếu dùng giá điều chỉnh; VN-Index dùng lịch sử chỉ số. Không bù phiên thiếu.`:'Chưa đủ phiên chung để so sánh.';
    const colors=['#4263eb','#00897b','#c17d10','#c6497a','#6b7c90'];
    $('compare-legend').innerHTML=series.map((s,i)=>`<span class="comparison-key" style="--series:${colors[i]}">${esc(s.name)} <b>${n(s.data.at(-1)?.value,2)}%</b></span>`).join('');
    const benchmarkDays=[...maps.at(-1).keys()].filter(day=>day>=days[0]&&day<=days.at(-1)).sort();
    const consecutive=benchmarkDays.length===days.length&&benchmarkDays.every((day,index)=>day===days[index]);
    $('comparison-statistics').innerHTML=`<table><thead><tr><th>Mã</th><th>Hiệu suất</th><th>Biến động năm</th><th>Sụt giảm lớn nhất</th><th>Độ phủ FA</th></tr></thead><tbody>${maps.map((m,i)=>{const stat=window.X10WorkspaceMath.performance(days.map(d=>m.get(d))),coverage=discovery?.items.find(r=>r.ticker===names[i]);return `<tr><th>${esc(names[i])}</th><td>${pct(stat.totalReturn)}</td><td>${!consecutive?'Thiếu phiên liên tục':stat.volatility==null?'Cần 20 lợi suất':pct(stat.volatility)}</td><td>${pct(stat.maxDrawdown)}</td><td>${names[i]==='VN-Index'?'Chỉ số':coverage?.fa_status==='READY'?'Đủ dữ liệu':'Chưa đủ dữ liệu'}</td></tr>`;}).join('')}</tbody></table>`;
  }
  const comparisonRanges=el('div','segment comparison-ranges',[21,63,126,253].map((count,i)=>`<button type="button" data-count="${count}" class="${count===253?'selected':''}">${['1 tháng','3 tháng','6 tháng','1 năm'][i]}</button>`).join(''));
  $('comparison-chart').before(comparisonRanges);$('compare-meta').after(el('div','table-wrap',''));comparison.lastElementChild.id='comparison-statistics';
  comparisonRanges.querySelectorAll('button').forEach(button=>button.onclick=()=>{comparisonSessions=Number(button.dataset.count);comparisonRanges.querySelectorAll('button').forEach(b=>b.classList.toggle('selected',b===button));renderComparison();});
  async function initDiscovery(){try{await requestDiscovery();const boards=new Map();for(const r of discovery.items){const ex=String(r.exchange||'').toUpperCase();if(ex)boards.set(ex,(boards.get(ex)||0)+1);}$('discover-board').innerHTML='<option value="">Tất cả sàn ('+n(discovery.items.length)+')</option>'+[...boards.entries()].sort((a,b)=>b[1]-a[1]).map(([b,cnt])=>`<option value="${esc(b)}">${esc(b)} (${n(cnt)})</option>`).join('');const sectors=[...new Set(discovery.items.map(r=>r.sector).filter(Boolean))].sort();$('discover-sector').innerHTML='<option value="">Tất cả ngành</option>'+sectors.map(s=>`<option>${esc(s)}</option>`).join('');$('sector-options').replaceChildren(...sectors.map(sector=>{const option=document.createElement('option');option.value=sector;return option;}));renderTable();movers();renderBreadth();}catch(e){$('discover-table').textContent=e.message;$('market-movers').textContent=e.message;}}
  $('open-discovery').onclick=()=>location.hash='market';
  $('hero-symbols').querySelectorAll('button').forEach(button=>{button.setAttribute('aria-pressed',String(button.dataset.index===heroSymbol));button.onclick=()=>selectHeroSymbol(button.dataset.index);});
  $('hero-range').querySelectorAll('button').forEach(button=>button.onclick=()=>{heroRange=button.dataset.range==='all'?'all':Number(button.dataset.range);$('hero-range').querySelectorAll('button').forEach(b=>b.classList.toggle('selected',b===button));if(heroTvChart){heroTvChart.setRange(heroRange);}else{const existing=charts.get('market-hero-chart');if(existing?.setRange)existing.setRange(heroRange);else renderHero();}});
  document.querySelectorAll('[data-mover]').forEach(button=>button.onclick=()=>{document.querySelectorAll('[data-mover]').forEach(b=>b.classList.toggle('selected',b===button));movers(button.dataset.mover);});
  $('discover-search').oninput=e=>{filters.q=e.target.value;filters.page=0;renderTable();};
  for(const [id,key] of [['discover-board','board'],['discover-sector','sector']])$(id).onchange=e=>{filters[key]=e.target.value;filters.page=0;renderTable();};
  $('discover-ready').onchange=e=>{filters.ready=e.target.checked;filters.page=0;renderTable();};$('clear-discovery').onclick=resetFilters;
  for(const [id,delta] of [['discover-prev',-1],['discover-next',1]])$(id).onclick=()=>{filters.page+=delta;renderTable();catalog.scrollIntoView({block:'start',behavior:'smooth'});};
  document.querySelectorAll('.discovery-presets [data-sort]').forEach(button=>button.onclick=()=>{filters.sort=button.dataset.sort;filters.direction=-1;filters.page=0;document.querySelectorAll('.discovery-presets button').forEach(b=>b.classList.toggle('selected',b===button));renderTable();});
  $('compare-open').onclick=compare;$('compare-close').onclick=()=>comparison.close();$('compare-clear').onclick=()=>{selected.clear();renderTable();};comparison.addEventListener('close',()=>{comparisonGeneration++;comparisonRows=null;destroy('comparison-chart');});
  document.addEventListener('keydown',e=>{if(window.X10CommandPalette)return;if((e.key==='/'||((e.ctrlKey||e.metaKey)&&e.key==='k'))&&!/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)){e.preventDefault();$('ticker').focus();$('ticker').select();}});
  window.addEventListener('x10:market',e=>{
    market=e.detail;
    renderIndices();
    syncHeroLiveQuote();
    if(activeView==='overview'&&discovery){renderBreadth();movers(activeMoverKind);}
  });
  window.addEventListener('x10:status',e=>{
    marketLive=Boolean(e.detail?.market_live);
    syncHeroLiveQuote();
    if(discovery){renderBreadth();movers(activeMoverKind);}
  });
  window.addEventListener('x10:view',e=>{activeView=e.detail.view;if(activeView==='overview')renderHero();initDiscovery();});
  let watchGeneration=0;
  window.addEventListener('x10:identity',async()=>{const generation=++watchGeneration;selected.clear();watching.clear();renderTable();try{const rows=await window.X10App.getWatchlist();if(generation!==watchGeneration)return;rows.forEach(t=>watching.add(t));renderTable();}catch{}});
  const heroWrap=document.querySelector('.market-hero'),heroAside=heroWrap?.querySelector('.hero-aside'),breadthPanel=heroAside?.querySelector('.breadth-panel');
  const moverPanel=$('market-movers').closest('article');
  moverPanel.classList.add('wide-movers');
  const pulseRow=el('div','overview-pulse-row');
  if(breadthPanel)pulseRow.append(breadthPanel);
  pulseRow.append(moverPanel);
  heroWrap?.classList.add('hero-fullwidth');
  heroWrap?.after(pulseRow);
  heroAside?.remove();
  $('sector-map').previousElementSibling.innerHTML='<h2>Bản đồ nhiệt thị trường</h2><span class="muted">12 nhóm ngành chuẩn VN · diện tích theo Vốn hóa / GTGD · màu theo biến động SSI gần nhất</span>';
  // Keep advanced tools accessible while reducing the primary navigation to seven items.
  const auxiliary=el('details','auxiliary-nav','<summary>Công cụ chuyên sâu</summary>');auxiliary.open=true;
  for(const view of ['liquidity','trading','ai','api','profile','method']){const link=document.querySelector(`nav a[href="#${view}"]`);if(link)auxiliary.append(link);}document.querySelector('nav').append(auxiliary);
  const mobileMenu=el('dialog','mobile-tools-dialog','<div class="panel-heading"><h2>Công cụ X10</h2><button class="subtle" id="close-mobile-tools">Đóng</button></div><div class="mobile-tool-links"></div>');
  for(const view of ['strategy','derivatives','alerts','foreign','liquidity','trading','ai','api','profile','method']){const source=document.querySelector(`nav a[href="#${view}"]`),link=source.cloneNode(true);link.onclick=()=>mobileMenu.close();mobileMenu.querySelector('.mobile-tool-links').append(link);}document.body.append(mobileMenu);
  const mobileMore=el('button','mobile-expert-button','Thêm');mobileMore.onclick=()=>mobileMenu.showModal();document.querySelector('nav').append(mobileMore);$('close-mobile-tools').onclick=()=>mobileMenu.close();
  const primaryLinks=[...document.querySelectorAll('#navigation>a')],desktopNames=new Map(primaryLinks.map(a=>[a.hash,a.textContent])),mobileNames={'#overview':'Thị trường','#stock':'Cổ phiếu','#market':'Bộ lọc','#foreign':'Khối ngoại','#portfolio':'Danh mục'},mobileMedia=matchMedia('(max-width:760px)');
  const navPaths={
    '#overview':'<path d="M4 20V10m5 10V4m6 16v-7m5 7V7"/>',
    '#stock':'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    '#market':'<circle cx="12" cy="12" r="9"/><path d="m16 8-2 6-6 2 2-6z"/>',
    '#foreign':'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    '#portfolio':'<rect x="3" y="7" width="18" height="14" rx="2"/><path d="M8 7V4h8v3M3 12h18"/>',
    '#strategy':'<path d="m12 3 9 5-9 5-9-5zM3 12l9 5 9-5M3 16l9 5 9-5"/>',
    '#derivatives':'<path d="m3 17 6-6 4 4 8-10M15 5h6v6"/>',
    '#alerts':'<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4M12 2V1"/>',
    '#liquidity':'<path d="M3 6h8M3 12h6M3 18h9M16 3v18m4-15v12"/>',
    '#trading':'<path d="M4 7h16l-4-4M20 17H4l4 4"/>',
    '#ai':'<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z"/>',
    '#api':'<path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14"/>',
    '#profile':'<circle cx="12" cy="8" r="4"/><path d="M5 20a7 7 0 0 1 14 0"/>',
    '#method':'<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6m-11 7 2 2 4-4"/>'
  };
  function labelNavigation(link,label){link.innerHTML=`<svg class="nav-symbol" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${navPaths[link.hash]||''}</svg><span class="nav-label">${esc(label)}</span>`;}
  const mobileNavigation=()=>primaryLinks.forEach(a=>labelNavigation(a,mobileMedia.matches?(mobileNames[a.hash]||desktopNames.get(a.hash)):desktopNames.get(a.hash)));mobileMedia.addEventListener('change',mobileNavigation);mobileNavigation();
  document.querySelectorAll('.auxiliary-nav a,.mobile-tool-links a').forEach(a=>labelNavigation(a,a.textContent));
  document.querySelector('.brand').innerHTML='<span class="mark">X10</span><span class="brand-name">Investment Lab<small>Phân tích · Rủi ro · Kỷ luật</small></span>';
  const tabIcon=paths=>`<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${paths}</svg>`;
  const stockTabItems=[
    ['chart','Biểu đồ','<path d="M7 3v4m0 10v4M17 3v7m0 8v3"/><rect x="4" y="7" width="6" height="10" rx="1"/><rect x="14" y="10" width="6" height="8" rx="1"/>'],
    ['ssi','Giao dịch SSI','<path d="M4 5h5m6 0h5M4 10h7m4 0h5M4 15h4m7 0h5M4 20h6m5 0h5M12 3v18"/>'],
    ['financials','Tài chính','<path d="M3 21h18M6 17v-5m6 5V4m6 13V8"/>'],
    ['news','Tin tức','<path d="M4 22h16a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v16a2 2 0 0 1-2 2Zm0 0a2 2 0 0 1-2-2v-9c0-1.1.9-2 2-2h2M18 14h-8M15 18h-5M10 6h8v4h-8V6Z"/>'],
    ['report','Báo cáo X10','<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6M8 13h8M8 17h6"/>']
  ];
  const newsPanel=el('article','panel stock-news-panel','');newsPanel.id='stock-news-panel';newsPanel.hidden=true;$('stock').append(newsPanel);
  const stockTabs=el('div','stock-sections',`<div class="stock-tab-tray" role="tablist" aria-label="Nội dung phân tích cổ phiếu">${stockTabItems.map(([key,label,paths])=>`<button type="button" id="stock-tab-${key}" role="tab" data-stock-tab="${key}" aria-selected="false" tabindex="-1">${tabIcon(paths)}<span>${label}</span></button>`).join('')}</div><div class="stock-ai-action"><button type="button" data-stock-tab="ai">${tabIcon('<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5zM20 3v4m-2-2h4"/>')}<span>Trợ lý AI X10</span></button></div>`);$('stock-metrics').after(stockTabs);
  const stockPanels={chart:[document.querySelector('.stock-primary-grid')],ssi:[$('ssi-profile')],financials:[$('fundamental-cards').closest('article'),$('financials-table').closest('article')],news:[newsPanel],report:[$('original-report').closest('article'),$('stock-detail').closest('article')]};
  for(const [key,panels] of Object.entries(stockPanels)){
    const ids=panels.map((panel,index)=>{if(!panel.id)panel.id=`stock-panel-${key}-${index}`;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',`stock-tab-${key}`);return panel.id;});
    $(`stock-tab-${key}`).setAttribute('aria-controls',ids.join(' '));
  }
  function stockTab(name){if(name==='ai'){location.hash='ai';return;}for(const [key,panels] of Object.entries(stockPanels))for(const panel of panels)panel.hidden=key!==name;stockTabs.querySelectorAll('[role="tab"]').forEach(b=>{const selected=b.dataset.stockTab===name;b.classList.toggle('selected',selected);b.setAttribute('aria-selected',String(selected));b.tabIndex=selected?0:-1;});window.dispatchEvent(new CustomEvent('x10:stock-tab',{detail:{tab:name}}));}
  stockTabs.querySelectorAll('button').forEach(button=>button.onclick=()=>stockTab(button.dataset.stockTab));stockTab('chart');
  stockTabs.querySelector('[role="tablist"]').addEventListener('keydown',event=>{
    const tabs=[...stockTabs.querySelectorAll('[role="tab"]')],index=tabs.indexOf(event.target);
    if(index<0||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
    event.preventDefault();const next=event.key==='Home'?0:event.key==='End'?tabs.length-1:(index+(event.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;
    stockTab(tabs[next].dataset.stockTab);tabs[next].focus({preventScroll:true});tabs[next].scrollIntoView({block:'nearest',inline:'nearest',behavior:'auto'});
  });
  window.addEventListener('x10:view',e=>{if(e.detail.view==='stock')stockTab('chart');});
  initDiscovery();renderHero();V.tree(document.body);
})();
