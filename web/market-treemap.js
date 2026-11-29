'use strict';
(() => {
  const VN30_SET = new Set([
    'ACB', 'BCM', 'BID', 'CTG', 'DGC', 'FPT', 'GAS', 'GVR', 'HDB', 'HPG',
    'LPB', 'MBB', 'MSN', 'MWG', 'PLX', 'SAB', 'SHB', 'SSB', 'SSI', 'STB',
    'TCB', 'TPB', 'VCB', 'VHM', 'VIB', 'VIC', 'VJC', 'VNM', 'VPB', 'VRE',
  ]);

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (v, d = 0) => v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString('vi-VN', { maximumFractionDigits: d });
  const pct = v => v == null || !Number.isFinite(Number(v)) ? '—' : `${Number(v) > 0 ? '+' : ''}${fmt(Number(v) * 100, 2)}%`;
  const money = v => {
    if (!fin(v)) return '—';
    const x = Number(v);
    if (Math.abs(x) >= 1e12) {
      const t = x / 1e12;
      return `${fmt(t, Math.abs(t) >= 100 ? 0 : 1)} nghìn tỷ`;
    }
    if (Math.abs(x) >= 1e9) {
      const b = x / 1e9;
      return `${fmt(b, Math.abs(b) >= 100 ? 0 : 1)} tỷ`;
    }
    if (Math.abs(x) >= 1e6) return `${fmt(x / 1e6, 0)} tr`;
    return fmt(x);
  };
  const fin = v => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v));

  // Squarified treemap layout (Bruls-Huizing-van Wijk) in arbitrary container coordinates.
  function squarify(items, x, y, w, h) {
    if (!items.length || w <= 0 || h <= 0) return [];
    const total = items.reduce((s, it) => s + Math.max(0.0001, it.weight), 0);
    const area = w * h;
    const scaled = items
      .map(it => ({ ...it, area: (Math.max(0.0001, it.weight) / total) * area }))
      .sort((a, b) => b.area - a.area);

    const rects = [];
    const worst = (row, side) => {
      if (!row.length || side <= 0) return Infinity;
      const sum = row.reduce((s, r) => s + r.area, 0);
      const maxA = Math.max(...row.map(r => r.area));
      const minA = Math.min(...row.map(r => r.area));
      const s2 = side * side;
      return Math.max((s2 * maxA) / (sum * sum || 1e-6), (sum * sum) / (s2 * minA || 1e-6));
    };

    const layoutRow = (row, rx, ry, rw, rh) => {
      const sum = row.reduce((s, r) => s + r.area, 0);
      const horizontal = rw >= rh;
      if (horizontal) {
        const stripW = sum / (rh || 1);
        let cy = ry;
        for (const r of row) {
          const itemH = r.area / (stripW || 1);
          rects.push({ ...r, x: rx, y: cy, w: stripW, h: itemH });
          cy += itemH;
        }
        return { x: rx + stripW, y: ry, w: Math.max(0, rw - stripW), h: rh };
      }
      const stripH = sum / (rw || 1);
      let cx = rx;
      for (const r of row) {
        const itemW = r.area / (stripH || 1);
        rects.push({ ...r, x: cx, y: ry, w: itemW, h: stripH });
        cx += itemW;
      }
      return { x: rx, y: ry + stripH, w: rw, h: Math.max(0, rh - stripH) };
    };

    let cx = x, cy = y, cw = w, ch = h;
    let remaining = [...scaled];
    let row = [];
    while (remaining.length) {
      const next = remaining[0];
      const side = Math.min(cw, ch);
      if (!row.length || worst([...row, next], side) <= worst(row, side)) {
        row.push(next);
        remaining.shift();
      } else {
        const box = layoutRow(row, cx, cy, cw, ch);
        cx = box.x; cy = box.y; cw = box.w; ch = box.h;
        row = [];
      }
    }
    if (row.length) layoutRow(row, cx, cy, cw, ch);
    return rects;
  }

  function heatColor(changePct) {
    const c = Number(changePct);
    if (!Number.isFinite(c) || c === 0) {
      return { bg: '#c58f1a', fg: '#ffffff', cls: 'flat' };
    }
    const p = c * 100;
    if (p >= 6.5) return { bg: '#8b5cf6', fg: '#ffffff', cls: 'ceil' };
    if (p >= 3) return { bg: '#059669', fg: '#ffffff', cls: 'positive' };
    if (p >= 1) return { bg: '#10b981', fg: '#ffffff', cls: 'positive' };
    if (p > 0) return { bg: '#1f9d73', fg: '#ffffff', cls: 'positive' };
    if (p <= -6.5) return { bg: '#0284c7', fg: '#ffffff', cls: 'floor' };
    if (p <= -3) return { bg: '#961a2c', fg: '#ffffff', cls: 'negative' };
    if (p <= -1) return { bg: '#be263b', fg: '#ffffff', cls: 'negative' };
    return { bg: '#d64557', fg: '#ffffff', cls: 'negative' };
  }

  const state = {
    discovery: null,
    liveQuotes: null,
    metric: 'market_cap',
    board: '',
    drillSector: null,
    sectorNodes: new Map(),
    stockNodes: new Map(),
    ro: null,
    rafId: 0,
  };

  function rawMetricVal(stock, metric) {
    if (metric === 'market_cap') return Math.max(1e10, Number(stock.market_cap) || (Number(stock._val ?? stock.trading_value) || 1e7) * 50);
    if (metric === 'unified_score') return Math.max(8, Number(stock.unified_score) || 10);
    if (metric === 'abs_change') return Math.max(0.25, Math.abs(Number(stock._chg ?? stock.change_pct) || 0) * 100);
    return Math.max(1e7, Number(stock._val ?? stock.trading_value) || 1e7);
  }

  function dampedWeight(rawVal, metric, exponent) {
    if (metric === 'unified_score' || metric === 'abs_change') return Math.max(1, rawVal);
    return Math.max(1, Math.pow(Math.max(1, rawVal / 1e9), exponent));
  }

  function ensureChrome(host) {
    const panel = host.closest('.panel');
    if (!panel) return {};
    let bar = panel.querySelector('.treemap-toolbar');
    if (!bar) {
      bar = document.createElement('div');
      bar.className = 'treemap-toolbar';
      bar.innerHTML = `
        <div class="treemap-breadcrumb" role="navigation" aria-label="Phạm vi bản đồ ngành">
          <button type="button" class="treemap-root-btn">Toàn thị trường (12 ngành)</button>
          <span class="treemap-crumb-sep" hidden>›</span>
          <strong class="treemap-crumb-sector" hidden></strong>
          <button type="button" class="treemap-filter-btn subtle" hidden>Lọc ngành ↗</button>
        </div>
        <div class="treemap-controls">
          <div class="segment treemap-board-seg" role="group" aria-label="Lọc rổ cổ phiếu bản đồ nhiệt">
            <button type="button" data-tm-board="" class="selected">Toàn thị trường</button>
            <button type="button" data-tm-board="VN30">VN30</button>
            <button type="button" data-tm-board="HOSE">HOSE</button>
            <button type="button" data-tm-board="HNX">HNX</button>
            <button type="button" data-tm-board="UPCOM">UPCOM</button>
          </div>
          <div class="segment treemap-metric-seg" role="group" aria-label="Kích thước ô theo chỉ tiêu">
            <button type="button" data-tm-metric="market_cap" class="selected">Vốn hóa</button>
            <button type="button" data-tm-metric="trading_value">GTGD</button>
            <button type="button" data-tm-metric="abs_change">Biến động</button>
            <button type="button" data-tm-metric="unified_score">Điểm X10</button>
          </div>
          <div class="treemap-legend" aria-hidden="true">
            <span>Sàn</span>
            <i style="background:#0284c7" title="Sàn"></i>
            <i style="background:#961a2c" title="<= -3%"></i>
            <i style="background:#d64557" title="Giảm"></i>
            <i style="background:#c58f1a" title="Tham chiếu"></i>
            <i style="background:#10b981" title="Tăng"></i>
            <i style="background:#059669" title=">= +3%"></i>
            <i style="background:#8b5cf6" title="Trần"></i>
            <span>Trần</span>
          </div>
        </div>`;
      host.before(bar);
      bar.querySelector('.treemap-root-btn').onclick = () => {
        state.drillSector = null;
        render(state.discovery, state.liveQuotes);
      };
      bar.querySelector('.treemap-filter-btn').onclick = () => {
        if (!state.drillSector) return;
        const sel = document.getElementById('discover-sector');
        if (sel) {
          sel.value = state.drillSector;
          sel.dispatchEvent(new Event('change', { bubbles: true }));
        }
        location.hash = 'market';
      };
      bar.querySelectorAll('[data-tm-board]').forEach(btn => {
        btn.onclick = () => {
          state.board = btn.dataset.tmBoard || '';
          bar.querySelectorAll('[data-tm-board]').forEach(b => b.classList.toggle('selected', b === btn));
          render(state.discovery, state.liveQuotes);
        };
      });
      bar.querySelectorAll('[data-tm-metric]').forEach(btn => {
        btn.onclick = () => {
          state.metric = btn.dataset.tmMetric;
          bar.querySelectorAll('[data-tm-metric]').forEach(b => b.classList.toggle('selected', b === btn));
          render(state.discovery, state.liveQuotes);
        };
      });
    }

    let stage = host.querySelector('.treemap-stage');
    let tooltip = host.querySelector('.treemap-tooltip');
    if (!stage) {
      host.classList.add('treemap-host');
      host.replaceChildren();
      stage = document.createElement('div');
      stage.className = 'treemap-stage';
      tooltip = document.createElement('div');
      tooltip.className = 'treemap-tooltip';
      tooltip.hidden = true;
      host.append(stage, tooltip);
      if (!state.ro && typeof ResizeObserver === 'function') {
        state.ro = new ResizeObserver(() => {
          if (state.rafId) cancelAnimationFrame(state.rafId);
          state.rafId = requestAnimationFrame(() => {
            state.rafId = 0;
            if (state.discovery) render(state.discovery, state.liveQuotes);
          });
        });
        state.ro.observe(stage);
      }
    }
    return { bar, stage, tooltip };
  }

  function render(discovery, liveQuotes = null) {
    const host = document.getElementById('sector-map');
    if (!host || !discovery) return;
    state.discovery = discovery;
    if (liveQuotes) state.liveQuotes = liveQuotes;
    const { bar, stage, tooltip } = ensureChrome(host);
    if (!stage) return;

    const stageW = Math.max(stage.clientWidth || host.clientWidth || 960, 320);
    const stageH = Math.max(stage.clientHeight || 560, 360);
    const quoteMap = new Map((state.liveQuotes || []).map(q => [q.ticker, q]));
    const eodAsOf = String(discovery.as_of || '').slice(0, 10);

    const rootBtn = bar.querySelector('.treemap-root-btn');
    const sep = bar.querySelector('.treemap-crumb-sep');
    const secLabel = bar.querySelector('.treemap-crumb-sector');
    const filterBtn = bar.querySelector('.treemap-filter-btn');
    const drilled = Boolean(state.drillSector);
    rootBtn.classList.toggle('is-link', drilled);
    sep.hidden = !drilled;
    secLabel.hidden = !drilled;
    filterBtn.hidden = !drilled;
    if (drilled) secLabel.textContent = state.drillSector;

    const filteredItems = (discovery.items || [])
      .filter(s => {
        if (state.board === 'VN30') return VN30_SET.has(s.ticker);
        if (state.board === 'HOSE' || state.board === 'HNX' || state.board === 'UPCOM') return String(s.exchange || '').toUpperCase() === state.board;
        return true;
      })
      .map(s => {
        const live = quoteMap.get(s.ticker);
        const liveDay = String(live?.price_as_of || live?.display_price_date || '').slice(0, 10);
        const useLive = Boolean(live && liveDay && liveDay >= eodAsOf && (live.price ?? live.display_price) != null);
        const px = useLive ? (live.price ?? live.display_price ?? s.close) : s.close;
        const chg = useLive ? (live.change_pct ?? live.display_change_pct ?? s.change_pct) : s.change_pct;
        const val = useLive && Number(live.total_value) > 0 ? Number(live.total_value) : s.trading_value;
        const validRow = (useLive || s.date === discovery.as_of) && chg != null && (val > 0 || s.market_cap > 0);
        return validRow ? { ...s, _price: px, _chg: chg, _val: val, _live: useLive } : null;
      })
      .filter(Boolean);

    const bySector = new Map();
    for (const st of filteredItems) {
      const name = st.sector || 'Hóa chất & Sản xuất';
      if (!bySector.has(name)) bySector.set(name, []);
      bySector.get(name).push(st);
    }

    const tileExp = drilled ? 0.78 : 0.65;
    const secExp = 0.58;

    const sectorEntries = [...bySector.entries()]
      .filter(([name]) => !drilled || name === state.drillSector)
      .map(([name, group]) => {
        const capSum = group.reduce((acc, x) => acc + (Number(x.market_cap) || 0), 0);
        const ret = capSum > 0
          ? group.reduce((acc, x) => acc + Number(x._chg || 0) * (Number(x.market_cap) || 0), 0) / capSum
          : group.reduce((acc, x) => acc + Number(x._chg || 0), 0) / Math.max(1, group.length);
        const sortedGroup = group
          .map(x => {
            const raw = rawMetricVal(x, state.metric);
            return { ...x, _rawMetric: raw, weight: dampedWeight(raw, state.metric, tileExp) };
          })
          .sort((a, b) => b._rawMetric - a._rawMetric);
        const rawSecSum = state.metric === 'unified_score'
          ? sortedGroup.reduce((acc, x) => acc + x._rawMetric, 0) / Math.max(1, sortedGroup.length)
          : sortedGroup.reduce((acc, x) => acc + x._rawMetric, 0);
        return {
          name,
          return_pct: ret,
          allStocks: sortedGroup,
          weight: dampedWeight(rawSecSum, state.metric, secExp),
        };
      })
      .filter(s => s.allStocks.length > 0)
      .sort((a, b) => b.weight - a.weight);

    const sectorRects = squarify(sectorEntries, 0, 0, 100, 100);
    const usedSectors = new Set();
    const usedStocks = new Set();

    const showTip = (stock, evt) => {
      if (!tooltip) return;
      const capText = stock.market_cap ? money(stock.market_cap) : '—';
      const valText = money(stock._val);
      const peText = stock.pe != null ? fmt(stock.pe, 1) : '—';
      const roeText = stock.roe != null ? `${fmt(stock.roe * 100, 1)}%` : '—';
      const chgCls = Number(stock._chg) > 0 ? 'positive' : Number(stock._chg) < 0 ? 'negative' : 'flat';
      tooltip.innerHTML = `
        <div class="tt-head"><strong>${esc(stock.ticker)}${stock._live ? ' · Live' : ''}</strong><span class="${chgCls}">${pct(stock._chg)}</span></div>
        <div class="tt-name">${esc(stock.company_name || '')}</div>
        <div class="tt-grid">
          <span>Giá khớp</span><b>${fmt(stock._price)} đ</b>
          <span>GTGD phiên</span><b>${esc(valText)}</b>
          <span>Vốn hóa</span><b>${esc(capText)}</b>
          <span>P/E · ROE</span><b>${peText} · ${roeText}</b>
          <span>Điểm X10</span><b>${fmt(stock.unified_score, 1)}</b>
        </div>
        <div class="tt-hint">Bấm ô cổ phiếu để mở Trading Desk</div>`;
      tooltip.hidden = false;
      const box = host.getBoundingClientRect();
      const tw = 276, th = 158;
      const lx = Math.min(Math.max(8, evt.clientX - box.left + 14), Math.max(8, box.width - tw - 8));
      const ly = Math.min(Math.max(8, evt.clientY - box.top + 14), Math.max(8, box.height - th - 8));
      tooltip.style.transform = `translate(${lx}px, ${ly}px)`;
    };
    const hideTip = () => { if (tooltip) tooltip.hidden = true; };

    for (const sec of sectorRects) {
      usedSectors.add(sec.name);
      let secEl = state.sectorNodes.get(sec.name);
      if (!secEl) {
        secEl = document.createElement('section');
        secEl.className = 'treemap-sector heat-sector';
        secEl.innerHTML = `<button type="button" class="heat-sector-heading"></button><div class="treemap-sector-body heat-stocks"></div>`;
        state.sectorNodes.set(sec.name, secEl);
        stage.append(secEl);
      } else if (!stage.contains(secEl)) {
        stage.append(secEl);
      }

      secEl.style.left = `${sec.x.toFixed(3)}%`;
      secEl.style.top = `${sec.y.toFixed(3)}%`;
      secEl.style.width = `${sec.w.toFixed(3)}%`;
      secEl.style.height = `${sec.h.toFixed(3)}%`;

      const secPxW = (sec.w / 100) * stageW;
      const secPxH = (sec.h / 100) * stageH;
      const secBodyH = Math.max(24, secPxH - 28);

      const headBtn = secEl.querySelector('.heat-sector-heading');
      const secTone = Number(sec.return_pct) > 0 ? 'positive' : Number(sec.return_pct) < 0 ? 'negative' : 'flat';
      headBtn.dataset.sector = sec.name;
      headBtn.title = drilled ? 'Thu gọn về toàn thị trường' : `${sec.name} · Phóng to ngành`;
      const showSecRet = secPxW >= 120;
      headBtn.innerHTML = `<b>${esc(sec.name)}</b>${showSecRet ? `<span class="${secTone}">${pct(sec.return_pct)}</span>` : ''}`;
      headBtn.onclick = () => {
        state.drillSector = state.drillSector === sec.name ? null : sec.name;
        render(state.discovery, state.liveQuotes);
      };

      const maxTiles = drilled ? 36 : Math.max(2, Math.min(12, Math.floor((secPxW * secBodyH) / 3600)));
      const sectorStocks = sec.allStocks.slice(0, maxTiles);
      const body = secEl.querySelector('.treemap-sector-body');
      const stockRects = squarify(sectorStocks, 0, 0, 100, 100);

      for (const st of stockRects) {
        usedStocks.add(st.ticker);
        let btn = state.stockNodes.get(st.ticker);
        if (!btn) {
          btn = document.createElement('button');
          btn.type = 'button';
          btn.dataset.ticker = st.ticker;
          state.stockNodes.set(st.ticker, btn);
        }
        if (btn.parentElement !== body) body.append(btn);

        const toneObj = heatColor(st._chg);
        const tilePxW = (st.w / 100) * secPxW;
        const tilePxH = (st.h / 100) * secBodyH;
        const sizeCls = (tilePxW >= 96 && tilePxH >= 56) ? 'tile-xl'
          : (tilePxW >= 64 && tilePxH >= 40) ? 'tile-lg'
          : (tilePxW >= 46 && tilePxH >= 30) ? 'tile-md'
          : (tilePxW >= 32 && tilePxH >= 18) ? 'tile-sm'
          : 'tile-micro';

        btn.className = `heat-stock treemap-tile ${toneObj.cls} ${sizeCls}`;
        btn.style.left = `${st.x.toFixed(3)}%`;
        btn.style.top = `${st.y.toFixed(3)}%`;
        btn.style.width = `${st.w.toFixed(3)}%`;
        btn.style.height = `${st.h.toFixed(3)}%`;
        btn.style.backgroundColor = toneObj.bg;
        btn.style.color = toneObj.fg;
        btn.setAttribute('aria-label', `${st.ticker} ${pct(st._chg)} · ${money(st._val)}`);
        btn.innerHTML = `<b>${esc(st.ticker)}</b><span>${pct(st._chg)}</span>`;
        btn.onclick = () => { hideTip(); window.X10App?.openTicker?.(st.ticker); };
        btn.onmouseenter = e => showTip(st, e);
        btn.onmousemove = e => showTip(st, e);
        btn.onmouseleave = hideTip;
      }
    }

    for (const [k, el] of state.sectorNodes) {
      if (!usedSectors.has(k)) { el.remove(); state.sectorNodes.delete(k); }
    }
    for (const [k, el] of state.stockNodes) {
      if (!usedStocks.has(k)) { el.remove(); state.stockNodes.delete(k); }
    }
  }

  window.X10Treemap = { render };
  window.addEventListener('x10:market', e => {
    if (state.discovery && e.detail?.quotes) render(state.discovery, e.detail.quotes);
  });
})();
