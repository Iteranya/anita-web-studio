// core.js — shared Studio helpers (ES module, zero dependencies).

export const $ = (sel, ctx = document) => ctx.querySelector(sel);
export const $$ = (sel, ctx = document) => Array.from(ctx.querySelectorAll(sel));

const ESC_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, c => ESC_MAP[c]);
}

export function on(root, selector, event, handler) {
  root.addEventListener(event, e => {
    const target = e.target.closest(selector);
    if (target && root.contains(target)) handler(e, target);
  });
}

export const debounce = (fn, ms = 250) => {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
};

export function fmtDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return isNaN(d) ? String(iso) : d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

// ── API ──────────────────────────────────────────────────────────────

export class ApiError extends Error {
  constructor(status, detail, data) {
    super(detail || ('HTTP ' + status));
    this.status = status;
    this.detail = detail;
    this.data = data;
  }
}

async function request(method, url, { json, body, headers } = {}) {
  const opts = {
    method,
    credentials: 'same-origin',
    headers: { Accept: 'application/json', ...(headers || {}) },
  };
  if (json !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(json);
  } else if (body !== undefined) {
    opts.body = body;
  }
  const doFetch = window.csrfFetch || fetch;
  const res = await doFetch(url, opts);

  let data = null;
  if (res.status !== 204) {
    const text = await res.text();
    if (text) {
      try { data = JSON.parse(text); } catch { data = text; }
    }
  }
  if (!res.ok) {
    let detail = 'HTTP ' + res.status;
    if (data && typeof data === 'object') detail = data.detail || data.message || detail;
    else if (typeof data === 'string' && data) detail = data.slice(0, 200);
    if (Array.isArray(detail)) detail = detail.map(d => d.msg || JSON.stringify(d)).join('; ');
    throw new ApiError(res.status, detail, data);
  }
  return data;
}

export const api = {
  get: url => request('GET', url),
  post: (url, json) => request('POST', url, json !== undefined ? { json } : {}),
  put: (url, json) => request('PUT', url, { json }),
  patch: (url, json) => request('PATCH', url, { json }),
  del: url => request('DELETE', url),
  upload: (url, formData) => request('POST', url, { body: formData }),
};

// ── Toasts ───────────────────────────────────────────────────────────

const TOAST_META = {
  success: { icon: 'fa-check', title: 'Success' },
  error:   { icon: 'fa-exclamation-triangle', title: 'Error' },
  info:    { icon: 'fa-info-circle', title: 'Info' },
};

function showToast({ type = 'info', title, message = '' } = {}) {
  const root = $('#toast-root');
  if (!root) return;
  const kind = TOAST_META[type] ? type : 'info';
  const meta = TOAST_META[kind];

  const el = document.createElement('div');
  el.className = 'toast toast-' + kind;
  el.setAttribute('role', 'status');
  el.innerHTML =
    `<i class="fas ${meta.icon} toast-icon" aria-hidden="true"></i>` +
    `<div class="toast-body">` +
      `<div class="toast-title">${esc(title || meta.title)}</div>` +
      (message ? `<div class="toast-msg">${esc(message)}</div>` : '') +
    `</div>` +
    `<button class="toast-close" type="button" aria-label="Dismiss"><i class="fas fa-times"></i></button>`;

  const remove = () => {
    clearTimeout(timer);
    el.classList.add('toast-out');
    setTimeout(() => el.remove(), 200);
  };
  el.querySelector('.toast-close').addEventListener('click', remove);
  root.appendChild(el);
  while (root.children.length > 4) root.firstElementChild.remove();
  const timer = setTimeout(remove, 5000);
}

export const toast = {
  success: (title, message) => showToast({ type: 'success', title, message }),
  error: (title, message) => showToast({ type: 'error', title, message }),
  info: (title, message) => showToast({ type: 'info', title, message }),
};

// Legacy bridge: anything still dispatching 'anita:toast' keeps working.
window.addEventListener('anita:toast', e => {
  const d = e.detail || {};
  showToast({ type: d.type || 'info', title: d.title, message: d.message || '' });
});

// ── Modals & confirm ─────────────────────────────────────────────────

export const modal = {
  open(idOrEl) {
    const el = typeof idOrEl === 'string' ? document.getElementById(idOrEl) : idOrEl;
    if (!el) return;
    el.classList.remove('hidden');
    el.setAttribute('aria-hidden', 'false');
    const focusable = el.querySelector('input:not([type=hidden]), select, textarea, button');
    if (focusable) focusable.focus();
  },
  close(idOrEl) {
    const el = typeof idOrEl === 'string' ? document.getElementById(idOrEl) : idOrEl;
    if (!el) return;
    el.classList.add('hidden');
    el.setAttribute('aria-hidden', 'true');
  },
};

document.addEventListener('click', e => {
  if (e.target.classList && e.target.classList.contains('modal-overlay')) modal.close(e.target);
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  const open = $$('.modal-overlay:not(.hidden)').pop();
  if (open) modal.close(open);
});

export function confirmDialog({
  title = 'Are you sure?',
  message = '',
  danger = false,
  okText = 'Confirm',
  cancelText = 'Cancel',
} = {}) {
  return new Promise(resolve => {
    const root = $('#confirm-root');
    if (!root) return resolve(window.confirm(message || title));

    root.innerHTML =
      `<div class="modal-overlay" role="dialog" aria-modal="true">` +
        `<div class="modal modal-sm">` +
          `<h2 class="modal-title">${esc(title)}</h2>` +
          (message ? `<p class="modal-text">${esc(message)}</p>` : '') +
          `<div class="modal-actions">` +
            `<button class="btn" data-cf="cancel" type="button">${esc(cancelText)}</button>` +
            `<button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" data-cf="ok" type="button">${esc(okText)}</button>` +
          `</div>` +
        `</div>` +
      `</div>`;
    const overlay = root.firstElementChild;
    let settled = false;
    const done = v => {
      if (settled) return;
      settled = true;
      overlay.remove();
      document.removeEventListener('keydown', key);
      resolve(v);
    };
    const key = e => {
      if (e.key === 'Escape') done(false);
      else if (e.key === 'Enter') done(true);
    };
    overlay.addEventListener('click', e => {
      if (e.target === overlay) return done(false);
      const b = e.target.closest('[data-cf]');
      if (!b) return;
      done(b.dataset.cf === 'ok');
    });
    document.addEventListener('keydown', key);
    overlay.querySelector('[data-cf="ok"]').focus();
  });
}

// ── Small shared helpers ─────────────────────────────────────────────

export function publicUrl(page) {
  if (page.type === 'css') return '/css/' + page.slug;
  if (page.type === 'js') return '/js/' + page.slug;
  return '/' + page.slug;
}

export function typeBadge(type) {
  const t = type || 'html';
  return `<span class="badge badge-${esc(t)}">${esc(t)}</span>`;
}
