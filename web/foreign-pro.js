(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (v, d = 0) => {
    const n = Number(v);
    return Number.isFinite(n) ? n.toLocaleString('vi-VN', { maximumFractionDigits: d, minimumFractionDigits: d }) : '—';
  };
  const fmtVnd = v => {
    const n = Number(v);
    if (!Number.isFinite(n)) return '—';
    const a = Math.abs(n);
    if (a >= 1e12) return `${fmt(n / 1e12, 2)} nghìn tỷ`;
    if (a >= 1e9) return `${fmt(n / 1e9, 2)} tỷ`;
    if (a >= 1e6) return `${fmt(n / 1e6, 1)} triệu`;
    return `${fmt(n, 0)} đ`;
  };
  const fmtSignedVnd = v => {
    const n = Number(v);
    if (!Number.isFinite(n)) return '—';
    return `${n > 0 ? '+' : ''}${fmtVnd(n)}`;
  };
  const fmtPct = (v, d = 2) => {
    const n = Number(v);
    return Number.isFinite(n) ? `${(n * 100).toLocaleString('vi-VN', { maximumFractionDigits: d, minimumFractionDigits: d })}%` : '—';
  };
  const tone = v => (Number(v) > 0 ? 'positive' : Number(v) < 0 ? 'negative' : '');

  let marketCache = null;
  let marketFetchMs = 0;
  let activePreset = 'strong_buy';
  let lastStockSym = '';
  let lastStockMs = 0;

  function renderPresetTable(host, rows, presetKey) {
    if (!host) return;
    if (!rows || !rows.length) {
      host.innerHTML = '<p class="muted" style="padding:10px 0">Chưa có mã thỏa điều kiện lọc khối ngoại này trong phiên hiện tại.</p>';
      return;
    }
    const showRoom = presetKey === 'scarce_room';
    host.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Mã</th><th>Sàn</th><th>Giá</th><th>Biến động</th>
              <th>${showRoom ? 'Room còn (%)' : 'Mua/Bán ròng'}</th>
              <th>${showRoom ? 'Room còn (tỷ)' : 'Tỷ trọng NN'}</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map(r => `
              <tr class="fg-click-row" data-fg-sym="${esc(r.ticker)}">
                <td><strong>${esc(r.ticker)}</strong></td>
                <td>${esc(r.exchange || '—')}</td>
                <td>${fmt(r.close)}</td>
                <td class="${tone(r.change_pct)}">${r.change_pct != null ? `${r.change_pct > 0 ? '+' : ''}${fmtPct(r.change_pct, 2)}` : '—'}</td>
                <td class="${showRoom ? '' : tone(r.net_value)}">${showRoom ? fmtPct(r.room_remaining_pct, 2) : fmtSignedVnd(r.net_value)}</td>
                <td>${showRoom ? fmtVnd(r.room_remaining_vnd) : (r.foreign_share_pct != null ? fmtPct(r.foreign_share_pct, 1) : '—')}</td>
              </tr>`).join('')}
          </tbody>
        </table>
      </div>
      <p class="muted" style="margin-top:8px">Bấm vào bất kỳ mã nào trong bảng để xem phân tích 60 phiên khối ngoại &amp; room ở phần bên dưới.</p>`;

    host.querySelectorAll('tr[data-fg-sym]').forEach(tr => {
      tr.onclick = () => {
        const sym = tr.dataset.fgSym;
        if (!sym) return;
        if ($('ticker')) $('ticker').value = sym;
        loadStockForeign(sym, true);
        $('fg-stock-section')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      };
    });
  }

  function renderDualAxisSvg(wrap, series) {
    if (!wrap) return;
    if (!series || !series.length) {
      wrap.innerHTML = '<p class="muted">Chưa có dữ liệu lịch sử 60 phiên khối ngoại từ SSI cho mã này.</p>';
      return;
    }
    const W = 740, H = 250, padL = 76, padR = 56, padT = 18, padB = 28;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const stepX = plotW / series.length;
    const barW = Math.max(3, stepX * 0.65);

    const nets = series.map(d => Number(d.net_value || 0));
    const maxAbsNet = Math.max(1e6, ...nets.map(Math.abs));
    const cumVals = series.map(d => Number(d.cum_net_value || 0));
    const cumMin = Math.min(0, ...cumVals), cumMax = Math.max(0, ...cumVals);
    const cumSpan = Math.max(1e6, cumMax - cumMin);

    const closes = series.map(d => Number(d.close || 0)).filter(v => v > 0);
    const pxMin = closes.length ? Math.min(...closes) * 0.985 : 0;
    const pxMax = closes.length ? Math.max(...closes) * 1.015 : 100;
    const pxSpan = Math.max(1, pxMax - pxMin);

    const midY = padT + plotH * 0.55;
    const halfH = plotH * 0.42;

    const bars = series.map((d, i) => {
      const nv = Number(d.net_value || 0);
      const bh = (Math.abs(nv) / maxAbsNet) * halfH;
      const x = padL + i * stepX + (stepX - barW) / 2;
      const y = nv >= 0 ? midY - bh : midY;
      return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(1, bh).toFixed(1)}" rx="1.5" fill="${nv >= 0 ? '#10b981' : '#f43f5e'}" opacity="0.72" data-idx="${i}"/>`;
    }).join('');

    const cumPts = series.map((d, i) => {
      const x = padL + (i + 0.5) * stepX;
      const y = padT + plotH - ((Number(d.cum_net_value || 0) - cumMin) / cumSpan) * plotH;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(' ');

    const pxPts = series.map((d, i) => {
      const c = Number(d.close || 0);
      if (c <= 0) return null;
      const x = padL + (i + 0.5) * stepX;
      const y = padT + plotH - ((c - pxMin) / pxSpan) * plotH;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).filter(Boolean).join(' ');

    const firstD = series[0]?.date || '', midD = series[Math.floor(series.length / 2)]?.date || '', lastD = series[series.length - 1]?.date || '';
    wrap.innerHTML = `
      <div class="fg-chart-legend">
        <span><i class="fg-dot" style="background:#10b981"></i>Mua ròng phiên</span>
        <span><i class="fg-dot" style="background:#f43f5e"></i>Bán ròng phiên</span>
        <span><i class="fg-dot" style="background:#0284c7"></i>Lũy kế khối ngoại (${fmtSignedVnd(cumVals[cumVals.length - 1])})</span>
        <span><i class="fg-dot" style="background:#6366f1"></i>Giá đóng cửa (trục phải)</span>
      </div>
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Phân kỳ Giá và Dòng tiền khối ngoại 60 phiên">
        <line x1="${padL}" y1="${midY.toFixed(1)}" x2="${W - padR}" y2="${midY.toFixed(1)}" stroke="rgba(148,163,184,0.35)" stroke-dasharray="3 3"/>
        <text x="${padL - 6}" y="${padT + 10}" text-anchor="end" font-size="10" fill="#0284c7">${esc(fmtVnd(cumMax))}</text>
        <text x="${padL - 6}" y="${padT + plotH}" text-anchor="end" font-size="10" fill="#0284c7">${esc(fmtVnd(cumMin))}</text>
        <text x="${W - padR + 6}" y="${padT + 10}" font-size="10" fill="#6366f1">${fmt(pxMax, 0)}</text>
        <text x="${W - padR + 6}" y="${padT + plotH}" font-size="10" fill="#6366f1">${fmt(pxMin, 0)}</text>
        ${bars}
        ${cumPts ? `<polyline fill="none" stroke="#0284c7" stroke-width="2.3" points="${cumPts}"/>` : ''}
        ${pxPts ? `<polyline fill="none" stroke="#6366f1" stroke-width="2" stroke-dasharray="4 3" points="${pxPts}"/>` : ''}
        <text x="${padL}" y="${H - 8}" font-size="10" fill="#64748b">${esc(firstD)}</text>
        <text x="${padL + plotW / 2}" y="${H - 8}" text-anchor="middle" font-size="10" fill="#64748b">${esc(midD)}</text>
        <text x="${W - padR}" y="${H - 8}" text-anchor="end" font-size="10" fill="#64748b">${esc(lastD)}</text>
      </svg>
      <div class="fg-chart-tip" id="fg-series-tip">Di chuột lên từng cột phiên để xem chi tiết Mua/Bán ròng, Lũy kế, Giá và Room còn lại.</div>`;

    const tip = $('fg-series-tip');
    wrap.querySelectorAll('rect[data-idx]').forEach(rect => {
      rect.addEventListener('mouseenter', () => {
        const d = series[Number(rect.dataset.idx)];
        if (!d || !tip) return;
        tip.innerHTML = `<strong>${esc(d.date)}</strong> · Giá: <b>${fmt(d.close)} đ</b> · Ròng phiên: <b class="${tone(d.net_value)}">${esc(fmtSignedVnd(d.net_value))}</b> · Lũy kế: <b>${esc(fmtSignedVnd(d.cum_net_value))}</b> · Tỷ trọng NN: <b>${d.foreign_share_pct != null ? fmtPct(d.foreign_share_pct, 1) : '—'}</b> · Room còn: <b>${d.room_remaining != null ? `${fmt(d.room_remaining)} CP` : '—'}</b>`;
      });
    });
  }

  function ensureShell() {
    const root = $('foreign');
    if (!root) return null;
    let wrap = $('foreign-pro-root');
    if (!wrap) {
      wrap = document.createElement('div');
      wrap.id = 'foreign-pro-root';
      wrap.innerHTML = `<div id="fg-market-section"></div><div id="fg-stock-section"></div>`;
      root.replaceChildren(wrap);
    }
    return wrap;
  }

  function renderMarket(data) {
    ensureShell();
    const host = $('fg-market-section');
    if (!host) return;
    const sum = data.summary || {};
    const sectors = (data.sectors || []).slice(0, 12);
    const maxSecAbs = Math.max(1e6, ...sectors.map(s => Math.abs(Number(s.net_value || 0))));
    const presets = data.presets || {};

    host.innerHTML = `
      <article class="panel">
        <div class="panel-heading">
          <h2>Bức tranh dòng tiền Khối ngoại toàn thị trường (HOSE · HNX · UPCOM)</h2>
          <span class="chip">${esc(data.source || 'SSI')} · ${fmt(sum.active_foreign_stocks)} / ${fmt(sum.universe_scanned)} mã có GD ngoại</span>
        </div>
        <div class="fg-kpi-grid">
          <div class="fg-kpi-card">
            <span>Tổng Mua khối ngoại</span>
            <strong class="positive">${fmtVnd(sum.total_buy_value)}</strong>
            <small>${fmt(sum.net_buy_count)} mã đang mua ròng</small>
          </div>
          <div class="fg-kpi-card">
            <span>Tổng Bán khối ngoại</span>
            <strong class="negative">${fmtVnd(sum.total_sell_value)}</strong>
            <small>${fmt(sum.net_sell_count)} mã đang bán ròng</small>
          </div>
          <div class="fg-kpi-card">
            <span>Mua / Bán ròng toàn thị trường</span>
            <strong class="${tone(sum.total_net_value)}">${fmtSignedVnd(sum.total_net_value)}</strong>
            <small>Tổng GTGD 3 sàn: ${fmtVnd(sum.market_total_value)}</small>
          </div>
          <div class="fg-kpi-card">
            <span>Tỷ trọng tham gia của Khối ngoại</span>
            <strong>${sum.foreign_participation_pct != null ? fmtPct(sum.foreign_participation_pct, 2) : '—'}</strong>
            <small>(Mua + Bán NN) / (2 × GTGD toàn thị trường)</small>
          </div>
        </div>
        <div class="fg-exchange-strip">
          ${(data.by_exchange || []).map(ex => `
            <div class="fg-ex-pill">
              <div><strong>${esc(ex.exchange)}</strong> <small class="muted">(${ex.active_count} mã)</small></div>
              <strong class="${tone(ex.net_value)}">${fmtSignedVnd(ex.net_value)}</strong>
            </div>`).join('')}
        </div>
      </article>

      <div class="fg-grid-2" style="margin-top:16px">
        <article class="panel">
          <div class="panel-heading">
            <h2>Dòng tiền ròng theo 12 ngành</h2>
            <span class="muted">Xanh: Mua ròng · Đỏ: Bán ròng</span>
          </div>
          ${sectors.length ? `
            <div class="fg-sector-list">
              ${sectors.map(s => {
                const nv = Number(s.net_value || 0);
                const halfPct = Math.min(48, (Math.abs(nv) / maxSecAbs) * 48);
                return `
                  <div class="fg-sector-row" title="Mua: ${fmtVnd(s.buy_value)} | Bán: ${fmtVnd(s.sell_value)} | Dẫn dắt: ${s.top_buy_ticker || s.top_sell_ticker || '—'}">
                    <span class="fg-sector-name">${esc(s.sector)}</span>
                    <div class="fg-div-track">
                      <div class="fg-div-bar ${nv >= 0 ? 'buy' : 'sell'}" style="width:${halfPct.toFixed(1)}%"></div>
                    </div>
                    <strong class="${tone(nv)}" style="text-align:right">${fmtSignedVnd(nv)}</strong>
                  </div>`;
              }).join('')}
            </div>` : '<p class="muted">Chưa ghi nhận giao dịch khối ngoại theo ngành.</p>'}
        </article>

        <article class="panel">
          <div class="panel-heading">
            <h2>Bộ lọc Khối ngoại hành động nhanh</h2>
            <span class="muted">Dữ liệu SSI toàn 3 sàn</span>
          </div>
          <div class="fg-preset-tabs" id="fg-preset-tabs">
            ${[
              ['strong_buy', `Mua ròng mạnh (${(presets.strong_buy || []).length})`],
              ['strong_sell', `Bán ròng mạnh (${(presets.strong_sell || []).length})`],
              ['domestic_absorb', `Nội hấp thụ tốt (${(presets.domestic_absorb || []).length})`],
              ['scarce_room', `Room khan hiếm (${(presets.scarce_room || []).length})`],
            ].map(([k, lbl]) => `<button type="button" class="fg-tab-btn ${activePreset === k ? 'active' : ''}" data-preset="${k}">${esc(lbl)}</button>`).join('')}
          </div>
          <div id="fg-preset-table"></div>
        </article>
      </div>`;

    renderPresetTable($('fg-preset-table'), presets[activePreset] || [], activePreset);
    $('fg-preset-tabs')?.querySelectorAll('button[data-preset]').forEach(btn => {
      btn.onclick = () => {
        activePreset = btn.dataset.preset || 'strong_buy';
        $('fg-preset-tabs').querySelectorAll('button').forEach(b => b.classList.toggle('active', b === btn));
        renderPresetTable($('fg-preset-table'), presets[activePreset] || [], activePreset);
      };
    });
  }

  function renderStockForeign(d) {
    ensureShell();
    const host = $('fg-stock-section');
    if (!host) return;
    const w = d.windows || {};
    const d5 = w.d5 || {}, d20 = w.d20 || {}, d60 = w.d60 || {};
    const div = d.divergence_20d || {};
    const divCls = div.code === 'DOMESTIC_ABSORB' ? 'absorb' : div.code === 'FOREIGN_ACCUM_DIP' ? 'accum' : div.code === 'ALIGNED_DOWN' ? 'down' : '';
    const deal = d.deal_analysis || {};
    const own = d.ownership_room || {};
    const fgPct = own.foreigner_pct != null ? own.foreigner_pct * 100 : null;
    const stPct = own.state_pct != null ? own.state_pct * 100 : 0;
    const otPct = own.other_pct != null ? own.other_pct * 100 : (fgPct != null ? Math.max(0, 100 - fgPct - stPct) : 0);

    host.innerHTML = `
      <article class="panel">
        <div class="fg-stock-header">
          <div>
            <h2 style="margin:0">${esc(d.ticker)} — Phân tích sâu Khối ngoại 60 phiên (${esc(d.exchange || 'VN')})</h2>
            <p class="muted" style="margin:3px 0 0">${esc(d.company_name || d.ticker)} · ${esc(d.sector || 'Thị trường VN')} · ${d.sessions_loaded || 0} phiên SSI</p>
          </div>
          <div class="fg-stock-actions">
            <span class="fg-regime-pill ${divCls}">${esc(div.title || 'Cân bằng')}</span>
            <button type="button" class="subtle" id="fg-go-stock">Phân tích cổ phiếu ↗</button>
            <button type="button" class="subtle" id="fg-go-liq">Thanh khoản &amp; Sổ lệnh ↗</button>
          </div>
        </div>

        <div class="fg-kpi-grid">
          <div class="fg-kpi-card">
            <span>Mua / Bán ròng 5 phiên</span>
            <strong class="${tone(d5.net_value)}">${fmtSignedVnd(d5.net_value)}</strong>
            <small>${d5.buy_days || 0} phiên mua · ${d5.sell_days || 0} phiên bán</small>
          </div>
          <div class="fg-kpi-card">
            <span>Mua / Bán ròng 20 phiên</span>
            <strong class="${tone(d20.net_value)}">${fmtSignedVnd(d20.net_value)}</strong>
            <small>${d20.buy_days || 0} phiên mua · ${d20.sell_days || 0} phiên bán</small>
          </div>
          <div class="fg-kpi-card">
            <span>Lũy kế 60 phiên gần nhất</span>
            <strong class="${tone(d60.net_value)}">${fmtSignedVnd(d60.net_value)}</strong>
            <small>KL ròng: ${fmt(d60.net_vol)} CP</small>
          </div>
          <div class="fg-kpi-card">
            <span>Chuỗi &amp; Mức độ chi phối</span>
            <strong class="${d.streak?.direction === 'BUY' ? 'positive' : d.streak?.direction === 'SELL' ? 'negative' : ''}">${esc(d.streak?.label || '—')}</strong>
            <small>${esc(d.dominance?.label || '')}${d.dominance?.participation_20d_pct != null ? ` (${fmtPct(d.dominance.participation_20d_pct, 1)} GTGD)` : ''}</small>
          </div>
        </div>

        <div class="fg-callout">
          <strong>Nhận diện phân kỳ Giá – Khối ngoại (20P):</strong> ${esc(div.description || '')}
          <br><strong>Cơ cấu lệnh Khớp lệnh vs Thỏa thuận:</strong> ${esc(deal.note || '')}
        </div>
      </article>

      <div class="fg-grid-2" style="margin-top:16px">
        <article class="panel">
          <div class="panel-heading">
            <h2>Cơ cấu Sở hữu &amp; Room khối ngoại</h2>
            <span class="muted">${esc(own.scarcity_label || '')}</span>
          </div>
          ${fgPct != null ? `
            <div class="fg-own-bar" title="Ngoại ${fmt(fgPct, 2)}% · Nhà nước ${fmt(stPct, 2)}% · Khác ${fmt(otPct, 2)}%">
              <span class="fg-own-seg-fg" style="width:${fgPct.toFixed(1)}%"></span>
              <span class="fg-own-seg-st" style="width:${stPct.toFixed(1)}%"></span>
              <span class="fg-own-seg-ot" style="width:${Math.max(0, 100 - fgPct - stPct).toFixed(1)}%"></span>
            </div>
            <p class="muted" style="margin:0 0 10px">Khối ngoại nắm: <b>${fmt(fgPct, 2)}%</b> (${fmt(own.foreigner_vol)} CP) · Nhà nước: <b>${fmt(stPct, 2)}%</b> · Khác: <b>${fmt(otPct, 2)}%</b></p>
          ` : '<p class="muted">Chưa có bảng phân bổ sở hữu từ SSI cho mã này.</p>'}
          <div class="fg-own-kv"><span>Room ngoại còn được mua</span><strong>${own.room_remaining_shares != null ? `${fmt(own.room_remaining_shares)} CP` : '—'}</strong></div>
          <div class="fg-own-kv"><span>Quy đổi giá trị room còn lại</span><strong>${fmtVnd(own.room_remaining_vnd)}</strong></div>
          <div class="fg-own-kv"><span>Thay đổi room 20 phiên qua</span><strong>${own.room_change_20d_shares != null ? `${own.room_change_20d_shares > 0 ? '+' : ''}${fmt(own.room_change_20d_shares)} CP` : '—'}</strong></div>
          <div class="fg-own-kv" style="border-bottom:0"><span>Ước tính số phiên lấp kín room (theo tốc độ mua 20P)</span><strong>${own.days_to_fill_room != null ? `${fmt(own.days_to_fill_room, 1)} phiên` : 'Không tính (đang bán ròng / đủ room)'}</strong></div>
        </article>

        <article class="panel">
          <div class="panel-heading">
            <h2>Biểu đồ Phân kỳ Giá &amp; Lũy kế Khối ngoại (60 phiên)</h2>
            <span class="muted">Dữ liệu SSI theo phiên</span>
          </div>
          <div class="fg-svg-wrap" id="fg-dual-svg"></div>
        </article>
      </div>`;

    renderDualAxisSvg($('fg-dual-svg'), d.series || []);

    $('fg-go-stock')?.addEventListener('click', () => {
      if ($('ticker')) $('ticker').value = d.ticker;
      location.hash = 'stock';
    });
    $('fg-go-liq')?.addEventListener('click', () => {
      if ($('ticker')) $('ticker').value = d.ticker;
      location.hash = 'liquidity';
    });
  }

  async function loadMarketForeign(force = false) {
    ensureShell();
    const now = Date.now();
    if (!force && marketCache && (now - marketFetchMs) < 15_000) {
      renderMarket(marketCache);
      return;
    }
    try {
      const resp = await fetch('/v1/web/foreign-market');
      if (!resp.ok) return;
      const body = await resp.json();
      if (body?.data) {
        marketCache = body.data;
        marketFetchMs = now;
        renderMarket(marketCache);
      }
    } catch { /* ignore transient network cancellation */ }
  }

  async function loadStockForeign(ticker, force = false) {
    ensureShell();
    const sym = String(ticker ?? $('ticker')?.value ?? '').trim().toUpperCase();
    const host = $('fg-stock-section');
    if (!sym) {
      lastStockSym = '';
      if (host) {
        host.innerHTML = `
          <article class="panel">
            <div class="panel-heading"><h2>Phân tích sâu Khối ngoại 60 phiên theo mã</h2><span class="chip">CHỌN MÃ</span></div>
            <p class="muted">Nhập mã cổ phiếu ở thanh tìm kiếm phía trên rồi bấm <strong>Phân tích</strong>, hoặc bấm trực tiếp vào một mã trong bảng <em>Bộ lọc Khối ngoại hành động nhanh</em> ở trên để xem biểu đồ phân kỳ và biến động room.</p>
          </article>`;
      }
      return;
    }
    const now = Date.now();
    if (!force && sym === lastStockSym && (now - lastStockMs) < 4000 && host?.children.length) return;
    lastStockSym = sym;
    lastStockMs = now;
    if (host && !host.children.length) {
      host.innerHTML = `<article class="panel"><p class="muted">Đang tải dữ liệu 60 phiên khối ngoại SSI cho ${esc(sym)}…</p></article>`;
    }
    try {
      const resp = await fetch(`/v1/web/foreign-intel?ticker=${encodeURIComponent(sym)}`);
      if (!resp.ok) return;
      const body = await resp.json();
      if (body?.data && sym === lastStockSym) renderStockForeign(body.data);
    } catch { /* ignore */ }
  }

  function injectStockTabLink() {
    const host = $('x10-stock-foreign');
    if (!host || host.querySelector('#fg-from-stock-btn')) return;
    const head = host.querySelector('div');
    if (!head) return;
    const btn = document.createElement('button');
    btn.id = 'fg-from-stock-btn';
    btn.type = 'button';
    btn.className = 'subtle';
    btn.textContent = 'Phân tích sâu khối ngoại ↗';
    btn.onclick = () => {
      location.hash = 'foreign';
    };
    head.append(btn);
  }

  window.addEventListener('x10:view', e => {
    if (e.detail?.view === 'foreign') {
      const sym = e.detail?.ticker ?? $('ticker')?.value ?? '';
      loadMarketForeign(false);
      loadStockForeign(sym, true);
    } else if (e.detail?.view === 'stock') {
      setTimeout(injectStockTabLink, 600);
    }
  });

  if (location.hash === '#foreign') {
    setTimeout(() => {
      loadMarketForeign(false);
      loadStockForeign($('ticker')?.value || '', true);
    }, 120);
  }
})();
