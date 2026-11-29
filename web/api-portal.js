(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  let portalState = null;
  let lastCreatedRawKey = '';
  let selectedEpIdx = 0;
  let codeLang = 'python';
  let lastRespText = 'Chọn endpoint rồi bấm "Gửi Request thử" để kiểm tra kết quả trực tiếp.';
  let lastRespMeta = 'Chưa gửi request';

  function buildTargetPath(ep, tickerVal, queryVal) {
    let path = ep.sample_path || ep.path;
    const tk = String(tickerVal || '').trim().toUpperCase();
    if (ep.path.includes('{ticker}')) {
      const useTk = tk || 'VCB';
      path = ep.path.replace('{ticker}', encodeURIComponent(useTk));
      const qRaw = ep.sample_path && ep.sample_path.includes('?') ? ep.sample_path.split('?')[1] : '';
      const q = String(queryVal || '').trim() || qRaw;
      if (q) path += (path.includes('?') ? '&' : '?') + q.replace(/^\?/, '');
    } else if (queryVal && String(queryVal).trim()) {
      path = ep.path + '?' + String(queryVal).trim().replace(/^\?/, '');
    }
    return path;
  }

  function renderCodeSnippet(ep, fullUrl, keyVal, bodyVal) {
    const method = ep.method || 'GET';
    if (codeLang === 'python') {
      if (method === 'POST') {
        return `import requests\n\nresp = requests.post(\n    "${fullUrl}",\n    headers={"X-API-Key": "${keyVal}"},\n    json=${bodyVal || '{}'},\n    timeout=10,\n)\nprint(resp.status_code, resp.json())`;
      }
      return `import requests\n\nresp = requests.get(\n    "${fullUrl}",\n    headers={"X-API-Key": "${keyVal}"},\n    timeout=10,\n)\nprint(resp.status_code, resp.json())`;
    }
    if (codeLang === 'curl') {
      if (method === 'POST') {
        return `curl -X POST "${fullUrl}" \\\n  -H "X-API-Key: ${keyVal}" \\\n  -H "Content-Type: application/json" \\\n  -d '${(bodyVal || '{}').replace(/\s+/g, ' ')}'`;
      }
      return `curl "${fullUrl}" \\\n  -H "X-API-Key: ${keyVal}"`;
    }
    if (method === 'POST') {
      return `const res = await fetch("${fullUrl}", {\n  method: "POST",\n  headers: { "X-API-Key": "${keyVal}", "Content-Type": "application/json" },\n  body: JSON.stringify(${bodyVal || '{}'}),\n});\nconsole.log(await res.json());`;
    }
    return `const res = await fetch("${fullUrl}", {\n  headers: { "X-API-Key": "${keyVal}" },\n});\nconsole.log(await res.json());`;
  }

  function syncPlaygroundSnippets() {
    if (!portalState) return;
    const eps = portalState.endpoints || [];
    const ep = eps[selectedEpIdx] || eps[0];
    if (!ep) return;
    const tkEl = $('api-pg-ticker');
    const qEl = $('api-pg-query');
    const kEl = $('api-pg-key');
    const bEl = $('api-pg-body');
    const path = buildTargetPath(ep, tkEl?.value, qEl?.value);
    const fullUrl = `${location.origin}${path}`;
    const keyVal = (kEl?.value || portalState.sandbox_key || '').trim();
    const snippet = renderCodeSnippet(ep, fullUrl, keyVal, bEl?.value || '');
    const codeBox = $('api-pg-code');
    if (codeBox) codeBox.textContent = snippet;
    const urlPreview = $('api-pg-url');
    if (urlPreview) urlPreview.textContent = `${ep.method} ${path}  (Scope: ${ep.scope})`;
  }

  function renderPortal() {
    const root = $('api');
    if (!root || !portalState) return;
    let host = $('api-portal-root');
    if (!host) {
      host = document.createElement('div');
      host.id = 'api-portal-root';
      root.replaceChildren(host);
    }

    const eps = portalState.endpoints || [];
    const ep = eps[selectedEpIdx] || eps[0] || { method: 'GET', path: '/v1/open/health', scope: 'public' };
    const defaultKey = lastCreatedRawKey || portalState.sandbox_key || '';
    const hasTicker = (ep.path || '').includes('{ticker}');
    const isPost = ep.method === 'POST';
    const sampleQuery = (!isPost && ep.sample_path && ep.sample_path.includes('?')) ? ep.sample_path.split('?')[1] : '';
    const sampleBody = isPost && ep.sample_body ? JSON.stringify(ep.sample_body, null, 2) : '';

    host.innerHTML = `
      <div class="api-banner">
        <div>
          <strong>Open API Thuần Phân Tích Định Lượng X10 (${eps.length} endpoints · Không mở luồng dữ liệu SSI)</strong>
          <p>${esc(portalState.source_attribution || '')}<br><em>Chú thích:</em> ${esc(portalState.disclaimer || '')}</p>
        </div>
        <div class="api-banner-actions">
          <a class="subtle" href="/api/docs" target="_blank" rel="noopener" style="padding:7px 12px;border-radius:8px;border:1px solid currentColor;text-decoration:none">Mở tài liệu /api/docs ↗</a>
          <a class="subtle" href="/api/openapi.json" target="_blank" rel="noopener" style="padding:7px 12px;border-radius:8px;border:1px solid currentColor;text-decoration:none">Tải OpenAPI JSON (Postman)</a>
        </div>
      </div>

      <div class="api-grid-2">
        <article class="panel">
          <div class="panel-heading">
            <h2>Quản lý API Key &amp; Phân quyền</h2>
            <span class="chip">${portalState.authenticated ? 'Đã đăng nhập' : 'Chế độ Sandbox'}</span>
          </div>

          <div class="api-sandbox-box">
            <div>
              <div style="font-size:12px;color:var(--muted,#64748b)">Academic Sandbox Key (Chỉ đọc · 30 req/phút · Trừ export:pdf):</div>
              <code id="api-sandbox-code">${esc(portalState.sandbox_key)}</code>
            </div>
            <div style="display:flex;gap:6px">
              <button type="button" class="subtle" id="api-copy-sandbox">Copy Key</button>
              <button type="button" class="subtle" id="api-use-sandbox">Dùng thử ngay</button>
            </div>
          </div>

          ${lastCreatedRawKey ? `
            <div class="api-new-secret">
              <strong>API Key vừa tạo (chỉ hiển thị 1 lần duy nhất — hãy sao chép và lưu lại ngay):</strong>
              <code>${esc(lastCreatedRawKey)}</code>
              <button type="button" class="subtle" id="api-copy-new">Copy Key mới</button>
            </div>` : ''}

          <form id="api-create-form">
            <label>Tên ứng dụng / nhóm tích hợp<input id="api-new-name" placeholder="VD: App nhóm K65 / Bot Telegram" minlength="2" maxlength="60" required></label>
            <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:6px">
              <label style="margin:0;flex:0 0 180px">Giới hạn (req/phút)
                <select id="api-new-rpm">
                  <option value="30">30 req/phút</option>
                  <option value="60" selected>60 req/phút</option>
                  <option value="120">120 req/phút</option>
                </select>
              </label>
            </div>
            <div class="api-scope-grid" id="api-new-scopes">
              ${(portalState.valid_scopes || []).map(sc => `
                <label class="api-scope-chk">
                  <input type="checkbox" value="${esc(sc)}" ${sc !== 'export:pdf' ? 'checked' : ''}> ${esc(sc)}
                </label>`).join('')}
            </div>
            <button type="submit">Tạo API Key mới${portalState.authenticated ? '' : ' (cần đăng nhập web)'}</button>
          </form>

          <h3 style="margin-top:16px">Danh sách API Key đang hoạt động</h3>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Tên</th><th>Prefix</th><th>Scopes</th><th>Limit</th><th>Lượt gọi</th><th>Thao tác</th></tr></thead>
              <tbody>
                ${(portalState.keys || []).map(k => `
                  <tr>
                    <td><strong>${esc(k.name)}</strong>${k.revoked_at ? ' <span class="negative">(Đã thu hồi)</span>' : ''}</td>
                    <td><code>${esc(k.key_prefix)}</code></td>
                    <td><small>${esc((k.scopes || []).join(', '))}</small></td>
                    <td>${k.rate_limit_per_min}/p</td>
                    <td>${k.total_requests || 0}</td>
                    <td>${k.is_sandbox ? '<span class="muted">Mặc định</span>' : (k.active ? `<button type="button" class="subtle" data-revoke-key="${esc(k.id)}">Thu hồi</button>` : '—')}</td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </article>

        <article class="panel">
          <div class="panel-heading">
            <h2>API Playground &amp; Sinh Code mẫu</h2>
            <span class="muted" id="api-pg-url">${esc(ep.method)} ${esc(ep.path)}</span>
          </div>

          <div class="api-pg-bar">
            <select id="api-pg-ep" aria-label="Chọn API Endpoint">
              ${eps.map((item, i) => `<option value="${i}" ${i === selectedEpIdx ? 'selected' : ''}>[${esc(item.group)}] ${esc(item.method)} ${esc(item.path)} — ${esc(item.title)}</option>`).join('')}
            </select>
          </div>

          <div class="api-pg-bar">
            <input id="api-pg-key" value="${esc(defaultKey)}" placeholder="Nhập X-API-Key..." aria-label="API Key">
            ${hasTicker ? `<input id="api-pg-ticker" value="${esc(window.X10App?.ticker?.() || 'VCB')}" placeholder="Mã CP (VD: VCB)" style="width:120px" aria-label="Mã cổ phiếu">` : ''}
            ${!isPost ? `<input id="api-pg-query" value="${esc(sampleQuery)}" placeholder="Query params (tuỳ chọn)" style="flex:1 1 160px" aria-label="Tham số truy vấn">` : ''}
            <button type="button" id="api-pg-send">Gửi Request thử</button>
          </div>

          ${isPost ? `<textarea id="api-pg-body" class="api-body-edit" rows="4" aria-label="JSON Body">${esc(sampleBody)}</textarea>` : ''}

          <div class="api-status-strip">
            <strong id="api-pg-meta">${esc(lastRespMeta)}</strong>
          </div>
          <pre class="api-pre" id="api-pg-out">${esc(lastRespText)}</pre>

          <div class="api-code-tabs" id="api-code-tabs">
            ${[['python', 'Python'], ['curl', 'cURL'], ['js', 'JavaScript']].map(([k, lbl]) => `
              <button type="button" class="api-tab-btn ${codeLang === k ? 'active' : ''}" data-lang="${k}">${lbl}</button>`).join('')}
            <button type="button" class="subtle" id="api-copy-code" style="margin-left:auto">Copy Code</button>
          </div>
          <pre class="api-pre" id="api-pg-code" style="max-height:190px"></pre>
        </article>
      </div>

      <article class="panel">
        <div class="panel-heading">
          <h2>Nhật ký gọi Open API gần nhất (Audit Log)</h2>
          <button type="button" class="subtle" id="api-refresh-logs">Làm mới</button>
        </div>
        ${(portalState.audit_logs || []).length ? `
          <div class="table-wrap">
            <table>
              <thead><tr><th>Thời gian</th><th>API Key</th><th>Method</th><th>Endpoint</th><th>Status</th><th>Độ trễ</th></tr></thead>
              <tbody>
                ${portalState.audit_logs.map(l => `
                  <tr>
                    <td>${esc(l.created_at)}</td>
                    <td>${esc(l.key_name)}</td>
                    <td><code>${esc(l.method)}</code></td>
                    <td><code>${esc(l.path)}</code></td>
                    <td class="${Number(l.status_code) < 400 ? 'positive' : 'negative'}">${l.status_code}</td>
                    <td>${Number(l.latency_ms || 0).toFixed(1)} ms</td>
                  </tr>`).join('')}
              </tbody>
            </table>
          </div>` : '<p class="muted">Chưa có lượt gọi Open API nào được ghi nhận. Hãy bấm "Gửi Request thử" ở Playground bên trên.</p>'}
      </article>`;

    syncPlaygroundSnippets();

    $('api-copy-sandbox')?.addEventListener('click', () => {
      navigator.clipboard?.writeText(portalState.sandbox_key || '');
    });
    $('api-use-sandbox')?.addEventListener('click', () => {
      if ($('api-pg-key')) $('api-pg-key').value = portalState.sandbox_key || '';
      syncPlaygroundSnippets();
    });
    $('api-copy-new')?.addEventListener('click', () => {
      navigator.clipboard?.writeText(lastCreatedRawKey);
    });
    $('api-copy-code')?.addEventListener('click', () => {
      navigator.clipboard?.writeText($('api-pg-code')?.textContent || '');
    });

    $('api-pg-ep')?.addEventListener('change', e => {
      selectedEpIdx = Number(e.target.value || 0);
      renderPortal();
    });
    ['api-pg-key', 'api-pg-ticker', 'api-pg-query', 'api-pg-body'].forEach(id => {
      $(id)?.addEventListener('input', syncPlaygroundSnippets);
    });

    $('api-code-tabs')?.querySelectorAll('button[data-lang]').forEach(btn => {
      btn.onclick = () => {
        codeLang = btn.dataset.lang || 'python';
        $('api-code-tabs').querySelectorAll('button[data-lang]').forEach(b => b.classList.toggle('active', b === btn));
        syncPlaygroundSnippets();
      };
    });

    $('api-refresh-logs')?.addEventListener('click', loadPortal);

    $('api-create-form')?.addEventListener('submit', async e => {
      e.preventDefault();
      if (!portalState.authenticated) {
        window.X10App?.requireUser?.();
        return;
      }
      const scopes = [...document.querySelectorAll('#api-new-scopes input:checked')].map(el => el.value);
      try {
        const res = await window.X10App.request('/v1/web/api-keys', {
          name: $('api-new-name')?.value || '',
          scopes,
          rate_limit_per_min: Number($('api-new-rpm')?.value || 60),
        });
        lastCreatedRawKey = res.raw_key || '';
        await loadPortal();
      } catch (err) {
        lastRespMeta = 'Lỗi tạo Key';
        lastRespText = err.message || String(err);
        renderPortal();
      }
    });

    host.querySelectorAll('button[data-revoke-key]').forEach(btn => {
      btn.onclick = async () => {
        try {
          await window.X10App.request('/v1/web/api-keys/revoke', { id: btn.dataset.revokeKey });
          await loadPortal();
        } catch (err) {
          lastRespMeta = 'Lỗi thu hồi Key';
          lastRespText = err.message || String(err);
          renderPortal();
        }
      };
    });

    $('api-pg-send')?.addEventListener('click', async () => {
      const targetPath = buildTargetPath(ep, $('api-pg-ticker')?.value, $('api-pg-query')?.value);
      const apiKey = ($('api-pg-key')?.value || '').trim();
      if (targetPath.includes('report.pdf')) {
        window.open(`${targetPath}${targetPath.includes('?') ? '&' : '?'}api_key=${encodeURIComponent(apiKey)}`, '_blank', 'noopener');
        return;
      }
      if ($('api-pg-meta')) $('api-pg-meta').textContent = `Đang gửi ${ep.method} ${targetPath} ...`;
      const t0 = performance.now();
      const opts = { method: ep.method, headers: { 'X-API-Key': apiKey } };
      if (ep.method === 'POST') {
        opts.headers['Content-Type'] = 'application/json';
        opts.body = $('api-pg-body')?.value || '{}';
      }
      try {
        const resp = await fetch(targetPath, opts);
        const ms = Math.round(performance.now() - t0);
        const rem = resp.headers.get('X-RateLimit-Remaining');
        lastRespMeta = `HTTP ${resp.status} · ${ms} ms${rem != null ? ` · X-RateLimit-Remaining: ${rem}` : ''}`;
        const rawText = await resp.text();
        try {
          lastRespText = JSON.stringify(JSON.parse(rawText), null, 2);
        } catch {
          lastRespText = rawText;
        }
        if ($('api-pg-meta')) $('api-pg-meta').textContent = lastRespMeta;
        if ($('api-pg-out')) $('api-pg-out').textContent = lastRespText;
      } catch (err) {
        if ($('api-pg-meta')) $('api-pg-meta').textContent = 'Lỗi kết nối';
        if ($('api-pg-out')) $('api-pg-out').textContent = String(err);
      }
    });
  }

  async function loadPortal() {
    try {
      const resp = await fetch('/v1/web/api-keys', { credentials: 'same-origin' });
      if (!resp.ok) return;
      const body = await resp.json();
      if (body?.data) {
        portalState = body.data;
        renderPortal();
      }
    } catch { /* ignore */ }
  }

  window.addEventListener('x10:view', e => {
    if (e.detail?.view === 'api') loadPortal();
  });
  window.addEventListener('x10:identity', () => {
    if (location.hash === '#api') loadPortal();
  });
  if (location.hash === '#api') {
    setTimeout(loadPortal, 120);
  }
})();
