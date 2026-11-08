'use strict';
(() => {
  const form = document.getElementById('login-form');
  const username = document.getElementById('username');
  const password = document.getElementById('password');
  const code = document.getElementById('mfa');
  const status = document.getElementById('login-status');
  const button = document.getElementById('submit-login');
  const reveal = document.getElementById('reveal-password');
  function say(message) { status.textContent = message; status.hidden = !message; }
  const generic = 'Unable to sign in. Check your credentials and verification code.';
  reveal.addEventListener('click', () => {
    const visible = password.type === 'text';
    password.type = visible ? 'password' : 'text';
    reveal.setAttribute('aria-pressed', String(!visible));
    reveal.setAttribute('aria-label', visible ? 'Show password' : 'Hide password');
  });
  // Never navigate away just because the session endpoint responds OK.
  // If the protected HTML route rejects the same browser session (for example,
  // after a cookie-scope or deployment change), automatic redirects between
  // /login and / can otherwise trap the user in a reload loop. Navigation to
  // / happens only after a successful, explicit sign-in below.
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!username.value.trim() || !password.value) { say('Enter your username and password.'); return; }
    say(''); button.disabled = true;
    try {
      const response = await fetch('/api/access/login', {
        method: 'POST', credentials: 'same-origin', cache: 'no-store',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ username: username.value.trim(), password: password.value, code: code.value.trim() }),
      });
      if (!response.ok) { say(response.status === 429 ? 'Too many attempts. Please try again later.' : generic); return; }
      password.value = ''; code.value = '';
      window.location.replace('/');
    } catch (_) { say('Atlas is currently unreachable. Verify your connection and try again.'); }
    finally { button.disabled = false; }
  });

})();
