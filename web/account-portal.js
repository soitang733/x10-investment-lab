(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (v, d = 0) => v == null || !Number.isFinite(Number(v)) ? '—' : Number(v).toLocaleString('vi-VN', { maximumFractionDigits: d });

  let authConfig = null;
  let gsiPromise = null;
  let gsiInitializedFor = '';
  let profileData = null;
  let statusMessage = '';
  let statusIsError = false;
  let googleNonce = null;

  async function createGoogleNonce() {
    const bytes = crypto.getRandomValues(new Uint8Array(32));
    const raw = btoa(String.fromCharCode(...bytes));
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw));
    const hashed = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('');
    return { raw, hashed };
  }

  async function getAuthConfig() {
    if (authConfig) return authConfig;
    try {
      const r = await fetch('/v1/web/auth-config', { credentials: 'same-origin' });
      const body = await r.json();
      authConfig = body?.data || { google_enabled: false, google_client_id: '' };
    } catch {
      authConfig = { google_enabled: false, google_client_id: '' };
    }
    return authConfig;
  }

  function loadGoogleScript(clientId) {
    if (!clientId) return Promise.resolve(false);
    if (window.google?.accounts?.id) return Promise.resolve(true);
    if (gsiPromise) return gsiPromise;
    gsiPromise = new Promise(resolve => {
      const s = document.createElement('script');
      s.src = 'https://accounts.google.com/gsi/client';
      s.async = true;
      s.defer = true;
      s.onload = () => resolve(Boolean(window.google?.accounts?.id));
      s.onerror = () => resolve(false);
      document.head.append(s);
    });
    return gsiPromise;
  }

  async function handleGoogleCredential(response) {
    const cred = response?.credential;
    if (!cred) return;
    statusMessage = 'Đang xác thực với Google...';
    statusIsError = false;
    renderProfile();
    try {
      const cfg = await getAuthConfig();
      if (cfg.supabase_enabled && window.X10Supabase) {
        await window.X10Supabase.signInWithGoogleIdToken(cred, googleNonce?.raw || '');
        statusMessage = 'Đăng nhập Google thành công!';
        statusIsError = false;
        $('auth-dialog')?.close?.();
        return;
      }
      const resp = await fetch('/v1/web/auth/google', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ credential: cred }),
      });
      const payload = await resp.json().catch(() => ({}));
      if (!resp.ok || !payload?.data) {
        throw new Error(payload?.error || `Đăng nhập Google thất bại (${resp.status})`);
      }
      const user = payload.data;
      const confirmedUser = typeof window.X10App?.confirmSession === 'function'
        ? await window.X10App.confirmSession(user)
        : user;
      profileData = confirmedUser;
      statusMessage = 'Đăng nhập Google thành công!';
      statusIsError = false;
      $('auth-dialog')?.close?.();
      if (typeof window.X10App?.setSession === 'function') {
        await window.X10App.setSession(confirmedUser);
        renderProfile();
        await loadProfileView();
      } else {
        location.reload();
      }
    } catch (err) {
      statusMessage = err?.message || 'Đăng nhập Google thất bại.';
      statusIsError = true;
      const dialogErr = $('auth-error');
      if (dialogErr && $('auth-dialog')?.open) dialogErr.textContent = statusMessage;
      renderProfile();
    }
  }

  async function mountGoogleButton(containerId) {
    const slot = $(containerId);
    if (!slot) return;
    if (containerId === 'auth-google-slot' && !$('auth-dialog')?.open) return;
    if (containerId === 'profile-google-slot' && location.hash !== '#profile') return;
    const cfg = await getAuthConfig();
    if (!cfg.google_enabled || !cfg.google_client_id) {
      if (containerId === 'auth-google-slot') {
        slot.replaceChildren();
        return;
      }
      slot.innerHTML = `
        <div class="acct-google-box">
          <strong>Đăng nhập bằng Google (Chưa gắn GOOGLE_CLIENT_ID)</strong>
          <p class="muted" style="margin:0;font-size:13px">
            Giao diện &amp; API xác thực Google đã sẵn sàng. Quản trị viên chỉ cần thêm biến
            <code>GOOGLE_CLIENT_ID</code> vào <code>/opt/x10/.env</code> là nút Google tự động hiển thị tại đây.
          </p>
        </div>`;
      return;
    }

    const ready = await loadGoogleScript(cfg.google_client_id);
    if (!ready || !$(containerId)) return;
    if (containerId === 'auth-google-slot' && !$('auth-dialog')?.open) return;
    if (containerId === 'profile-google-slot' && location.hash !== '#profile') return;
    googleNonce = cfg.supabase_enabled ? await createGoogleNonce() : null;
    const initializationKey = `${cfg.google_client_id}:${googleNonce?.hashed || 'legacy'}`;
    if (gsiInitializedFor !== initializationKey) {
      window.google.accounts.id.initialize({
        client_id: cfg.google_client_id,
        callback: handleGoogleCredential,
        ux_mode: 'popup',
        ...(googleNonce ? { nonce: googleNonce.hashed } : {}),
      });
      gsiInitializedFor = initializationKey;
    }
    const host = document.createElement('div');
    if (containerId === 'auth-google-slot') {
      const hint = document.createElement('div');
      hint.style.fontSize = '12px';
      hint.style.color = 'var(--muted, #64748b)';
      hint.textContent = 'Đăng nhập nhanh bằng Google:';
      slot.replaceChildren(hint, host);
    } else {
      slot.replaceChildren(host);
    }
    window.google.accounts.id.renderButton(host, {
      theme: document.body.classList.contains('light') ? 'outline' : 'filled_black',
      size: 'large',
      type: 'standard',
      text: 'continue_with',
      shape: 'rectangular',
      locale: 'vi',
      width: 280,
    });
  }

  function renderProfile() {
    const section = $('profile');
    if (!section) return;
    let root = $('account-portal-root');
    if (!root) {
      root = document.createElement('div');
      root.id = 'account-portal-root';
      root.setAttribute('data-no-vi', '1');
      section.replaceChildren(root);
    }

    const curUser = window.X10App?.user?.();
    if (!curUser) {
      root.innerHTML = `
        <div class="acct-grid-2">
          <article class="panel">
            <div class="panel-heading">
              <h2>Đăng nhập bằng Google</h2>
              <span class="chip">OAuth 2.0</span>
            </div>
            <p class="muted">Lưu riêng Watchlist, Danh mục mô phỏng, Cảnh báo, API Key và Lịch sử trợ lý AI theo Gmail của bạn.</p>
            <div id="profile-google-slot"></div>
            ${statusMessage ? `<p class="acct-msg ${statusIsError ? 'negative' : 'positive'}">${esc(statusMessage)}</p>` : ''}
          </article>

          <article class="panel">
            <div class="panel-heading">
              <h2>Tài khoản X10 (Tên đăng nhập &amp; Mật khẩu)</h2>
              <span class="chip">PBKDF2</span>
            </div>
            <form id="profile-local-auth">
              <label>Tên đăng nhập<input id="prof-auth-user" autocomplete="username" minlength="3" maxlength="40" placeholder="VD: baonguyen" required></label>
              <label>Mật khẩu (tối thiểu 12 ký tự)<input id="prof-auth-pass" type="password" autocomplete="current-password" minlength="12" maxlength="256" required></label>
              <div class="inline" style="margin-top:10px">
                <button type="submit" value="login">Đăng nhập</button>
                <button type="submit" value="register" class="subtle">Tạo tài khoản mới</button>
              </div>
              <div id="prof-auth-err" class="acct-msg negative" role="alert"></div>
            </form>
          </article>
        </div>`;

      mountGoogleButton('profile-google-slot');
      $('profile-local-auth')?.addEventListener('submit', async e => {
        e.preventDefault();
        const errEl = $('prof-auth-err');
        if (errEl) errEl.textContent = '';
        const action = e.submitter?.value === 'register' ? 'register' : 'login';
        try {
          const user = await window.X10App.request(`/v1/web/${action}`, {
            username: $('prof-auth-user')?.value || '',
            password: $('prof-auth-pass')?.value || '',
          });
          if ($('prof-auth-pass')) $('prof-auth-pass').value = '';
          statusMessage = action === 'register' ? 'Đã tạo tài khoản và đăng nhập.' : 'Đăng nhập thành công.';
          statusIsError = false;
          await window.X10App.setSession(user);
          await loadProfileView();
        } catch (err) {
          if (errEl) errEl.textContent = err?.message || String(err);
        }
      });
      return;
    }

    const p = profileData || curUser;
    const isGoogle = ['google', 'supabase'].includes(p.auth_provider || curUser.auth_provider);
    const dName = p.display_name || curUser.display_name || curUser.username;
    const initials = esc((dName || 'X').trim().slice(0, 2).toUpperCase());
    const paper = p.paper || {};

    root.innerHTML = `
      <article class="panel">
        <div class="acct-hero">
          <div class="acct-identity">
            ${p.avatar_url
              ? `<img class="acct-avatar" src="${esc(p.avatar_url)}" alt="${esc(dName)}" referrerpolicy="no-referrer">`
              : `<span class="acct-avatar" aria-hidden="true">${initials}</span>`}
            <div class="acct-meta">
              <h2>${esc(dName)}</h2>
              <p class="acct-sub">
                ${p.email ? `${esc(p.email)} · ` : ''}Tài khoản: <code>@${esc(p.username || curUser.username)}</code>
                · Nguồn: <strong>${isGoogle ? 'Google Account' : 'X10 Local'}</strong>
              </p>
            </div>
          </div>
          <div class="acct-actions">
            <button type="button" class="subtle" id="prof-logout-btn">Đăng xuất</button>
            <button type="button" class="subtle danger-btn" id="prof-logout-all-btn">Đăng xuất tất cả thiết bị (${fmt(p.active_sessions ?? 1)})</button>
          </div>
        </div>
        ${statusMessage ? `<p class="acct-msg ${statusIsError ? 'negative' : 'positive'}">${esc(statusMessage)}</p>` : ''}
      </article>

      <div class="acct-stats">
        <div class="acct-stat-card">
          <small>Danh sách theo dõi</small>
          <strong>${fmt(p.watchlist_count ?? 0)} mã</strong>
          <button type="button" class="subtle" data-go-view="overview" style="margin-top:6px">Mở Watchlist</button>
        </div>
        <div class="acct-stat-card">
          <small>Tài sản Paper Trading</small>
          <strong>${paper.equity != null ? `${fmt(paper.equity)} VND` : '—'}</strong>
          <button type="button" class="subtle" data-go-view="portfolio" style="margin-top:6px">${fmt(paper.positions_count ?? 0)} vị thế · ${fmt(paper.trades_count ?? 0)} lệnh</button>
        </div>
        <div class="acct-stat-card">
          <small>API Keys đang bật</small>
          <strong>${fmt(p.api_keys_count ?? 0)} keys</strong>
          <button type="button" class="subtle" data-go-view="api" style="margin-top:6px">Quản lý Cổng API</button>
        </div>
        <div class="acct-stat-card">
          <small>Cảnh báo &amp; Trợ lý AI</small>
          <strong>${fmt(p.alert_rules_count ?? 0)} quy tắc · ${fmt(p.research_history_count ?? 0)} AI</strong>
          <button type="button" class="subtle" data-go-view="alerts" style="margin-top:6px">${fmt(p.unread_alerts ?? 0)} cảnh báo chưa đọc</button>
        </div>
      </div>

      <div class="acct-grid-2">
        <article class="panel">
          <div class="panel-heading">
            <h2>Thông tin hiển thị</h2>
            <span class="chip">${isGoogle ? 'Google Synced' : 'Hồ sơ'}</span>
          </div>
          <form id="prof-update-form">
            <label>Tên hiển thị<input id="prof-display-name" value="${esc(dName)}" minlength="1" maxlength="60" required></label>
            <button type="submit" style="margin-top:10px">Lưu tên hiển thị</button>
          </form>
        </article>

        <article class="panel">
          <div class="panel-heading">
            <h2>Bảo mật tài khoản</h2>
            <span class="chip">${isGoogle ? 'Google SSO' : 'Mật khẩu'}</span>
          </div>
          ${isGoogle
            ? '<p class="muted">Tài khoản của bạn được bảo vệ bằng đăng nhập Google (OAuth 2.0) và phiên Cookie HttpOnly + CSRF. Khi bạn bấm <strong>Đăng xuất</strong>, X10 sẽ hủy phiên trên máy chủ và tắt tự chọn Google.</p>'
            : `<form id="prof-pw-form">
                 <label>Mật khẩu hiện tại<input id="prof-pw-cur" type="password" required minlength="1"></label>
                 <label>Mật khẩu mới (12–256 ký tự)<input id="prof-pw-new" type="password" required minlength="12" maxlength="256"></label>
                 <button type="submit" style="margin-top:10px">Đổi mật khẩu</button>
               </form>`}
        </article>
      </div>`;

    root.querySelectorAll('[data-go-view]').forEach(btn => {
      btn.onclick = () => { location.hash = btn.dataset.goView || 'overview'; };
    });

    $('prof-logout-btn')?.addEventListener('click', async () => {
      statusMessage = '';
      await window.X10App.logout(false);
    });

    $('prof-logout-all-btn')?.addEventListener('click', async () => {
      if (!window.confirm('Đăng xuất khỏi tất cả các trình duyệt và thiết bị đang đăng nhập?')) return;
      statusMessage = 'Đã đăng xuất khỏi toàn bộ thiết bị.';
      statusIsError = false;
      await window.X10App.logout(true);
    });

    $('prof-update-form')?.addEventListener('submit', async e => {
      e.preventDefault();
      try {
        await window.X10App.request('/v1/web/profile/update', { display_name: $('prof-display-name')?.value || '' });
        const me = await window.X10App.request('/v1/web/me');
        await window.X10App.setSession(me);
        statusMessage = 'Đã cập nhật tên hiển thị.';
        statusIsError = false;
        await loadProfileView();
      } catch (err) {
        statusMessage = err?.message || String(err);
        statusIsError = true;
        renderProfile();
      }
    });

    $('prof-pw-form')?.addEventListener('submit', async e => {
      e.preventDefault();
      try {
        await window.X10App.request('/v1/web/profile/password', {
          current_password: $('prof-pw-cur')?.value || '',
          new_password: $('prof-pw-new')?.value || '',
        });
        if ($('prof-pw-cur')) $('prof-pw-cur').value = '';
        if ($('prof-pw-new')) $('prof-pw-new').value = '';
        statusMessage = 'Đã đổi mật khẩu thành công.';
        statusIsError = false;
        renderProfile();
      } catch (err) {
        statusMessage = err?.message || String(err);
        statusIsError = true;
        renderProfile();
      }
    });
  }

  async function loadProfileView() {
    if (!window.X10App?.user?.()) {
      profileData = null;
      renderProfile();
      return;
    }
    renderProfile();
    try {
      profileData = await window.X10App.request('/v1/web/profile');
    } catch {
      profileData = window.X10App?.user?.() || null;
    }
    renderProfile();
  }

  window.addEventListener('x10:view', e => {
    if (e.detail?.view === 'profile') loadProfileView();
    else $('profile-google-slot')?.replaceChildren();
  });

  window.addEventListener('x10:identity', () => {
    if (location.hash === '#profile') loadProfileView();
  });

  document.addEventListener('DOMContentLoaded', () => {
    const dialog = $('auth-dialog');
    if (dialog) {
      const syncGoogleDialog = () => {
        if (dialog.open && !window.X10App?.user?.()) mountGoogleButton('auth-google-slot');
        else $('auth-google-slot')?.replaceChildren();
      };
      new MutationObserver(syncGoogleDialog).observe(dialog, { attributes: true, attributeFilter: ['open'] });
      syncGoogleDialog();
    }
    if (location.hash === '#profile') setTimeout(loadProfileView, 120);
  });
})();
