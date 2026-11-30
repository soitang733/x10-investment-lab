'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const currentTicker = () => String(window.X10App?.ticker?.() || $('ticker')?.value || 'FPT').trim().toUpperCase() || 'FPT';

  if (document.getElementById('x10-mac-ai-fab')) return;

  /* ------------------------------------------------------------------------
     1. FLOATING MACOS / APPLE INTELLIGENCE ANIMATED ORB
     ------------------------------------------------------------------------ */
  const fab = document.createElement('button');
  fab.id = 'x10-mac-ai-fab';
  fab.type = 'button';
  fab.setAttribute('aria-label', 'Mở Trợ lý AI X10');
  fab.setAttribute('aria-expanded', 'false');
  fab.innerHTML = `
    <span class="mac-ai-orb-ring" aria-hidden="true"></span>
    <svg class="mac-ai-orb-svg" viewBox="0 0 64 64" fill="none" aria-hidden="true">
      <defs>
        <radialGradient id="mac-glass-bg" cx="35%" cy="28%" r="72%">
          <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.96"/>
          <stop offset="38%" stop-color="#6366f1" stop-opacity="0.95"/>
          <stop offset="74%" stop-color="#ec4899" stop-opacity="0.95"/>
          <stop offset="100%" stop-color="#0f172a" stop-opacity="0.98"/>
        </radialGradient>
        <radialGradient id="mac-plasma-cyan" cx="30%" cy="75%" r="60%">
          <stop offset="0%" stop-color="#2dd4bf" stop-opacity="0.95"/>
          <stop offset="100%" stop-color="#2dd4bf" stop-opacity="0"/>
        </radialGradient>
        <radialGradient id="mac-plasma-amber" cx="80%" cy="28%" r="55%">
          <stop offset="0%" stop-color="#fbbf24" stop-opacity="0.88"/>
          <stop offset="100%" stop-color="#f43f5e" stop-opacity="0"/>
        </radialGradient>
        <linearGradient id="mac-sheen" x1="12" y1="6" x2="42" y2="34" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#ffffff" stop-opacity="0.78"/>
          <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
        </linearGradient>
        <clipPath id="mac-orb-clip"><circle cx="32" cy="32" r="29"/></clipPath>
      </defs>
      <g clip-path="url(#mac-orb-clip)">
        <circle cx="32" cy="32" r="30" fill="url(#mac-glass-bg)"/>
        <ellipse class="mac-orb-wave-1" cx="22" cy="44" rx="22" ry="16" fill="url(#mac-plasma-cyan)"/>
        <ellipse class="mac-orb-wave-2" cx="46" cy="20" rx="19" ry="15" fill="url(#mac-plasma-amber)"/>
        <ellipse cx="26" cy="17" rx="17" ry="10" fill="url(#mac-sheen)"/>
      </g>
      <circle cx="32" cy="32" r="28.5" stroke="rgba(255,255,255,0.45)" stroke-width="1.2"/>
      <g class="mac-orb-spark">
        <path d="M32 18 L35.2 28.8 L46 32 L35.2 35.2 L32 46 L28.8 35.2 L18 32 L28.8 28.8 Z" fill="#ffffff" fill-opacity="0.96"/>
        <circle cx="44" cy="21" r="2.2" fill="#ffffff" fill-opacity="0.9"/>
      </g>
    </svg>
    <span class="mac-ai-pill" id="x10-mac-ai-pill">Trợ lý AI X10 · Dữ liệu X10</span>`;
  document.body.append(fab);

  /* ------------------------------------------------------------------------
     2. FLOATING MACOS FROSTED-GLASS CHAT WINDOW
     ------------------------------------------------------------------------ */
  const panel = document.createElement('section');
  panel.id = 'x10-mac-ai-panel';
  panel.setAttribute('aria-label', 'Cửa sổ Trợ lý AI X10');
  panel.hidden = true;
  panel.innerHTML = `
    <header class="mac-ai-titlebar">
      <div class="mac-traffic-lights" role="group" aria-label="Điều khiển cửa sổ">
        <button type="button" class="mac-dot mac-dot-close" id="mac-ai-close" title="Đóng">✕</button>
        <button type="button" class="mac-dot mac-dot-min" id="mac-ai-min" title="Thu gọn / Mở rộng">–</button>
        <button type="button" class="mac-dot mac-dot-full" id="mac-ai-expand" title="Mở toàn trang Trợ lý AI">↗</button>
      </div>
      <div class="mac-ai-mode-seg" role="tablist" aria-label="Phạm vi trả lời AI">
        <button type="button" id="mac-ai-mode-market" data-ai-mode="market" class="is-active">Tổng quan</button>
        <button type="button" id="mac-ai-mode-stock" data-ai-mode="stock">Theo mã</button>
      </div>
      <div class="mac-ai-controls">
        <div class="mac-ai-ticker-box" id="x10-mac-ai-ticker-wrap" hidden>
          <input id="x10-mac-ai-ticker" list="ticker-list" maxlength="12" aria-label="Mã cổ phiếu hỏi AI" value="${esc(currentTicker())}">
        </div>
        <button type="button" class="mac-ai-new-btn" id="mac-ai-new" title="Cuộc trò chuyện mới" hidden>+ Mới</button>
      </div>
    </header>
    <div class="mac-ai-body" id="x10-mac-ai-messages" data-no-vi="1" aria-live="polite"></div>
    <footer class="mac-ai-foot">
      <div id="x10-mac-ai-gate" class="mac-ai-gate" hidden>
        <span>Đăng nhập tài khoản web để hỏi AI trên dữ liệu thật.</span>
        <button type="button" id="x10-mac-ai-login">Đăng nhập</button>
      </div>
      <form class="mac-ai-form" id="x10-mac-ai-form">
        <textarea id="x10-mac-ai-input" rows="1" maxlength="1000" placeholder="Hỏi tổng quan thị trường, top mã X10, ngành hoặc bất kỳ mã nào…" required></textarea>
        <button type="submit" class="mac-ai-send" id="x10-mac-ai-send" aria-label="Gửi câu hỏi">↑</button>
      </form>
      <div class="mac-ai-disclaimer">
        <span>Enter gửi · Shift+Enter xuống dòng</span>
        <span>X10 tạo dữ kiện · Gemini chỉ diễn giải</span>
      </div>
    </footer>`;
  document.body.append(panel);

  const msgBox = $('x10-mac-ai-messages');
  const tickerWrap = $('x10-mac-ai-ticker-wrap');
  const tickerInput = $('x10-mac-ai-ticker');
  const newBtn = $('mac-ai-new');
  const qInput = $('x10-mac-ai-input');
  const sendBtn = $('x10-mac-ai-send');
  const gateBox = $('x10-mac-ai-gate');
  const pill = $('x10-mac-ai-pill');

  const THINKING_STEPS = [
    'Đang đọc dữ liệu thị trường & bộ lọc X10…',
    'Đang đối chiếu chỉ số FA/TA & thanh khoản…',
    'Đang tổng hợp phân tích & nguồn tham chiếu…',
  ];

  const state = { open: false, busy: false, mode: 'market', messages: [], thinkTimer: null, thinkSec: 0 };

  function updateModeUI() {
    $('mac-ai-mode-market')?.classList.toggle('is-active', state.mode === 'market');
    $('mac-ai-mode-stock')?.classList.toggle('is-active', state.mode === 'stock');
    if (tickerWrap) tickerWrap.hidden = state.mode !== 'stock';
    if (newBtn) newBtn.hidden = state.messages.length === 0;
    const tk = String(tickerInput.value || currentTicker()).trim().toUpperCase() || 'FPT';
    if (pill) pill.textContent = state.mode === 'market' ? 'Trợ lý AI X10 · Toàn thị trường' : `Trợ lý AI X10 · ${tk}`;
    if (qInput) {
      qInput.placeholder = state.mode === 'market'
        ? 'Hỏi thị trường, top mã X10, ngành, phái sinh…'
        : `Hỏi nhanh về ${tk}: tín hiệu, FA/TA, rủi ro…`;
    }
  }

  function syncTicker(tk) {
    const clean = String(tk || currentTicker()).trim().toUpperCase() || 'FPT';
    if (tickerInput && document.activeElement !== tickerInput) tickerInput.value = clean;
    updateModeUI();
    renderStarterChips();
  }

  function syncAuthGate() {
    const authed = Boolean(window.X10App?.identity?.());
    if (gateBox) gateBox.hidden = authed;
  }

  function starterPrompts() {
    if (state.mode === 'market') {
      return [
        'Mã nào đang đạt bộ lọc X10 và điều kiện nào còn thiếu?',
        'Tổng quan VN-Index, độ rộng thị trường và nhóm ngành hút tiền hôm nay?',
        'Phái sinh VN30 & VN100 đang phản ánh tâm lý thị trường thế nào?',
        'Đánh giá rủi ro và gợi ý cân bằng danh mục hiện tại của tôi?',
      ];
    }
    const tk = String(tickerInput.value || currentTicker()).trim().toUpperCase() || 'FPT';
    return [
      `Vì sao ${tk} có điểm X10 và tín hiệu hiện tại?`,
      `Rủi ro lớn nhất của ${tk} lúc này là gì?`,
      `Tin mới ảnh hưởng tới ${tk} thế nào?`,
      `Cần theo dõi mốc giá và khối lượng nào của ${tk}?`,
    ];
  }

  function renderStarterChips() {
    const host = msgBox.querySelector('.mac-ai-chips');
    if (!host) return;
    host.replaceChildren(...starterPrompts().map(prompt => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = prompt;
      btn.onclick = () => {
        qInput.value = prompt;
        qInput.focus();
      };
      return btn;
    }));
  }

  function stopThinkingTimer() {
    if (state.thinkTimer) {
      clearInterval(state.thinkTimer);
      state.thinkTimer = null;
    }
    state.thinkSec = 0;
  }

  function buildThinkingBubble() {
    const box = document.createElement('div');
    box.className = 'mac-ai-thinking';
    box.id = 'x10-mac-ai-thinking';
    box.innerHTML = `
      <span class="mac-thinking-dots" aria-hidden="true"><i></i><i></i><i></i></span>
      <span class="mac-thinking-label">
        <strong id="x10-mac-think-text">${esc(THINKING_STEPS[Math.min(THINKING_STEPS.length - 1, Math.floor(state.thinkSec / 3))])}</strong>
        <small id="x10-mac-think-clock">Đang suy nghĩ… ${state.thinkSec}s</small>
      </span>`;
    return box;
  }

  function renderThread() {
    updateModeUI();
    const nodes = [];
    if (state.messages.length === 0) {
      const welcome = document.createElement('div');
      welcome.className = 'mac-ai-welcome';
      welcome.innerHTML = state.mode === 'market'
        ? `<strong>Trợ lý AI X10 · Toàn thị trường</strong><p>X10 chuẩn bị dữ kiện SSI và kết quả định lượng; Gemini chỉ diễn giải, không tự tạo tín hiệu hay khuyến nghị mua bán.</p><div class="mac-ai-chips"></div>`
        : `<strong>Trợ lý AI X10 · Theo mã</strong><p>AI diễn giải FA, TA, thanh khoản và rủi ro do X10 cung cấp. Dữ liệu thiếu sẽ được nêu rõ.</p><div class="mac-ai-chips"></div>`;
      nodes.push(welcome);
    }

    for (const m of state.messages) {
      const bubble = document.createElement('article');
      bubble.className = `mac-ai-msg ${m.role === 'user' ? 'is-user' : 'is-bot'}`;
      if (m.role === 'user') {
        bubble.textContent = m.text;
      } else {
        const meta = document.createElement('span');
        meta.className = 'mac-ai-msg-meta';
        meta.textContent = m.ticker === 'MARKET' ? 'Toàn thị trường · Diễn giải bởi Gemini' : `${m.ticker} · Diễn giải bởi Gemini`;
        bubble.append(meta);
        const provenance = document.createElement('div');
        provenance.className = 'mac-ai-provenance';
        provenance.innerHTML = `<span>AI diễn giải · ${esc(m.grounding?.ai_provider||'Gemini')}</span><span>Dữ kiện · X10</span><span>Thị trường · SSI</span><p>${esc(m.grounding?.statement||'Dữ kiện và tín hiệu do X10 cung cấp; AI không thể thay đổi kết quả X10.')}</p>`;
        bubble.append(provenance);
        for (const para of String(m.text || '').split(/\n\s*\n/)) {
          const lines = para.split('\n');
          const first = lines[0].trim();
          if (lines.length > 1 && first.length < 90 && /^(?:\d+[.)]\s*)?(?:kết quả(?: định lượng)? x10|sức khỏe doanh nghiệp|xu hướng và dòng tiền|tín hiệu mô hình x10|ai diễn giải|mốc cần theo dõi|kết luận|tóm tắt|dữ kiện|dữ liệu|rủi ro|giới hạn|nguồn|điều kiện|cần theo dõi|nhận định|thị trường|cổ phiếu)/i.test(first)) {
            const h = document.createElement('h4');
            h.textContent = first;
            const p = document.createElement('p');
            p.textContent = lines.slice(1).join('\n');
            if (/^(?:kết quả(?: định lượng)? x10|sức khỏe doanh nghiệp|xu hướng và dòng tiền|tín hiệu mô hình x10)/i.test(first)) {
              h.className = 'mac-ai-evidence-title';
              p.className = 'mac-ai-evidence-body';
            }
            bubble.append(h, p);
          } else {
            const p = document.createElement('p');
            p.textContent = para;
            bubble.append(p);
          }
        }
        if (Array.isArray(m.sources) && m.sources.length) {
          const srcWrap = document.createElement('div');
          srcWrap.className = 'mac-ai-sources';
          m.sources.forEach((s, idx) => {
            try {
              const url = new URL(s.url);
              if (!['http:', 'https:'].includes(url.protocol)) return;
              const a = document.createElement('a');
              a.href = url.href;
              a.target = '_blank';
              a.rel = 'noopener noreferrer';
              a.textContent = `[${s.id || idx + 1}] ${s.title || url.hostname}`;
              srcWrap.append(a);
            } catch { /* skip malformed url */ }
          });
          if (srcWrap.children.length) bubble.append(srcWrap);
        }
      }
      nodes.push(bubble);
    }

    if (state.busy) nodes.push(buildThinkingBubble());

    msgBox.replaceChildren(...nodes);
    renderStarterChips();
    msgBox.scrollTop = msgBox.scrollHeight;
  }

  function openPanel(show) {
    state.open = show;
    panel.hidden = !show;
    panel.classList.remove('is-collapsed');
    fab.classList.toggle('is-open', show);
    fab.setAttribute('aria-expanded', String(show));
    if (show) {
      syncTicker(currentTicker());
      syncAuthGate();
      requestAnimationFrame(() => {
        msgBox.scrollTop = msgBox.scrollHeight;
        qInput.focus();
      });
    }
  }

  /* Gentle dragging with click discrimination (desktop only, clamped to viewport) */
  let drag = null;
  fab.addEventListener('pointerdown', e => {
    if (e.button !== 0 || window.innerWidth <= 760) return;
    const rect = fab.getBoundingClientRect();
    drag = { id: e.pointerId, sx: e.clientX, sy: e.clientY, left: rect.left, top: rect.top, moved: false };
  });
  window.addEventListener('pointermove', e => {
    if (!drag || e.pointerId !== drag.id) return;
    const dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
    if (!drag.moved && Math.hypot(dx, dy) < 7) return;
    drag.moved = true;
    const nx = Math.max(12, Math.min(window.innerWidth - 70, drag.left + dx));
    const ny = Math.max(12, Math.min(window.innerHeight - 70, drag.top + dy));
    fab.style.left = `${nx}px`;
    fab.style.top = `${ny}px`;
    fab.style.right = 'auto';
    fab.style.bottom = 'auto';
  });
  window.addEventListener('pointerup', e => {
    if (!drag || e.pointerId !== drag.id) return;
    const wasDrag = drag.moved;
    drag = null;
    if (wasDrag) fab.dataset.justDragged = '1';
  });

  fab.onclick = () => {
    if (fab.dataset.justDragged === '1') {
      delete fab.dataset.justDragged;
      return;
    }
    openPanel(!state.open);
  };

  $('mac-ai-close').onclick = () => openPanel(false);
  $('mac-ai-min').onclick = () => panel.classList.toggle('is-collapsed');
  $('mac-ai-expand').onclick = () => {
    openPanel(false);
    location.hash = 'ai';
  };
  $('mac-ai-mode-market').onclick = () => { state.mode = 'market'; renderThread(); };
  $('mac-ai-mode-stock').onclick = () => { state.mode = 'stock'; renderThread(); };
  newBtn.onclick = () => { state.messages = []; renderThread(); qInput.focus(); };
  $('x10-mac-ai-login').onclick = () => $('account')?.click();

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && state.open) openPanel(false);
  });

  qInput.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      $('x10-mac-ai-form').requestSubmit();
    }
  });

  $('x10-mac-ai-form').onsubmit = async e => {
    e.preventDefault();
    if (state.busy) return;
    const question = qInput.value.trim();
    if (!question) return;
    if (!window.X10App?.identity?.()) {
      syncAuthGate();
      $('account')?.click();
      return;
    }
    const isMarket = state.mode === 'market';
    const tk = isMarket ? 'MARKET' : (String(tickerInput.value || currentTicker()).trim().toUpperCase() || 'FPT');
    state.messages.push({ role: 'user', ticker: tk, text: question });
    qInput.value = '';

    state.busy = true;
    state.thinkSec = 0;
    sendBtn.disabled = true;
    panel.classList.add('is-loading');
    fab.classList.add('is-thinking');
    renderThread();

    stopThinkingTimer();
    state.thinkTimer = setInterval(() => {
      state.thinkSec += 1;
      const tEl = $('x10-mac-think-text'), cEl = $('x10-mac-think-clock');
      if (tEl) tEl.textContent = THINKING_STEPS[Math.min(THINKING_STEPS.length - 1, Math.floor(state.thinkSec / 3))];
      if (cEl) cEl.textContent = `Đang suy nghĩ… ${state.thinkSec}s`;
    }, 1000);

    try {
      const payload = isMarket ? { scope: 'MARKET', ticker: 'MARKET', question } : { ticker: tk, question };
      const r = await window.X10App.request('/v1/ai-analysis', payload);
      state.messages.push({ role: 'bot', ticker: tk, text: r.answer || 'Không có nội dung trả lời.', sources: r.sources || [], grounding: r.grounding || null });
      window.dispatchEvent(new CustomEvent('x10:ai-answer', { detail: { ticker: tk, question, answer: r.answer, sources: r.sources || [], id: r.history_id, grounding: r.grounding || null } }));
    } catch (err) {
      state.messages.push({ role: 'bot', ticker: tk, text: err?.message || 'Chưa thể kết nối trợ lý AI lúc này.' });
    } finally {
      stopThinkingTimer();
      state.busy = false;
      sendBtn.disabled = false;
      panel.classList.remove('is-loading');
      fab.classList.remove('is-thinking');
      renderThread();
    }
  };

  tickerInput.addEventListener('change', () => { updateModeUI(); renderStarterChips(); });
  window.addEventListener('x10:view', () => syncTicker(currentTicker()));
  window.addEventListener('x10:stock-summary', e => syncTicker(e.detail?.ticker || currentTicker()));
  window.addEventListener('x10:identity', () => syncAuthGate());
  $('ticker')?.addEventListener('change', () => syncTicker($('ticker').value));

  renderThread();
  syncTicker(currentTicker());
  syncAuthGate();
})();
