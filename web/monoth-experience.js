'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (v, d = 0) => v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString('vi-VN', { maximumFractionDigits: d });
  const pct = v => v == null || !Number.isFinite(Number(v)) ? '—' : `${Number(v) > 0 ? '+' : ''}${fmt(Number(v) * 100, 2)}%`;

  /* ------------------------------------------------------------------------
     1. MONOTH PRICE ALERT FLASH & STACKED TOAST SYSTEM
     ------------------------------------------------------------------------ */
  let flashEl = null, toastStack = null, flashTimer = null;
  function ensureAlertFX() {
    if (!flashEl) {
      flashEl = document.createElement('div');
      flashEl.id = 'x10-alert-flash';
      flashEl.className = 'x10-alert-flash';
      flashEl.hidden = true;
      document.body.append(flashEl);
    }
    if (!toastStack) {
      toastStack = document.createElement('div');
      toastStack.id = 'x10-toast-stack';
      toastStack.className = 'x10-toast-stack';
      toastStack.setAttribute('aria-live', 'polite');
      document.body.append(toastStack);
    }
  }

  function triggerAlertFX(alert = {}) {
    ensureAlertFX();
    const isWarning = ['CRITICAL', 'HIGH', 'WARNING', 'SELL'].includes(String(alert.severity || '').toUpperCase());
    flashEl.dataset.tone = isWarning ? 'danger' : 'accent';
    flashEl.hidden = false;
    flashEl.classList.remove('is-active');
    void flashEl.offsetWidth;
    flashEl.classList.add('is-active');
    if (flashTimer) clearTimeout(flashTimer);
    flashTimer = setTimeout(() => { flashEl.classList.remove('is-active'); flashEl.hidden = true; }, 1600);

    const toast = document.createElement('button');
    toast.type = 'button';
    toast.className = `x10-toast ${isWarning ? 'is-alert' : 'is-info'}`;
    toast.innerHTML = `<span class="x10-toast-icon" aria-hidden="true">⚡</span><span class="x10-toast-body"><strong>${esc(alert.title || 'Cảnh báo giá X10')}</strong><small>${esc(alert.body || '')}</small></span>`;
    toast.onclick = () => {
      toast.remove();
      location.hash = 'alerts';
    };
    while (toastStack.children.length >= 3) toastStack.firstElementChild.remove();
    toastStack.append(toast);
    setTimeout(() => {
      toast.classList.add('is-leaving');
      setTimeout(() => toast.remove(), 220);
    }, 5200);
  }

  window.X10AlertFX = { trigger: triggerAlertFX };
  window.addEventListener('x10:alert-triggered', e => triggerAlertFX(e.detail || {}));

  function installAlertPreviewButton() {
    const actions = document.querySelector('#alerts .panel-heading .inline');
    if (!actions || document.getElementById('preview-alert-fx')) return;
    const btn = document.createElement('button');
    btn.id = 'preview-alert-fx';
    btn.type = 'button';
    btn.className = 'subtle';
    btn.textContent = 'Thử hiệu ứng cảnh báo';
    btn.onclick = () => {
      const tk = window.X10App?.ticker?.() || 'FPT';
      triggerAlertFX({
        severity: 'CRITICAL',
        title: `Mô phỏng cảnh báo ${tk}`,
        body: `Khớp hiệu ứng cảnh báo giá trực tiếp (không ghi vào nhật ký hệ thống). Bấm để mở Cảnh báo.`,
      });
    };
    actions.prepend(btn);
  }

  /* ------------------------------------------------------------------------
     2. MONOTH FUTURES STRIP ON #overview (VN30 & VN100)
     ------------------------------------------------------------------------ */
  const stripState = { rows: [], tab: 'strip', lastFetch: 0, marketLive: Boolean(window.X10MarketStatus?.market_live) };

  function ensureFuturesStrip() {
    const ribbon = $('index-ribbon');
    if (!ribbon) return null;
    let panel = $('futures-strip-panel');
    if (!panel) {
      panel = document.createElement('section');
      panel.id = 'futures-strip-panel';
      panel.className = 'futures-strip-panel';
      panel.setAttribute('aria-label', 'Dải hợp đồng tương lai VN30 và VN100');
      panel.innerHTML = `
        <div class="futures-strip-head">
          <div class="futures-strip-title">
            <span class="futures-kicker">PHÁI SINH CHỈ SỐ</span>
            <strong>VN30 &amp; VN100</strong>
            <span id="futures-live-pill" class="futures-live-pill">SAU PHIÊN</span>
          </div>
          <div class="futures-strip-controls">
            <div class="segment futures-tabs" role="tablist">
              <button type="button" data-fstrip-tab="strip" class="selected">Dải HĐTL</button>
              <button type="button" data-fstrip-tab="basis">Chênh lệch</button>
            </div>
            <button type="button" class="futures-more subtle" data-go="derivatives">Chi tiết ↗</button>
          </div>
        </div>
        <div id="futures-strip-body" class="futures-strip-body"></div>`;
      ribbon.after(panel);
      panel.querySelectorAll('[data-fstrip-tab]').forEach(btn => {
        btn.onclick = () => {
          stripState.tab = btn.dataset.fstripTab;
          panel.querySelectorAll('[data-fstrip-tab]').forEach(b => b.classList.toggle('selected', b === btn));
          renderFuturesStrip();
        };
      });
      panel.querySelector('.futures-more').onclick = () => { location.hash = 'derivatives'; };
    }
    return panel;
  }

  function renderFuturesStrip() {
    const panel = ensureFuturesStrip();
    if (!panel) return;
    const body = $('futures-strip-body'), livePill = $('futures-live-pill');
    const rows = stripState.rows || [];
    if (!rows.length) {
      body.innerHTML = '<span class="muted">Đang tải hợp đồng tương lai VN30 &amp; VN100…</span>';
      return;
    }
    const isLive = stripState.marketLive && rows.some(r => r.status === 'OK');
    livePill.textContent = isLive ? 'TRONG PHIÊN' : 'ĐÓNG CỬA / GẦN NHẤT';
    livePill.classList.toggle('is-live', isLive);

    const pickByIndex = idx => {
      const sub = rows.filter(r => r.underlying_index === idx);
      const valid = sub.filter(r => r.display_pair && Number.isFinite(Number(r.display_pair.basis)));
      return (valid.length ? valid : sub).slice(0, 2);
    };
    const items = [...pickByIndex('VN30'), ...pickByIndex('VN100')];

    const openDerivatives = ticker => {
      const sel = $('basis-contract-select');
      if (sel) { sel.value = ticker; sel.dispatchEvent(new Event('change', { bubbles: true })); }
      location.hash = 'derivatives';
      setTimeout(() => {
        const s2 = $('basis-contract-select');
        if (s2 && s2.value !== ticker && [...s2.options].some(o => o.value === ticker)) {
          s2.value = ticker;
          s2.dispatchEvent(new Event('change', { bubbles: true }));
        }
      }, 220);
    };

    if (stripState.tab === 'strip') {
      body.className = 'futures-strip-body mode-strip';
      body.replaceChildren(...items.map(item => {
        const p = item.display_pair || {};
        const basis = Number(p.basis), hasBasis = Number.isFinite(basis);
        const cls = !hasBasis ? 'muted' : basis > 0 ? 'positive' : basis < 0 ? 'negative' : 'flat';
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'fstrip-chip';
        btn.innerHTML = `
          <span class="fstrip-sym"><b>${esc(item.ticker)}</b><small>${esc(item.underlying_index || '')}</small></span>
          <span class="fstrip-price">${fmt(p.future, 2)}</span>
          <span class="fstrip-basis ${cls}">${hasBasis ? `${basis > 0 ? '+' : ''}${fmt(basis, 2)}đ (${pct(p.basis_pct)})` : 'Chưa có cặp giá'}</span>`;
        btn.onclick = () => openDerivatives(item.ticker);
        return btn;
      }));
    } else {
      body.className = 'futures-strip-body mode-basis';
      const frontPairs = ['VN30', 'VN100'].map(idx => pickByIndex(idx)[0]).filter(Boolean);
      body.replaceChildren(...frontPairs.map(item => {
        const p = item.display_pair || {};
        const basis = Number(p.basis), hasBasis = Number.isFinite(basis);
        const cls = !hasBasis ? 'muted' : basis > 0 ? 'positive' : basis < 0 ? 'negative' : 'flat';
        const stateLbl = window.X10VI?.tr?.(p.market_state || '') || (p.market_state || '—');
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'fstrip-basis-card';
        btn.innerHTML = `
          <div class="fstrip-basis-top"><strong>${esc(item.underlying_index)} vs ${esc(item.ticker)}</strong><span class="action-pill ${basis > 0 ? 'basis-premium' : basis < 0 ? 'basis-discount' : 'basis-par'}">${esc(stateLbl)}</span></div>
          <div class="fstrip-basis-vals">
            <span>Cơ sở: <b>${fmt(p.spot, 2)}</b></span>
            <span>HĐTL: <b>${fmt(p.future, 2)}</b></span>
            <span class="${cls}">Basis: <b>${hasBasis ? `${basis > 0 ? '+' : ''}${fmt(basis, 2)} điểm (${pct(p.basis_pct)})` : '—'}</b></span>
          </div>`;
        btn.onclick = () => openDerivatives(item.ticker);
        return btn;
      }));
    }
  }

  async function refreshFuturesStrip(force = false) {
    if (!$('overview') || $('overview').hidden) return;
    if (!force && Date.now() - stripState.lastFetch < 10000 && stripState.rows.length) {
      renderFuturesStrip();
      return;
    }
    stripState.lastFetch = Date.now();
    try {
      const r = await fetch('/v1/web/derivatives', { credentials: 'same-origin' });
      if (!r.ok) return;
      const json = await r.json();
      stripState.rows = Array.isArray(json.data) ? json.data : [];
      renderFuturesStrip();
    } catch { /* keep strip graceful */ }
  }

  /* ------------------------------------------------------------------------
     3. MONOTH EXPANDABLE WATCHLIST WITH MINI-CHART & INLINE PRICE ALERT
     ------------------------------------------------------------------------ */
  const wlState = { catalog: new Map(), list: [], rules: [], expanded: null, chartInstance: null };

  async function refreshWatchRules() {
    if (!window.X10App?.identity?.()) { wlState.rules = []; return; }
    try {
      const rows = await window.X10App.request('/v1/web/alert-rules');
      wlState.rules = Array.isArray(rows) ? rows : [];
      renderMonothWatchlist();
    } catch { /* optional when logged out */ }
  }

  async function mountMiniChart(host, ticker) {
    if (wlState.chartInstance) {
      try { wlState.chartInstance.remove(); } catch {}
      wlState.chartInstance = null;
    }
    host.innerHTML = '<span class="muted" style="font-size:11px">Đang tải diễn biến 63 phiên…</span>';
    try {
      const r = await fetch(`/v1/prices?ticker=${encodeURIComponent(ticker)}&limit=63`, { credentials: 'same-origin' });
      if (!r.ok) throw Error('Không tải được lịch sử giá.');
      const json = await r.json();
      const rows = (json.data || json || [])
        .map(x => ({ time: String(x.date || '').slice(0, 10), value: Number(x.adjusted_close ?? x.close) }))
        .filter(x => x.time && Number.isFinite(x.value));
      if (rows.length < 2 || !window.LightweightCharts) {
        host.innerHTML = '<span class="muted" style="font-size:11px">Chưa đủ phiên để vẽ mini-chart.</span>';
        return;
      }
      host.replaceChildren();
      const up = rows.at(-1).value >= rows[0].value;
      const lineColor = up ? '#059669' : '#e11d48';
      const topColor = up ? 'rgba(5, 150, 105, 0.28)' : 'rgba(225, 29, 72, 0.25)';
      const bottomColor = up ? 'rgba(5, 150, 105, 0.02)' : 'rgba(225, 29, 72, 0.02)';
      const chart = window.LightweightCharts.createChart(host, {
        width: Math.max(220, host.clientWidth || 300),
        height: 98,
        rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.12, bottom: 0.12 } },
        timeScale: { borderVisible: false, visible: false },
        grid: { vertLines: { visible: false }, horzLines: { visible: false } },
        crosshair: { horzLine: { visible: false } },
      });
      const area = chart.addSeries(window.LightweightCharts.AreaSeries, {
        lineColor, topColor, bottomColor, lineWidth: 2, priceLineVisible: false, lastValueVisible: true,
      });
      area.setData(rows);
      chart.timeScale().fitContent();
      wlState.chartInstance = chart;
      if (window.X10ChartTooltip) {
        window.X10ChartTooltip.attach(chart, host, [{ series: area, label: ticker, format: v => `${fmt(v)} đ` }], { compact: true });
      }
    } catch (e) {
      host.innerHTML = `<span class="muted" style="font-size:11px">${esc(e.message)}</span>`;
    }
  }

  function renderMonothWatchlist() {
    const host = $('watchlist');
    if (!host) return;
    if (!window.X10App?.identity?.()) return;
    if (!wlState.list.length) return;

    host.replaceChildren();
    const listWrap = document.createElement('div');
    listWrap.className = 'monoth-watchlist';

    wlState.list.forEach(ticker => {
      const info = wlState.catalog.get(ticker) || {};
      const price = info.price_vnd ?? info.close ?? null;
      const chg = info.change_pct ?? null;
      const cls = chg == null ? 'muted' : Number(chg) > 0 ? 'positive' : Number(chg) < 0 ? 'negative' : 'flat';
      const tickerRules = wlState.rules.filter(r => r.ticker === ticker && r.enabled);
      const isExpanded = wlState.expanded === ticker;

      const wrap = document.createElement('div');
      wrap.className = `mwatch-item ${isExpanded ? 'is-expanded' : ''}`;

      const row = document.createElement('div');
      row.className = 'mwatch-row';
      row.innerHTML = `
        <button type="button" class="mwatch-toggle" aria-expanded="${isExpanded}">
          <span class="mwatch-chevron" aria-hidden="true">▶</span>
          <strong>${esc(ticker)}</strong>
          ${tickerRules.length ? `<span class="mwatch-alert-dot" title="Có ${tickerRules.length} cảnh báo đang bật"></span>` : ''}
        </button>
        <span class="mwatch-price">${fmt(price)}</span>
        <span class="mwatch-chg ${cls}">${pct(chg)}</span>
        <span class="mwatch-signal">${esc(window.X10VI?.tr?.(info.final_action || info.signal || 'Theo dõi') || 'Theo dõi')}</span>
        <button type="button" class="mwatch-remove subtle" aria-label="Bỏ theo dõi ${esc(ticker)}">Bỏ</button>`;

      row.querySelector('.mwatch-toggle').onclick = () => {
        wlState.expanded = isExpanded ? null : ticker;
        renderMonothWatchlist();
      };
      row.querySelector('.mwatch-remove').onclick = async () => {
        await window.X10App.request('/v1/web/watchlist', { ticker, enabled: false });
        const next = await window.X10App.getWatchlist();
        wlState.list = next;
        if (wlState.expanded === ticker) wlState.expanded = null;
        window.dispatchEvent(new CustomEvent('x10:watchlist', { detail: next }));
      };
      wrap.append(row);

      if (isExpanded) {
        const drawer = document.createElement('div');
        drawer.className = 'mwatch-drawer';
        const defaultTarget = Number.isFinite(Number(price)) ? Math.round(Number(price) * 1.03 / 100) * 100 : 50000;
        drawer.innerHTML = `
          <div class="mwatch-chart"></div>
          <form class="mwatch-alert-form">
            <select aria-label="Điều kiện cảnh báo">
              <option value="price_above">Giá vượt</option>
              <option value="price_below">Giá dưới</option>
            </select>
            <input type="number" min="100" step="100" value="${defaultTarget}" aria-label="Ngưỡng giá VND" required>
            <button type="submit">Đặt cảnh báo</button>
            <button type="button" class="subtle mwatch-open">Mở ${esc(ticker)} ↗</button>
          </form>
          <div class="mwatch-rule-status muted"></div>`;

        drawer.querySelector('.mwatch-open').onclick = () => window.X10App?.openTicker?.(ticker);
        const statusEl = drawer.querySelector('.mwatch-rule-status');
        if (tickerRules.length) {
          statusEl.textContent = `Đang bật ${tickerRules.length} quy tắc: ` + tickerRules.map(r => `${r.kind === 'price_above' ? '≥' : '≤'} ${fmt(r.threshold)}đ`).join(' · ');
        }
        drawer.querySelector('.mwatch-alert-form').onsubmit = async e => {
          e.preventDefault();
          const kind = e.target.querySelector('select').value;
          const threshold = Number(e.target.querySelector('input').value);
          if (!Number.isFinite(threshold) || threshold <= 0) return;
          try {
            await window.X10App.request('/v1/web/alert-rule', { ticker, kind, threshold });
            statusEl.textContent = `Đã lưu cảnh báo ${ticker} ${kind === 'price_above' ? 'vượt' : 'dưới'} ${fmt(threshold)} VND.`;
            await refreshWatchRules();
          } catch (err) {
            statusEl.textContent = err.message;
          }
        };
        wrap.append(drawer);
        requestAnimationFrame(() => mountMiniChart(drawer.querySelector('.mwatch-chart'), ticker));
      }

      listWrap.append(wrap);
    });
    host.replaceChildren(listWrap);
  }

  window.addEventListener('x10:discovery-catalog', e => {
    wlState.catalog = new Map((e.detail || []).map(x => [x.ticker, x]));
    renderMonothWatchlist();
  });
  window.addEventListener('x10:watchlist', e => {
    wlState.list = Array.isArray(e.detail) ? e.detail : [];
    renderMonothWatchlist();
    refreshWatchRules();
  });
  window.addEventListener('x10:identity', () => { wlState.expanded = null; wlState.rules = []; refreshWatchRules(); });
  window.addEventListener('x10:market', () => refreshFuturesStrip(false));
  window.addEventListener('x10:status', e => { stripState.marketLive = Boolean(e.detail?.market_live); renderFuturesStrip(); });
  window.addEventListener('x10:derivatives-data', e => {
    if (Array.isArray(e.detail)) { stripState.rows = e.detail; stripState.lastFetch = Date.now(); renderFuturesStrip(); }
  });
  window.addEventListener('x10:view', e => {
    if (e.detail?.view === 'overview') refreshFuturesStrip(false);
    if (e.detail?.view === 'alerts') installAlertPreviewButton();
  });

  ensureAlertFX();
  installAlertPreviewButton();
  if (!$('overview')?.hidden) refreshFuturesStrip(true);
})();
