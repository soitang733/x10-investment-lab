'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fin = v => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v));
  const fmt = (v, d = 0) => fin(v) ? Number(v).toLocaleString('vi-VN', { maximumFractionDigits: d }) : '—';
  const pct = (v, d = 2) => fin(v) ? `${Number(v) > 0 ? '+' : ''}${fmt(Number(v) * 100, d)}%` : '—';
  const money = v => {
    if (!fin(v)) return '—';
    const x = Number(v);
    if (Math.abs(x) >= 1e12) return `${fmt(x / 1e12, 2)} nghìn tỷ`;
    if (Math.abs(x) >= 1e9) return `${fmt(x / 1e9, 1)} tỷ`;
    if (Math.abs(x) >= 1e6) return `${fmt(x / 1e6, 1)} tr`;
    return fmt(x);
  };
  const get = async url => {
    const r = await fetch(url, { credentials: 'same-origin', signal: AbortSignal.timeout(15000) });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return (await r.json()).data;
  };
  const currentView = () => (location.hash.slice(1) || 'overview');

  let cachedMarket = null;
  let cachedCatalog = [];
  let marketLive = Boolean(window.X10MarketStatus?.market_live);
  window.addEventListener('x10:market', e => { cachedMarket = e.detail; });
  window.addEventListener('x10:discovery-catalog', e => { cachedCatalog = Array.isArray(e.detail) ? e.detail : []; });

  /* ========================================================================
     1. #overview — Market Intelligence Pro (VN-Index Impact, 12 Sectors, Foreign)
     ======================================================================== */
  let lastMproFetch = 0;
  let mproInFlight = false;

  function ensureMarketProPanel() {
    const sectorHost = $('sector-map')?.closest('article');
    if (!sectorHost) return null;
    let panel = $('x10-market-pro-panel');
    if (!panel) {
      panel = document.createElement('article');
      panel.id = 'x10-market-pro-panel';
      panel.className = 'panel x10-mpro-panel';
      panel.innerHTML = `
        <div class="x10-mpro-head">
          <div>
            <span class="section-kicker">MARKET INTELLIGENCE · FIREANT + SSI</span>
            <h2>Tác động chỉ số · Sức mạnh 12 ngành · Khối ngoại</h2>
          </div>
          <span class="muted" id="x10-mpro-status">Đang đồng bộ…</span>
        </div>
        <div class="x10-mpro-grid">
          <section class="x10-mpro-card" id="x10-mpro-impact">
            <div class="x10-mpro-card-top"><h3>Tác động VN-Index</h3><small id="x10-mpro-ref">Điểm ước tính</small></div>
            <div id="x10-mpro-impact-body" class="empty">Đang tính toán mức đóng góp…</div>
          </section>
          <section class="x10-mpro-card" id="x10-mpro-sectors">
            <div class="x10-mpro-card-top"><h3>Dẫn dắt 12 nhóm ngành</h3><small>Bấm để lọc ngành</small></div>
            <div id="x10-mpro-sectors-body" class="empty">Đang tổng hợp ngành…</div>
          </section>
          <section class="x10-mpro-card" id="x10-mpro-foreign">
            <div class="x10-mpro-card-top"><h3>Khối ngoại SSI</h3><small id="x10-mpro-ftime">SSI gần nhất</small></div>
            <div id="x10-mpro-foreign-body" class="empty">Đang đọc dòng tiền ngoại…</div>
          </section>
        </div>`;
      sectorHost.before(panel);
    }
    return panel;
  }

  function renderMarketPro(data) {
    const panel = ensureMarketProPanel();
    if (!panel || !data) return;

    const st = $('x10-mpro-status');
    if (st) {
      const timeTxt = data.as_of && String(data.as_of).includes('T')
        ? new Date(data.as_of).toLocaleTimeString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })
        : String(data.as_of || '');
      st.textContent = `${data.live_quotes_count || 0} mã SSI ${marketLive ? 'trong phiên' : 'gần nhất'} · cập nhật ${timeTxt}`;
    }

    // 1. VN-Index Impact
    const imp = data.vnindex_impact || {};
    const refEl = $('x10-mpro-ref');
    if (refEl && imp.vnindex_ref) refEl.textContent = `Mốc ${fmt(imp.vnindex_ref, 2)} · ${imp.live_count || 0} mã ${marketLive ? 'trong phiên' : 'gần nhất'}`;
    const gainers = imp.gainers || [];
    const losers = imp.losers || [];
    const maxAbsImp = Math.max(0.05, ...gainers.map(x => Math.abs(x.impact_points || 0)), ...losers.map(x => Math.abs(x.impact_points || 0)));
    const impBody = $('x10-mpro-impact-body');
    if (impBody) {
      if (!gainers.length && !losers.length) {
        impBody.textContent = 'Chưa có biến động đóng góp VN-Index.';
      } else {
        const colHtml = (rows, isUp) => rows.slice(0, 6).map(r => {
          const w = Math.min(100, Math.round((Math.abs(r.impact_points) / maxAbsImp) * 100));
          return `<button type="button" class="x10-impact-row" data-pro-ticker="${esc(r.ticker)}" title="${esc(r.company_name || '')} (${pct(r.change_pct)})">
            <i class="x10-impact-fill ${isUp ? 'is-up' : 'is-down'}" style="width:${w}%"></i>
            <b>${esc(r.ticker)}</b>
            <span class="${isUp ? 'positive' : 'negative'}">${isUp ? '+' : ''}${fmt(r.impact_points, 2)}</span>
          </button>`;
        }).join('') || '<span class="muted">—</span>';
        impBody.className = 'x10-impact-split';
        impBody.innerHTML = `<div class="x10-impact-col">${colHtml(gainers, true)}</div><div class="x10-impact-col">${colHtml(losers, false)}</div>`;
        impBody.querySelectorAll('[data-pro-ticker]').forEach(btn => {
          btn.onclick = () => window.X10App?.openTicker?.(btn.dataset.proTicker);
        });
      }
    }

    // 2. 12 Sector Leaders
    const secs = data.sector_leaders || [];
    const maxSecRet = Math.max(0.005, ...secs.map(s => Math.abs(s.return_pct || 0)));
    const secBody = $('x10-mpro-sectors-body');
    if (secBody) {
      secBody.className = 'x10-sector-list';
      secBody.innerHTML = secs.slice(0, 12).map(s => {
        const ret = Number(s.return_pct || 0);
        const w = Math.min(100, Math.max(6, Math.round((Math.abs(ret) / maxSecRet) * 100)));
        const col = ret > 0 ? '#10b981' : ret < 0 ? '#ef4444' : '#94a3b8';
        return `<button type="button" class="x10-sector-row" data-pro-sector="${esc(s.name)}" title="GTGD: ${money(s.trading_value)} · ${s.advancing}↑ / ${s.declining}↓">
          <span class="x10-sector-name">${esc(s.name)}</span>
          <span class="x10-sector-bar"><i style="width:${w}%;background:${col}"></i></span>
          <span class="x10-sector-val ${ret > 0 ? 'positive' : ret < 0 ? 'negative' : 'flat'}">${pct(ret)}</span>
        </button>`;
      }).join('');
      secBody.querySelectorAll('[data-pro-sector]').forEach(btn => {
        btn.onclick = () => {
          window.X10Discovery?.applyPatch?.({ sector: btn.dataset.proSector });
          location.hash = 'market';
        };
      });
    }

    // 3. Foreign Flow Top
    const ft = data.foreign_top || {};
    const fBuy = ft.net_buy || [];
    const fSell = ft.net_sell || [];
    const maxNet = Math.max(1e6, ...fBuy.map(x => Math.abs(x.net_value || 0)), ...fSell.map(x => Math.abs(x.net_value || 0)));
    const fTimeEl = $('x10-mpro-ftime');
    if (fTimeEl && ft.as_of) fTimeEl.textContent = new Date(ft.as_of).toLocaleTimeString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
    const fBody = $('x10-mpro-foreign-body');
    if (fBody) {
      if (!fBuy.length && !fSell.length) {
        fBody.textContent = 'Chưa nhận được dòng tiền khối ngoại từ phiên SSI.';
      } else {
        const fCol = (rows, isBuy) => rows.slice(0, 5).map(r => {
          const w = Math.min(100, Math.round((Math.abs(r.net_value) / maxNet) * 100));
          return `<button type="button" class="x10-impact-row" data-pro-ticker="${esc(r.ticker)}">
            <i class="x10-impact-fill ${isBuy ? 'is-up' : 'is-down'}" style="width:${w}%"></i>
            <b>${esc(r.ticker)}</b>
            <span class="${isBuy ? 'positive' : 'negative'}">${isBuy ? '+' : ''}${money(r.net_value)}</span>
          </button>`;
        }).join('') || '<span class="muted">—</span>';
        const netCls = (ft.total_net || 0) >= 0 ? 'positive' : 'negative';
        fBody.className = '';
        fBody.innerHTML = `
          <div class="x10-foreign-summary">
            <span>Mua: <b class="positive">${money(ft.total_buy)}</b></span>
            <span>Bán: <b class="negative">${money(ft.total_sell)}</b></span>
            <span>Ròng: <b class="${netCls}">${money(ft.total_net)}</b></span>
          </div>
          <div class="x10-impact-split" style="margin-top:8px">
            <div class="x10-impact-col">${fCol(fBuy, true)}</div>
            <div class="x10-impact-col">${fCol(fSell, false)}</div>
          </div>`;
        fBody.querySelectorAll('[data-pro-ticker]').forEach(btn => {
          btn.onclick = () => window.X10App?.openTicker?.(btn.dataset.proTicker);
        });
      }
    }
  }

  async function refreshMarketPro(force = false) {
    if (currentView() !== 'overview') return;
    if (mproInFlight || (!force && Date.now() - lastMproFetch < 8000)) return;
    mproInFlight = true;
    lastMproFetch = Date.now();
    try {
      const data = await get('/v1/web/market-pro');
      renderMarketPro(data);
    } catch {
      // Keep previous data silently on transient network hiccup
    } finally {
      mproInFlight = false;
    }
  }

  /* ========================================================================
     2. #stock — Live Trading Desk (Order Book + Active Buy/Sell + Tape + 10P Foreign)
     ======================================================================== */
  let deskTicker = '';
  let deskInFlight = false;
  let lastDeskFetch = 0;

  function ensureStockDesk() {
    const rightPanel = document.querySelector('#stock .stock-primary-grid > .panel:nth-child(2)');
    if (!rightPanel) return null;
    let desk = $('x10-stock-desk');
    if (!desk) {
      desk = document.createElement('div');
      desk.id = 'x10-stock-desk';
      desk.className = 'x10-stock-desk';
      desk.innerHTML = `
        <div class="x10-desk-head">
          <h3>Sổ lệnh & Khớp lệnh live (SSI)</h3>
          <span class="muted" id="x10-desk-clock" style="font-size:10.5px">Đang kết nối…</span>
        </div>
        <div id="x10-desk-book" class="muted" style="font-size:11.5px">Đang nạp 3 bước giá…</div>
        <div class="x10-active-bar-wrap" id="x10-desk-active"></div>
        <div class="x10-tape-scroll" id="x10-desk-tape"></div>`;
      rightPanel.append(desk);
    }
    return desk;
  }

  async function refreshStockDesk(force = false) {
    if (currentView() !== 'stock') return;
    const sym = window.X10App?.ticker?.() || '';
    if (!sym || deskInFlight) return;
    if (!force && sym === deskTicker && Date.now() - lastDeskFetch < 3500) return;
    const desk = ensureStockDesk();
    if (!desk) return;
    deskTicker = sym;
    deskInFlight = true;
    lastDeskFetch = Date.now();
    try {
      const [book, tape, fhist] = await Promise.all([
        get(`/v1/web/liquidity?ticker=${encodeURIComponent(sym)}`).catch(() => null),
        get(`/v1/web/tape?ticker=${encodeURIComponent(sym)}&limit=35`).catch(() => null),
        get(`/v1/web/foreign-history?ticker=${encodeURIComponent(sym)}`).catch(() => null),
      ]);
      if (sym !== (window.X10App?.ticker?.() || sym)) return;

      const clockEl = $('x10-desk-clock');
      const ts = tape?.as_of || book?.as_of;
      if (clockEl) {
        clockEl.textContent = ts
          ? `${book?.fresh && marketLive ? 'SSI trong phiên · ' : 'SSI gần nhất · '}${new Date(ts).toLocaleTimeString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}`
          : 'Chờ dữ liệu SSI';
      }

      const bookEl = $('x10-desk-book');
      if (bookEl) {
        const bids = book?.bids || [];
        const asks = book?.asks || [];
        const maxLen = Math.max(bids.length, asks.length);
        if (!maxLen) {
          bookEl.textContent = book?.reason || 'Chưa có độ sâu 3 bước giá SSI cho mã này (đang đăng ký…).';
        } else {
          const rows = Array.from({ length: maxLen }, (_, i) => {
            const b = bids[i], a = asks[i];
            return `<tr>
              <td>${fmt(b?.quantity)}</td>
              <td class="positive" style="font-weight:700">${fmt(b?.price)}</td>
              <td class="negative" style="font-weight:700">${fmt(a?.price)}</td>
              <td>${fmt(a?.quantity)}</td>
            </tr>`;
          }).join('');
          const obiPct = book?.obi != null ? `${fmt(book.obi * 100, 1)}%` : '—';
          bookEl.innerHTML = `<table class="x10-desk-table">
            <thead><tr><th>KL mua</th><th>Mua</th><th>Bán</th><th>KL bán</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
          <div style="display:flex;justify-content:space-between;font-size:10.5px;color:var(--muted);margin-top:4px">
            <span>OBI: <b>${obiPct}</b></span>
            <span>Spread: <b>${book?.spread != null ? fmt(book.spread) : '—'}</b></span>
          </div>`;
        }
      }

      const activeEl = $('x10-desk-active');
      if (activeEl) {
        const bVol = Number(tape?.active_buy_vol || 0);
        const sVol = Number(tape?.active_sell_vol || 0);
        const tot = bVol + sVol;
        if (tot > 0) {
          const bPct = Math.round((bVol / tot) * 100);
          activeEl.innerHTML = `
            <div class="x10-active-labels">
              <span class="positive">Mua CĐ: ${fmt(bVol)} (${bPct}%)</span>
              <span class="negative">Bán CĐ: ${fmt(sVol)} (${100 - bPct}%)</span>
            </div>
            <div class="x10-active-track">
              <div class="x10-active-buy" style="width:${bPct}%"></div>
              <div class="x10-active-sell" style="width:${100 - bPct}%"></div>
            </div>`;
        } else {
          activeEl.innerHTML = `<div class="muted" style="font-size:11px">Mua/Bán chủ động sẽ tự cập nhật khi có tick khớp lệnh SSI.</div>`;
        }
      }

      const tapeEl = $('x10-desk-tape');
      if (tapeEl) {
        const ticks = tape?.trades || [];
        if (!ticks.length) {
          tapeEl.innerHTML = '<div style="padding:10px;font-size:11px;color:var(--muted)">Chưa có lịch sử tick khớp lệnh trong phiên.</div>';
        } else {
          const rows = ticks.slice(0, 25).map(t => {
            const tm = new Date(t.time).toLocaleTimeString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
            const cls = t.side === 'BUY' ? 'is-buy' : t.side === 'SELL' ? 'is-sell' : 'is-neutral';
            const lbl = t.side === 'BUY' ? 'MUA' : t.side === 'SELL' ? 'BÁN' : '—';
            const pCls = t.change_pct > 0 ? 'positive' : t.change_pct < 0 ? 'negative' : '';
            return `<tr>
              <td class="muted">${esc(tm)}</td>
              <td class="${pCls}" style="font-weight:700">${fmt(t.price)}</td>
              <td>${t.quantity > 0 ? fmt(t.quantity) : '—'}</td>
              <td><span class="x10-tape-badge ${cls}">${lbl}</span></td>
            </tr>`;
          }).join('');
          tapeEl.innerHTML = `<table class="x10-desk-table">
            <thead><tr><th>Giờ</th><th>Giá</th><th>KL</th><th>Chiều</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>`;
        }
      }

      // 10-Session Foreign Net Flow chart in #ssi-profile
      renderStockForeignChart(sym, fhist?.items || []);
    } finally {
      deskInFlight = false;
    }
  }

  function renderStockForeignChart(sym, items) {
    const ssiHost = $('ssi-profile');
    if (!ssiHost) return;
    let panel = $('x10-stock-foreign');
    if (!panel) {
      panel = document.createElement('div');
      panel.id = 'x10-stock-foreign';
      panel.className = 'x10-foreign-panel';
      ssiHost.append(panel);
    }
    const recent = (items || []).slice(-12);
    if (!recent.length) {
      panel.innerHTML = `<h4>Dòng tiền khối ngoại 10–12 phiên (${esc(sym)})</h4><p class="muted">Chưa có chuỗi giao dịch khối ngoại cho mã này.</p>`;
      return;
    }
    const maxAbs = Math.max(1e6, ...recent.map(r => Math.abs(r.net_value || 0)));
    const sumNet = recent.reduce((acc, r) => acc + Number(r.net_value || 0), 0);
    const bars = recent.map(r => {
      const net = Number(r.net_value || 0);
      const h = Math.max(6, Math.round((Math.abs(net) / maxAbs) * 70));
      const col = net >= 0 ? '#10b981' : '#ef4444';
      const lbl = String(r.date || '').slice(5).replace('-', '/');
      return `<div class="x10-fbar-col" title="${esc(r.date)}: Mua ${money(r.buy_value)} · Bán ${money(r.sell_value)} · Ròng ${money(net)}">
        <span style="color:${col};font-weight:700">${net >= 0 ? '+' : ''}${fmt(net / 1e9, 1)}t</span>
        <div class="x10-fbar-fill" style="height:${h}px;background:${col}"></div>
        <span class="muted">${esc(lbl)}</span>
      </div>`;
    }).join('');
    panel.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap">
      <h4 style="margin:0;font-size:13.5px">Khối ngoại Mua/Bán ròng (${recent.length} phiên · ${esc(sym)})</h4>
      <span class="${sumNet >= 0 ? 'positive' : 'negative'}" style="font-size:12px;font-weight:750">Tổng ròng: ${sumNet >= 0 ? '+' : ''}${money(sumNet)}</span>
    </div>
    <div class="x10-foreign-bars">${bars}</div>`;
  }

  /* ========================================================================
     3. #market — Screener Pro Fundamental & Technical Filters
     ======================================================================== */
  function ensureScreenerPro() {
    const presets = document.querySelector('#market .discovery-presets');
    if (!presets || $('x10-screener-pro')) return;
    const bar = document.createElement('div');
    bar.id = 'x10-screener-pro';
    bar.className = 'x10-screener-pro';
    bar.innerHTML = `
      <label><span>P/E tối đa</span><input id="pro-max-pe" type="number" min="1" step="0.5" placeholder="VD: 12"></label>
      <label><span>P/B tối đa</span><input id="pro-max-pb" type="number" min="0.1" step="0.1" placeholder="VD: 2.0"></label>
      <label><span>ROE ≥ (%)</span><input id="pro-min-roe" type="number" min="0" step="1" placeholder="VD: 15"></label>
      <label><span>Vốn hóa ≥ (nghìn tỷ)</span><input id="pro-min-cap" type="number" min="0" step="1" placeholder="VD: 10"></label>
      <label><span>Đột biến KL ≥ (x)</span><input id="pro-min-vr" type="number" min="0.5" step="0.1" placeholder="VD: 1.5"></label>
      <label class="x10-screener-check"><input id="pro-bo20" type="checkbox"> Vượt đỉnh 20P</label>
      <label class="x10-screener-check"><input id="pro-fgbuy" type="checkbox"> Khối ngoại mua ròng</label>`;
    presets.before(bar);

    const numBind = (id, key) => {
      const el = $(id);
      if (!el) return;
      el.addEventListener('input', () => {
        const raw = el.value.trim();
        const val = raw === '' ? null : Number(raw);
        window.X10Discovery?.applyPatch?.({ [key]: Number.isFinite(val) && val > 0 ? val : null });
      });
    };
    numBind('pro-max-pe', 'maxPe');
    numBind('pro-max-pb', 'maxPb');
    numBind('pro-min-roe', 'minRoe');
    numBind('pro-min-cap', 'minCap');
    numBind('pro-min-vr', 'minVolRatio');
    $('pro-bo20')?.addEventListener('change', e => window.X10Discovery?.applyPatch?.({ onlyBreakout20: e.target.checked }));
    $('pro-fgbuy')?.addEventListener('change', e => window.X10Discovery?.applyPatch?.({ onlyForeignBuy: e.target.checked }));

    window.addEventListener('x10:filters-reset', () => {
      for (const id of ['pro-max-pe', 'pro-max-pb', 'pro-min-roe', 'pro-min-cap', 'pro-min-vr']) {
        if ($(id)) $(id).value = '';
      }
      if ($('pro-bo20')) $('pro-bo20').checked = false;
      if ($('pro-fgbuy')) $('pro-fgbuy').checked = false;
    });
  }

  /* ========================================================================
     4. #derivatives — SSI iBoard Futures Candlestick Chart + Live Order Book
     ======================================================================== */
  const derivState = { contract: '', interval: '1d', chart: null, loading: false };

  function ensureDerivativesDesk() {
    const derivSec = $('derivatives');
    const anchor = $('basis-history-note')?.previousElementSibling || $('basis-chart');
    if (!derivSec || !anchor) return null;
    let desk = $('x10-deriv-desk');
    if (!desk) {
      desk = document.createElement('div');
      desk.id = 'x10-deriv-desk';
      desk.className = 'x10-deriv-desk';
      desk.innerHTML = `
        <section class="x10-deriv-card">
          <h4 id="x10-deriv-chart-title">Biểu đồ hợp đồng tương lai</h4>
          <div id="x10-deriv-chart-host"></div>
        </section>
        <section class="x10-deriv-card">
          <h4 id="x10-deriv-book-title">Sổ lệnh 3 bước giá HĐTL</h4>
          <div id="x10-deriv-book-host" class="empty">Đang đọc sổ lệnh HĐTL…</div>
        </section>`;
      anchor.before(desk);
    }
    return desk;
  }

  async function refreshDerivativesDesk(contract, force = false) {
    if (currentView() !== 'derivatives' || !contract) return;
    const desk = ensureDerivativesDesk();
    if (!desk) return;

    const titleEl = $('x10-deriv-chart-title');
    if (titleEl) titleEl.textContent = `Biểu đồ nến ${contract} (${({ '1d': 'Ngày', '1w': 'Tuần', '1M': 'Tháng' })[derivState.interval] || derivState.interval})`;
    const bTitle = $('x10-deriv-book-title');
    if (bTitle) bTitle.textContent = `Sổ lệnh 3 bước giá · ${contract}`;

    const needChart = force || contract !== derivState.contract;
    derivState.contract = contract;

    try {
      const book = await get(`/v1/web/liquidity?ticker=${encodeURIComponent(contract)}`).catch(() => null);
      const bookHost = $('x10-deriv-book-host');
      if (bookHost) {
        const bids = book?.bids || [], asks = book?.asks || [];
        const maxLen = Math.max(bids.length, asks.length);
        if (!maxLen) {
          bookHost.className = 'empty';
          bookHost.textContent = book?.reason || 'Chưa có bước giá SSI cho hợp đồng này.';
        } else {
          bookHost.className = '';
          const rows = Array.from({ length: maxLen }, (_, i) => {
            const b = bids[i], a = asks[i];
            return `<tr>
              <td>${fmt(b?.quantity)}</td>
              <td class="positive" style="font-weight:700">${fmt(b?.price, 1)}</td>
              <td class="negative" style="font-weight:700">${fmt(a?.price, 1)}</td>
              <td>${fmt(a?.quantity)}</td>
            </tr>`;
          }).join('');
          bookHost.innerHTML = `<table class="x10-desk-table">
            <thead><tr><th>KL mua</th><th>Mua</th><th>Bán</th><th>KL bán</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
          <div style="display:flex;justify-content:space-between;font-size:11px;color:var(--muted);margin-top:8px">
            <span>OBI: <b>${book?.obi != null ? `${fmt(book.obi * 100, 1)}%` : '—'}</b></span>
            <span>Midpoint: <b>${book?.midpoint != null ? fmt(book.midpoint, 1) : '—'}</b></span>
          </div>`;
        }
      }
    } catch {}

    if (needChart && window.X10TVProChart && $('x10-deriv-chart-host')) {
      try {
        const data = await get(`/v1/web/chart?ticker=${encodeURIComponent(contract)}&interval=${encodeURIComponent(derivState.interval)}`);
        const bars = data?.bars || [];
        if (contract !== derivState.contract) return;
        const host = $('x10-deriv-chart-host');
        if (!bars.length) {
          if (derivState.chart) { derivState.chart.destroy(); derivState.chart = null; }
          host.innerHTML = '<p class="empty">Chưa đủ nến lịch sử cho hợp đồng này.</p>';
          return;
        }
        const meta = { ticker: contract, interval: derivState.interval, timeframes: ['1d', '1w', '1M'], digits: 1, compact: true, rangeSessions: derivState.interval === '1d' ? 63 : 'all' };
        if (!derivState.chart) {
          derivState.chart = window.X10TVProChart.mount(host, {
            ...meta,
            bars,
            onIntervalChange: nextTf => {
              derivState.interval = nextTf;
              refreshDerivativesDesk(derivState.contract, true);
            },
          });
        } else {
          derivState.chart.setData(bars, meta);
        }
      } catch {}
    }
  }

  window.addEventListener('x10:derivatives-view', e => {
    const sel = e.detail?.selected;
    if (sel) refreshDerivativesDesk(sel, sel !== derivState.contract);
  });

  /* ========================================================================
     5. Global Command Palette (Ctrl + K) — FireAnt Terminal Style
     ======================================================================== */
  const SCREENS = [
    { kind: 'screen', code: 'THỊ TRƯỜNG', label: 'Nhịp thị trường (Tổng quan)', sub: 'Heatmap 12 ngành · Tác động VN-Index · SSI iBoard', run: () => { location.hash = 'overview'; } },
    { kind: 'screen', code: 'CỔ PHIẾU', label: 'Phân tích cổ phiếu & Sổ lệnh', sub: 'Biểu đồ TradingView Pro · Khớp lệnh · FA/TA', run: () => { location.hash = 'stock'; } },
    { kind: 'screen', code: 'BỘ LỌC', label: 'Bộ lọc cổ phiếu Pro', sub: 'Lọc P/E, P/B, ROE, Vốn hóa, Đột biến KL, X10', run: () => { location.hash = 'market'; } },
    { kind: 'screen', code: 'PHÁI SINH', label: 'Phái sinh VN30 & VN100', sub: 'Chênh lệch Basis · Biểu đồ HĐTL · Sổ lệnh', run: () => { location.hash = 'derivatives'; } },
    { kind: 'screen', code: 'CHIẾN LƯỢC', label: 'Xếp hạng & Backtest X10', sub: 'Danh mục mô hình · Hiệu suất lịch sử', run: () => { location.hash = 'strategy'; } },
    { kind: 'screen', code: 'DANH MỤC', label: 'Sức khỏe danh mục & VaR', sub: 'Rủi ro tập trung · Stress test', run: () => { location.hash = 'portfolio'; } },
    { kind: 'screen', code: 'GIAO DỊCH', label: 'Giao dịch mô phỏng (Paper)', sub: 'Kiểm tra độ sâu & Đặt lệnh giả lập', run: () => { location.hash = 'trading'; } },
    { kind: 'screen', code: 'CẢNH BÁO', label: 'Trung tâm cảnh báo thông minh', sub: 'Giá vượt ngưỡng · OBI · Basis HĐTL', run: () => { location.hash = 'alerts'; } },
    { kind: 'screen', code: 'TRỢ LÝ AI', label: 'Trợ lý giải thích thị trường', sub: 'Phân tích AI có trích dẫn nguồn dữ liệu', run: () => { location.hash = 'ai'; } },
    { kind: 'preset', code: 'GIÁ TRỊ', label: 'Preset: Cổ phiếu giá trị (P/E ≤ 12 & ROE ≥ 15%)', sub: 'Mở bộ lọc định giá hấp dẫn + hiệu quả vốn cao', run: () => { window.X10Discovery?.setThesis?.('value_gem'); location.hash = 'market'; } },
    { kind: 'preset', code: 'VƯỢT ĐỈNH', label: 'Preset: Cổ phiếu vượt đỉnh 20 phiên', sub: 'Mở bộ lọc breakout giá đóng cửa 20 phiên', run: () => { window.X10Discovery?.setThesis?.('breakout_20'); location.hash = 'market'; } },
    { kind: 'preset', code: 'KHỐI NGOẠI', label: 'Preset: Khối ngoại đang mua ròng live', sub: 'Lọc các mã có dòng tiền ngoại dương trong phiên', run: () => { window.X10Discovery?.setThesis?.('foreign_buy'); location.hash = 'market'; } },
  ];

  function setupCommandPalette() {
    const actionsEl = document.querySelector('.top-actions');
    if (actionsEl && !$('x10-cmdk-btn')) {
      const trig = document.createElement('button');
      trig.type = 'button';
      trig.id = 'x10-cmdk-btn';
      trig.className = 'x10-cmdk-btn';
      trig.innerHTML = '<span>Tìm nhanh</span><kbd>Ctrl+K</kbd>';
      actionsEl.prepend(trig);
      trig.onclick = () => openCmdk();
    }

    let backdrop = $('x10-cmdk-backdrop');
    if (!backdrop) {
      backdrop = document.createElement('div');
      backdrop.id = 'x10-cmdk-backdrop';
      backdrop.className = 'x10-cmdk-backdrop';
      backdrop.hidden = true;
      backdrop.innerHTML = `
        <div class="x10-cmdk-modal" role="dialog" aria-modal="true" aria-label="Tìm nhanh cổ phiếu, ngành và màn hình">
          <div class="x10-cmdk-input-wrap">
            <span style="font-size:15px">⌘</span>
            <input id="x10-cmdk-input" class="x10-cmdk-input" type="search" placeholder="Gõ mã cổ phiếu (VD: FPT, VCB), tên ngành hoặc màn hình…" autocomplete="off">
            <button type="button" id="x10-cmdk-close" class="subtle" style="min-height:28px;padding:4px 9px;font-size:11px">ESC</button>
          </div>
          <div id="x10-cmdk-results" class="x10-cmdk-results"></div>
          <div class="x10-cmdk-foot">
            <span>↑↓ chọn · Enter mở ngay · Esc đóng</span>
            <span id="x10-cmdk-count">704 mã sẵn sàng</span>
          </div>
        </div>`;
      document.body.append(backdrop);
    }

    const input = $('x10-cmdk-input');
    const resultsEl = $('x10-cmdk-results');
    const countEl = $('x10-cmdk-count');
    let visibleItems = [];
    let activeIdx = 0;

    function buildResults(queryRaw) {
      const q = String(queryRaw || '').trim().toLowerCase();
      const liveMap = new Map((cachedMarket?.quotes || []).map(x => [x.ticker, x]));
      const cat = cachedCatalog.length ? cachedCatalog : (window.X10Discovery?.getCatalog?.()?.items || []);
      if (countEl) countEl.textContent = `${fmt(cat.length || 0)} mã cổ phiếu`;

      const out = [];
      const stocks = cat
        .filter(r => !q || r.ticker.toLowerCase().includes(q) || String(r.company_name || '').toLowerCase().includes(q) || String(r.sector || '').toLowerCase().includes(q))
        .sort((a, b) => {
          if (q) {
            const at = a.ticker.toLowerCase(), bt = b.ticker.toLowerCase();
            if (at === q && bt !== q) return -1;
            if (bt === q && at !== q) return 1;
            if (at.startsWith(q) && !bt.startsWith(q)) return -1;
            if (bt.startsWith(q) && !at.startsWith(q)) return 1;
          }
          return (Number(b.trading_value) || 0) - (Number(a.trading_value) || 0);
        })
        .slice(0, q ? 12 : 6);

      if (stocks.length) {
        out.push({ header: q ? 'Cổ phiếu phù hợp' : 'Cổ phiếu nổi bật' });
        for (const s of stocks) {
          const lq = liveMap.get(s.ticker);
          const px = lq?.price ?? s.close;
          const chg = lq?.change_pct ?? s.change_pct;
          out.push({
            code: s.ticker,
            label: s.company_name || s.ticker,
            sub: `${s.exchange || ''} · ${s.sector || ''}${s.pe ? ` · P/E ${fmt(s.pe, 1)}` : ''}`,
            right: `${fmt(px)} (${pct(chg)})`,
            rightCls: chg > 0 ? 'positive' : chg < 0 ? 'negative' : 'muted',
            run: () => window.X10App?.openTicker?.(s.ticker),
          });
        }
      }

      const sectors = [...new Set(cat.map(r => r.sector).filter(Boolean))]
        .filter(sec => !q || sec.toLowerCase().includes(q))
        .slice(0, q ? 6 : 4);
      if (sectors.length) {
        out.push({ header: 'Ngành chuẩn VN' });
        for (const sec of sectors) {
          out.push({
            code: 'NGÀNH',
            label: sec,
            sub: 'Mở bộ lọc cổ phiếu theo ngành này',
            right: 'Lọc ↗',
            rightCls: 'muted',
            run: () => { window.X10Discovery?.applyPatch?.({ sector: sec }); location.hash = 'market'; },
          });
        }
      }

      const matchedScreens = SCREENS.filter(sc => !q || sc.label.toLowerCase().includes(q) || sc.sub.toLowerCase().includes(q) || sc.code.toLowerCase().includes(q)).slice(0, q ? 6 : 4);
      if (matchedScreens.length) {
        out.push({ header: 'Màn hình & Preset lọc nhanh' });
        for (const sc of matchedScreens) {
          out.push({ code: sc.code, label: sc.label, sub: sc.sub, right: 'Mở ↵', rightCls: 'muted', run: sc.run });
        }
      }

      visibleItems = [];
      let html = '';
      for (const entry of out) {
        if (entry.header) {
          html += `<div class="x10-cmdk-group">${esc(entry.header)}</div>`;
        } else {
          const idx = visibleItems.length;
          visibleItems.push(entry);
          html += `<button type="button" class="x10-cmdk-item${idx === activeIdx ? ' is-active' : ''}" data-cmdk-idx="${idx}">
            <span class="x10-cmdk-left">
              <span class="x10-cmdk-code">${esc(entry.code)}</span>
              <span style="min-width:0"><strong style="display:block;font-size:12.5px">${esc(entry.label)}</strong><span class="x10-cmdk-sub">${esc(entry.sub)}</span></span>
            </span>
            <span class="${entry.rightCls || ''}" style="font-size:11.5px;font-weight:700;white-space:nowrap">${esc(entry.right || '')}</span>
          </button>`;
        }
      }
      if (!visibleItems.length) html = '<div style="padding:18px;text-align:center;color:var(--muted);font-size:12px">Không tìm thấy kết quả phù hợp.</div>';
      resultsEl.innerHTML = html;
      resultsEl.querySelectorAll('[data-cmdk-idx]').forEach(btn => {
        btn.onclick = () => {
          const item = visibleItems[Number(btn.dataset.cmdkIdx)];
          closeCmdk();
          item?.run?.();
        };
      });
    }

    async function openCmdk() {
      backdrop.hidden = false;
      activeIdx = 0;
      input.value = '';
      if (!cachedCatalog.length) {
        try {
          const d = await get('/v1/web/discover');
          if (d?.items?.length) cachedCatalog = d.items;
        } catch {}
      }
      buildResults('');
      requestAnimationFrame(() => input.focus());
    }

    function closeCmdk() {
      backdrop.hidden = true;
    }

    input.addEventListener('input', () => { activeIdx = 0; buildResults(input.value); });
    input.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        activeIdx = visibleItems.length ? (activeIdx + 1) % visibleItems.length : 0;
        buildResults(input.value);
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        activeIdx = visibleItems.length ? (activeIdx - 1 + visibleItems.length) % visibleItems.length : 0;
        buildResults(input.value);
      } else if (e.key === 'Enter' && visibleItems[activeIdx]) {
        e.preventDefault();
        const chosen = visibleItems[activeIdx];
        closeCmdk();
        chosen.run?.();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        closeCmdk();
      }
    });
    $('x10-cmdk-close')?.addEventListener('click', closeCmdk);
    backdrop.addEventListener('click', e => { if (e.target === backdrop) closeCmdk(); });
    document.addEventListener('keydown', e => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (backdrop.hidden) openCmdk();
        else closeCmdk();
      } else if (e.key === '/' && backdrop.hidden && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || '')) {
        e.preventDefault();
        openCmdk();
      }
    });

    window.X10CommandPalette = { open: openCmdk, close: closeCmdk };
  }

  /* ========================================================================
     6. Lifecycle Hooks & Polling
     ======================================================================== */
  function syncActiveView() {
    const view = currentView();
    if (view === 'overview') {
      ensureMarketProPanel();
      refreshMarketPro(false);
    } else if (view === 'stock') {
      ensureStockDesk();
      refreshStockDesk(true);
    } else if (view === 'market') {
      ensureScreenerPro();
    } else if (view === 'derivatives') {
      const sel = $('basis-contract-select')?.value;
      if (sel) refreshDerivativesDesk(sel, false);
    }
  }

  window.addEventListener('x10:view', () => requestAnimationFrame(syncActiveView));
  window.addEventListener('x10:stock-summary', () => {
    if (currentView() === 'stock') refreshStockDesk(true);
  });
  window.addEventListener('x10:market', () => {
    const view = currentView();
    if (view === 'overview') refreshMarketPro(false);
    else if (view === 'stock') refreshStockDesk(false);
    else if (view === 'derivatives' && derivState.contract) refreshDerivativesDesk(derivState.contract, false);
  });
  window.addEventListener('x10:status', e => {
    marketLive = Boolean(e.detail?.market_live);
    const ftime = $('x10-mpro-ftime');
    if (ftime) ftime.textContent = marketLive ? 'Trong phiên' : 'SSI gần nhất';
    syncActiveView();
  });

  setInterval(() => {
    if (document.hidden) return;
    if (currentView() === 'stock') refreshStockDesk(false);
    else if (currentView() === 'derivatives' && derivState.contract) refreshDerivativesDesk(derivState.contract, false);
  }, 4500);

  setupCommandPalette();
  requestAnimationFrame(syncActiveView);
})();
