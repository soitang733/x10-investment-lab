(() => {
  'use strict';

  let client = null;
  let session = null;
  let subscription = null;

  const readyPromise = (async () => {
    try {
      const response = await fetch('/v1/web/auth-config', { cache: 'no-store', credentials: 'same-origin' });
      const body = await response.json();
      const config = body?.data || {};
      if (!config.supabase_enabled || !config.supabase_url || !config.supabase_publishable_key) return null;
      if (!window.supabase?.createClient) throw new Error('Không tải được Supabase Auth SDK.');
      client = window.supabase.createClient(config.supabase_url, config.supabase_publishable_key, {
        auth: {
          flowType: 'pkce',
          detectSessionInUrl: true,
          persistSession: true,
          autoRefreshToken: true,
          storageKey: 'x10-investment-lab-auth',
        },
      });
      const current = await client.auth.getSession();
      if (current.error) throw current.error;
      session = current.data?.session || null;
      const listener = client.auth.onAuthStateChange((event, nextSession) => {
        session = nextSession || null;
        window.dispatchEvent(new CustomEvent('x10:supabase-auth', {
          detail: { event, authenticated: Boolean(session) },
        }));
      });
      subscription = listener.data?.subscription || null;
      return session;
    } catch (error) {
      console.warn('Supabase Auth chưa sẵn sàng:', error?.message || error);
      return null;
    }
  })();

  window.X10Supabase = {
    ready: () => readyPromise,
    enabled: async () => {
      await readyPromise;
      return Boolean(client);
    },
    accessToken: async () => {
      await readyPromise;
      return session?.access_token || '';
    },
    signInGoogle: async () => {
      await readyPromise;
      if (!client) throw new Error('Đăng nhập Supabase chưa được cấu hình.');
      const { error } = await client.auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: `${location.origin}/` },
      });
      if (error) throw error;
    },
    signInWithGoogleIdToken: async (token, nonce) => {
      await readyPromise;
      if (!client) throw new Error('Đăng nhập Supabase chưa được cấu hình.');
      const credentials = { provider: 'google', token };
      if (nonce) credentials.nonce = nonce;
      const { data, error } = await client.auth.signInWithIdToken(credentials);
      if (error) throw error;
      session = data?.session || null;
      return session;
    },
    signOut: async (allDevices = false) => {
      await readyPromise;
      if (!client) return;
      const { error } = await client.auth.signOut({ scope: allDevices ? 'global' : 'local' });
      if (error) throw error;
      session = null;
    },
    destroy: () => subscription?.unsubscribe?.(),
  };
})();
