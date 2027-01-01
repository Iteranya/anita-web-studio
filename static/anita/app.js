// app.js — Studio shell boot: sidebar behavior + view module loader.
import { $, $$ } from './core.js';

const view = document.body.dataset.view || 'dashboard';

// Highlight the active nav entry.
$$('.nav-item').forEach(a => a.classList.toggle('active', a.dataset.nav === view));

// Sidebar collapse (persisted).
const app = $('#app');
if (localStorage.getItem('anita:sidebar') === 'collapsed') app.classList.add('sidebar-collapsed');
$('#sidebar-toggle')?.addEventListener('click', () => {
  app.classList.toggle('sidebar-collapsed');
  localStorage.setItem('anita:sidebar', app.classList.contains('sidebar-collapsed') ? 'collapsed' : 'open');
});

// Log out.
$('#logout-btn')?.addEventListener('click', async () => {
  try {
    const doFetch = window.csrfFetch || fetch;
    await doFetch('/anita/auth/logout', { method: 'POST' });
  } catch { /* ignore — still redirect */ }
  window.location.href = '/anita/auth/login';
});

// Boot the view module (js/{view}.js exporting init(root)).
const root = $('#view');
try {
  const mod = await import(`/static/anita/js/${view}.js`);
  if (typeof mod.init === 'function') await mod.init(root);
} catch (err) {
  console.error(`Failed to start view "${view}":`, err);
  root.insertAdjacentHTML('afterbegin',
    `<div class="alert alert-error"><i class="fas fa-exclamation-triangle"></i> Failed to start view "${view}": ${String(err.message || err)}</div>`);
}
