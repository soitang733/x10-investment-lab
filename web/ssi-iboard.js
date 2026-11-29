'use strict';
(() => {
  const hostHome = document.querySelector('#overview .product-home');
  if (!hostHome) return;

  const VN30_SET = new Set([
    'ACB', 'BCM', 'BID', 'CTG', 'DGC', 'FPT', 'GAS', 'GVR', 'HDB', 'HPG',
    'LPB', 'MBB', 'MSN', 'MWG', 'PLX', 'SAB', 'SHB', 'SSB', 'SSI', 'STB',
    'TCB', 'TPB', 'VCB', 'VHM', 'VIB', 'VIC', 'VJC', 'VNM', 'VPB', 'VRE',
  ]);

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = v => (v == null || v === '' || !Number.isFinite(Number(v)) ? null : Number(v));

  const state = {
    quotes: [],
    watchlist: new Set(),
    tab: 'vn30',
    search: '',
    unitThousands: true,
    showPct: true,
    sortKey: 'ticker',
    sortDir: 1,
    prevCells: new Map(),
    flashTimers: new Map(),
    rowsByTicker: new Map(),
    marketLive: Boolean(window.X10MarketStatus?.market_live),
  };

  const panel = document.createElement('article');
  panel.id = 'x10-iboard-panel';
  panel.className = 'panel';
  panel.innerHTML = `
    <div class="ib-head">
      <div class="ib-title-wrap">
        <span class="section-kicker">SSI FASTCONNECT V3</span>
        <h2>Bảng giá điện tử SSI iBoard</h2>
        <span class="ib-live-badge" id="ib-live-badge"><i class="ib-live-dot"></i><span id="ib-live-time">Đang kết nối SSI…</span></span>
      </div>
      <div class="ib-counts" id="ib-counts"></div>
    </div>
    <div class="ib-controls">
      <div class="ib-tabs" id="ib-tabs" role="tablist" aria-label="Nhóm bảng giá SSI">
        <button type="button" data-ib-tab="vn30" class="selected">VN30</button>
        <button type="button" data-ib-tab="vn100">VN100</button>
        <button type="button" data-ib-tab="der">Phái sinh</button>
        <button type="button" data-ib-tab="watch">Watchlist</button>
        <button type="button" data-ib-tab="gainers">Tăng mạnh</button>
        <button type="button" data-ib-tab="losers">Giảm mạnh</button>
        <button type="button" data-ib-tab="foreign">Khối ngoại</button>
      </div>
      <div class="ib-tools">
        <input type="search" id="ib-search" placeholder="Tìm mã trên bảng…" autocomplete="off" aria-label="Tìm mã trên bảng giá SSI">
        <button type="button" id="ib-unit-toggle" class="subtle">Giá: Nghìn đ</button>
        <button type="button" id="ib-chg-toggle" class="subtle">Hiển thị: %</button>
      </div>
    </div>
    <div class="ib-table-scroll">
      <table class="ib-table" aria-label="Bảng giá trực tuyến SSI iBoard">
        <thead>
          <tr>
            <th rowspan="2" class="ib-col-sym ib-sort" data-ib-sort="ticker">CK ↕</th>
            <th rowspan="2" class="ib-sort" data-ib-sort="ceiling">Trần</th>
            <th rowspan="2" class="ib-sort" data-ib-sort="floor">Sàn</th>
            <th rowspan="2" class="ib-sort" data-ib-sort="reference">TC</th>
            <th colspan="6">Bên mua</th>
            <th colspan="3" class="ib-grp-match">Khớp lệnh</th>
            <th colspan="6">Bên bán</th>
            <th rowspan="2" class="ib-sort" data-ib-sort="volume">Tổng KL ↕</th>
            <th colspan="2">Trong phiên</th>
            <th colspan="3">ĐTNN</th>
          </tr>
          <tr>
            <th>Giá 3</th><th>KL 3</th><th>Giá 2</th><th>KL 2</th><th>Giá 1</th><th>KL 1</th>
            <th class="ib-grp-match ib-sort" data-ib-sort="price">Giá ↕</th>
            <th class="ib-grp-match">KL</th>
            <th class="ib-grp-match ib-sort" data-ib-sort="change_pct">+/- ↕</th>
            <th>Giá 1</th><th>KL 1</th><th>Giá 2</th><th>KL 2</th><th>Giá 3</th><th>KL 3</th>
            <th>Cao</th><th>Thấp</th>
            <th class="ib-sort" data-ib-sort="foreign_buy_value">Mua ↕</th>
            <th class="ib-sort" data-ib-sort="foreign_sell_value">Bán ↕</th>
            <th>Room</th>
          </tr>
        </thead>
        <tbody id="ib-tbody"></tbody>
      </table>
    </div>
    <div class="ib-foot">
      <span>Quy ước SSI: <b class="ib-ceil">Tím</b> Trần · <b class="ib-up">Xanh</b> Tăng · <b class="ib-ref">Vàng</b> Tham chiếu · <b class="ib-down">Đỏ</b> Giảm · <b class="ib-floor">Lơ</b> Sàn</span>
      <span>Bấm <b>CK</b> để phân tích mã · Bấm giá Mua/Bán để mở sổ lệnh chi tiết</span>
    </div>
  `;

  const shortcut = hostHome.querySelector('.market-discovery-shortcut');
  if (shortcut) shortcut.before(panel);
  else hostHome.append(panel);

  // Add shortcut chip in #market discovery header to jump directly to live iBoard
  const discHeading = document.querySelector('#market .discovery-panel .section-heading');
  if (discHeading && !document.getElementById('ib-market-jump')) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'ib-market-jump';
    btn.className = 'subtle ib-jump-chip';
    btn.textContent = 'Mở Bảng giá SSI ↗';
    btn.onclick = () => {
      location.hash = 'overview';
      setTimeout(() => document.getElementById('x10-iboard-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 120);
    };
    discHeading.append(btn);
  }

  function toneClass(px, ref, ceil, floor) {
    const p = num(px), r = num(ref), c = num(ceil), f = num(floor);
    if (p == null || p <= 0) return 'ib-muted';
    if (c != null && Math.abs(p - c) < 1e-6) return 'ib-ceil';
    if (f != null && Math.abs(p - f) < 1e-6) return 'ib-floor';
    if (r == null || r <= 0) return '';
    if (Math.abs(p - r) < 1e-6) return 'ib-ref';
    return p > r ? 'ib-up' : 'ib-down';
  }

  function fmtPx(val, isDer) {
    const v = num(val);
    if (v == null || v <= 0) return '—';
    if (isDer) return v.toLocaleString('vi-VN', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    if (state.unitThousands) {
      return (v / 1000).toLocaleString('vi-VN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    return v.toLocaleString('vi-VN', { maximumFractionDigits: 0 });
  }

  function fmtVol(val, compactBig = false) {
    const v = num(val);
    if (v == null || v <= 0) return '—';
    if (compactBig && v >= 1e6) return `${(v / 1e6).toLocaleString('vi-VN', { maximumFractionDigits: 2 })}M`;
    return v.toLocaleString('vi-VN', { maximumFractionDigits: 0 });
  }

  function fmtForeignVal(val) {
    const v = num(val);
    if (v == null) return '—';
    if (v === 0) return '0';
    if (Math.abs(v) >= 1e9) return `${(v / 1e9).toLocaleString('vi-VN', { maximumFractionDigits: 2 })} tỷ`;
    return `${(v / 1e6).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} tr`;
  }

  function fmtRoom(rem, total) {
    const r = num(rem), t = num(total);
    if (r == null) return '—';
    if (r === 0) return 'Hết';
    if (r >= 1e9) return `${(r / 1e9).toLocaleString('vi-VN', { maximumFractionDigits: 2 })}B`;
    if (r >= 1e6) return `${(r / 1e6).toLocaleString('vi-VN', { maximumFractionDigits: 1 })}M`;
    return t ? `${((r / t) * 100).toFixed(0)}%` : r.toLocaleString('vi-VN', { maximumFractionDigits: 0 });
  }

  function fmtChange(q, isDer) {
    const px = num(q.price ?? q.display_price);
    const ref = num(q.reference);
    const cp = num(q.change_pct ?? q.display_change_pct);
    if (state.showPct) {
      if (cp == null) return '—';
      const p = cp * 100;
      return `${p > 0 ? '+' : ''}${p.toLocaleString('vi-VN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`;
    }
    if (px == null || ref == null) return '—';
    const diff = px - ref;
    if (isDer) return `${diff > 0 ? '+' : ''}${diff.toLocaleString('vi-VN', { maximumFractionDigits: 1 })}`;
    const shown = state.unitThousands ? diff / 1000 : diff;
    return `${shown > 0 ? '+' : ''}${shown.toLocaleString('vi-VN', { minimumFractionDigits: state.unitThousands ? 2 : 0, maximumFractionDigits: 2 })}`;
  }

  function filteredQuotes() {
    let rows = state.quotes.slice();
    if (state.tab === 'vn30') rows = rows.filter(q => q.exchange !== 'DER' && VN30_SET.has(q.ticker));
    else if (state.tab === 'vn100') rows = rows.filter(q => q.exchange !== 'DER');
    else if (state.tab === 'der') rows = rows.filter(q => q.exchange === 'DER');
    else if (state.tab === 'watch') rows = rows.filter(q => state.watchlist.has(q.ticker));
    else if (state.tab === 'gainers') rows = rows.filter(q => q.exchange !== 'DER' && num(q.change_pct) != null).sort((a, b) => Number(b.change_pct) - Number(a.change_pct));
    else if (state.tab === 'losers') rows = rows.filter(q => q.exchange !== 'DER' && num(q.change_pct) != null).sort((a, b) => Number(a.change_pct) - Number(b.change_pct));
    else if (state.tab === 'foreign') rows = rows.filter(q => q.exchange !== 'DER' && (num(q.foreign_buy_value) != null || num(q.foreign_sell_value) != null)).sort((a, b) => ((Number(b.foreign_buy_value) || 0) - (Number(b.foreign_sell_value) || 0)) - ((Number(a.foreign_buy_value) || 0) - (Number(a.foreign_sell_value) || 0)));

    const kw = state.search.trim().toUpperCase();
    if (kw) rows = rows.filter(q => String(q.ticker || '').includes(kw));

    if (!['gainers', 'losers', 'foreign'].includes(state.tab)) {
      rows.sort((a, b) => {
        const av = a[state.sortKey], bv = b[state.sortKey];
        if (av == null && bv == null) return String(a.ticker).localeCompare(String(b.ticker));
        if (av == null) return 1;
        if (bv == null) return -1;
        return typeof av === 'string' ? state.sortDir * av.localeCompare(bv) : state.sortDir * (Number(av) - Number(bv));
      });
    }
    return rows;
  }

  function flashClassForTone(cls) {
    if (cls === 'ib-ceil') return 'ib-flash-ceil';
    if (cls === 'ib-floor') return 'ib-flash-floor';
    if (cls === 'ib-ref') return 'ib-flash-ref';
    if (cls === 'ib-down') return 'ib-flash-down';
    return 'ib-flash-up';
  }

  function buildCells(q) {
    const isDer = q.exchange === 'DER';
    const ref = q.reference, ceil = q.ceiling, floor = q.floor;
    const lastPx = q.price ?? q.display_price;
    const matchTone = toneClass(lastPx, ref, ceil, floor);
    const bids = q.bids || [], asks = q.asks || [], ohlcv = q.session_ohlcv || {};
    const b2 = bids[2] || {}, b1 = bids[1] || {}, b0 = bids[0] || {};
    const a0 = asks[0] || {}, a1 = asks[1] || {}, a2 = asks[2] || {};
    return [
      { k: 'sym', text: q.ticker, cls: `ib-col-sym ${matchTone}`, title: `${q.ticker} (${q.exchange || 'HOSE'}) — Xem phân tích` },
      { k: 'ceil', text: fmtPx(ceil, isDer), cls: 'ib-ceil' },
      { k: 'floor', text: fmtPx(floor, isDer), cls: 'ib-floor' },
      { k: 'ref', text: fmtPx(ref, isDer), cls: 'ib-ref' },
      { k: 'bp3', text: fmtPx(b2.price, isDer), cls: `${toneClass(b2.price, ref, ceil, floor)} ib-col-click`, action: 'liq' },
      { k: 'bv3', text: fmtVol(b2.quantity), cls: toneClass(b2.price, ref, ceil, floor) },
      { k: 'bp2', text: fmtPx(b1.price, isDer), cls: `${toneClass(b1.price, ref, ceil, floor)} ib-col-click`, action: 'liq' },
      { k: 'bv2', text: fmtVol(b1.quantity), cls: toneClass(b1.price, ref, ceil, floor) },
      { k: 'bp1', text: fmtPx(b0.price, isDer), cls: `${toneClass(b0.price, ref, ceil, floor)} ib-col-click`, action: 'liq' },
      { k: 'bv1', text: fmtVol(b0.quantity), cls: toneClass(b0.price, ref, ceil, floor) },
      { k: 'px', text: fmtPx(lastPx, isDer), cls: `ib-col-match ${matchTone}` },
      { k: 'lqty', text: fmtVol(q.last_qty), cls: `ib-col-match ${matchTone}` },
      { k: 'chg', text: fmtChange(q, isDer), cls: `ib-col-match ${matchTone}` },
      { k: 'ap1', text: fmtPx(a0.price, isDer), cls: `${toneClass(a0.price, ref, ceil, floor)} ib-col-click`, action: 'liq' },
      { k: 'av1', text: fmtVol(a0.quantity), cls: toneClass(a0.price, ref, ceil, floor) },
      { k: 'ap2', text: fmtPx(a1.price, isDer), cls: `${toneClass(a1.price, ref, ceil, floor)} ib-col-click`, action: 'liq' },
      { k: 'av2', text: fmtVol(a1.quantity), cls: toneClass(a1.price, ref, ceil, floor) },
      { k: 'ap3', text: fmtPx(a2.price, isDer), cls: `${toneClass(a2.price, ref, ceil, floor)} ib-col-click`, action: 'liq' },
      { k: 'av3', text: fmtVol(a2.quantity), cls: toneClass(a2.price, ref, ceil, floor) },
      { k: 'vol', text: fmtVol(q.volume ?? q.display_volume, true), cls: '' },
      { k: 'high', text: fmtPx(ohlcv.high, isDer), cls: toneClass(ohlcv.high, ref, ceil, floor) },
      { k: 'low', text: fmtPx(ohlcv.low, isDer), cls: toneClass(ohlcv.low, ref, ceil, floor) },
      { k: 'fbuy', text: isDer ? '—' : fmtForeignVal(q.foreign_buy_value), cls: 'ib-up' },
      { k: 'fsell', text: isDer ? '—' : fmtForeignVal(q.foreign_sell_value), cls: 'ib-down' },
      { k: 'froom', text: isDer ? '—' : fmtRoom(q.foreign_room_remaining, q.foreign_room_total), cls: 'ib-muted' },
    ];
  }

  function updateSummaryCounts(rows) {
    let ceil = 0, up = 0, ref = 0, down = 0, floor = 0;
    let latestTs = '';
    for (const q of rows) {
      if (q.price_as_of && q.price_as_of > latestTs) latestTs = q.price_as_of;
      if (q.book_as_of && q.book_as_of > latestTs) latestTs = q.book_as_of;
      const cls = toneClass(q.price ?? q.display_price, q.reference, q.ceiling, q.floor);
      if (cls === 'ib-ceil') ceil++;
      else if (cls === 'ib-floor') floor++;
      else if (cls === 'ib-ref') ref++;
      else if (cls === 'ib-up') up++;
      else if (cls === 'ib-down') down++;
    }
    const countsEl = document.getElementById('ib-counts');
    if (countsEl) {
      countsEl.innerHTML = [
        ['ib-ceil', `Trần ${ceil}`],
        ['ib-up', `Tăng ${up}`],
        ['ib-ref', `TC ${ref}`],
        ['ib-down', `Giảm ${down}`],
        ['ib-floor', `Sàn ${floor}`],
      ].map(([cls, lbl]) => `<span class="ib-count-pill ${cls}">${lbl}</span>`).join('');
    }
    const liveTime = document.getElementById('ib-live-time');
    if (liveTime && latestTs) {
      liveTime.textContent = `${state.marketLive ? 'TRONG PHIÊN' : 'SSI GẦN NHẤT'} · ${new Date(latestTs).toLocaleTimeString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}`;
    }
  }

  function render() {
    const tbody = document.getElementById('ib-tbody');
    if (!tbody) return;
    const rows = filteredQuotes();
    updateSummaryCounts(rows);

    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="25" style="text-align:center;padding:18px;color:var(--muted)">${state.tab === 'watch' ? 'Chưa có mã nào trong Watchlist hoặc chưa khớp điều kiện lọc.' : 'Đang chờ dữ liệu live từ SSI FastConnect V3…'}</td></tr>`;
      return;
    }

    const fragment = document.createDocumentFragment();
    const keep = new Set();
    for (const q of rows) {
      keep.add(q.ticker);
      let tr = state.rowsByTicker.get(q.ticker);
      const isNew = !tr;
      if (!tr) {
        tr = document.createElement('tr');
        tr.dataset.ibTicker = q.ticker;
        for (let i = 0; i < 25; i++) tr.appendChild(document.createElement('td'));
        state.rowsByTicker.set(q.ticker, tr);
      }
      const prev = state.prevCells.get(q.ticker) || {};
      const nextPrev = {};
      const cells = buildCells(q);
      cells.forEach((c, idx) => {
        const td = tr.children[idx];
        nextPrev[c.k] = c.text;
        const changed = !isNew && prev[c.k] !== undefined && prev[c.k] !== c.text;
        td.textContent = c.text;
        td.className = c.cls;
        if (c.title) td.title = c.title;
        if (idx === 0) {
          td.onclick = () => window.X10App?.openTicker?.(q.ticker);
        } else if (c.action === 'liq') {
          td.onclick = () => {
            const input = document.getElementById('ticker');
            if (input) input.value = q.ticker;
            location.hash = 'liquidity';
          };
        } else {
          td.onclick = null;
        }
        if (changed) {
          const fCls = flashClassForTone(toneClass(q.price ?? q.display_price, q.reference, q.ceiling, q.floor));
          const key = `${q.ticker}:${c.k}`;
          clearTimeout(state.flashTimers.get(key));
          td.classList.remove('ib-flash-up', 'ib-flash-down', 'ib-flash-ceil', 'ib-flash-floor', 'ib-flash-ref');
          void td.offsetWidth;
          td.classList.add(fCls);
          state.flashTimers.set(key, setTimeout(() => td.classList.remove(fCls), 680));
        }
      });
      state.prevCells.set(q.ticker, nextPrev);
      fragment.appendChild(tr);
    }
    tbody.replaceChildren(fragment);
  }

  panel.querySelector('#ib-tabs').onclick = e => {
    const btn = e.target.closest('[data-ib-tab]');
    if (!btn) return;
    state.tab = btn.dataset.ibTab;
    panel.querySelectorAll('#ib-tabs button').forEach(b => b.classList.toggle('selected', b === btn));
    render();
  };

  panel.querySelector('#ib-search').oninput = e => {
    state.search = e.target.value;
    render();
  };

  panel.querySelector('#ib-unit-toggle').onclick = e => {
    state.unitThousands = !state.unitThousands;
    e.currentTarget.textContent = state.unitThousands ? 'Giá: Nghìn đ' : 'Giá: VND';
    render();
  };

  panel.querySelector('#ib-chg-toggle').onclick = e => {
    state.showPct = !state.showPct;
    e.currentTarget.textContent = state.showPct ? 'Hiển thị: %' : 'Hiển thị: +/-';
    render();
  };

  panel.querySelectorAll('th[data-ib-sort]').forEach(th => {
    th.onclick = () => {
      const k = th.dataset.ibSort;
      if (state.sortKey === k) state.sortDir *= -1;
      else {
        state.sortKey = k;
        state.sortDir = k === 'ticker' ? 1 : -1;
      }
      render();
    };
  });

  window.addEventListener('x10:market', e => {
    if (Array.isArray(e.detail?.quotes)) {
      state.quotes = e.detail.quotes;
      render();
    }
  });

  window.addEventListener('x10:status', e => {
    state.marketLive = Boolean(e.detail?.market_live);
    render();
  });

  window.addEventListener('x10:watchlist', e => {
    state.watchlist = new Set(Array.isArray(e.detail) ? e.detail : []);
    if (state.tab === 'watch') render();
  });
})();
