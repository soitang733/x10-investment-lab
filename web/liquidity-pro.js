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
    if (!Number.isFinite(n) || n === 0) return '0 đ';
    const a = Math.abs(n);
    if (a >= 1e9) return `${fmt(n / 1e9, 2)} tỷ`;
    if (a >= 1e6) return `${fmt(n / 1e6, 1)} triệu`;
    return `${fmt(n, 0)} đ`;
  };
  const fmtPct = (v, d = 2) => {
    const n = Number(v);
    return Number.isFinite(n) ? `${(n * 100).toLocaleString('vi-VN', { maximumFractionDigits: d, minimumFractionDigits: d })}%` : '—';
  };

  let currentIntel = null;
  let lastTicker = '';
  let lastFetchMs = 0;
  let planSide = 'BUY';
  let planCapital = 500_000_000;
  let planPart = 0.10;

  function recomputeClientPlan(intel, side, capital, part) {
    const ob = intel.order_book || {};
    const stats = intel.session_stats || {};
    const flow = intel.flow_regime || {};
    const levels = (side === 'SELL' ? ob.bids : ob.asks) || [];
    const midpoint = Number(ob.midpoint) || Number(stats.matched_price) || 0;
    const topPx = (levels[0] && Number(levels[0].price)) || midpoint || 0;
    const lot = 100;
    const budget = Math.max(100_000, Number(capital) || 500_000_000);
    const targetShares = topPx > 0 ? Math.floor(budget / topPx / lot) * lot : 0;

    let remaining = targetShares;
    let gross = 0;
    const oppDepthVnd = levels.reduce((s, r) => s + Number(r.price || 0) * Number(r.quantity || 0), 0);
    for (const lvl of levels) {
      const px = Number(lvl.price || 0);
      const avail = Math.floor(Number(lvl.quantity || 0) / lot) * lot;
      const take = Math.min(remaining, avail);
      if (take > 0) {
        gross += take * px;
        remaining -= take;
      }
      if (remaining <= 0) break;
    }
    const filledShares = targetShares - remaining;
    const vwap = filledShares > 0 ? gross / filledShares : null;
    let slippageFrac = null;
    if (vwap != null && midpoint > 0) {
      slippageFrac = Math.max(0, (vwap / midpoint - 1) * (side === 'BUY' ? 1 : -1));
    }
    const slippageBps = slippageFrac != null ? slippageFrac * 10000 : null;
    const slippageVnd = slippageFrac != null ? gross * slippageFrac : null;
    const feeVnd = (gross > 0 ? gross : budget) * 0.0015;
    const taxVnd = side === 'SELL' ? (gross > 0 ? gross : budget) * 0.001 : 0;

    const advV = Number(flow.adv20_value || 0);
    const pctAdv = advV > 0 ? budget / advV : null;
    const days5 = advV > 0 ? budget / (advV * 0.05) : null;
    const days10 = advV > 0 ? budget / (advV * 0.10) : null;
    const days20 = advV > 0 ? budget / (advV * 0.20) : null;
    const daysSel = advV > 0 ? budget / (advV * part) : null;
    const vol20 = Number(flow.daily_vol_20d) > 0 ? Number(flow.daily_vol_20d) : 0.02;
    const relSpread = Number(ob.relative_spread) > 0 ? Number(ob.relative_spread) : 0.0025;
    const halfSpreadVnd = budget * relSpread * 0.5;
    const impactFrac = advV > 0 ? 0.5 * vol20 * Math.sqrt(Math.min(5, budget / advV)) : null;
    const impactBps = impactFrac != null ? impactFrac * 10000 : null;
    const impactVnd = impactFrac != null ? budget * impactFrac : null;
    const bookFull = targetShares > 0 && remaining === 0 && levels.length > 0;
    const totalCostVnd = feeVnd + taxVnd + (bookFull && slippageVnd != null ? slippageVnd : (impactVnd != null ? impactVnd : halfSpreadVnd));
    const totalCostBps = budget > 0 ? (totalCostVnd / budget) * 10000 : null;

    const recSessions = daysSel != null ? Math.max(1, Math.ceil(daysSel)) : 1;
    const perSession = budget / recSessions;
    const slices = perSession < 200e6 ? 1 : perSession < 800e6 ? 2 : perSession < 3e9 ? 4 : 6;
    const vndSlice = perSession / slices;

    let guidance = 'Chưa có dữ liệu ADV 20 phiên để lập lịch giải ngân.';
    if (advV > 0) {
      if ((pctAdv || 0) <= 0.03 && bookFull) {
        guidance = `Quy mô lệnh nhỏ (${fmt((pctAdv || 0) * 100, 2)}% ADV20) và khớp trọn trong 3 bước giá hiện tại; có thể đi ${slices} lệnh LO quanh giá thị trường.`;
      } else if (recSessions <= 1) {
        guidance = `Nên chia thành ${slices} lệnh LO trong 1 phiên (~${fmt(vndSlice / 1e6, 0)} triệu/lần, tránh quét MP hết 3 bước giá để hạn chế trượt giá).`;
      } else {
        guidance = `Quy mô lớn (${fmt((pctAdv || 0) * 100, 1)}% ADV20): nên rải tối thiểu ${recSessions} phiên (${Math.round(part * 100)}% ADV/phiên, mỗi phiên ~${slices} đợt LO ~${fmt(vndSlice / 1e6, 0)} triệu).`;
      }
    }

    return {
      targetShares, filledShares, remaining, fillRatio: targetShares > 0 ? filledShares / targetShares : 0,
      oppDepthVnd, vwap, slippageBps, slippageVnd, feeVnd, taxVnd,
      bookStatus: !levels.length || targetShares <= 0 ? 'NO_BOOK' : remaining === 0 ? 'FULL_IN_BOOK' : filledShares > 0 ? 'PARTIAL_IN_BOOK' : 'NO_FILL',
      pctAdv, days5, days10, days20, daysSel, recSessions, slices, vndSlice,
      impactBps, impactVnd, halfSpreadVnd, totalCostVnd, totalCostBps, guidance,
    };
  }

  function renderPlanOutput(host, intel, side, capital, part) {
    const p = recomputeClientPlan(intel, side, capital, part);
    const statusMap = {
      FULL_IN_BOOK: '<span class="positive">Khớp đủ ngay trong 3 bước giá</span>',
      PARTIAL_IN_BOOK: `<span style="color:#d97706">Khớp 1 phần (${fmt(p.fillRatio * 100, 0)}%) — thiếu độ sâu</span>`,
      NO_BOOK: '<span class="muted">Ngoài giờ / chưa có 3 bước giá đối ứng</span>',
      NO_FILL: '<span class="negative">Vốn nhỏ hơn 1 lô (100 CP)</span>',
    };
    host.innerHTML = `
      <div class="liq-plan-cards">
        <div class="liq-plan-card">
          <h4>Khớp tức thì trên sổ lệnh (3 bước)</h4>
          <div class="liq-plan-kv"><span>Tình trạng</span><strong>${statusMap[p.bookStatus] || p.bookStatus}</strong></div>
          <div class="liq-plan-kv"><span>Số lượng mục tiêu / khớp</span><strong>${fmt(p.targetShares)} / ${fmt(p.filledShares)} CP</strong></div>
          <div class="liq-plan-kv"><span>Tổng tiền đối ứng 3 mức</span><strong>${fmtVnd(p.oppDepthVnd)}</strong></div>
          <div class="liq-plan-kv"><span>Giá khớp bình quân dự kiến</span><strong>${p.vwap != null ? `${fmt(p.vwap)} đ` : '—'}</strong></div>
          <div class="liq-plan-kv"><span>Trượt giá so với giá giữa</span><strong>${p.slippageBps != null ? `${fmt(p.slippageBps, 1)} bps (~${fmtVnd(p.slippageVnd)})` : '—'}</strong></div>
        </div>
        <div class="liq-plan-card">
          <h4>Kế hoạch giải ngân theo ADV20 (${Math.round(part * 100)}% / phiên)</h4>
          <div class="liq-plan-kv"><span>Tỷ trọng so với ADV20</span><strong>${p.pctAdv != null ? fmtPct(p.pctAdv, 2) : '—'}</strong></div>
          <div class="liq-plan-kv"><span>Số phiên tại 5% / 10% / 20%</span><strong>${p.days5 != null ? `${fmt(p.days5, 2)} / ${fmt(p.days10, 2)} / ${fmt(p.days20, 2)}` : '—'}</strong></div>
          <div class="liq-plan-kv"><span>Khuyến nghị chia phiên</span><strong>${p.recSessions} phiên · ${p.slices} lệnh/phiên</strong></div>
          <div class="liq-plan-kv"><span>Tác động thị trường ước tính</span><strong>${p.impactBps != null ? `${fmt(p.impactBps, 1)} bps (${fmtVnd(p.impactVnd)})` : '—'}</strong></div>
          <div class="liq-plan-kv"><span>Tổng chi phí (Phí + Thuế + Impact)</span><strong>${fmtVnd(p.totalCostVnd)} (${p.totalCostBps != null ? `${fmt(p.totalCostBps, 1)} bps` : '—'})</strong></div>
        </div>
      </div>
      <p class="liq-guidance">${esc(p.guidance)}</p>`;
  }

  function renderFlowSvg(svgWrap, history) {
    if (!history || !history.length) {
      svgWrap.innerHTML = '<p class="muted">Chưa có lịch sử GTGD 60 phiên.</p>';
      return;
    }
    const W = 720, H = 220, padL = 52, padR = 14, padT = 16, padB = 28;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const maxVal = Math.max(1, ...history.map(d => Math.max(Number(d.trading_value || 0), Number(d.adv20_value || 0))));
    const barW = Math.max(3, (plotW / history.length) * 0.72);
    const stepX = plotW / history.length;

    const barsSvg = history.map((d, i) => {
      const val = Number(d.trading_value || 0);
      const bh = (val / maxVal) * plotH;
      const x = padL + i * stepX + (stepX - barW) / 2;
      const y = padT + plotH - bh;
      const color = d.is_surge ? '#f59e0b' : (d.is_up ? '#10b981' : '#f43f5e');
      return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="1.5" fill="${color}" opacity="${d.is_surge ? '0.95' : '0.78'}" data-idx="${i}"/>`;
    }).join('');

    const pts = history.map((d, i) => {
      if (!Number.isFinite(Number(d.adv20_value))) return null;
      const x = padL + (i + 0.5) * stepX;
      const y = padT + plotH - (Number(d.adv20_value) / maxVal) * plotH;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).filter(Boolean).join(' ');

    const yTicks = [0, 0.5, 1].map(frac => {
      const y = padT + plotH - frac * plotH;
      const lbl = maxVal >= 1e9 ? `${fmt((maxVal * frac) / 1e9, 1)} tỷ` : `${fmt((maxVal * frac) / 1e6, 0)} tr`;
      return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="rgba(148,163,184,0.22)" stroke-dasharray="3 3"/><text x="${padL - 6}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="10" fill="#64748b">${esc(lbl)}</text>`;
    }).join('');

    const firstD = history[0]?.date || '', midD = history[Math.floor(history.length / 2)]?.date || '', lastD = history[history.length - 1]?.date || '';
    svgWrap.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Biểu đồ GTGD 60 phiên và ADV20">
        ${yTicks}
        ${barsSvg}
        ${pts ? `<polyline fill="none" stroke="#0284c7" stroke-width="2" points="${pts}"/>` : ''}
        <text x="${padL}" y="${H - 8}" font-size="10" fill="#64748b">${esc(firstD)}</text>
        <text x="${padL + plotW / 2}" y="${H - 8}" text-anchor="middle" font-size="10" fill="#64748b">${esc(midD)}</text>
        <text x="${W - padR}" y="${H - 8}" text-anchor="end" font-size="10" fill="#64748b">${esc(lastD)}</text>
      </svg>
      <div class="liq-chart-tip" id="liq-flow-tip">Di chuột lên cột phiên để xem GTGD, giá đóng cửa và ADV20 · Cột vàng: phiên đột biến thanh khoản (&ge; 1,5x ADV20).</div>`;

    const tip = $('liq-flow-tip');
    svgWrap.querySelectorAll('rect[data-idx]').forEach(rect => {
      rect.addEventListener('mouseenter', () => {
        const d = history[Number(rect.dataset.idx)];
        if (!d || !tip) return;
        tip.innerHTML = `<strong>${esc(d.date)}</strong> · Giá: <b>${fmt(d.close)} đ</b> · KL: <b>${fmt(d.volume)} CP</b> · GTGD: <b>${fmtVnd(d.trading_value)}</b> · TB20: <b>${fmtVnd(d.adv20_value)}</b>${d.is_surge ? ' · <span style="color:#d97706">Đột biến (&ge;1,5x ADV20)</span>' : ''}`;
      });
    });
  }

  function renderIntel(intel) {
    currentIntel = intel;
    const section = $('liquidity');
    if (!section) return;

    let host = $('liq-pro-workspace');
    if (!host) {
      host = document.createElement('div');
      host.id = 'liq-pro-workspace';
      section.prepend(host);
    }

    // Tuck legacy widgets neatly into a collapsible technical details block while keeping IDs intact
    let fold = $('liq-legacy-fold');
    if (!fold) {
      fold = document.createElement('details');
      fold.id = 'liq-legacy-fold';
      fold.className = 'liq-legacy-fold';
      fold.innerHTML = '<summary>Công cụ độ sâu gốc &amp; Kiểm tra hấp thụ tài khoản đăng nhập</summary>';
      const directChildren = [...section.children].filter(el => el !== host && el !== fold);
      section.append(fold);
      for (const el of directChildren) fold.append(el);
    }

    const sc = intel.score || {};
    const flow = intel.flow_regime || {};
    const stats = intel.session_stats || {};
    const ob = intel.order_book || {};
    const fgn = intel.foreign || {};
    const vp = intel.volume_profile || {};
    const peer = intel.peer_benchmark || {};
    const grade = String(sc.grade || 'C');
    const gradeCls = grade.startsWith('A') ? '' : grade === 'B' ? 'grade-b' : grade === 'C' ? 'grade-c' : 'grade-d';

    const bids = ob.bids || [];
    const asks = ob.asks || [];
    const maxNotional = Math.max(1, ...[...bids, ...asks].map(r => Number(r.notional_vnd || 0)));

    const vpMax = vp.bins?.length ? Math.max(1, ...vp.bins.map(b => Number(b.trading_value || 0))) : 1;

    host.innerHTML = `
      <article class="panel">
        <div class="liq-hero-header">
          <div class="liq-symbol-block">
            <div class="liq-grade-badge ${gradeCls}">
              <strong>${esc(grade)}</strong>
              <span>${fmt(sc.overall, 0)}/100</span>
            </div>
            <div class="liq-title-meta">
              <h2>${esc(intel.ticker)} — ${esc(intel.company_name || intel.ticker)} (${esc(intel.exchange || 'VN')})</h2>
              <p>${esc(intel.sector || 'Thị trường chứng khoán VN')} · <b>${esc(sc.headline || '')}</b> · Nguồn: ${esc(intel.book_source || 'SSI')}</p>
            </div>
          </div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            <span class="chip">${esc(flow.regime_label || 'Đang theo dõi')}</span>
            <button type="button" id="liq-go-foreign" class="subtle">Phân tích khối ngoại ↗</button>
          </div>
        </div>

        <div class="liq-kpi-strip">
          <div class="liq-kpi-box">
            <span>GTGD TB 20 phiên (ADV20)</span>
            <strong>${fmtVnd(flow.adv20_value)}</strong>
            <small>TB5: ${fmtVnd(flow.adv5_value)} (${flow.value_ratio_5_vs_20 != null ? `${fmt(flow.value_ratio_5_vs_20, 2)}x` : '—'})</small>
          </div>
          <div class="liq-kpi-box">
            <span>Lệnh an toàn / 1 phiên</span>
            <strong>${fmtVnd(sc.max_safe_order_5pct)} – ${fmtVnd(sc.max_safe_order_10pct)}</strong>
            <small>5% đến 10% ADV20 (ít trượt giá)</small>
          </div>
          <div class="liq-kpi-box">
            <span>Độ nhạy giá (Amihud)</span>
            <strong>${flow.amihud_pct_per_bn != null ? `${fmt(flow.amihud_pct_per_bn, 3)}% / 1 tỷ` : '—'}</strong>
            <small>Biến động TB trên mỗi 1 tỷ khớp</small>
          </div>
          <div class="liq-kpi-box">
            <span>Thứ hạng thanh khoản</span>
            <strong>${peer.market_rank ? `#${peer.market_rank} / ${peer.market_total}` : '—'}</strong>
            <small>${peer.sector_rank ? `Ngành: #${peer.sector_rank}/${peer.sector_total}` : `Hoạt động ${flow.active_sessions_60 || 0}/${flow.total_sessions_60 || 0} phiên`}</small>
          </div>
        </div>

        <div class="liq-pillars">
          ${(sc.pillars || []).map(p => `
            <div class="liq-pillar-row">
              <span>${esc(p.label)} (${Math.round(Number(p.weight || 0) * 100)}%)</span>
              <div class="liq-pillar-track"><div class="liq-pillar-fill" style="width:${Math.max(4, Math.min(100, Number(p.score || 0))).toFixed(1)}%"></div></div>
              <strong>${fmt(p.score, 0)}</strong>
            </div>
          `).join('')}
        </div>

        <div class="liq-flags">
          ${(sc.risk_flags || []).length
            ? sc.risk_flags.map(f => `<span class="liq-flag ${f.level === 'high' ? 'high' : ''}">${esc(f.text)}</span>`).join('')
            : '<span class="liq-flag ok">Không có cảnh báo rủi ro thanh khoản bất thường trong 60 phiên gần nhất</span>'}
        </div>
      </article>

      <div class="liq-grid-2">
        <article class="panel">
          <div class="panel-heading">
            <h2>Dự tính trượt giá &amp; Kế hoạch giải ngân</h2>
            <span class="muted">Vận hành offline 24/7</span>
          </div>
          <div class="liq-planner-controls">
            <div class="liq-seg" id="liq-side-seg">
              <button type="button" data-side="BUY" class="${planSide === 'BUY' ? 'active' : ''}">MUA</button>
              <button type="button" data-side="SELL" class="${planSide === 'SELL' ? 'active' : ''}">BÁN</button>
            </div>
            <input id="liq-cap-input" class="liq-cap-input" type="number" min="1000000" step="10000000" value="${Math.round(planCapital)}" aria-label="Quy mô vốn dự kiến">
            <div class="liq-seg" id="liq-part-seg">
              <button type="button" data-part="0.05" class="${planPart === 0.05 ? 'active' : ''}">5% ADV</button>
              <button type="button" data-part="0.10" class="${planPart === 0.10 ? 'active' : ''}">10% ADV</button>
              <button type="button" data-part="0.20" class="${planPart === 0.20 ? 'active' : ''}">20% ADV</button>
            </div>
          </div>
          <div class="liq-chip-row" id="liq-cap-chips">
            ${[[50e6, '50 triệu'], [200e6, '200 triệu'], [500e6, '500 triệu'], [1e9, '1 tỷ'], [5e9, '5 tỷ'], [10e9, '10 tỷ']]
              .map(([v, lbl]) => `<button type="button" class="liq-chip-btn ${Math.abs(planCapital - v) < 1e5 ? 'active' : ''}" data-cap="${v}">${lbl}</button>`).join('')}
          </div>
          <div id="liq-plan-output"></div>
        </article>

        <article class="panel">
          <div class="panel-heading">
            <h2>Sổ lệnh SSI 3 mức &amp; Giá trị đặt</h2>
            <span class="muted">${ob.spread != null ? `Spread: ${fmt(ob.spread)} đ (${fmtPct(ob.relative_spread, 2)}) · OBI ${fmt(ob.obi, 2)}` : 'Ngoài phiên / chưa đủ 2 chiều'}</span>
          </div>
          <div class="liq-book-split">
            <div class="liq-book-side bid">
              <h4><span class="positive">BÊN MUA (BID)</span><span>${fmtVnd(ob.bid_depth_vnd)}</span></h4>
              ${bids.length ? bids.map(r => `
                <div class="liq-book-row">
                  <div class="liq-book-bar" style="width:${(Number(r.notional_vnd || 0) / maxNotional * 100).toFixed(1)}%"></div>
                  <strong class="positive">${fmt(r.price)}</strong>
                  <span>${fmt(r.quantity)} CP</span>
                  <span style="text-align:right">${fmtVnd(r.notional_vnd)}</span>
                </div>`).join('') : '<p class="muted">Chưa có lệnh chờ mua.</p>'}
            </div>
            <div class="liq-book-side ask">
              <h4><span class="negative">BÊN BÁN (ASK)</span><span>${fmtVnd(ob.ask_depth_vnd)}</span></h4>
              ${asks.length ? asks.map(r => `
                <div class="liq-book-row">
                  <div class="liq-book-bar" style="width:${(Number(r.notional_vnd || 0) / maxNotional * 100).toFixed(1)}%"></div>
                  <strong class="negative">${fmt(r.price)}</strong>
                  <span>${fmt(r.quantity)} CP</span>
                  <span style="text-align:right">${fmtVnd(r.notional_vnd)}</span>
                </div>`).join('') : '<p class="muted">Chưa có lệnh chờ bán.</p>'}
            </div>
          </div>
          <div class="liq-kpi-strip" style="margin-top:10px;margin-bottom:0;grid-template-columns:repeat(3,minmax(0,1fr))">
            <div class="liq-kpi-box">
              <span>Giá khớp / VWAP phiên</span>
              <strong>${stats.matched_price ? fmt(stats.matched_price) : '—'} / ${stats.avg_price ? fmt(stats.avg_price, 0) : '—'}</strong>
              <small>${stats.price_vs_vwap_pct != null ? `${stats.price_vs_vwap_pct >= 0 ? 'Trên' : 'Dưới'} VWAP ${fmtPct(Math.abs(stats.price_vs_vwap_pct), 2)}` : 'Kho Dữ liệu EOD'}</small>
            </div>
            <div class="liq-kpi-box">
              <span>GTGD phiên gần nhất</span>
              <strong>${fmtVnd(stats.total_value)}</strong>
              <small>Khớp ${fmt(stats.total_volume)} CP</small>
            </div>
            <div class="liq-kpi-box">
              <span>Khối ngoại mua / bán ròng</span>
              <strong class="${(fgn.net_value || 0) > 0 ? 'positive' : (fgn.net_value || 0) < 0 ? 'negative' : ''}">${fgn.net_value != null ? fmtVnd(fgn.net_value) : '—'}</strong>
              <small>${fgn.remaining_room != null ? `Room còn: ${fmt(fgn.remaining_room)} CP` : 'Từ SSI iBoard'}</small>
            </div>
          </div>
        </article>
      </div>

      <div class="liq-grid-equal">
        <article class="panel">
          <div class="panel-heading">
            <h2>Hồ sơ khối lượng theo vùng giá (60 phiên)</h2>
            <span class="muted">${vp.poc_price ? `POC: ${fmt(vp.poc_price)} đ · Vùng 70%: ${fmt(vp.val_price)}–${fmt(vp.vah_price)}` : 'Chưa đủ dữ liệu'}</span>
          </div>
          ${vp.bins?.length ? `
            <div class="liq-vp-list">
              ${[...vp.bins].reverse().map(b => {
                const upPct = (Number(b.up_value || 0) / vpMax) * 100;
                const dnPct = (Number(b.down_value || 0) / vpMax) * 100;
                return `
                  <div class="liq-vp-row ${b.is_poc ? 'is-poc' : ''} ${b.in_value_area ? 'in-va' : ''}">
                    <span class="liq-vp-price">${fmt(b.price_mid, 0)} ${b.is_poc ? '★' : ''}</span>
                    <div class="liq-vp-bar-wrap" title="${fmt(b.price_low, 0)}–${fmt(b.price_high, 0)} đ: ${fmtVnd(b.trading_value)} (${fmt(b.share_pct * 100, 1)}%)">
                      <span class="liq-vp-up" style="width:${upPct.toFixed(1)}%"></span>
                      <span class="liq-vp-down" style="width:${dnPct.toFixed(1)}%"></span>
                    </div>
                    <span style="text-align:right">${fmtVnd(b.trading_value)}</span>
                  </div>`;
              }).join('')}
            </div>
            <p class="muted" style="margin-top:8px">Vùng giá POC (★) tập trung dòng tiền lớn nhất 60 phiên qua; giá hiện tại cách POC ${vp.close_vs_poc_pct != null ? `${vp.close_vs_poc_pct >= 0 ? '+' : ''}${fmtPct(vp.close_vs_poc_pct, 2)}` : '—'}.</p>
          ` : '<p class="muted">Chưa có dữ liệu thanh khoản lịch sử.</p>'}
        </article>

        <article class="panel">
          <div class="panel-heading">
            <h2>So sánh thanh khoản cùng ngành (${esc(intel.sector || 'Thị trường')})</h2>
            <span class="muted">${peer.sector_median_adv20 ? `Trung vị ngành: ${fmtVnd(peer.sector_median_adv20)}/phiên` : ''}</span>
          </div>
          ${(peer.peers || []).length ? `
            <div class="table-wrap">
              <table>
                <thead><tr><th>Mã</th><th>Sàn</th><th>Giá EOD X10</th><th>ADV20 (GTGD)</th><th>KL TB20</th></tr></thead>
                <tbody>
                  ${peer.peers.map(p => `
                    <tr class="liq-peer-row ${p.is_current ? 'is-current' : ''}" data-peer="${esc(p.ticker)}">
                      <td><strong>${esc(p.ticker)}</strong></td>
                      <td>${esc(p.exchange || '—')}</td>
                      <td>${fmt(p.close)}${p.price_date ? `<small style="display:block;color:var(--muted);font-weight:400">${esc(p.price_date)}</small>` : ''}</td>
                      <td>${fmtVnd(p.adv20_value)}</td>
                      <td>${fmt(p.avg_vol20)}</td>
                    </tr>`).join('')}
                </tbody>
              </table>
            </div>
            <p class="muted" style="margin-top:8px">Giá trong bảng là giá EOD cùng kỳ tín hiệu X10 nên có thể khác giá SSI gần nhất ở đầu trang. Bấm vào một mã cùng ngành để đối chiếu hồ sơ thanh khoản &amp; kế hoạch lệnh.</p>
          ` : '<p class="muted">Chưa có dữ liệu so sánh cùng ngành.</p>'}
        </article>
      </div>

      <article class="panel">
        <div class="panel-heading">
          <h2>Diễn biến GTGD 60 phiên &amp; Đường trung bình ADV20</h2>
          <span class="muted">Tỷ trọng phiên tăng: ${flow.up_volume_ratio_20d != null ? fmtPct(flow.up_volume_ratio_20d, 1) : '—'} · Đột biến 20P: ${flow.surge_up_20d || 0} tăng / ${flow.surge_down_20d || 0} giảm</span>
        </div>
        <div class="liq-svg-wrap" id="liq-flow-svg"></div>
      </article>
    `;

    const planOut = $('liq-plan-output');
    renderPlanOutput(planOut, intel, planSide, planCapital, planPart);
    renderFlowSvg($('liq-flow-svg'), intel.history_60d || []);

    const goForeignBtn = $('liq-go-foreign');
    if (goForeignBtn) {
      goForeignBtn.onclick = () => {
        if ($('ticker') && intel.ticker) $('ticker').value = intel.ticker;
        location.hash = 'foreign';
      };
    }

    $('liq-side-seg')?.querySelectorAll('button').forEach(btn => {
      btn.onclick = () => {
        planSide = btn.dataset.side || 'BUY';
        $('liq-side-seg').querySelectorAll('button').forEach(b => b.classList.toggle('active', b === btn));
        renderPlanOutput(planOut, intel, planSide, planCapital, planPart);
      };
    });

    $('liq-part-seg')?.querySelectorAll('button').forEach(btn => {
      btn.onclick = () => {
        planPart = Number(btn.dataset.part || 0.10);
        $('liq-part-seg').querySelectorAll('button').forEach(b => b.classList.toggle('active', b === btn));
        renderPlanOutput(planOut, intel, planSide, planCapital, planPart);
      };
    });

    const capInput = $('liq-cap-input');
    if (capInput) {
      capInput.oninput = () => {
        const val = Number(capInput.value);
        if (Number.isFinite(val) && val >= 1e6) {
          planCapital = val;
          $('liq-cap-chips')?.querySelectorAll('button').forEach(b => b.classList.toggle('active', Math.abs(Number(b.dataset.cap) - planCapital) < 1e5));
          renderPlanOutput(planOut, intel, planSide, planCapital, planPart);
        }
      };
    }

    $('liq-cap-chips')?.querySelectorAll('button').forEach(btn => {
      btn.onclick = () => {
        planCapital = Number(btn.dataset.cap || 500_000_000);
        if (capInput) capInput.value = String(Math.round(planCapital));
        $('liq-cap-chips').querySelectorAll('button').forEach(b => b.classList.toggle('active', b === btn));
        renderPlanOutput(planOut, intel, planSide, planCapital, planPart);
      };
    });

    host.querySelectorAll('.liq-peer-row[data-peer]').forEach(row => {
      row.onclick = () => {
        const sym = row.dataset.peer;
        if (!sym) return;
        const tInput = $('ticker');
        if (tInput) tInput.value = sym;
        lastTicker = '';
        lastFetchMs = 0;
        if (window.X10App?.openTicker) {
          // Stay on #liquidity and reload liquidity intel for clicked peer
          $('search')?.click();
        } else {
          fetchIntel(sym, true);
        }
      };
    });
  }

  function renderEmptyPrompt() {
    const section = $('liquidity');
    if (!section) return;
    let host = $('liq-pro-workspace');
    if (!host) {
      host = document.createElement('div');
      host.id = 'liq-pro-workspace';
      section.prepend(host);
    }
    lastTicker = '';
    currentIntel = null;
    host.innerHTML = `
      <article class="panel">
        <div class="panel-heading"><h2>Chưa chọn mã cổ phiếu</h2><span class="chip">SẴN SÀNG</span></div>
        <p class="muted">Hãy nhập mã cổ phiếu (VD: VCB, FPT, HPG, VGI...) vào ô tìm kiếm phía trên rồi bấm <strong>Phân tích</strong> để chấm điểm thanh khoản, dự tính trượt giá và lập kế hoạch đi lệnh.</p>
      </article>`;
  }

  async function fetchIntel(ticker, force = false) {
    const sym = String(ticker ?? $('ticker')?.value ?? '').trim().toUpperCase();
    if (!sym) {
      renderEmptyPrompt();
      return;
    }
    const now = Date.now();
    if (!force && sym === lastTicker && (now - lastFetchMs) < 3500 && currentIntel) {
      renderIntel(currentIntel);
      return;
    }
    lastTicker = sym;
    lastFetchMs = now;
    try {
      const resp = await fetch(`/v1/web/liquidity-intel?ticker=${encodeURIComponent(sym)}&capital=${Math.round(planCapital)}&side=${planSide}&participation=${planPart}`);
      if (!resp.ok) return;
      const body = await resp.json();
      if (body?.data && sym === lastTicker) renderIntel(body.data);
    } catch {
      /* keep legacy fallback visible if request cancelled */
    }
  }

  window.addEventListener('x10:liquidity-data', e => {
    const tk = (e.detail && e.detail.ticker !== undefined) ? e.detail.ticker : ($('ticker')?.value || '');
    fetchIntel(tk, true);
  });

  window.addEventListener('x10:view', e => {
    if (e.detail?.view === 'liquidity') {
      fetchIntel(e.detail?.ticker ?? $('ticker')?.value ?? '', false);
    }
  });

  if (location.hash === '#liquidity') {
    setTimeout(() => fetchIntel($('ticker')?.value || '', false), 150);
  }
})();
