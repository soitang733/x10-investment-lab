'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const finite = v => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v));
  const fmt = (v, d = 0) => finite(v) ? Number(v).toLocaleString('vi-VN', { maximumFractionDigits: d }) : '—';
  const pct = (v, d = 2) => finite(v) ? `${Number(v) > 0 ? '+' : ''}${fmt(Number(v) * 100, d)}%` : '—';
  const money = v => {
    if (!finite(v)) return '—';
    const val = Number(v);
    if (Math.abs(val) >= 1e12) return `${fmt(val / 1e12, 2)} nghìn tỷ`;
    if (Math.abs(val) >= 1e9) return `${fmt(val / 1e9, 2)} tỷ`;
    if (Math.abs(val) >= 1e6) return `${fmt(val / 1e6, 1)} triệu`;
    return `${fmt(val)} đ`;
  };
  const median = arr => {
    const clean = arr.filter(Number.isFinite).sort((a, b) => a - b);
    if (!clean.length) return null;
    const mid = Math.floor(clean.length / 2);
    return clean.length % 2 ? clean[mid] : (clean[mid - 1] + clean[mid]) / 2;
  };
  const mean = arr => {
    const clean = arr.filter(Number.isFinite);
    return clean.length ? clean.reduce((a, b) => a + b, 0) / clean.length : null;
  };
  const el = (tag, cls, html = '') => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (html) node.innerHTML = html;
    return node;
  };

  /* ========================================================================
     1. #market — SMART INVESTOR THESIS BAR & VISUAL COHORT DISTRIBUTION
     ======================================================================== */
  const THESIS_DEFS = [
    { key: '', label: 'Tất cả kho mã', hint: 'Toàn bộ cổ phiếu có trong kho phân tích' },
    { key: 'value_gem', label: 'Giá trị (P/E≤12 · ROE≥15%)', hint: 'Định giá P/E thấp kết hợp hiệu quả sinh lời ROE cao' },
    { key: 'breakout_20', label: 'Vượt đỉnh 20P', hint: 'Giá đóng cửa vượt đỉnh 20 phiên gần nhất với thanh khoản ≥ 2 tỷ' },
    { key: 'foreign_buy', label: 'Khối ngoại mua ròng', hint: 'Mã đang có giá trị mua ròng khối ngoại dương theo dữ liệu SSI gần nhất' },
    { key: 'x10_buy', label: 'Tín hiệu X10 BUY', hint: 'Các mã đạt đầy đủ 6 cổng MUA định lượng của bộ máy X10' },
    { key: 'vol_surge', label: 'Đột biến KL (≥1,3x TB20)', hint: 'Khối lượng vượt 1,3 lần trung bình 20 phiên & GTGD ≥ 1 tỷ' },
    { key: 'x10_leader', label: 'Dẫn dắt X10 (≥ 50đ)', hint: 'Điểm tổng hợp X10 từ 50 trở lên' },
    { key: 'ta_strong', label: 'Đà kỹ thuật mạnh (TA ≥ 55)', hint: 'Sức mạnh giá & xu hướng kỹ thuật TA từ 55' },
    { key: 'fa_solid', label: 'Cơ bản vững (FA chuẩn ≥ 55)', hint: 'Báo cáo tài chính đủ dữ liệu và điểm FA ≥ 55' },
    { key: 'outperform_6m', label: 'Vượt trội 6T (>0% · ≥5 tỷ)', hint: 'Hiệu suất 6 tháng dương và thanh khoản ≥ 5 tỷ' },
    { key: 'liquid_20b', label: 'Thanh khoản lớn (≥ 20 tỷ)', hint: 'Giá trị giao dịch phiên ≥ 20 tỷ đồng' },
  ];

  let catalogItems = [];

  function ensureMarketEnhancements() {
    const toolbar = document.querySelector('#market .discovery-toolbar');
    const tableHost = $('discover-table');
    if (!toolbar || !tableHost) return;

    if (!$('po-thesis-bar')) {
      const bar = el('div', 'po-thesis-bar');
      bar.id = 'po-thesis-bar';
      toolbar.before(bar);
    }
    if (!$('po-cohort-strip')) {
      const strip = el('div', 'po-cohort-strip');
      strip.id = 'po-cohort-strip';
      tableHost.before(strip);
    }
    // Add quick sort button for Volume Ratio inside .discovery-presets if missing
    const presets = document.querySelector('#market .discovery-presets');
    if (presets && !presets.querySelector('[data-sort="volume_ratio"]')) {
      const btn = el('button', '', 'Đột biến KL');
      btn.type = 'button';
      btn.dataset.sort = 'volume_ratio';
      btn.onclick = () => window.X10Discovery?.applyPatch?.({ sort: 'volume_ratio', direction: -1 });
      const countEl = $('discover-count');
      if (countEl) countEl.before(btn); else presets.append(btn);
    }
  }

  function renderThesisBar(activeThesis) {
    ensureMarketEnhancements();
    const bar = $('po-thesis-bar');
    if (!bar) return;
    const items = catalogItems.length ? catalogItems : (window.X10Discovery?.getCatalog?.()?.items || []);
    const matcher = window.X10Discovery?.matchesThesis;
    const chips = THESIS_DEFS.map(def => {
      const cnt = !items.length ? null : (!def.key ? items.length : matcher ? items.filter(r => matcher(r, def.key)).length : null);
      return `<button type="button" class="po-thesis-chip ${activeThesis === def.key ? 'is-active' : ''}" data-thesis="${esc(def.key)}" title="${esc(def.hint)}"><span>${esc(def.label)}</span>${cnt != null ? `<b>${fmt(cnt)}</b>` : ''}</button>`;
    }).join('');
    bar.innerHTML = `<span class="po-thesis-label">Lọc nhanh theo chiến lược</span>${chips}`;
    bar.querySelectorAll('[data-thesis]').forEach(btn => {
      btn.onclick = () => {
        const key = btn.dataset.thesis;
        if (key === '') window.X10Discovery?.applyPatch?.({ thesis: '', scoreBand: '' });
        else window.X10Discovery?.setThesis?.(key);
      };
    });
  }

  function renderCohortStrip(detail = {}) {
    ensureMarketEnhancements();
    const strip = $('po-cohort-strip');
    if (!strip) return;
    const matched = Array.isArray(detail.matchedRows) ? detail.matchedRows : [];
    const totalAll = catalogItems.length || Number(detail.totalCount) || matched.length || 0;
    const totalMarketVal = catalogItems.reduce((s, r) => s + (finite(r.trading_value) ? Number(r.trading_value) : 0), 0);
    const cohortVal = matched.reduce((s, r) => s + (finite(r.trading_value) ? Number(r.trading_value) : 0), 0);
    const sharePct = totalMarketVal > 0 ? cohortVal / totalMarketVal : null;

    const scores = matched.map(r => Number(r.unified_score)).filter(Number.isFinite);
    const faMean = mean(matched.map(r => Number(r.fa_score)));
    const taMean = mean(matched.map(r => Number(r.ta_score)));
    const r6List = matched.map(r => Number(r.r_6m)).filter(Number.isFinite);
    const r6PosCount = r6List.filter(v => v > 0).length;
    const volSurgeCount = matched.filter(r => finite(r.volume_ratio) && Number(r.volume_ratio) >= 1.3).length;
    const faReadyCount = matched.filter(r => r.fa_status === 'READY').length;

    const high = matched.filter(r => finite(r.unified_score) && Number(r.unified_score) >= 60).length;
    const mid = matched.filter(r => finite(r.unified_score) && Number(r.unified_score) >= 50 && Number(r.unified_score) < 60).length;
    const midlow = matched.filter(r => finite(r.unified_score) && Number(r.unified_score) >= 35 && Number(r.unified_score) < 50).length;
    const low = matched.filter(r => finite(r.unified_score) && Number(r.unified_score) < 35).length;
    const scoredTotal = high + mid + midlow + low || 1;
    const activeBand = detail.filters?.scoreBand || '';

    const tiers = [
      { key: 'high', label: '≥ 60 Dẫn dắt', count: high, color: '#059669' },
      { key: 'mid', label: '50–59 Khá', count: mid, color: '#0284c7' },
      { key: 'midlow', label: '35–49 Trung tính', count: midlow, color: '#d97706' },
      { key: 'low', label: '< 35 Yếu', count: low, color: '#94a3b8' },
    ];

    strip.innerHTML = `
      <div class="po-cohort-kpis">
        <div class="po-cohort-kpi">
          <span>Số mã khớp bộ lọc</span>
          <strong>${fmt(matched.length)} <small>/ ${fmt(totalAll)}</small></strong>
          <small>${totalAll ? `${fmt((matched.length / totalAll) * 100, 1)}% toàn thị trường` : 'Đang đọc kho mã'}</small>
        </div>
        <div class="po-cohort-kpi">
          <span>Thanh khoản nhóm</span>
          <strong>${money(cohortVal)}</strong>
          <small>${sharePct != null ? `Chiếm ${fmt(sharePct * 100, 1)}% tổng GTGD` : 'Độ phủ thanh khoản'}</small>
        </div>
        <div class="po-cohort-kpi">
          <span>Điểm X10 trung vị</span>
          <strong>${fmt(median(scores), 1)}</strong>
          <small>FA TB ${fmt(faMean, 1)} · TA TB ${fmt(taMean, 1)}</small>
        </div>
        <div class="po-cohort-kpi">
          <span>Hiệu suất 6T trung vị</span>
          <strong>${pct(median(r6List))}</strong>
          <small>${r6List.length ? `${fmt((r6PosCount / r6List.length) * 100, 0)}% mã tăng 6T` : 'Chưa đủ lịch sử'}</small>
        </div>
      </div>
      <div class="po-dist-wrap">
        <div class="po-dist-head">
          <span>Phân bố điểm X10 trong nhóm đang lọc (bấm từng dải để lọc sâu)</span>
          <span><b>${fmt(volSurgeCount)}</b> mã đột biến KL (≥1,3x) · <b>${fmt(faReadyCount)}</b> mã đủ BCTC FA</span>
        </div>
        <div class="po-dist-bar" role="group" aria-label="Phân bố dải điểm X10">
          ${tiers.map(t => `<button type="button" data-band="${t.key}" style="width:${(t.count / scoredTotal) * 100}%;background:${t.color}" title="${esc(`${t.label}: ${fmt(t.count)} mã`)}"></button>`).join('')}
        </div>
        <div class="po-dist-legend">
          ${tiers.map(t => `<button type="button" data-band="${t.key}" class="po-dist-pill ${activeBand === t.key ? 'is-active' : ''}"><i style="background:${t.color}"></i>${esc(t.label)}: <b>${fmt(t.count)}</b></button>`).join('')}
          ${activeBand ? `<button type="button" data-band="" class="po-dist-pill">Bỏ lọc dải điểm ✕</button>` : ''}
        </div>
      </div>`;

    strip.querySelectorAll('[data-band]').forEach(btn => {
      btn.onclick = () => window.X10Discovery?.setScoreBand?.(btn.dataset.band || '');
    });

    // Keep sort preset active state synced
    document.querySelectorAll('#market .discovery-presets [data-sort]').forEach(btn => {
      btn.classList.toggle('selected', btn.dataset.sort === detail.filters?.sort);
    });
  }

  window.addEventListener('x10:discovery-catalog', e => {
    catalogItems = Array.isArray(e.detail) ? e.detail : [];
    renderThesisBar(window.X10Discovery?.getFilters?.()?.thesis || '');
  });
  window.addEventListener('x10:discovery-table', e => {
    renderThesisBar(e.detail?.filters?.thesis || '');
    renderCohortStrip(e.detail || {});
  });

  /* ========================================================================
     2. #stock — SCORE ARCHITECTURE (4 FA PILLARS + 5 TA) & PRICE RULER
     ======================================================================== */
  function ensureStockVisualsHost() {
    const anchor = $('stock-score-context');
    if (!anchor) return null;
    let host = $('po-stock-visuals');
    if (!host) {
      host = el('div', 'po-stock-visuals');
      host.id = 'po-stock-visuals';
      anchor.after(host);
    }
    return host;
  }

  function pillarBar(label, weightText, scoreVal, coverageVal, color) {
    const has = finite(scoreVal);
    const width = has ? Math.max(2, Math.min(100, Number(scoreVal))) : 0;
    const covTxt = finite(coverageVal) ? ` · phủ ${fmt(Number(coverageVal) * 100, 0)}%` : '';
    return `
      <div class="po-pillar-row">
        <span class="po-pillar-label">${esc(label)}<small>${esc(weightText)}</small></span>
        <div class="po-pillar-track"><div class="po-pillar-fill" style="width:${width}%;background:${has ? color : 'transparent'}"></div></div>
        <span class="po-pillar-val">${has ? `${fmt(scoreVal, 1)}/100` : 'Thiếu'}${esc(covTxt)}</span>
      </div>`;
  }

  function renderPriceRuler(s) {
    const close = finite(s.close) ? Number(s.close) : null;
    const markers = [
      { key: 'ma200', label: 'MA200', val: s.ma200, color: '#6366f1' },
      { key: 'ma100', label: 'MA100', val: s.ma100, color: '#0ea5e9' },
      { key: 'ma50', label: 'MA50', val: s.ma50, color: '#0d9488' },
      { key: 'ma20', label: 'MA20', val: s.ma20, color: '#14b8a6' },
      { key: 'high20', label: 'Đỉnh 20P', val: s.high_close20, color: '#d97706' },
      { key: 'high60', label: 'Đỉnh 60P', val: s.high_close60, color: '#e11d48' },
    ].filter(m => finite(m.val) && Number(m.val) > 0)
      .map(m => ({ ...m, val: Number(m.val) }))
      .sort((a, b) => a.val - b.val);

    if (close === null || !markers.length) {
      return '<p class="muted">Chưa đủ các mốc MA/đỉnh 20-60 phiên để vẽ thước đo vị thế giá.</p>';
    }

    const allVals = [close, ...markers.map(m => m.val)];
    const rawMin = Math.min(...allVals), rawMax = Math.max(...allVals);
    const pad = (rawMax - rawMin || close * 0.1) * 0.14;
    const lo = rawMin - pad, hi = rawMax + pad, span = hi - lo || 1;
    const xPos = v => 26 + ((v - lo) / span) * 388;
    const closeX = Math.max(26, Math.min(414, xPos(close)));
    const closeLbl = `Giá ${fmt(close)}`;
    const closeHalfW = (closeLbl.length * 6.0 + 10) / 2;
    const closeLblX = Math.max(20 + closeHalfW, Math.min(420 - closeHalfW, closeX));

    // 4-lane overlap-free label placer (2 above, 2 below track at y=50)
    const lanes = [
      { y: 13, above: true, used: [] },
      { y: 31, above: true, used: [[closeLblX - closeHalfW - 6, closeLblX + closeHalfW + 6]] },
      { y: 77, above: false, used: [] },
      { y: 95, above: false, used: [] },
    ];
    const fits = (lane, l, r) => lane.used.every(([ul, ur]) => r + 5 <= ul || l - 5 >= ur);
    const placedMarkers = markers.map((m, idx) => {
      const mx = Math.max(26, Math.min(414, xPos(m.val)));
      const halfW = (m.label.length * 6.0 + 10) / 2;
      const idealX = Math.max(20 + halfW, Math.min(420 - halfW, mx));
      const order = idx % 2 === 0 ? [1, 0, 2, 3] : [2, 3, 0, 1];
      let chosenLane = null, tx = idealX;
      for (const li of order) {
        if (fits(lanes[li], idealX - halfW, idealX + halfW)) { chosenLane = lanes[li]; break; }
      }
      if (!chosenLane) {
        // Nudge along least-crowded lane
        let bestScore = Infinity;
        for (const li of order) {
          const lane = lanes[li];
          const maxRight = lane.used.reduce((acc, [, ur]) => Math.max(acc, ur), 18);
          const candX = Math.min(420 - halfW, maxRight + halfW + 6);
          if (fits(lane, candX - halfW, candX + halfW) && Math.abs(candX - idealX) < bestScore) {
            bestScore = Math.abs(candX - idealX);
            chosenLane = lane;
            tx = candX;
          }
        }
        if (!chosenLane) chosenLane = lanes[3];
      }
      chosenLane.used.push([tx - halfW, tx + halfW]);
      return { ...m, mx, tx, ty: chosenLane.y, above: chosenLane.above };
    });

    const chips = markers.map(m => {
      const diff = (close - m.val) / m.val;
      const cls = diff >= 0 ? 'positive' : 'negative';
      return `<span class="po-ruler-chip">${esc(m.label)}: <b>${fmt(m.val)}</b> (<span class="${cls}">${pct(diff, 1)}</span>)</span>`;
    }).join('');

    return `
      <div class="po-ruler-wrap">
        <svg class="po-ruler-svg" viewBox="0 0 440 106" role="img" aria-label="Thước đo vị thế giá so với MA và đỉnh gần nhất">
          <rect x="20" y="50" width="400" height="6" rx="3" fill="var(--line)"/>
          ${placedMarkers.map(m => {
            const needLeader = Math.abs(m.tx - m.mx) > 4;
            const stemY = m.above ? 37 : 63;
            const endY = m.above ? m.ty + 4 : m.ty - 9;
            return `<line x1="${m.mx.toFixed(1)}" y1="38" x2="${m.mx.toFixed(1)}" y2="66" stroke="${m.color}" stroke-width="2"/>${needLeader ? `<line x1="${m.mx.toFixed(1)}" y1="${stemY}" x2="${m.tx.toFixed(1)}" y2="${endY}" stroke="${m.color}" stroke-width="1" stroke-dasharray="2 2" opacity="0.7"/>` : ''}<text x="${m.tx.toFixed(1)}" y="${m.ty}" text-anchor="middle" font-size="9" font-weight="600" fill="var(--muted)">${esc(m.label)}</text>`;
          }).join('')}
          <circle class="po-pin-halo" cx="${closeX.toFixed(1)}" cy="53" r="11" fill="none" stroke="var(--accent, #059669)" stroke-width="2"/>
          <circle cx="${closeX.toFixed(1)}" cy="53" r="7" fill="var(--accent, #059669)" stroke="#fff" stroke-width="2"/>
          <text x="${closeLblX.toFixed(1)}" y="31" text-anchor="middle" font-size="10" font-weight="700" fill="var(--text)">${esc(closeLbl)}</text>
        </svg>
        <div class="po-ruler-chips">${chips}</div>
      </div>`;
  }

  function renderHorizonBars(s) {
    const items = [
      { label: '3 tháng', val: s.r_3m },
      { label: '6 tháng', val: s.r_6m },
      { label: '12 tháng', val: s.r_12m },
      { label: 'VN-Index 6T', val: s.vnindex_r_6m, bench: true },
      { label: 'RS 6T (vượt trội)', val: s.rs_6m },
    ].filter(x => finite(x.val));
    if (!items.length) return '<p class="muted">Chưa có dữ liệu hiệu suất đa kỳ hạn.</p>';
    const maxAbs = Math.max(0.1, ...items.map(x => Math.abs(Number(x.val))));
    return `<div class="po-horizon-bars">${items.map(x => {
      const v = Number(x.val), ratio = Math.min(48, (Math.abs(v) / maxAbs) * 48);
      const left = v >= 0 ? 50 : 50 - ratio;
      const color = x.bench ? '#64748b' : v >= 0 ? '#10b981' : '#f43f5e';
      return `<div class="po-horizon-row"><span>${esc(x.label)}</span><div class="po-horizon-track"><div class="po-horizon-zero"></div><div class="po-horizon-fill" style="left:${left.toFixed(1)}%;width:${Math.max(1.5, ratio).toFixed(1)}%;background:${color}"></div></div><b class="${v >= 0 ? 'positive' : 'negative'}" style="text-align:right">${pct(v, 1)}</b></div>`;
    }).join('')}</div>`;
  }

  function enhanceStockMetricCards(s) {
    const cards = [...document.querySelectorAll('#stock-metrics .metric')];
    if (cards.length < 4 || !s) return;

    const scoreTone = v => !finite(v) ? 'neutral' : Number(v) >= 60 ? 'high' : Number(v) >= 35 ? 'mid' : 'low';
    const scoreTier = v => !finite(v) ? 'Chưa có' : Number(v) >= 60 ? 'Dẫn dắt' : Number(v) >= 35 ? 'Trung tính' : 'Yếu';
    const actionKey = String(s.final_action || 'WATCH').toUpperCase();
    const actionToneMap = { BUY: 'high', SCREEN_BUY: 'high', HOLD: 'mid', WATCH: 'watch', EXIT: 'low', DATA_REVIEW: 'neutral' };

    const rebuildCard = (card, { tone, badge, badgeTone, footHtml, asActionPill = false }) => {
      if (!card) return;
      card.dataset.tone = tone;
      const labelEl = card.querySelector('.po-kpi-head > span:first-child') || card.querySelector('small:first-child, span:first-child');
      const strongEl = card.querySelector('strong');
      if (!labelEl || !strongEl) return;
      const labelText = labelEl.textContent.trim();

      const head = el('div', 'po-kpi-head');
      const lblSpan = document.createElement('span');
      lblSpan.textContent = labelText;
      head.append(lblSpan);
      if (badge) head.append(el('span', `po-kpi-badge tone-${badgeTone || tone}`, esc(badge)));

      const valWrap = el('div', 'po-kpi-value');
      if (asActionPill) strongEl.classList.add('po-kpi-action-pill', `action-${actionKey}`);
      valWrap.append(strongEl);

      const foot = el('div', 'po-kpi-foot', footHtml);
      card.replaceChildren(head, valWrap, foot);
    };

    const clamp = v => finite(v) ? Math.max(0, Math.min(100, Number(v))) : 0;

    // 1. Điểm tổng hợp
    const uVal = s.unified_score;
    const uTone = scoreTone(uVal);
    rebuildCard(cards[0], {
      tone: uTone,
      badge: scoreTier(uVal),
      footHtml: `<div class="po-kpi-bar"><i style="width:${clamp(uVal)}%"></i></div><div class="po-kpi-sub"><span>Ngưỡng MUA ≥ 60</span><b>20% FA · 80% TA</b></div>`
    });

    // 2. Tín hiệu
    const sigDate = s.signal_date ? String(s.signal_date).slice(0, 10).split('-').reverse().join('/') : '—';
    const isReview = actionKey === 'DATA_REVIEW';
    const ctxText = isReview ? 'Chưa đủ 252 phiên khớp lệnh' : (s.market_bull ? 'VN-Index ≥ MA50' : 'Thị trường phòng thủ');
    rebuildCard(cards[1], {
      tone: actionToneMap[actionKey] || 'watch',
      badge: isReview ? 'Không nội suy' : (s.market_bull ? 'Tích cực' : 'Phòng thủ'),
      asActionPill: true,
      footHtml: `<div class="po-kpi-bar is-full"><i style="width:100%"></i></div><div class="po-kpi-sub"><span>${esc(ctxText)}</span><b>${esc(sigDate)}</b></div>`
    });

    // 3. FA
    const faVal = s.fa_score;
    const faCov = finite(s.fa_coverage) ? `${fmt(Number(s.fa_coverage) * 100, 1)}% phủ` : 'Chưa đủ';
    const effTxt = finite(s.effective_fa) ? `FA hiệu dụng ${fmt(s.effective_fa, 1)}` : (s.fa_status === 'READY' ? 'Đủ dữ liệu' : 'Thiếu BCTC');
    rebuildCard(cards[2], {
      tone: finite(faVal) ? (Number(faVal) >= 55 ? 'info' : scoreTone(faVal)) : 'neutral',
      badge: faCov,
      badgeTone: s.fa_status === 'READY' ? 'high' : 'watch',
      footHtml: `<div class="po-kpi-bar"><i style="width:${clamp(faVal)}%"></i></div><div class="po-kpi-sub"><span>${esc(effTxt)}</span><b>Trọng số 20%</b></div>`
    });

    // 4. TA
    const taVal = s.ta_score;
    const gates = [s.momentum_pass, s.rs_pass, s.trend_pass, s.breakout_pass, s.volume_pass, s.market_bull];
    const passCnt = gates.filter(g => g === 1 || g === true).length;
    const vr = finite(s.volume_ratio) ? `${fmt(s.volume_ratio, 2)}x TB20` : '—';
    rebuildCard(cards[3], {
      tone: scoreTone(taVal),
      badge: `${passCnt}/6 cổng`,
      footHtml: `<div class="po-kpi-bar"><i style="width:${clamp(taVal)}%"></i></div><div class="po-kpi-sub"><span>KL ${esc(vr)}</span><b>Trọng số 80%</b></div>`
    });
  }

  function renderStockVisuals(detail) {
    const host = ensureStockVisualsHost();
    if (!host) return;
    const s = detail?.signal || {}, ticker = detail?.ticker || $('ticker')?.value || '';
    if (!s || (!finite(s.unified_score) && !finite(s.fa_score) && !finite(s.ta_score))) {
      host.innerHTML = '';
      return;
    }
    enhanceStockMetricCards(s);

    const effFa = finite(s.effective_fa) ? Number(s.effective_fa) : (finite(s.fa_score) ? Number(s.fa_score) : 0);
    const ta = finite(s.ta_score) ? Number(s.ta_score) : 0;
    const faContrib = effFa * 0.2, taContrib = ta * 0.8;
    const faWidth = Math.max(0, Math.min(20, faContrib));
    const taWidth = Math.max(0, Math.min(80, taContrib));
    const vr = finite(s.volume_ratio) ? Number(s.volume_ratio) : null;

    host.innerHTML = `
      <article class="panel po-vis-card">
        <h3><span>Cấu trúc điểm X10 · ${esc(ticker)}</span><span class="chip">${fmt(s.unified_score, 1)} / 100</span></h3>
        <div>
          <div class="po-split-track" role="img" aria-label="Đóng góp FA ${fmt(faContrib, 1)} điểm và TA ${fmt(taContrib, 1)} điểm">
            <div class="po-split-fa" style="width:${faWidth.toFixed(1)}%"></div>
            <div class="po-split-ta" style="width:${taWidth.toFixed(1)}%"></div>
          </div>
          <div class="po-split-meta">
            <span><b style="color:#0284c7">● FA hiệu dụng (20%):</b> +${fmt(faContrib, 1)} đ (gốc ${fmt(s.fa_score, 1)} · phủ ${fmt((s.fa_coverage || 0) * 100, 0)}%)</span>
            <span><b style="color:#059669">● TA kỹ thuật (80%):</b> +${fmt(taContrib, 1)} đ (TA ${fmt(ta, 1)})</span>
          </div>
        </div>
        <div class="po-pillars">
          ${pillarBar('Chất lượng (FA)', '40%', s.quality_score, s.quality_coverage, '#0284c7')}
          ${pillarBar('Tăng trưởng (FA)', '25%', s.growth_score, s.growth_coverage, '#0ea5e9')}
          ${pillarBar('Định giá (FA)', '20%', s.value_score, s.value_coverage, '#6366f1')}
          ${pillarBar('An toàn TC (FA)', '15%', s.safety_score, s.safety_coverage, '#8b5cf6')}
          ${pillarBar('Kỹ thuật tổng (TA)', '80%', s.ta_score, vr != null ? null : null, vr != null && vr >= 1.3 ? '#059669' : '#10b981')}
        </div>
        <div class="po-split-meta">
          <span>Khối lượng phiên / TB20: <b>${vr != null ? `${fmt(vr, 2)}x` : '—'}</b></span>
          <span>GTGD TB20: <b>${money(s.avg_trading_value_20d)}</b></span>
        </div>
      </article>
      <article class="panel po-vis-card">
        <h3><span>Thước đo vị thế giá &amp; Sức mạnh 3T–12T</span><span class="chip">${esc(window.X10VI?.tr?.(s.market_context || '') || s.market_context || 'VN-INDEX')}</span></h3>
        ${renderPriceRuler(s)}
        ${renderHorizonBars(s)}
        <div class="po-next-workflow">
          <button type="button" class="subtle" data-stock-go="liquidity">Kiểm tra sổ lệnh ↗</button>
          <button type="button" class="subtle" data-stock-go="trading">Mô phỏng đặt lệnh ↗</button>
          <button type="button" class="subtle" data-stock-go="alerts">Tạo cảnh báo giá ↗</button>
          <button type="button" class="subtle" data-stock-go="ai">Hỏi trợ lý AI ↗</button>
        </div>
      </article>`;

    host.querySelectorAll('[data-stock-go]').forEach(btn => {
      btn.onclick = () => {
        const dest = btn.dataset.stockGo;
        if (dest === 'trading' && $('order-ticker')) $('order-ticker').value = ticker;
        if (dest === 'alerts' && $('rule-ticker')) $('rule-ticker').value = ticker;
        location.hash = dest;
      };
    });
  }

  window.addEventListener('x10:stock-summary', e => renderStockVisuals(e.detail));

  /* ========================================================================
     3. #derivatives — TERM-STRUCTURE CURVE VISUAL (VN30 & VN100)
     ======================================================================== */
  function renderTermStructure(detail = {}) {
    const hostPanel = document.querySelector('#derivatives .panel');
    const basisTable = $('basis-table');
    if (!hostPanel || !basisTable) return;
    let host = $('po-term-structure');
    if (!host) {
      host = el('div', 'po-term-structure');
      host.id = 'po-term-structure';
      basisTable.before(host);
    }
    const all = Array.isArray(detail.all) ? detail.all : [];
    const selectedTicker = detail.selected || '';
    if (!all.length) { host.innerHTML = ''; return; }

    const buildGroupCard = idx => {
      const items = all
        .filter(r => r.underlying_index === idx && r.display_pair && finite(r.display_pair.future))
        .slice()
        .sort((a, b) => String(a.expiry || '').localeCompare(String(b.expiry || '')));
      if (!items.length) {
        return `<div class="po-term-card"><div class="po-term-head"><h3>Đường cong kỳ hạn ${idx}</h3><span class="chip">Chưa có giá</span></div><p class="muted">Chưa có cặp giá kỳ hạn cho rổ ${idx}.</p></div>`;
      }
      const spot = Number(items.find(r => finite(r.display_pair?.spot))?.display_pair.spot);
      const pts = items.map(r => Number(r.display_pair.future));
      const allVals = Number.isFinite(spot) ? [spot, ...pts] : pts;
      const minV = Math.min(...allVals), maxV = Math.max(...allVals);
      const pad = (maxV - minV || 10) * 0.22;
      const lo = minV - pad, hi = maxV + pad, span = hi - lo || 1;
      const yAt = v => 122 - ((v - lo) / span) * 86;
      const n = items.length;
      const xAt = i => 42 + (n === 1 ? 130 : (i / (n - 1)) * 256);
      const spotY = Number.isFinite(spot) ? yAt(spot) : null;
      const spotTxt = Number.isFinite(spot) ? `Spot ${fmt(spot, 2)}` : '';
      const spotW = spotTxt.length * 5.6 + 14;
      const poly = items.map((r, i) => `${xAt(i).toFixed(1)},${yAt(Number(r.display_pair.future)).toFixed(1)}`).join(' ');
      const lineColor = idx === 'VN30' ? '#4f46e5' : '#0d9488';

      return `
        <div class="po-term-card">
          <div class="po-term-head">
            <h3>Đường cong kỳ hạn ${idx} (${n} kỳ hạn)</h3>
            <span class="chip">${Number.isFinite(spot) ? `Cơ sở ${idx}: ${fmt(spot, 2)}` : 'Đang chờ cơ sở'}</span>
          </div>
          <svg class="po-term-svg" viewBox="0 0 400 156" role="img" aria-label="Đường cong giá hợp đồng tương lai ${idx} qua các kỳ đáo hạn">
            ${spotY != null ? `<line x1="18" y1="${spotY.toFixed(1)}" x2="316" y2="${spotY.toFixed(1)}" stroke="#64748b" stroke-width="1.5" stroke-dasharray="5 4"/><rect x="${(394 - spotW).toFixed(1)}" y="${Math.max(4, Math.min(132, spotY - 10)).toFixed(1)}" width="${spotW.toFixed(1)}" height="19" rx="5" fill="var(--panel)" stroke="var(--line)"/><text x="${(394 - spotW / 2).toFixed(1)}" y="${(Math.max(4, Math.min(132, spotY - 10)) + 13).toFixed(1)}" text-anchor="middle" font-size="9.5" font-weight="600" fill="var(--muted)">${esc(spotTxt)}</text>` : ''}
            ${n > 1 ? `<polyline class="po-term-polyline" points="${poly}" fill="none" stroke="${lineColor}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>` : ''}
            ${items.map((r, i) => {
              const p = r.display_pair, fVal = Number(p.future), b = Number(p.basis);
              const x = xAt(i), y = yAt(fVal), isSel = r.ticker === selectedTicker;
              const fill = b > 0 ? '#059669' : b < 0 ? '#e11d48' : '#64748b';
              const placeBelow = y < 28 || (spotY != null && Math.abs(y - spotY) < 11 && spotY < y);
              const valY = placeBelow ? Math.min(130, y + 17) : Math.max(14, y - 10);
              return `<g style="cursor:pointer" data-term-select="${esc(r.ticker)}">${isSel ? `<circle class="po-pin-halo" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="10" fill="none" stroke="${fill}" stroke-width="2"/>` : ''}<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${isSel ? 7 : 5.5}" fill="${fill}" stroke="#fff" stroke-width="2"/><text x="${x.toFixed(1)}" y="${valY.toFixed(1)}" text-anchor="middle" font-size="9.5" font-weight="700" fill="var(--text)">${fmt(fVal, 1)}</text><text x="${x.toFixed(1)}" y="148" text-anchor="middle" font-size="9" fill="var(--muted)">${esc(r.ticker.slice(0, 6))}</text></g>`;
            }).join('')}
          </svg>
          <div class="po-term-nodes">
            ${items.map(r => {
              const p = r.display_pair, b = Number(p.basis);
              const cls = b > 0 ? 'positive' : b < 0 ? 'negative' : 'flat';
              return `<button type="button" class="po-term-node ${r.ticker === selectedTicker ? 'is-selected' : ''}" data-term-select="${esc(r.ticker)}"><b>${esc(r.ticker)}</b><span class="${cls}">${b > 0 ? '+' : ''}${fmt(b, 2)}đ (${pct(p.basis_pct, 2)})</span><small class="muted">Đáo hạn ${esc(r.expiry || '—')}</small></button>`;
            }).join('')}
          </div>
        </div>`;
    };

    host.innerHTML = buildGroupCard('VN30') + buildGroupCard('VN100');
    host.querySelectorAll('[data-term-select]').forEach(elNode => {
      elNode.onclick = () => {
        const sel = $('basis-contract-select');
        if (sel) {
          sel.value = elNode.dataset.termSelect;
          sel.dispatchEvent(new Event('change', { bubbles: true }));
        }
      };
    });
  }

  window.addEventListener('x10:derivatives-view', e => renderTermStructure(e.detail));

  /* ========================================================================
     4. #strategy — PERIOD COMPARISON BAR CHART & ACTION FUNNEL
     ======================================================================== */
  let cachedSummary = null;
  async function renderStrategyVisuals(detail = {}) {
    const periodsEl = $('backtest-periods');
    if (!periodsEl) return;
    let host = $('po-period-chart');
    if (!host) {
      host = el('div', 'po-strategy-visuals');
      host.id = 'po-period-chart';
      periodsEl.before(host);
    }
    const re = detail?.backtest?.research_evaluation || {};
    const blocks = [
      { label: 'Train 2019–2024', s: re.train_2019_2024, b: re.train_benchmark },
      { label: 'Validation 2025', s: re.validation_2025, b: re.validation_2025_benchmark },
      { label: 'Stress 2026', s: re.stress_2026, b: re.stress_2026_benchmark },
    ].filter(x => x.s || x.b);

    if (!cachedSummary) {
      try {
        const r = await fetch('/v1/summary', { credentials: 'same-origin' });
        if (r.ok) cachedSummary = await r.json();
      } catch { /* optional */ }
    }

    const maxRate = Math.max(0.15, ...blocks.flatMap(x => [Math.abs(x.s?.cagr || 0), Math.abs(x.b?.cagr || 0)]));
    const barW = v => finite(v) ? Math.min(100, (Math.abs(Number(v)) / maxRate) * 100).toFixed(1) : '0';

    const actions = cachedSummary?.actions || [];
    const totalAct = actions.reduce((s, a) => s + Number(a.count || 0), 0) || 1;
    const actColors = { BUY: '#059669', HOLD: '#0284c7', WATCH: '#d97706', EXIT: '#e11d48', DATA_REVIEW: '#64748b' };
    const cov = cachedSummary?.coverage || {};

    host.innerHTML = `
      <div class="po-strategy-box">
        <h3>Đối chiếu CAGR theo giai đoạn (X10 vs VN-Index)</h3>
        ${blocks.length ? blocks.map(x => `
          <div class="po-period-item">
            <strong>${esc(x.label)} <small class="muted">(Sharpe X10: ${fmt(x.s?.sharpe, 2)} · MaxDD: ${pct(x.s?.maximum_drawdown, 1)})</small></strong>
            <div class="po-period-pair">
              <div class="po-period-bar-row"><span>X10</span><div class="po-pillar-track"><div class="po-pillar-fill" style="width:${barW(x.s?.cagr)}%;background:${(x.s?.cagr || 0) >= 0 ? '#4f46e5' : '#e11d48'}"></div></div><b class="${(x.s?.cagr || 0) >= 0 ? 'positive' : 'negative'}">${pct(x.s?.cagr, 1)}</b></div>
              <div class="po-period-bar-row"><span>VN-Index</span><div class="po-pillar-track"><div class="po-pillar-fill" style="width:${barW(x.b?.cagr)}%;background:#64748b"></div></div><span>${pct(x.b?.cagr, 1)}</span></div>
            </div>
          </div>`).join('') : '<p class="muted">Chưa có số liệu phân kỳ kiểm thử.</p>'}
      </div>
      <div class="po-strategy-box">
        <h3>Phân bố tín hiệu toàn kho (${fmt(cov.total || totalAct)} mã)</h3>
        <div class="po-funnel-bar">
          ${actions.map(a => `<span style="width:${(Number(a.count) / totalAct) * 100}%;background:${actColors[a.final_action] || '#94a3b8'}" title="${esc(window.X10VI?.tr?.(a.final_action) || a.final_action)}: ${fmt(a.count)}"></span>`).join('')}
        </div>
        <div class="po-funnel-list">
          ${actions.map(a => `<div class="po-funnel-chip"${a.final_action === 'DATA_REVIEW' ? ' title="Mã mới niêm yết (IPO) hoặc UPCoM giao dịch thưa chưa đủ 200–252 phiên khớp lệnh — X10 không điền khuyết giá ảo"' : ''}><span>${esc(window.X10VI?.tr?.(a.final_action) || a.final_action)}</span><b>${fmt(a.count)}</b></div>`).join('')}
          <div class="po-funnel-chip"><span>FA đủ dữ liệu</span><b>${fmt(cov.fa_ready)}</b></div>
          <div class="po-funnel-chip"><span>TA sẵn sàng</span><b>${fmt(cov.ta_ready)}</b></div>
        </div>
        <p class="muted" style="margin:8px 0 0;font-size:12px;line-height:1.45">* <strong>Chưa đủ lịch sử (&lt; 252P)</strong>: mã mới niêm yết hoặc UPCoM giao dịch thưa chưa đủ 200–252 phiên tính MA200/r_12m — X10 không nội suy giá ảo.</p>
      </div>`;
  }

  window.addEventListener('x10:strategy-data', e => renderStrategyVisuals(e.detail));

  /* ========================================================================
     5. #liquidity, #trading, #portfolio — CAPITAL CHIPS, BOOK TUG & RISK METERS
     ======================================================================== */
  function mountCapitalChips(inputId, onSelect) {
    const input = $(inputId);
    if (!input || document.querySelector(`.po-capital-chips[data-for="${inputId}"]`)) return;
    const host = el('div', 'po-capital-chips', `<span>Vốn nhanh:</span>${[
      [10e6, '10 triệu'],
      [20e6, '20 triệu'],
      [50e6, '50 triệu'],
      [100e6, '100 triệu'],
      [200e6, '200 triệu'],
    ].map(([val, lbl]) => `<button type="button" class="subtle" data-cap="${val}">${lbl}</button>`).join('')}`);
    host.dataset.for = inputId;
    const targetParent = input.closest('label') || input;
    targetParent.after(host);
    host.querySelectorAll('[data-cap]').forEach(btn => {
      btn.onclick = () => {
        const cap = Number(btn.dataset.cap);
        input.value = cap;
        input.dispatchEvent(new Event('input', { bubbles: true }));
        if (onSelect) onSelect(cap);
      };
    });
  }

  function installCapitalPresets() {
    mountCapitalChips('order-capital', async cap => {
      const tk = String($('order-ticker')?.value || '').trim().toUpperCase();
      const qtyInput = $('order-quantity');
      if (!tk || !qtyInput) return;
      const item = catalogItems.find(r => r.ticker === tk);
      if (item && finite(item.close) && Number(item.close) > 0) {
        const lots = Math.max(100, Math.floor(cap / Number(item.close) / 100) * 100);
        qtyInput.value = lots;
        qtyInput.dispatchEvent(new Event('input', { bubbles: true }));
      }
    });
    mountCapitalChips('absorb-capital');
  }

  window.addEventListener('x10:liquidity-data', e => {
    const bookTable = $('book-table');
    if (!bookTable) return;
    let tug = $('po-book-tug');
    if (!tug) {
      tug = el('div', 'po-book-tug');
      tug.id = 'po-book-tug';
      bookTable.before(tug);
    }
    const b = e.detail || {};
    const bidQty = (b.bids || []).reduce((s, r) => s + Number(r.quantity || 0), 0);
    const askQty = (b.asks || []).reduce((s, r) => s + Number(r.quantity || 0), 0);
    const tot = bidQty + askQty;
    if (!tot) {
      tug.innerHTML = '<span class="muted">Chưa có khối lượng đặt 3 bước giá để vẽ áp lực mua/bán.</span>';
      return;
    }
    const bidPct = (bidQty / tot) * 100, askPct = 100 - bidPct;
    tug.innerHTML = `
      <div class="po-book-tug-labels">
        <span class="positive">Tổng đặt MUA: ${fmt(bidQty)} CP (${fmt(bidPct, 1)}%)</span>
        <span class="negative">Tổng đặt BÁN: ${fmt(askQty)} CP (${fmt(askPct, 1)}%)</span>
      </div>
      <div class="po-book-tug-bar">
        <span style="width:${bidPct.toFixed(1)}%;background:#10b981"></span>
        <span style="width:${askPct.toFixed(1)}%;background:#f43f5e"></span>
      </div>`;
  });

  window.addEventListener('x10:risk-data', e => {
    const host = $('risk-summary');
    if (!host) return;
    const r = e.detail || {}, hhi = finite(r.concentration_hhi) ? Number(r.concentration_hhi) : null;
    if (hhi == null) return;
    let meter = host.querySelector('.po-risk-meter');
    if (!meter) {
      meter = el('div', 'po-risk-meter');
      host.append(meter);
    }
    const level = hhi < 0.15 ? 'Phân tán tốt' : hhi <= 0.25 ? 'Tập trung trung bình' : 'Tập trung cao';
    const pinPct = Math.max(2, Math.min(98, (hhi / 0.5) * 100));
    meter.innerHTML = `
      <div class="po-dist-head"><span>Thước đo tập trung danh mục (HHI)</span><b>${fmt(hhi, 3)} · ${level}</b></div>
      <div class="po-hhi-track"><span class="po-hhi-pin" style="left:${pinPct.toFixed(1)}%"></span></div>`;
  });

  window.addEventListener('x10:stress-data', e => {
    const host = $('stress-result');
    if (!host) return;
    const d = e.detail || {};
    if (!finite(d.base_equity) && !finite(d.pnl)) return;
    let vis = host.querySelector('.po-stress-visual');
    if (!vis) {
      vis = el('div', 'po-stress-visual');
      host.append(vis);
    }
    const base = Number(d.base_equity || 0), stressed = Number(d.stressed_equity || (base + Number(d.pnl || 0)));
    const ratio = base > 0 ? Math.max(5, Math.min(100, (stressed / base) * 100)) : 100;
    vis.innerHTML = `
      <div class="po-dist-head"><span>Tài sản trước vs sau cú sốc</span><b>${money(base)} → ${money(stressed)}</b></div>
      <div class="po-pillar-track"><div class="po-pillar-fill" style="width:${ratio.toFixed(1)}%;background:${stressed < base ? '#f43f5e' : '#10b981'}"></div></div>`;
  });

  installCapitalPresets();
  window.addEventListener('x10:view', () => installCapitalPresets());
})();
