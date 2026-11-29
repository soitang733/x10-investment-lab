'use strict';
(() => {
  const library=window.LightweightCharts;
  if(!library)return;
  const date=value=>typeof value==='number'?new Date(value*1000):typeof value==='string'?new Date(value+'T00:00:00+07:00'):new Date(value.year,value.month-1,value.day);
  const format=(value,options)=>new Intl.DateTimeFormat('vi-VN',{...options,timeZone:'Asia/Ho_Chi_Minh'}).format(date(value));

  // Chart chrome per theme. On light, axes and ticks need more contrast than the
  // dark palette gave: #dfe8f2 borders sat at ~1.1:1 against white and the grid
  // at ~1.06:1, so axis labels had no visible anchor. Values below clear 3:1 for
  // text and keep the grid faint enough not to compete with the series.
  const CHROME={
    light:{background:'#ffffff',text:'#4a5b70',grid:'#eaeff5',border:'#c9d5e2',crosshair:'#8296ab'},
    dark:{background:'#101c2c',text:'#9fb1c9',grid:'#1d2c3e',border:'#28384d',crosshair:'#3d5673'},
  };
  const chrome=()=>document.body.classList.contains('light')?CHROME.light:CHROME.dark;
  const charts=new Set();
  const palette=()=>{const c=chrome();return {layout:{background:{type:'solid',color:c.background},textColor:c.text},grid:{vertLines:{color:c.grid},horzLines:{color:c.grid}},rightPriceScale:{borderColor:c.border},timeScale:{borderColor:c.border},crosshair:{vertLine:{color:c.crosshair,labelBackgroundColor:c.border},horzLine:{color:c.crosshair,labelBackgroundColor:c.border}}};};
  new MutationObserver(()=>{for(const chart of charts)chart.applyOptions(palette());}).observe(document.body,{attributes:true,attributeFilter:['class']});
  // Apply presentation settings at the integration boundary; preserve original chart tools.
  window.LightweightCharts={...library,createChart(container,options){
    const c=chrome();
    const chart=library.createChart(container,{
      ...options,
      layout:{...options?.layout,background:{type:'solid',color:c.background},textColor:c.text},
      grid:{vertLines:{color:c.grid},horzLines:{color:c.grid}},
      rightPriceScale:{...options?.rightPriceScale,borderColor:c.border},
      crosshair:{vertLine:{color:c.crosshair,labelBackgroundColor:c.border},horzLine:{color:c.crosshair,labelBackgroundColor:c.border}},
      localization:{locale:'vi-VN',timeFormatter:value=>format(value,typeof value==='number'?{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}:{day:'2-digit',month:'2-digit',year:'numeric'})},
      timeScale:{...options?.timeScale,borderColor:c.border,tickMarkFormatter:(value,type)=>format(value,type>=3?{hour:'2-digit',minute:'2-digit'}:type===0?{year:'numeric'}:type===1?{month:'short'}:{day:'2-digit',month:'2-digit'})},
    });
    charts.add(chart);const remove=chart.remove.bind(chart);chart.remove=()=>{charts.delete(chart);remove();};return chart;
  }};

  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num=(v,d=2)=>v==null||!Number.isFinite(Number(v))?'—':Number(v).toLocaleString('vi-VN',{maximumFractionDigits:d});
  const timeText=value=>format(value,typeof value==='number'?{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}:{day:'2-digit',month:'2-digit',year:'numeric'});

  function attach(chart, container, items = [], opts = {}) {
    if (!chart || !container || !items.length) return () => {};
    if (getComputedStyle(container).position === 'static') container.style.position = 'relative';
    container.querySelector('.lw-tracking-tooltip')?.remove();
    const tip = document.createElement('div');
    tip.className = 'lw-tracking-tooltip';
    tip.hidden = true;
    container.append(tip);

    const handler = param => {
      if (!param || !param.point || !param.time || param.point.x < 0 || param.point.x > container.clientWidth || param.point.y < 0 || param.point.y > container.clientHeight) {
        tip.hidden = true;
        return;
      }
      const rows = [];
      let anchorPrice = null;
      let headerBadge = '';
      for (const cfg of items) {
        const d = param.seriesData.get(cfg.series);
        if (!d) continue;
        if (d.open !== undefined && d.close !== undefined) {
          if (anchorPrice === null) anchorPrice = d.close;
          const chg = d.open ? (d.close - d.open) / d.open : 0;
          headerBadge = `<span class="${chg >= 0 ? 'positive' : 'negative'}">${chg >= 0 ? '+' : ''}${num(chg * 100, 2)}%</span>`;
          rows.push(['Mở', num(d.open, opts.digits ?? 2)]);
          rows.push(['Cao', num(d.high, opts.digits ?? 2)]);
          rows.push(['Thấp', num(d.low, opts.digits ?? 2)]);
          rows.push(['Đóng', `<b>${num(d.close, opts.digits ?? 2)}</b>`]);
        } else if (d.value !== undefined) {
          if (anchorPrice === null) anchorPrice = d.value;
          const valStr = cfg.format ? cfg.format(d.value, d) : num(d.value, opts.digits ?? 2);
          rows.push([cfg.label || 'Giá trị', `<b>${esc(valStr)}</b>`]);
          if (opts.baselineZero && cfg === items[0]) {
            headerBadge = `<span class="action-pill ${d.value > 0 ? 'basis-premium' : d.value < 0 ? 'basis-discount' : 'basis-par'}">${d.value > 0 ? 'Premium' : d.value < 0 ? 'Discount' : 'Par'}</span>`;
          }
        }
      }
      if (!rows.length) { tip.hidden = true; return; }
      tip.innerHTML = `<div class="lwt-head"><strong>${esc(timeText(param.time))}</strong>${headerBadge}</div><div class="lwt-rows">${rows.map(([k, v]) => `<div class="lwt-row"><span>${esc(k)}</span><span>${v}</span></div>`).join('')}</div>`;
      tip.hidden = false;
      const tipW = tip.offsetWidth || 190, tipH = tip.offsetHeight || 86;
      const primaryY = anchorPrice !== null && items[0].series.priceToCoordinate ? items[0].series.priceToCoordinate(anchorPrice) : null;
      const rawY = Number.isFinite(primaryY) ? primaryY : param.point.y;
      const left = Math.min(Math.max(8, param.point.x + 14 > container.clientWidth - tipW ? param.point.x - tipW - 14 : param.point.x + 14), Math.max(8, container.clientWidth - tipW - 8));
      const top = Math.min(Math.max(8, rawY - tipH / 2), Math.max(8, container.clientHeight - tipH - 8));
      tip.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
    };
    chart.subscribeCrosshairMove(handler);
    return () => {
      try { chart.unsubscribeCrosshairMove(handler); } catch {}
      tip.remove();
    };
  }
  window.X10ChartTooltip = { attach };
})();
