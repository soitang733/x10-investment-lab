'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const currentView = () => (location.hash.slice(1) || 'overview');
  const currentTicker = () => String(window.X10App?.ticker?.() || $('ticker')?.value || '').trim().toUpperCase();

  const marketState = { data: null, loading: false, sentiment: '', theme: '' };
  const stockState = { ticker: '', data: null, loading: false, sentiment: '', theme: '', source: '' };
  const reportCommentState = { ticker: '', data: null, loading: false };

  function renderNewsDigest(data, { scope = 'market', activeTheme = '', onThemeClick = null } = {}) {
    const d = data?.digest;
    if (!d || !d.executive_summary) return '';
    const themes = d.themes || [];
    const tickers = d.mentioned_tickers || [];
    const takeaways = (d.takeaways && d.takeaways.length) ? d.takeaways : (d.highlights || []);
    const toneCls = d.tone_code === 'positive' ? 'is-pos' : d.tone_code === 'negative' ? 'is-neg' : 'is-neu';
    const heading = d.headline || (scope === 'stock' ? 'Bản tin nhanh cổ phiếu' : 'Bản tin nhanh thị trường');
    const modeLabel = d.synthesis_mode === 'ai' ? 'Tổng hợp AI · X10' : 'Điểm tin nhanh';
    return `
      <section class="x10-news-digest" data-no-vi="1" aria-label="Bản tin tổng hợp nhanh">
        <div class="x10-digest-top">
          <div class="x10-digest-headline">
            <span class="x10-news-pill ${toneCls}">${esc(d.tone_label || 'Phân hóa')}</span>
            <strong>${esc(heading)}</strong>
            <span class="x10-digest-ai-badge">${esc(modeLabel)}</span>
          </div>
          <div class="x10-digest-meter" title="Tích cực ${d.positive_pct || 0}% · Trung tính ${d.neutral_pct || 0}% · Tiêu cực ${d.negative_pct || 0}%">
            <i class="is-pos" style="width:${d.positive_pct || 0}%"></i>
            <i class="is-neu" style="width:${d.neutral_pct || 0}%"></i>
            <i class="is-neg" style="width:${d.negative_pct || 0}%"></i>
          </div>
        </div>
        <p class="x10-digest-summary">${esc(d.executive_summary)}</p>
        ${d.freshness_note ? `<div class="x10-digest-freshness">${esc(d.freshness_note)}</div>` : ''}
        ${takeaways.length ? `<div class="x10-digest-section-title">Điểm chính nhà đầu tư cần nắm</div><ul class="x10-digest-takeaways">${takeaways.map(item => {
          const tTone = item.tone || item.sentiment || 'neutral';
          const hCls = tTone === 'positive' ? 'is-pos' : tTone === 'negative' ? 'is-neg' : 'is-neu';
          const txt = item.text || item.title || '';
          const when = item.date_short || item.published_at || 'Mới cập nhật';
          const href = safeExternalUrl(item.url);
          const meta = href !== '#'
            ? `<a class="x10-digest-src" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(item.source || 'Nguồn tin')} · ${esc(when)} ↗</a>`
            : `<small>${esc(item.source || 'Nguồn tin')} · ${esc(when)}</small>`;
          return `<li><span class="x10-news-pill ${hCls}">${esc(item.tag || 'Điểm tin')}</span><span class="x10-digest-takeaway-text">${esc(txt)}</span>${meta}</li>`;
        }).join('')}</ul>` : ''}
        ${d.watch_point ? `<div class="x10-digest-watch"><strong>Cần theo dõi:</strong> ${esc(d.watch_point)}</div>` : ''}
        ${themes.length ? `<div class="x10-digest-row"><span class="x10-digest-lbl">Chủ đề lọc nhanh:</span><div class="x10-digest-tags">${themes.map(t => `<button type="button" class="x10-digest-theme ${activeTheme === t.key ? 'is-active' : ''}" data-digest-theme="${esc(t.key)}" data-digest-scope="${scope}">${esc(t.label)} <b>${t.count}</b></button>`).join('')}</div></div>` : ''}
        ${tickers.length && scope === 'market' ? `<div class="x10-digest-row"><span class="x10-digest-lbl">Mã nhắc nhiều:</span><div class="x10-digest-tags">${tickers.map(m => `<button type="button" class="x10-digest-ticker" data-digest-ticker="${esc(m.ticker)}" title="Mở phân tích ${esc(m.ticker)}">${esc(m.ticker)} <small>(${m.mentions})</small></button>`).join('')}</div></div>` : ''}
      </section>
    `;
  }

  function wireDigestInteractions(container, scope, onThemeToggle) {
    if (!container) return;
    container.querySelectorAll('[data-digest-theme]').forEach(btn => {
      btn.onclick = () => onThemeToggle?.(btn.dataset.digestTheme || '');
    });
    container.querySelectorAll('[data-digest-ticker]').forEach(btn => {
      btn.onclick = () => {
        const tk = btn.dataset.digestTicker;
        if (tk) window.X10App?.openTicker?.(tk);
      };
    });
  }

  async function downloadPdf(url, fallbackName, btn, statusEl) {
    const oldText = btn ? btn.textContent : '';
    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Đang tạo PDF…';
    }
    if (statusEl) statusEl.textContent = 'Đang kết xuất PDF A4…';
    try {
      const resp = await fetch(url, { credentials: 'same-origin', signal: AbortSignal.timeout(45000) });
      if (!resp.ok) {
        let msg = `Không xuất được PDF (HTTP ${resp.status})`;
        try {
          const body = await resp.json();
          if (body?.error) msg = body.error;
        } catch {}
        throw new Error(msg);
      }
      const blob = await resp.blob();
      const disp = resp.headers.get('Content-Disposition') || '';
      const match = disp.match(/filename="?([^"]+)"?/i);
      const filename = match ? match[1] : fallbackName;
      const objUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = objUrl;
      a.download = filename;
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(objUrl), 5000);
      if (statusEl) statusEl.textContent = `Đã tải ${filename}`;
    } catch (err) {
      if (statusEl) statusEl.textContent = err.message || 'Lỗi xuất PDF';
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = oldText;
      }
    }
  }

  function safeExternalUrl(raw) {
    try {
      const u = new URL(String(raw || ''));
      return u.protocol === 'http:' || u.protocol === 'https:' ? u.href : '#';
    } catch {
      return '#';
    }
  }

  function renderNewsCards(items, { emptyText = 'Chưa có bài viết phù hợp bộ lọc.' } = {}) {
    if (!items || !items.length) {
      return `<p class="empty">${esc(emptyText)}</p>`;
    }
    return `<div class="x10-news-grid">${items.map(item => {
      const s = item.sentiment === 'positive' ? 'is-pos' : item.sentiment === 'negative' ? 'is-neg' : 'is-neu';
      const href = safeExternalUrl(item.url);
      return `<article class="x10-news-card">
        <div class="x10-news-card-meta">
          <span class="x10-news-pill is-src">${esc(item.source || 'Tài chính')}</span>
          <span class="x10-news-pill ${s}">${esc(item.sentiment_label || 'Trung tính')}</span>
          ${item.category ? `<span class="x10-news-pill is-cat">${esc(item.category)}</span>` : ''}
          <span>${esc(item.published_at || 'Mới cập nhật')}</span>
        </div>
        <a class="x10-news-card-title" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(item.title)}</a>
        ${item.summary ? `<p class="x10-news-card-summary">${esc(item.summary)}</p>` : ''}
      </article>`;
    }).join('')}</div>`;
  }

  function renderSummaryStrip(data) {
    if (!data) return '';
    const s = data.sentiment_summary || {};
    const when = data.fetched_at && String(data.fetched_at).includes('T')
      ? new Date(data.fetched_at).toLocaleTimeString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })
      : '';
    return `
      <span>Tổng cộng <b>${data.total || 0}</b> bài viết</span>
      <span class="x10-news-pill is-pos">Tích cực: ${s.positive || 0}</span>
      <span class="x10-news-pill is-neu">Trung tính: ${s.neutral || 0}</span>
      <span class="x10-news-pill is-neg">Tiêu cực: ${s.negative || 0}</span>
      ${when ? `<span>· Quét lúc ${esc(when)}${data.cached ? ' (cache)' : ' (live)'}</span>` : ''}
    `;
  }

  /* =====================================================================
     1. #overview — Market News Feed + Market Digest PDF Button
     ===================================================================== */
  function ensureMarketNewsPanel() {
    const sectorArticle = $('sector-map')?.closest('article');
    if (!sectorArticle) return null;
    let panel = $('x10-market-news-panel');
    if (!panel) {
      panel = document.createElement('article');
      panel.id = 'x10-market-news-panel';
      panel.className = 'panel x10-news-panel';
      panel.innerHTML = `
        <div class="x10-news-head">
          <div>
            <span class="section-kicker">TIN TỨC TÀI CHÍNH · QUÉT ĐA NGUỒN</span>
            <h2>Điểm tin thị trường trực tuyến</h2>
          </div>
          <div class="x10-news-controls">
            <div class="x10-news-filters" id="x10-market-news-filters">
              <button type="button" class="x10-news-chip is-active" data-mnews-sent="">Tất cả</button>
              <button type="button" class="x10-news-chip" data-mnews-sent="positive">Tích cực</button>
              <button type="button" class="x10-news-chip" data-mnews-sent="neutral">Trung tính</button>
              <button type="button" class="x10-news-chip" data-mnews-sent="negative">Tiêu cực</button>
            </div>
            <button type="button" id="x10-market-news-refresh" class="x10-news-refresh">Quét tin mới</button>
            <button type="button" id="x10-market-news-ai" class="x10-news-refresh">Hỏi AI tổng hợp tin</button>
            <button type="button" id="x10-market-pdf-btn" class="x10-pdf-btn">Xuất bản tin PDF</button>
            <span id="x10-market-pdf-status" class="x10-news-toast"></span>
          </div>
        </div>
        <div id="x10-market-news-strip" class="x10-news-summary-strip">Đang chuẩn bị luồng tin…</div>
        <div id="x10-market-news-body" class="empty">Đang quét tin từ CafeF, Vietstock, VnEconomy, VnExpress…</div>
      `;
      sectorArticle.after(panel);

      panel.querySelectorAll('[data-mnews-sent]').forEach(btn => {
        btn.onclick = () => {
          marketState.sentiment = btn.dataset.mnewsSent || '';
          panel.querySelectorAll('[data-mnews-sent]').forEach(b => b.classList.toggle('is-active', b === btn));
          paintMarketNews();
        };
      });
      $('x10-market-news-refresh').onclick = () => loadMarketNews(true);
      $('x10-market-news-ai').onclick = () => {
        const fab = $('x10-mac-ai-fab');
        const panel = $('x10-mac-ai-panel');
        if (panel && panel.hidden && fab) fab.click();
        const modeMkt = $('mac-ai-mode-market');
        if (modeMkt && !modeMkt.classList.contains('is-active')) modeMkt.click();
        const inp = $('x10-mac-ai-input');
        if (inp) {
          inp.value = 'Tổng hợp điểm tin tài chính mới nhất hôm nay và tác động tới VN-Index, dòng tiền khối ngoại.';
          inp.focus();
        }
      };
      $('x10-market-pdf-btn').onclick = () => {
        downloadPdf(
          '/v1/web/report-pdf?scope=market&include_news=1',
          'X10_BaoCao_ThiTruongVN.pdf',
          $('x10-market-pdf-btn'),
          $('x10-market-pdf-status')
        );
      };
    }
    return panel;
  }

  function paintMarketNews() {
    const body = $('x10-market-news-body');
    const strip = $('x10-market-news-strip');
    if (!body || !strip) return;
    if (!marketState.data) return;
    strip.innerHTML = renderSummaryStrip(marketState.data);
    let items = marketState.data.items || [];
    if (marketState.sentiment) {
      items = items.filter(a => a.sentiment === marketState.sentiment);
    }
    if (marketState.theme) {
      items = items.filter(a => Array.isArray(a.themes) && a.themes.includes(marketState.theme));
    }
    const digestHtml = renderNewsDigest(marketState.data, { scope: 'market', activeTheme: marketState.theme });
    body.className = '';
    body.innerHTML = digestHtml + renderNewsCards(items.slice(0, 8), { emptyText: 'Chưa có tin thị trường ở nhóm bộ lọc này.' });
    wireDigestInteractions(body, 'market', tk => {
      marketState.theme = marketState.theme === tk ? '' : tk;
      paintMarketNews();
    });
  }

  async function loadMarketNews(refresh = false) {
    if (!ensureMarketNewsPanel() || marketState.loading) return;
    if (!refresh && marketState.data) {
      paintMarketNews();
      return;
    }
    marketState.loading = true;
    const btn = $('x10-market-news-refresh');
    if (btn) { btn.disabled = true; btn.textContent = 'Đang quét…'; }
    try {
      const resp = await fetch(`/v1/web/news?scope=market&limit=24&refresh=${refresh ? '1' : '0'}`, {
        credentials: 'same-origin',
        signal: AbortSignal.timeout(25000),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      marketState.data = (await resp.json()).data;
      paintMarketNews();
    } catch {
      const body = $('x10-market-news-body');
      if (body && !marketState.data) body.textContent = 'Tạm thời chưa quét được tin thị trường. Bấm "Quét tin mới" để thử lại.';
    } finally {
      marketState.loading = false;
      if (btn) { btn.disabled = false; btn.textContent = 'Quét tin mới'; }
    }
  }

  /* =====================================================================
     2. #stock — Header PDF Button + Report Tab Export Bar + Ticker News Tab
     ===================================================================== */
  function ensureStockHeaderPdfButton() {
    const host = document.querySelector('#stock-identity .stock-next-actions');
    if (!host || $('stock-export-pdf')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'stock-export-pdf';
    btn.textContent = 'Xuất báo cáo PDF';
    btn.onclick = () => {
      const sym = currentTicker();
      if (!sym) { $('ticker')?.focus(); return; }
      downloadPdf(
        `/v1/web/report-pdf?ticker=${encodeURIComponent(sym)}&depth=full&include_news=1`,
        `X10_BaoCao_${sym}.pdf`,
        btn,
        $('x10-report-pdf-status')
      );
    };
    host.prepend(btn);
  }

  function ensureStockReportPdfBar() {
    const ws = $('stock-report-workspace');
    const parent = ws?.parentElement;
    if (!parent || $('x10-report-pdf-bar')) return;
    const bar = document.createElement('div');
    bar.id = 'x10-report-pdf-bar';
    bar.className = 'x10-pdf-bar';
    bar.innerHTML = `
      <div class="x10-pdf-bar-left">
        <strong>Xuất báo cáo nghiên cứu A4 (PDF)</strong>
        <span>Gộp tín hiệu định lượng X10, biểu đồ kỹ thuật, BCTC, định giá ngành & tin tức mạng.</span>
      </div>
      <div class="x10-pdf-bar-actions">
        <select id="x10-pdf-depth" aria-label="Độ sâu báo cáo PDF">
          <option value="full">Đầy đủ (6 trang A4)</option>
          <option value="compact">Tóm tắt (3 trang A4)</option>
        </select>
        <label class="x10-pdf-check">
          <input type="checkbox" id="x10-pdf-include-news" checked> Kèm tin tức mạng
        </label>
        <button type="button" id="x10-pdf-preview-btn" class="x10-news-refresh">Xem trước bản in</button>
        <button type="button" id="x10-pdf-download-btn" class="x10-pdf-btn">Tải báo cáo PDF</button>
        <span id="x10-report-pdf-status" class="x10-news-toast"></span>
      </div>
    `;
    ws.before(bar);

    const buildUrl = format => {
      const sym = currentTicker();
      const depth = $('x10-pdf-depth')?.value || 'full';
      const incNews = $('x10-pdf-include-news')?.checked ? '1' : '0';
      return `/v1/web/report-pdf?ticker=${encodeURIComponent(sym)}&depth=${encodeURIComponent(depth)}&include_news=${incNews}&format=${format}`;
    };

    $('x10-pdf-preview-btn').onclick = () => { if (!currentTicker()) { $('ticker')?.focus(); return; } window.open(buildUrl('html'), '_blank', 'noopener'); };
    $('x10-pdf-download-btn').onclick = () => {
      const sym = currentTicker();
      if (!sym) { $('ticker')?.focus(); return; }
      downloadPdf(
        buildUrl('pdf'),
        `X10_BaoCao_${sym}.pdf`,
        $('x10-pdf-download-btn'),
        $('x10-report-pdf-status')
      );
    };
  }

  function ensureAnalystCommentaryPanel() {
    const ws = $('stock-report-workspace');
    if (!ws) return null;
    let host = $('x10-analyst-commentary');
    if (!host) {
      host = document.createElement('section');
      host.id = 'x10-analyst-commentary';
      host.className = 'x10-analyst-card';
      host.setAttribute('data-no-vi', '1');
      ws.before(host);
    }
    return host;
  }

  function paintAnalystCommentary() {
    const host = ensureAnalystCommentaryPanel();
    if (!host) return;
    const sym = reportCommentState.ticker || currentTicker();
    const d = reportCommentState.data;
    if (!d) {
      host.innerHTML = `<div class="x10-analyst-empty">Đang tổng hợp nhận định & luận điểm đầu tư cho ${esc(sym || 'mã đang xem')}…</div>`;
      return;
    }
    const modeLabel = d.mode === 'ai' ? 'Phân tích AI · X10 Research' : 'Phân tích định lượng · X10';
    const highs = (d.highlights || []).slice(0, 3);
    const risks = (d.risks_and_watch || []).slice(0, 4);
    host.innerHTML = `
      <div class="x10-analyst-head">
        <div>
          <span class="section-kicker">BÁO CÁO PHÂN TÍCH CHUYÊN SÂU · ${esc(sym)}</span>
          <h3>${esc(d.headline || `Nhận định chuyên sâu cổ phiếu ${sym}`)}</h3>
        </div>
        <div class="x10-analyst-actions">
          <span class="x10-digest-ai-badge">${esc(modeLabel)}</span>
          <button type="button" id="x10-analyst-refresh" class="x10-news-refresh">${reportCommentState.loading ? 'Đang cập nhật…' : 'Cập nhật nhận định'}</button>
        </div>
      </div>
      <p class="x10-analyst-exec">${esc(d.executive_summary || '')}</p>
      ${highs.length ? `<div class="x10-analyst-thesis-grid">${highs.map(h => {
        const cls = h.tone === 'positive' ? 'is-pos' : h.tone === 'negative' ? 'is-neg' : 'is-neu';
        return `<div class="x10-analyst-thesis ${cls}"><strong>${esc(h.label || 'Nhận định')}</strong><p>${esc(h.text || '')}</p></div>`;
      }).join('')}</div>` : ''}
      <div class="x10-analyst-grid">
        <article class="x10-analyst-pane">
          <h4>Phân tích Kỹ thuật & Dòng tiền</h4>
          <p>${esc(d.technical_commentary || '')}</p>
        </article>
        <article class="x10-analyst-pane">
          <h4>Sức khỏe Tài chính & KQKD</h4>
          <p>${esc(d.financial_commentary || '')}</p>
        </article>
        <article class="x10-analyst-pane">
          <h4>Định giá tương đối & Khối ngoại</h4>
          <p>${esc(d.valuation_flow_commentary || '')}</p>
        </article>
        <article class="x10-analyst-pane">
          <h4>Rủi ro trọng yếu & Điểm cần theo dõi</h4>
          ${risks.length ? `<ul class="x10-analyst-risks">${risks.map(r => `<li>${esc(r)}</li>`).join('')}</ul>` : '<p>Chưa ghi nhận cảnh báo rủi ro đặc biệt ngoài biến động thị trường chung.</p>'}
        </article>
      </div>
    `;
    const btn = $('x10-analyst-refresh');
    if (btn) {
      btn.disabled = reportCommentState.loading;
      btn.onclick = () => loadReportCommentary(true);
    }
  }

  async function loadReportCommentary(refresh = false) {
    const host = ensureAnalystCommentaryPanel();
    if (!host || reportCommentState.loading) return;
    const sym = currentTicker();
    if (!sym) {
      host.hidden = true;
      return;
    }
    host.hidden = false;
    if (!refresh && reportCommentState.ticker === sym && reportCommentState.data) {
      paintAnalystCommentary();
      return;
    }
    reportCommentState.loading = true;
    if (reportCommentState.ticker !== sym) {
      reportCommentState.ticker = sym;
      reportCommentState.data = null;
      paintAnalystCommentary();
    } else {
      const btn = $('x10-analyst-refresh');
      if (btn) { btn.disabled = true; btn.textContent = 'Đang cập nhật…'; }
    }
    try {
      const resp = await fetch(`/v1/web/report-commentary?ticker=${encodeURIComponent(sym)}&refresh=${refresh ? '1' : '0'}`, {
        credentials: 'same-origin',
        signal: AbortSignal.timeout(30000),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      reportCommentState.ticker = sym;
      reportCommentState.data = (await resp.json()).data;
      paintAnalystCommentary();
    } catch {
      if (!reportCommentState.data) {
        host.innerHTML = `<div class="x10-analyst-empty">Chưa tải được bản phân tích chi tiết cho ${esc(sym)}. Bấm <button type="button" id="x10-analyst-retry" class="x10-news-refresh">Thử lại</button></div>`;
        const rbtn = $('x10-analyst-retry');
        if (rbtn) rbtn.onclick = () => loadReportCommentary(true);
      }
    } finally {
      reportCommentState.loading = false;
      const btn = $('x10-analyst-refresh');
      if (btn) { btn.disabled = false; btn.textContent = 'Cập nhật nhận định'; }
    }
  }

  function ensureStockNewsPanelShell() {
    const panel = $('stock-news-panel');
    if (!panel || panel.dataset.ready === '1') return panel;
    panel.dataset.ready = '1';
    panel.innerHTML = `
      <div class="x10-news-head">
        <div>
          <span class="section-kicker">TIN TỨC DOANH NGHIỆP · QUÉT ĐA NGUỒN</span>
          <h2 id="x10-stock-news-title">Tin tức trực tuyến</h2>
        </div>
        <div class="x10-news-controls">
          <div class="x10-news-filters" id="x10-stock-news-filters">
            <button type="button" class="x10-news-chip is-active" data-snews-sent="">Tất cả</button>
            <button type="button" class="x10-news-chip" data-snews-sent="positive">Tích cực</button>
            <button type="button" class="x10-news-chip" data-snews-sent="neutral">Trung tính</button>
            <button type="button" class="x10-news-chip" data-snews-sent="negative">Tiêu cực</button>
          </div>
          <button type="button" id="x10-stock-news-refresh" class="x10-news-refresh">Quét tin trực tuyến</button>
        </div>
      </div>
      <div id="x10-stock-news-strip" class="x10-news-summary-strip">Đang chuẩn bị dữ liệu tin tức…</div>
      <div id="x10-stock-news-body" class="empty">Chọn tab Tin tức để quét báo chí tài chính cho mã đang xem.</div>
    `;
    panel.querySelectorAll('[data-snews-sent]').forEach(btn => {
      btn.onclick = () => {
        stockState.sentiment = btn.dataset.snewsSent || '';
        panel.querySelectorAll('[data-snews-sent]').forEach(b => b.classList.toggle('is-active', b === btn));
        paintStockNews();
      };
    });
    $('x10-stock-news-refresh').onclick = () => loadStockNews(true);
    return panel;
  }

  function paintStockNews() {
    const body = $('x10-stock-news-body');
    const strip = $('x10-stock-news-strip');
    const title = $('x10-stock-news-title');
    if (!body || !strip) return;
    const sym = stockState.ticker || currentTicker();
    if (title) title.textContent = `Tin tức tài chính cho ${sym}`;
    if (!stockState.data) return;
    strip.innerHTML = renderSummaryStrip(stockState.data);
    let items = stockState.data.items || [];
    if (stockState.sentiment) {
      items = items.filter(a => a.sentiment === stockState.sentiment);
    }
    if (stockState.theme) {
      items = items.filter(a => Array.isArray(a.themes) && a.themes.includes(stockState.theme));
    }
    const digestHtml = renderNewsDigest(stockState.data, { scope: 'stock', activeTheme: stockState.theme });
    body.className = '';
    body.innerHTML = digestHtml + renderNewsCards(items, { emptyText: `Chưa tìm thấy tin tức mới cho ${sym} từ CafeF, TinNhanhCK, VnEconomy, VnExpress, Google News.` });
    wireDigestInteractions(body, 'stock', tk => {
      stockState.theme = stockState.theme === tk ? '' : tk;
      paintStockNews();
    });
  }

  async function loadStockNews(refresh = false) {
    const panel = ensureStockNewsPanelShell();
    if (!panel || stockState.loading) return;
    const sym = currentTicker();
    if (!sym) {
      if ($('x10-stock-news-title')) $('x10-stock-news-title').textContent = 'Chưa chọn mã cổ phiếu';
      if ($('x10-stock-news-body')) {
        $('x10-stock-news-body').className = 'empty';
        $('x10-stock-news-body').textContent = 'Nhập mã cổ phiếu ở thanh trên rồi bấm Phân tích để quét tin tức.';
      }
      return;
    }
    if (!refresh && stockState.ticker === sym && stockState.data) {
      paintStockNews();
      return;
    }
    stockState.loading = true;
    const btn = $('x10-stock-news-refresh');
    const title = $('x10-stock-news-title');
    const body = $('x10-stock-news-body');
    if (title) title.textContent = `Tin tức tài chính cho ${sym}`;
    if (btn) { btn.disabled = true; btn.textContent = 'Đang quét…'; }
    if (body && stockState.ticker !== sym) {
      body.className = 'empty';
      body.textContent = `Đang quét tin trực tuyến cho ${sym} từ 5 nguồn báo chí tài chính…`;
    }
    try {
      const resp = await fetch(`/v1/web/news?scope=stock&ticker=${encodeURIComponent(sym)}&limit=24&refresh=${refresh ? '1' : '0'}`, {
        credentials: 'same-origin',
        signal: AbortSignal.timeout(30000),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      stockState.ticker = sym;
      stockState.data = (await resp.json()).data;
      paintStockNews();
    } catch {
      if (body) {
        body.className = 'empty';
        body.textContent = `Chưa tải được tin tức cho ${sym}. Bấm "Quét tin trực tuyến" để thử lại.`;
      }
    } finally {
      stockState.loading = false;
      if (btn) { btn.disabled = false; btn.textContent = 'Quét tin trực tuyến'; }
    }
  }

  // Keep PDF button attached whenever #stock-identity re-renders
  const stockId = $('stock-identity');
  if (stockId) {
    new MutationObserver(() => ensureStockHeaderPdfButton()).observe(stockId, { childList: true });
  }

  function syncHooks() {
    ensureStockHeaderPdfButton();
    ensureStockReportPdfBar();
    ensureAnalystCommentaryPanel();
    ensureStockNewsPanelShell();
    if (currentView() === 'overview') {
      ensureMarketNewsPanel();
      if (!marketState.data) loadMarketNews(false);
    } else if (currentView() === 'stock') {
      const newsTabBtn = $('stock-tab-news');
      const repTabBtn = $('stock-tab-report');
      if (newsTabBtn?.classList.contains('selected')) {
        loadStockNews(false);
      }
      if (repTabBtn?.classList.contains('selected')) {
        loadReportCommentary(false);
      }
    }
  }

  window.addEventListener('x10:view', () => requestAnimationFrame(syncHooks));
  window.addEventListener('x10:stock-summary', () => {
    requestAnimationFrame(() => {
      ensureStockHeaderPdfButton();
      ensureStockReportPdfBar();
      ensureAnalystCommentaryPanel();
      const newsTabBtn = $('stock-tab-news');
      const repTabBtn = $('stock-tab-report');
      if (newsTabBtn?.classList.contains('selected')) loadStockNews(false);
      if (repTabBtn?.classList.contains('selected')) loadReportCommentary(false);
    });
  });
  window.addEventListener('x10:stock-tab', e => {
    if (e.detail?.tab === 'news') loadStockNews(false);
    if (e.detail?.tab === 'report') {
      ensureStockReportPdfBar();
      loadReportCommentary(false);
    }
  });

  requestAnimationFrame(syncHooks);
})();
