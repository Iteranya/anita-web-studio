// static/auth/api.js
// Minimal auth API client — self-contained.
// Uses window.csrfFetch (from /static/js/csrf.js) so mutating calls carry X-CSRFToken.

function form(fields) {
  const fd = new FormData();
  Object.entries(fields).forEach(([key, value]) => {
    if (value !== null && value !== undefined) fd.append(key, value);
  });
  return fd;
}

async function parseError(response) {
  let message = 'Request failed (HTTP ' + response.status + ')';
  try {
    const body = await response.json();
    if (body && body.detail) {
      message = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
    }
  } catch (e) { /* non-JSON error body */ }
  return new Error(message);
}

async function request(method, url, body) {
  const opts = { method, credentials: 'same-origin' };
  if (body) opts.body = body;

  const doFetch = window.csrfFetch || fetch;
  const response = await doFetch(url, opts);
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return null;
  return response.json();
}

export const authApi = {
  checkSetup() {
    return request('GET', '/anita/auth/check-setup');
  },
  login(username, password, rememberMe = false) {
    return request('POST', '/anita/auth/login', form({
      username,
      password,
      remember_me: String(rememberMe),
    }));
  },
  logout() {
    return request('POST', '/anita/auth/logout');
  },
  setupAdmin(username, password, confirmPassword) {
    return request('POST', '/anita/auth/setup', form({
      username,
      password,
      confirm_password: confirmPassword,
    }));
  },
  register(username, password, confirmPassword, displayName = null) {
    return request('POST', '/anita/auth/register', form({
      username,
      password,
      confirm_password: confirmPassword,
      display_name: displayName,
    }));
  },
};
