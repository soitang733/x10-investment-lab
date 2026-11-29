'use strict';
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (v, d = 0) => v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString('vi-VN', { maximumFractionDigits: d });
  const pct = v => v == null || !Number.isFinite(Number(v)) ? '—' : `${Number(v) > 0 ? '+' : ''}${fmt(Number(v) * 100, 2)}%`;

  /* ------------------------------------------------------------------------
     1. PER-VIEW ANIMATED MULTI-COLOR SVG ILLUSTRATIONS (.heading #x10-hero-art)
     ------------------------------------------------------------------------ */
  const HERO_ARTS = {
    overview: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <defs>
          <linearGradient id="ov-g1" x1="0" y1="0" x2="240" y2="80"><stop stop-color="#14b8a6"/><stop offset=".55" stop-color="#0ea5e9"/><stop offset="1" stop-color="#6366f1"/></linearGradient>
          <linearGradient id="ov-fill" x1="0" y1="12" x2="0" y2="76"><stop stop-color="#14b8a6" stop-opacity=".34"/><stop offset="1" stop-color="#0ea5e9" stop-opacity="0"/></linearGradient>
        </defs>
        <g opacity=".82">
          <rect class="x10-svg-bar" x="18" y="42" width="10" height="28" rx="3" fill="#10b981" style="animation-delay:0s"/>
          <rect class="x10-svg-bar" x="34" y="34" width="10" height="36" rx="3" fill="#0ea5e9" style="animation-delay:.3s"/>
          <rect class="x10-svg-bar" x="50" y="48" width="10" height="22" rx="3" fill="#f43f5e" style="animation-delay:.6s"/>
          <rect class="x10-svg-bar" x="66" y="28" width="10" height="42" rx="3" fill="#10b981" style="animation-delay:.9s"/>
          <rect class="x10-svg-bar" x="82" y="36" width="10" height="34" rx="3" fill="#6366f1" style="animation-delay:1.2s"/>
        </g>
        <path d="M104 62 C126 58, 138 30, 158 34 C178 38, 192 16, 222 14 L222 72 L104 72 Z" fill="url(#ov-fill)"/>
        <path class="x10-svg-draw" d="M104 62 C126 58, 138 30, 158 34 C178 38, 192 16, 222 14" stroke="url(#ov-g1)" stroke-width="3" stroke-linecap="round"/>
        <circle class="x10-svg-sonar" cx="222" cy="14" r="9" stroke="#14b8a6" stroke-width="1.6"/>
        <circle cx="222" cy="14" r="4.5" fill="#10b981" stroke="#fff" stroke-width="1.5"/>
      </svg>`,
    stock: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <defs><linearGradient id="st-g" x1="16" y1="68" x2="224" y2="14"><stop stop-color="#10b981"/><stop offset=".6" stop-color="#06b6d4"/><stop offset="1" stop-color="#3b82f6"/></linearGradient></defs>
        <line x1="28" y1="22" x2="28" y2="64" stroke="#10b981" stroke-width="2"/><rect x="22" y="32" width="12" height="22" rx="2.5" fill="#10b981"/>
        <line x1="50" y1="18" x2="50" y2="56" stroke="#f43f5e" stroke-width="2"/><rect x="44" y="25" width="12" height="19" rx="2.5" fill="#f43f5e"/>
        <line x1="72" y1="14" x2="72" y2="52" stroke="#10b981" stroke-width="2"/><rect x="66" y="20" width="12" height="22" rx="2.5" fill="#10b981"/>
        <path class="x10-svg-draw" d="M20 56 Q84 44, 136 28 T220 18" stroke="url(#st-g)" stroke-width="3" stroke-linecap="round"/>
        <path class="x10-svg-draw" d="M20 62 Q92 56, 150 42 T220 34" stroke="#f59e0b" stroke-width="2" stroke-dasharray="4 4" stroke-linecap="round"/>
        <g class="x10-svg-float">
          <circle cx="196" cy="24" r="14" stroke="#06b6d4" stroke-width="1.6" stroke-dasharray="3 3"/>
          <circle cx="196" cy="24" r="5" fill="#10b981"/>
        </g>
      </svg>`,
    market: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <defs><linearGradient id="mk-g" x1="20" y1="10" x2="220" y2="70"><stop stop-color="#4f46e5"/><stop offset=".55" stop-color="#06b6d4"/><stop offset="1" stop-color="#10b981"/></linearGradient></defs>
        <rect x="20" y="14" width="52" height="52" rx="10" fill="#10b981" opacity=".88"/>
        <rect x="78" y="14" width="38" height="28" rx="7" fill="#06b6d4" opacity=".85"/>
        <rect x="78" y="46" width="38" height="20" rx="6" fill="#f43f5e" opacity=".82"/>
        <rect x="122" y="14" width="36" height="52" rx="8" fill="#6366f1" opacity=".82"/>
        <g class="x10-svg-float">
          <circle cx="196" cy="36" r="18" stroke="url(#mk-g)" stroke-width="3"/>
          <line x1="209" y1="49" x2="222" y2="62" stroke="url(#mk-g)" stroke-width="3.5" stroke-linecap="round"/>
          <circle class="x10-svg-pulse" cx="196" cy="36" r="6" fill="#10b981"/>
        </g>
      </svg>`,
    foreign: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <defs><linearGradient id="fg-g" x1="20" y1="10" x2="220" y2="70"><stop stop-color="#0284c7"/><stop offset=".5" stop-color="#0d9488"/><stop offset="1" stop-color="#10b981"/></linearGradient></defs>
        <circle cx="52" cy="40" r="24" stroke="url(#fg-g)" stroke-width="2.5"/>
        <ellipse cx="52" cy="40" rx="11" ry="24" stroke="url(#fg-g)" stroke-width="1.8"/>
        <line x1="28" y1="40" x2="76" y2="40" stroke="url(#fg-g)" stroke-width="1.8"/>
        <rect class="x10-svg-bar" x="104" y="24" width="16" height="40" rx="3" fill="#10b981"/>
        <rect class="x10-svg-bar" x="126" y="42" width="16" height="22" rx="3" fill="#f43f5e" style="animation-delay:.25s"/>
        <rect class="x10-svg-bar" x="148" y="18" width="16" height="46" rx="3" fill="#10b981" style="animation-delay:.5s"/>
        <path class="x10-svg-draw" d="M174 52 L194 34 L218 18" stroke="#0284c7" stroke-width="2.8" stroke-linecap="round"/>
        <circle class="x10-svg-pulse" cx="218" cy="18" r="4.5" fill="#10b981"/>
      </svg>`,
    derivatives: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <defs><linearGradient id="dv-g1" x1="16" y1="40" x2="224" y2="40"><stop stop-color="#7c3aed"/><stop offset=".5" stop-color="#0ea5e9"/><stop offset="1" stop-color="#10b981"/></linearGradient></defs>
        <line x1="16" y1="42" x2="224" y2="42" stroke="#64748b" stroke-width="1.5" stroke-dasharray="5 4"/>
        <path class="x10-svg-draw" d="M20 56 C56 12, 96 14, 128 40 C160 66, 194 62, 222 22" stroke="url(#dv-g1)" stroke-width="3" stroke-linecap="round"/>
        <path class="x10-svg-draw" d="M20 46 C58 26, 98 28, 128 42 C158 56, 196 50, 222 28" stroke="#ec4899" stroke-width="2.2" stroke-linecap="round" opacity=".85"/>
        <circle class="x10-svg-pulse" cx="128" cy="41" r="5" fill="#7c3aed"/>
        <circle class="x10-svg-pulse" cx="222" cy="22" r="5" fill="#10b981"/>
      </svg>`,
    portfolio: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <g transform="translate(56,40)">
          <circle r="26" stroke="#e2e8f0" stroke-opacity=".28" stroke-width="10"/>
          <circle r="26" stroke="#2563eb" stroke-width="10" stroke-dasharray="62 164" stroke-linecap="round"/>
          <circle r="26" stroke="#10b981" stroke-width="10" stroke-dasharray="48 164" stroke-dashoffset="-66" stroke-linecap="round"/>
          <circle r="26" stroke="#7c3aed" stroke-width="10" stroke-dasharray="36 164" stroke-dashoffset="-118" stroke-linecap="round"/>
        </g>
        <path class="x10-svg-draw" d="M114 58 L142 46 L168 50 L198 22 L222 16" stroke="#10b981" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
        <g class="x10-svg-float" transform="translate(194,38)">
          <path d="M16 0 L30 6 V18 C30 27 16 33 16 33 C16 33 2 27 2 18 V6 Z" fill="#2563eb" fill-opacity=".18" stroke="#3b82f6" stroke-width="2"/>
          <path d="M10 16 L14 20 L22 12" stroke="#10b981" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
        </g>
      </svg>`,
    trading: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <rect x="22" y="20" width="76" height="14" rx="4" fill="#10b981" opacity=".88"/>
        <rect x="22" y="42" width="54" height="14" rx="4" fill="#f43f5e" opacity=".85"/>
        <path class="x10-svg-draw" d="M112 28 H168 L156 18 M168 28 L156 38" stroke="#10b981" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
        <path class="x10-svg-draw" d="M168 50 H112 L124 40 M112 50 L124 60" stroke="#f59e0b" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
        <circle class="x10-svg-sonar" cx="204" cy="40" r="16" stroke="#10b981" stroke-width="2"/>
        <circle cx="204" cy="40" r="11" fill="#10b981"/>
        <path d="M199 40 L203 44 L210 36" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>`,
    strategy: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <defs><linearGradient id="sr-f" x1="0" y1="10" x2="0" y2="74"><stop stop-color="#4f46e5" stop-opacity=".35"/><stop offset="1" stop-color="#14b8a6" stop-opacity="0"/></linearGradient></defs>
        <path d="M22 64 L64 54 L106 42 L152 28 L216 14 L216 68 L22 68 Z" fill="url(#sr-f)"/>
        <path class="x10-svg-draw" d="M22 64 L64 54 L106 42 L152 28 L216 14" stroke="#4f46e5" stroke-width="3" stroke-linecap="round"/>
        <path class="x10-svg-draw" d="M22 66 L74 60 L126 56 L176 48 L216 42" stroke="#14b8a6" stroke-width="2.2" stroke-dasharray="4 4"/>
        <circle class="x10-svg-pulse" cx="216" cy="14" r="5" fill="#f59e0b"/>
      </svg>`,
    liquidity: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <rect class="x10-svg-bar" x="24" y="34" width="22" height="34" rx="4" fill="#10b981"/>
        <rect class="x10-svg-bar" x="52" y="24" width="22" height="44" rx="4" fill="#0d9488" style="animation-delay:.3s"/>
        <rect class="x10-svg-bar" x="80" y="16" width="22" height="52" rx="4" fill="#06b6d4" style="animation-delay:.6s"/>
        <rect class="x10-svg-bar" x="122" y="26" width="22" height="42" rx="4" fill="#f43f5e" style="animation-delay:.2s"/>
        <rect class="x10-svg-bar" x="150" y="36" width="22" height="32" rx="4" fill="#fb7185" style="animation-delay:.5s"/>
        <path d="M186 58 A22 22 0 1 1 226 58" stroke="#0891b2" stroke-width="4" stroke-linecap="round"/>
        <line class="x10-svg-float" x1="206" y1="54" x2="218" y2="34" stroke="#10b981" stroke-width="3" stroke-linecap="round"/>
      </svg>`,
    alerts: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <circle class="x10-svg-sonar" cx="120" cy="40" r="26" stroke="#f43f5e" stroke-width="2"/>
        <circle class="x10-svg-sonar" cx="120" cy="40" r="18" stroke="#f59e0b" stroke-width="2" style="animation-delay:.7s"/>
        <g class="x10-svg-float">
          <path d="M104 46 C104 34, 110 24, 120 24 C130 24, 136 34, 136 46 L142 52 H98 Z" fill="#f59e0b" stroke="#ea580c" stroke-width="2" stroke-linejoin="round"/>
          <circle cx="120" cy="56" r="4" fill="#e11d48"/>
        </g>
        <path class="x10-svg-draw" d="M24 54 L56 40 L84 48" stroke="#ea580c" stroke-width="2.5" stroke-linecap="round"/>
        <path class="x10-svg-draw" d="M156 46 L184 26 L216 32" stroke="#e11d48" stroke-width="2.5" stroke-linecap="round"/>
      </svg>`,
    ai: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <defs><linearGradient id="ai-g" x1="20" y1="16" x2="210" y2="68"><stop stop-color="#7c3aed"/><stop offset=".5" stop-color="#ec4899"/><stop offset="1" stop-color="#06b6d4"/></linearGradient></defs>
        <path class="x10-svg-draw" d="M36 52 L88 26 L136 48 L184 22 L214 44 M88 26 L136 18 L184 22" stroke="url(#ai-g)" stroke-width="2.2" stroke-linecap="round"/>
        <circle class="x10-svg-pulse" cx="36" cy="52" r="5" fill="#7c3aed"/>
        <circle class="x10-svg-pulse" cx="88" cy="26" r="6" fill="#ec4899" style="animation-delay:.4s"/>
        <circle class="x10-svg-pulse" cx="136" cy="48" r="5" fill="#06b6d4" style="animation-delay:.8s"/>
        <circle class="x10-svg-pulse" cx="184" cy="22" r="6" fill="#8b5cf6" style="animation-delay:1.1s"/>
        <path class="x10-svg-float" d="M204 12 L207 20 L215 23 L207 26 L204 34 L201 26 L193 23 L201 20 Z" fill="#ec4899"/>
      </svg>`,
    api: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <defs><linearGradient id="api-g" x1="20" y1="12" x2="220" y2="68"><stop stop-color="#0f766e"/><stop offset=".5" stop-color="#0284c7"/><stop offset="1" stop-color="#6366f1"/></linearGradient></defs>
        <rect x="22" y="16" width="84" height="48" rx="10" fill="#0f766e" fill-opacity=".12" stroke="url(#api-g)" stroke-width="2"/>
        <path d="M44 34 L34 40 L44 46 M66 34 L76 40 L66 46 M58 31 L52 49" stroke="url(#api-g)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
        <path class="x10-svg-draw" d="M114 40 H158" stroke="#0284c7" stroke-width="2.6" stroke-dasharray="4 4"/>
        <rect class="x10-svg-float" x="164" y="18" width="54" height="44" rx="10" fill="#6366f1" fill-opacity=".14" stroke="#6366f1" stroke-width="2"/>
        <path d="M177 34 H205 M177 44 H197" stroke="#6366f1" stroke-width="2.6" stroke-linecap="round"/>
      </svg>`,
    profile: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <defs><linearGradient id="pf-g" x1="20" y1="12" x2="220" y2="68"><stop stop-color="#0f766e"/><stop offset=".55" stop-color="#0284c7"/><stop offset="1" stop-color="#6366f1"/></linearGradient></defs>
        <circle cx="60" cy="40" r="24" fill="#0f766e" fill-opacity=".14" stroke="url(#pf-g)" stroke-width="2.2"/>
        <circle cx="60" cy="34" r="8" stroke="url(#pf-g)" stroke-width="2.2"/>
        <path d="M45 55 C48 47, 72 47, 75 55" stroke="url(#pf-g)" stroke-width="2.2" stroke-linecap="round"/>
        <path class="x10-svg-draw" d="M98 40 H156" stroke="#0284c7" stroke-width="2.4" stroke-dasharray="4 4"/>
        <rect class="x10-svg-float" x="166" y="18" width="52" height="44" rx="10" fill="#6366f1" fill-opacity=".14" stroke="#6366f1" stroke-width="2"/>
        <path d="M180 34 H204 M180 44 H196" stroke="#10b981" stroke-width="2.6" stroke-linecap="round"/>
      </svg>`,
    method: () => `
      <svg viewBox="0 0 240 80" fill="none">
        <rect x="26" y="18" width="58" height="44" rx="9" fill="#0f766e" fill-opacity=".14" stroke="#0d9488" stroke-width="2"/>
        <path d="M40 34 H70 M40 44 H62" stroke="#0d9488" stroke-width="2.5" stroke-linecap="round"/>
        <path class="x10-svg-draw" d="M96 40 H150" stroke="#3b82f6" stroke-width="2.5" stroke-dasharray="4 4"/>
        <g class="x10-svg-float">
          <circle cx="192" cy="40" r="22" stroke="#8b5cf6" stroke-width="2.5" fill="#8b5cf6" fill-opacity=".12"/>
          <path d="M183 40 L190 47 L203 33" stroke="#10b981" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
        </g>
      </svg>`,
  };

  function syncHeroArt(view) {
    const active = view || location.hash.slice(1) || 'overview';
    document.body.dataset.view = active;
    const heading = document.querySelector('.heading');
    if (!heading) return;
    let art = document.getElementById('x10-hero-art');
    if (!art) {
      art = document.createElement('div');
      art.id = 'x10-hero-art';
      art.className = 'x10-hero-art';
      art.setAttribute('aria-hidden', 'true');
      const src = heading.querySelector('.source');
      if (src) src.before(art); else heading.append(art);
    }
    art.innerHTML = (HERO_ARTS[active] || HERO_ARTS.overview)();
  }

  /* ------------------------------------------------------------------------
     2. SMOOTH GPU LIVE TICKER TAPE (.topbar -> #x10-ticker-tape) & MOTION TOGGLE
     ------------------------------------------------------------------------ */
  const tapeData = { indices: [], items: [], liveQuotes: new Map(), marketLive: false };
  const tapeAnim = { offset: 0, lastTs: 0, paused: false, hover: false, raf: 0, lastSig: '' };

  function syncMotionButton() {
    const off = document.body.classList.contains('x10-motion-off');
    const btn = document.getElementById('x10-motion-toggle');
    if (btn) {
      btn.textContent = off ? 'Hiệu ứng động: Đang tắt' : 'Hiệu ứng động: Đang bật';
      btn.setAttribute('aria-pressed', String(!off));
    }
  }

  function ensureMotionToggle() {
    const saved = localStorage.getItem('x10-motion');
    if (saved === 'off') document.body.classList.add('x10-motion-off');
    else document.body.classList.remove('x10-motion-off');

    const box = document.querySelector('.sidebar-bottom');
    if (!box || document.getElementById('x10-motion-toggle')) {
      syncMotionButton();
      return;
    }
    const btn = document.createElement('button');
    btn.id = 'x10-motion-toggle';
    btn.type = 'button';
    btn.className = 'subtle';
    btn.style.marginTop = '6px';
    btn.onclick = () => {
      const nextOff = !document.body.classList.contains('x10-motion-off');
      document.body.classList.toggle('x10-motion-off', nextOff);
      try { localStorage.setItem('x10-motion', nextOff ? 'off' : 'on'); } catch {}
      syncMotionButton();
    };
    box.append(btn);
    syncMotionButton();
  }

  function tickTicker(ts) {
    tapeAnim.raf = requestAnimationFrame(tickTicker);
    const track = document.querySelector('#x10-ticker-tape .x10-tape-track');
    if (!track) return;
    if (!tapeAnim.lastTs) tapeAnim.lastTs = ts;
    const dt = Math.min(0.05, Math.max(0, (ts - tapeAnim.lastTs) / 1000));
    tapeAnim.lastTs = ts;

    const motionOff = document.body.classList.contains('x10-motion-off');
    if (motionOff) {
      track.style.transform = 'translate3d(0, 0, 0)';
      return;
    }
    if (tapeAnim.paused || tapeAnim.hover) return;

    const half = track.scrollWidth / 2;
    if (half <= 10) return;
    tapeAnim.offset = (tapeAnim.offset + 44 * dt) % half;
    track.style.transform = `translate3d(${-tapeAnim.offset.toFixed(2)}px, 0, 0)`;
  }

  function startTickerLoop() {
    if (!tapeAnim.raf) {
      tapeAnim.lastTs = 0;
      tapeAnim.raf = requestAnimationFrame(tickTicker);
    }
  }

  function renderTickerTape() {
    const topbar = document.querySelector('.topbar');
    if (!topbar) return;
    let tape = document.getElementById('x10-ticker-tape');
    if (!tape) {
      tape = document.createElement('div');
      tape.id = 'x10-ticker-tape';
      tape.className = 'x10-ticker-tape';
      tape.setAttribute('aria-label', 'Bảng chạy chỉ số và cổ phiếu nổi bật');
      tape.innerHTML = `<span class="x10-tape-live" aria-hidden="true"><i></i><b>SSI GẦN NHẤT</b></span><div class="x10-tape-viewport"><div class="x10-tape-track"></div></div><button type="button" id="x10-tape-toggle" class="x10-tape-toggle" aria-label="Tạm dừng bảng chạy" title="Tạm dừng / Chạy tiếp bảng giá">⏸</button>`;
      topbar.after(tape);
      const vp = tape.querySelector('.x10-tape-viewport');
      vp.addEventListener('mouseenter', () => { tapeAnim.hover = true; });
      vp.addEventListener('mouseleave', () => { tapeAnim.hover = false; });
      tape.querySelector('#x10-tape-toggle').onclick = () => {
        tapeAnim.paused = !tapeAnim.paused;
        const tgl = tape.querySelector('#x10-tape-toggle');
        tgl.textContent = tapeAnim.paused ? '▶' : '⏸';
        tgl.setAttribute('aria-label', tapeAnim.paused ? 'Chạy tiếp bảng giá' : 'Tạm dừng bảng giá');
        tape.classList.toggle('is-paused', tapeAnim.paused);
      };
    }

    const entries = [];
    const seen = new Set();
    for (const idx of tapeData.indices || []) {
      const price = idx.price ?? idx.index_value;
      const chg = idx.change_pct ?? (idx.index_change_percent != null ? Number(idx.index_change_percent) / 100 : null);
      if (!idx.ticker || price == null || seen.has(idx.ticker)) continue;
      seen.add(idx.ticker);
      entries.push({ ticker: idx.ticker, price, chg, isIndex: true });
    }
    const sorted = (tapeData.items || [])
      .filter(r => r.close != null && r.trading_value != null)
      .slice()
      .sort((a, b) => (b.trading_value || 0) - (a.trading_value || 0));
    for (const s of sorted) {
      if (entries.length >= 18 || seen.has(s.ticker)) continue;
      seen.add(s.ticker);
      const live = tapeData.liveQuotes.get(s.ticker);
      entries.push({
        ticker: s.ticker,
        price: live?.price ?? s.close,
        chg: live?.change_pct ?? s.change_pct,
        isIndex: false,
      });
    }
    if (!entries.length) {
      tape.hidden = true;
      return;
    }
    tape.hidden = false;
    const liveBadge=tape.querySelector('.x10-tape-live');
    if(liveBadge){
      liveBadge.classList.toggle('is-live',tapeData.marketLive);
      const label=liveBadge.querySelector('b');
      if(label)label.textContent=tapeData.marketLive?'TRONG PHIÊN':'SSI GẦN NHẤT';
    }

    const sig = entries.map(e => `${e.ticker}:${e.price}:${e.chg}`).join('|');
    if (sig === tapeAnim.lastSig) {
      startTickerLoop();
      return;
    }
    tapeAnim.lastSig = sig;

    const chipHtml = e => {
      const c = Number(e.chg);
      const cls = !Number.isFinite(c) || c === 0 ? 'flat' : c > 0 ? 'up' : 'down';
      const arrow = cls === 'up' ? '▲' : cls === 'down' ? '▼' : '•';
      return `<button type="button" class="x10-tape-chip ${cls}" data-tape-ticker="${esc(e.ticker)}" ${e.isIndex ? 'data-tape-index="1"' : ''}><b>${esc(e.ticker)}</b><span>${fmt(e.price, e.isIndex ? 2 : 0)}</span><span class="tape-pct">${arrow} ${pct(e.chg)}</span></button>`;
    };

    const html = entries.map(chipHtml).join('');
    const track = tape.querySelector('.x10-tape-track');
    track.innerHTML = `${html}${html}`;
    const half = track.scrollWidth / 2;
    if (half > 10) tapeAnim.offset = tapeAnim.offset % half;
    track.querySelectorAll('[data-tape-ticker]').forEach(btn => {
      btn.onclick = () => {
        if (btn.dataset.tapeIndex) {
          location.hash = 'overview';
          document.querySelector(`#index-ribbon [data-index="${btn.dataset.tapeTicker}"]`)?.click();
        } else {
          window.X10App?.openTicker?.(btn.dataset.tapeTicker);
        }
      };
    });
    startTickerLoop();
  }

  function triggerVisualReveal() {
    if (document.body.classList.contains('x10-motion-off')) return;
    document.querySelectorAll('.po-pillar-fill, .po-split-fa, .po-split-ta, .po-horizon-fill, .po-book-tug-bar > span').forEach(bar => {
      bar.classList.remove('x10-bar-anim');
      void bar.offsetWidth;
      bar.classList.add('x10-bar-anim');
    });
  }

  /* ------------------------------------------------------------------------
     3. DECORATE WORKFLOW BADGES, INDEX TILES & ILLUSTRATED EMPTY STATES
     ------------------------------------------------------------------------ */
  function decorateWorkflowAndTiles() {
    document.querySelectorAll('.research-workflow ol li a').forEach((a, idx) => {
      if (a.querySelector('.wf-badge')) return;
      const num = `0${idx + 1}`;
      const badge = document.createElement('span');
      badge.className = `wf-badge wf-${idx + 1}`;
      badge.textContent = num;
      const copy = document.createElement('span');
      copy.className = 'wf-copy';
      while (a.firstChild) copy.append(a.firstChild);
      a.append(badge, copy);
    });

    document.querySelectorAll('#index-ribbon .index-tile').forEach(tile => {
      const sm = tile.querySelector('small');
      tile.classList.remove('is-up', 'is-down', 'is-flat');
      if (sm?.classList.contains('positive')) tile.classList.add('is-up');
      else if (sm?.classList.contains('negative')) tile.classList.add('is-down');
      else tile.classList.add('is-flat');
    });

    document.querySelectorAll('.empty:not(#signal-explanation)').forEach(el => {
      if (el.querySelector('.x10-empty-art')) return;
      const art = document.createElement('span');
      art.className = 'x10-empty-art';
      art.setAttribute('aria-hidden', 'true');
      art.innerHTML = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="8" stroke="var(--hero-a, #0d9488)" stroke-width="1.8" stroke-dasharray="3 3"/><circle cx="12" cy="12" r="3" fill="var(--hero-b, #0284c7)"/></svg>`;
      el.prepend(art);
    });
  }

  window.addEventListener('x10:view', e => {
    syncHeroArt(e.detail?.view);
    requestAnimationFrame(() => { decorateWorkflowAndTiles(); triggerVisualReveal(); });
  });
  for (const ev of ['x10:stock-summary', 'x10:derivatives-view', 'x10:strategy-data', 'x10:liquidity-data']) {
    window.addEventListener(ev, () => requestAnimationFrame(triggerVisualReveal));
  }
  window.addEventListener('x10:market', e => {
    const liveMap = new Map((e.detail?.indices || []).filter(r => r.price != null).map(r => [r.ticker, r]));
    const dailyMap = new Map((e.detail?.daily_indices || []).map(r => [r.ticker, r]));
    const order = ['VNINDEX', 'VN30', 'VN100', 'HNXINDEX', 'HNX30', 'HNXUPCOMINDEX'];
    const merged = order.map(code => liveMap.get(code) || dailyMap.get(code)).filter(Boolean);
    for (const r of liveMap.values()) {
      if (!order.includes(r.ticker)) merged.push(r);
    }
    tapeData.indices = merged;
    tapeData.liveQuotes = new Map(
      (e.detail?.quotes || []).filter(q => q.exchange !== 'DER' && q.price != null).map(q => [q.ticker, q])
    );
    renderTickerTape();
    requestAnimationFrame(decorateWorkflowAndTiles);
  });
  window.addEventListener('x10:status', e => {
    tapeData.marketLive=Boolean(e.detail?.market_live);
    renderTickerTape();
  });
  window.addEventListener('x10:discovery-catalog', e => {
    tapeData.items = e.detail || [];
    renderTickerTape();
  });

  const mainEl = document.querySelector('main');
  if (mainEl) new MutationObserver(() => requestAnimationFrame(decorateWorkflowAndTiles)).observe(mainEl, { childList: true, subtree: true });

  ensureMotionToggle();
  syncHeroArt(location.hash.slice(1) || 'overview');
  decorateWorkflowAndTiles();
})();
