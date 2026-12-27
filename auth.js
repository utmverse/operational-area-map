/*
 * Operational Area Map: sign-in with GitHub through Supabase.
 *
 * In a private deployment, config.js names a Supabase project. Each page then
 * stays behind a sign-in screen until the visitor has signed in with a GitHub
 * account that has access to the repository, and OAM_AUTH.ready resolves with
 * the Supabase client the page uses to load its data. Supabase itself only
 * serves the map data to those accounts, so this screen is not the only
 * protection.
 *
 * Without a Supabase project (the public deployment and local development),
 * OAM_AUTH.ready resolves at once and the pages behave exactly as before.
 */
(function () {
  'use strict';

  const SUPABASE_JS_URL = 'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.121.0/dist/umd/supabase.js';
  const SUPABASE_JS_INTEGRITY = 'sha384-8iyj9fdzaHyaEbnrpV+/XO7DfQDpyCLUCXjvf8ZUSCdo2V6Tl2aFEkgp+PKsaN+p';
  const OAUTH_PARAMS = ['code', 'error', 'error_code', 'error_description'];
  const GITHUB_MARK = '<svg viewBox="0 0 16 16" width="18" height="18" aria-hidden="true" focusable="false"><path fill="currentColor" d="M8 0c4.42 0 8 3.58 8 8a8.013 8.013 0 0 1-5.45 7.59c-.4.08-.55-.17-.55-.38 0-.27.01-1.13.01-2.2 0-.75-.25-1.23-.54-1.48 1.78-.2 3.65-.88 3.65-3.95 0-.88-.31-1.59-.82-2.15.08-.2.36-1.02-.08-2.12 0 0-.67-.22-2.2.82-.64-.18-1.32-.27-2-.27-.68 0-1.36.09-2 .27-1.53-1.03-2.2-.82-2.2-.82-.44 1.1-.16 1.92-.08 2.12-.51.56-.82 1.28-.82 2.15 0 3.06 1.86 3.75 3.64 3.95-.23.2-.44.55-.51 1.07-.46.21-1.61.55-2.33-.66-.15-.24-.6-.83-1.23-.82-.67.01-.27.38.01.53.34.19.73.9.82 1.13.16.45.68 1.31 2.69.94 0 .67.01 1.3.01 1.49 0 .21-.15.45-.55.38A7.995 7.995 0 0 1 0 8c0-4.42 3.58-8 8-8Z"/></svg>';

  const config = window.OAM_CONFIG || {};
  const enabled = Boolean(config.supabaseUrl && config.supabasePublishableKey);

  if (!enabled) {
    window.OAM_AUTH = Object.freeze({
      enabled: false,
      ready: Promise.resolve({ enabled: false, client: null, user: null }),
      signOut: () => Promise.resolve()
    });
    return;
  }

  // Hide the page until access is confirmed. Only the sign-in screen shows.
  document.documentElement.classList.add('oam-gated');
  injectStyles();

  let resolveReady;
  const ready = new Promise(resolve => { resolveReady = resolve; });
  let client = null;
  let gate = null;

  window.OAM_AUTH = Object.freeze({ enabled: true, ready, signOut });

  whenDomReady().then(start);

  async function start() {
    show('checking');
    const oauthError = readOAuthError();

    let supabaseLib;
    try {
      supabaseLib = await loadSupabase();
    } catch (error) {
      console.error('Loading the sign-in library failed:', error);
      show('error', { message: 'The sign-in service could not be loaded. Check your connection and try again.' });
      return;
    }

    client = supabaseLib.createClient(config.supabaseUrl, config.supabasePublishableKey, {
      auth: { flowType: 'pkce', persistSession: true, autoRefreshToken: true, detectSessionInUrl: true }
    });

    let session = null;
    try {
      // Waits for the sign-in code GitHub sent back, if any, to be exchanged.
      const { data, error } = await client.auth.getSession();
      if (error) throw error;
      session = data.session;
    } catch (error) {
      console.error('Restoring the sign-in failed:', error);
      removeOAuthParams();
      show('signed-out', { notice: 'Sign-in did not complete. Please try again.' });
      return;
    }
    removeOAuthParams();

    if (!session) {
      if (oauthError) console.warn('GitHub sign-in returned an error:', oauthError);
      // A fixed message: the URL's own text is never shown, so a crafted link
      // cannot put its words on this page.
      show('signed-out', oauthError ? { notice: 'Sign-in did not complete. Please try again.' } : {});
      return;
    }

    const login = githubLogin(session.user);
    let allowed = false;
    try {
      const { data, error } = await client.rpc('has_map_access');
      if (error) throw error;
      allowed = data === true;
    } catch (error) {
      console.error('Checking map access failed:', error);
      show('error', {
        message: 'Your access could not be checked. Try again in a moment. If this keeps happening, ask a maintainer to check the map access setup.',
        signOut: true
      });
      return;
    }

    if (!allowed) {
      show('no-access', { login });
      return;
    }
    grant(session.user, login);
  }

  function grant(user, login) {
    if (gate) gate.remove();
    gate = null;
    document.documentElement.classList.remove('oam-gated');
    renderAccount(login);
    client.auth.onAuthStateChange(event => {
      if (event === 'SIGNED_OUT') window.location.reload();
    });
    resolveReady({ enabled: true, client, user });
  }

  async function signIn(event) {
    const button = event && event.currentTarget;
    if (button) {
      button.disabled = true;
      button.lastChild.textContent = 'Opening GitHub…';
    }
    try {
      const { error } = await client.auth.signInWithOAuth({
        provider: 'github',
        options: { redirectTo: urlWithoutOAuthParams() }
      });
      if (error) throw error;
    } catch (error) {
      console.error('Starting sign-in failed:', error);
      show('signed-out', { notice: 'Sign-in could not start. Please try again.' });
    }
  }

  async function signOut() {
    try {
      if (client) await client.auth.signOut({ scope: 'local' });
    } catch (error) {
      console.error('Signing out failed:', error);
    } finally {
      window.location.reload();
    }
  }

  // --- Sign-in screen -------------------------------------------------------

  function show(state, details) {
    const options = details || {};
    const screen = ensureGate();
    const message = screen.querySelector('.oam-gate-message');
    const notice = screen.querySelector('.oam-gate-notice');
    const actions = screen.querySelector('.oam-gate-actions');
    screen.dataset.state = state;
    actions.replaceChildren();
    notice.textContent = options.notice || '';
    notice.hidden = !options.notice;

    if (state === 'checking') {
      message.textContent = 'Checking your sign-in…';
    } else if (state === 'signed-out') {
      message.textContent = 'Sign in with your GitHub account to continue.';
      actions.append(button('Sign in with GitHub', 'primary', signIn, GITHUB_MARK));
    } else if (state === 'no-access') {
      message.textContent = `You're signed in as @${options.login}, but this GitHub account doesn't have access yet. Ask a maintainer to give it access to the repository. New access can take up to an hour to reach the map.`;
      actions.append(button('Check again', 'primary', () => window.location.reload()), button('Sign out', 'secondary', signOut));
    } else {
      message.textContent = options.message || 'Something went wrong.';
      actions.append(button('Try again', 'primary', () => window.location.reload()));
      if (options.signOut) actions.append(button('Sign out', 'secondary', signOut));
    }

    const first = actions.querySelector('button');
    if (first) first.focus();
  }

  function ensureGate() {
    if (gate) return gate;
    gate = document.createElement('div');
    gate.className = 'oam-gate';
    gate.setAttribute('role', 'dialog');
    gate.setAttribute('aria-modal', 'true');
    gate.setAttribute('aria-labelledby', 'oamGateTitle');
    gate.setAttribute('aria-describedby', 'oamGateMessage');
    gate.innerHTML =
      '<div class="oam-gate-card">' +
        '<div class="oam-gate-eyebrow">Shared UAS Airspace Awareness</div>' +
        '<div class="oam-gate-title"><h1 id="oamGateTitle"></h1></div>' +
        '<p id="oamGateMessage" class="oam-gate-message" role="status" aria-live="polite"></p>' +
        '<p class="oam-gate-notice" role="alert" hidden></p>' +
        '<div class="oam-gate-actions"></div>' +
        '<p class="oam-gate-note">Access is limited to GitHub accounts that a maintainer has given access to the repository.</p>' +
      '</div>';
    const pageTitle = document.querySelector('h1');
    gate.querySelector('h1').textContent = (pageTitle ? pageTitle.textContent : document.title).trim();
    const release = document.querySelector('.release-label');
    if (release) {
      const label = document.createElement('span');
      label.className = 'oam-gate-label';
      label.textContent = release.textContent.trim();
      gate.querySelector('.oam-gate-title').appendChild(label);
    }
    document.body.appendChild(gate);
    return gate;
  }

  function button(text, kind, onClick, icon) {
    const element = document.createElement('button');
    element.type = 'button';
    element.className = `oam-gate-button ${kind}`;
    if (icon) element.insertAdjacentHTML('beforeend', icon);
    element.appendChild(document.createElement('span')).textContent = text;
    element.addEventListener('click', onClick);
    return element;
  }

  // The login comes from the user's GitHub profile as Supabase recorded it. It
  // is only displayed, always as text, and never used to decide access.
  function renderAccount(login) {
    document.querySelectorAll('[data-oam-account]').forEach(container => {
      const name = document.createElement('span');
      name.append('Signed in as ');
      name.appendChild(document.createElement('strong')).textContent = `@${login}`;
      const signOutButton = document.createElement('button');
      signOutButton.type = 'button';
      signOutButton.textContent = 'Sign out';
      signOutButton.addEventListener('click', signOut);
      container.replaceChildren(name, signOutButton);
      container.hidden = false;
    });
  }

  // --- Helpers --------------------------------------------------------------

  function githubLogin(user) {
    const metadata = (user && user.user_metadata) || {};
    return String(metadata.user_name || metadata.preferred_username || (user && user.email) || 'your account');
  }

  function readOAuthError() {
    const query = new URLSearchParams(window.location.search);
    const hash = new URLSearchParams(window.location.hash.replace(/^#/, ''));
    const description = query.get('error_description') || hash.get('error_description') || query.get('error') || hash.get('error');
    return description ? description.replace(/\+/g, ' ') : '';
  }

  function urlWithoutOAuthParams() {
    const url = new URL(window.location.href);
    OAUTH_PARAMS.forEach(name => url.searchParams.delete(name));
    if (/(^|&)(error|access_token)=/.test(url.hash.replace(/^#/, ''))) url.hash = '';
    return url.href;
  }

  function removeOAuthParams() {
    const clean = urlWithoutOAuthParams();
    if (clean !== window.location.href && window.history && window.history.replaceState) {
      window.history.replaceState(window.history.state, '', clean);
    }
  }

  function loadSupabase() {
    if (window.supabase && typeof window.supabase.createClient === 'function') return Promise.resolve(window.supabase);
    return new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = SUPABASE_JS_URL;
      script.integrity = SUPABASE_JS_INTEGRITY;
      script.crossOrigin = 'anonymous';
      script.onload = () => (window.supabase && typeof window.supabase.createClient === 'function'
        ? resolve(window.supabase)
        : reject(new Error('The Supabase library loaded without createClient')));
      script.onerror = () => reject(new Error(`Could not load ${SUPABASE_JS_URL}`));
      document.head.appendChild(script);
    });
  }

  function whenDomReady() {
    if (document.readyState !== 'loading') return Promise.resolve();
    return new Promise(resolve => document.addEventListener('DOMContentLoaded', resolve, { once: true }));
  }

  function injectStyles() {
    const style = document.createElement('style');
    style.id = 'oam-auth-styles';
    style.textContent = `
      html.oam-gated body { visibility: hidden; }
      .oam-gate { visibility: visible; position: fixed; inset: 0; z-index: 10000; display: flex; align-items: center; justify-content: center; padding: 24px; overflow: auto; background: #f6f8fb; color: #172033; font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
      .oam-gate-card { width: min(440px, 100%); padding: 28px; background: #fff; border: 1px solid #e2e8f0; border-radius: 16px; box-shadow: 0 12px 35px rgba(15,23,42,.12); }
      .oam-gate-eyebrow { margin-bottom: 8px; font-size: 11px; font-weight: 800; letter-spacing: .12em; text-transform: uppercase; color: #2563eb; }
      .oam-gate-title { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; margin-bottom: 12px; }
      .oam-gate-title h1 { margin: 0; font-size: 22px; line-height: 1.2; letter-spacing: -.02em; }
      .oam-gate-label { display: inline-flex; align-items: center; padding: 3px 9px; border: 1px solid #bfdbfe; border-radius: 999px; background: #fff; color: #1d4ed8; font-size: 11px; font-weight: 700; line-height: 1.3; white-space: nowrap; font-variant-numeric: tabular-nums; }
      .oam-gate-message { margin: 0 0 18px; color: #475569; font-size: 14px; line-height: 1.55; overflow-wrap: anywhere; }
      .oam-gate-notice { margin: -6px 0 18px; padding: 10px 12px; border-left: 4px solid #dc2626; border-radius: 8px; background: #fef2f2; color: #991b1b; font-size: 13px; line-height: 1.5; overflow-wrap: anywhere; }
      .oam-gate-notice[hidden] { display: none; }
      .oam-gate-actions { display: flex; flex-wrap: wrap; gap: 10px; }
      .oam-gate-actions:empty { display: none; }
      .oam-gate-button { display: inline-flex; align-items: center; justify-content: center; gap: 8px; min-height: 44px; padding: 0 18px; border: 1px solid transparent; border-radius: 10px; font: inherit; font-size: 14px; font-weight: 700; cursor: pointer; transition: background-color .15s, border-color .15s; }
      .oam-gate-button.primary { background: #0f172a; color: #fff; }
      .oam-gate-button.primary:hover { background: #1e293b; }
      .oam-gate-button.secondary { background: #fff; color: #172033; border-color: #7f8ea3; }
      .oam-gate-button.secondary:hover { background: #f1f5f9; }
      .oam-gate-button:focus-visible { outline: 2px solid transparent; outline-offset: 2px; box-shadow: 0 0 0 3px rgba(37,99,235,.35); }
      .oam-gate-button:disabled { opacity: .7; cursor: progress; }
      .oam-gate-note { margin: 20px 0 0; padding-top: 14px; border-top: 1px solid #e2e8f0; color: #64748b; font-size: 12px; line-height: 1.5; }
      [data-oam-account] { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; font-size: 12px; line-height: 1.4; }
      [data-oam-account][hidden] { display: none; }
      [data-oam-account] button { padding: 0; border: 0; background: none; color: inherit; font: inherit; font-weight: 700; text-decoration: underline; text-underline-offset: 2px; cursor: pointer; }
      [data-oam-account] button:focus-visible { outline: 2px solid currentColor; outline-offset: 2px; border-radius: 2px; }
    `;
    document.head.appendChild(style);
  }
})();
