// js/config.js — Settings view: load, save, PocketBase card.
import { $, $$, api, toast, confirmDialog } from '../core.js';

let busy = false;

// ── PocketBase card ──────────────────────────────────────────────────

function applyPbMode() {
  const mode = $('#cfg-pb-mode')?.value || 'managed';
  $('#cfg-pb-managed')?.classList.toggle('hidden', mode !== 'managed');
  $('#cfg-pb-external')?.classList.toggle('hidden', mode !== 'external');
  if (mode === 'managed') refreshPbStatus();
}

async function refreshPbStatus() {
  const dot = $('#cfg-pb-status-dot');
  const text = $('#cfg-pb-status-text');
  const ver = $('#cfg-pb-version');
  const dl = $('#cfg-pb-download');
  const open = $('#cfg-pb-open');
  if (!text) return;

  try {
    const s = await api.get('/api/pb/status');
    let cls = 'err';
    let label = s.mode === 'managed' ? 'Not running' : 'External';
    if (s.reachable) { cls = 'ok'; label = 'Connected'; }
    else if (s.binary_present === false) { cls = 'warn'; label = 'Binary not installed'; }
    else if (s.running) { cls = 'warn'; label = 'Running (not responding)'; }

    if (dot) dot.className = 'status-dot ' + cls;
    text.textContent = label + (s.url ? ' · ' + s.url : '');
    if (ver) ver.textContent = (s.version ? 'v' + s.version : '') + (s.superuser_email ? ' · ' + s.superuser_email : '');
    if (dl) dl.classList.toggle('hidden', !!s.binary_present);
    if (open) open.href = (s.url || 'http://127.0.0.1:8090').replace(/\/$/, '') + '/_/';
  } catch {
    text.textContent = 'Status unavailable';
    if (dot) dot.className = 'status-dot';
    if (dl) dl.classList.add('hidden');
  }
}

async function pbPost(url, btn, busyLabel) {
  const orig = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = busyLabel || 'Working…'; }
  try {
    return await api.post(url);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = orig; }
  }
}

async function pbDownload() {
  const btn = $('#cfg-pb-download');
  try {
    const data = await pbPost('/api/pb/download', btn, 'Downloading…');
    toast.success('PocketBase ' + (data?.version || '') + ' installed');
    refreshPbStatus();
  } catch (e) { toast.error('Download failed', e.message); }
}

async function pbRestart() {
  const btn = $('#cfg-pb-restart');
  try {
    await pbPost('/api/pb/restart', btn, 'Restarting…');
    toast.success('PocketBase restarted');
    refreshPbStatus();
  } catch (e) { toast.error('Restart failed', e.message); }
}

async function pbReveal() {
  const box = $('#cfg-pb-revealed');
  try {
    const data = await pbPost('/api/pb/reveal-credentials', $('#cfg-pb-reveal'), '…');
    if (box) {
      box.textContent = 'Email: ' + data.email + '\nPassword: ' + data.password;
      box.classList.remove('hidden');
    }
  } catch (e) { toast.error('Could not reveal credentials', e.message); }
}

async function pbReset() {
  const ok = await confirmDialog({
    title: 'Reset service credentials?',
    message: 'A new password will be generated and PocketBase will be restarted.',
    danger: true,
    okText: 'Reset',
  });
  if (!ok) return;
  try {
    await pbPost('/api/pb/reset-credentials', $('#cfg-pb-reset'), 'Resetting…');
    toast.success('Credentials rotated', 'Click Reveal to view the new password.');
    $('#cfg-pb-revealed')?.classList.add('hidden');
    refreshPbStatus();
  } catch (e) { toast.error('Reset failed', e.message); }
}

async function pbTest() {
  const out = $('#cfg-pb-test-result');
  if (out) out.textContent = 'Testing…';
  try {
    const data = await pbPost('/api/pb/test', $('#cfg-pb-test'), 'Testing…');
    if (out) out.textContent = data.ok
      ? `✓ OK (${data.collections} collections)`
      : ('✗ ' + (data.error || 'failed'));
  } catch (e) {
    if (out) out.textContent = '✗ ' + e.message;
  }
}

// ── favicon ──────────────────────────────────────────────────────────

function syncFaviconPreview() {
  const input = $('#cfg-favicon');
  const img = $('#cfg-favicon-preview');
  if (!input || !img) return;
  const v = input.value.trim();
  img.src = v || '/static/assets/favicon.ico';
}

async function uploadFavicon(file) {
  const fd = new FormData();
  fd.append('files', file);
  const res = await api.upload('/api/media/', fd);
  const rep = res?.files?.[0];
  if (!rep || rep.error || !rep.saved_as) throw new Error(rep?.error || 'Upload failed');
  $('#cfg-favicon').value = '/media/' + rep.saved_as;
  syncFaviconPreview();
  toast.success('Favicon uploaded', 'Click Save settings to apply it.');
}

// ── load / save ──────────────────────────────────────────────────────

async function load() {
  try {
    const data = await api.get('/api/config/');

    $('#cfg-ai-endpoint').value = data.ai_endpoint || '';
    $('#cfg-base-llm').value = data.base_llm || '';
    $('#cfg-temperature').value = data.temperature !== undefined ? data.temperature : 0.7;
    $('#cfg-system-note').value = data.system_note || '';
    $('#cfg-theme').value = data.theme || 'default';
    $('#cfg-favicon').value = data.favicon || '';
    syncFaviconPreview();
    $('#cfg-allow-registration').checked = !!data.allow_registration;

    $('#cfg-pb-mode').value = data.pb_mode || 'managed';
    $('#cfg-pb-url').value = data.pb_url || '';
    $('#cfg-pb-email').value = data.pb_admin_email || '';
    $('#cfg-pb-port').value = data.pb_port || 8090;
    $('#cfg-pb-public-url').value = data.pb_public_url || '';
    $('#cfg-pb-public-proxy').checked = !!data.pb_public_proxy;

    $('#cfg-midtrans-merchant').value = data.midtrans_merchant_id || '';
    $('#cfg-midtrans-production').checked = !!data.midtrans_is_production;
    $('#cfg-midtrans-notify').value = data.midtrans_notification_url || '';
    $('#cfg-midtrans-order-prefix').value = data.midtrans_order_prefix || 'ORD-';
    $('#cfg-midtrans-user-collection').value = data.midtrans_user_collection || 'users';
    $('#cfg-midtrans-txn-collection').value = data.midtrans_transaction_collection || 'transactions';
    $('#cfg-midtrans-reg-collection').value = data.midtrans_registration_collection || 'registrations';

    // Secrets are write-only — never populate.
    ['#cfg-pb-password', '#cfg-midtrans-key', '#cfg-ai-key'].forEach(s => { $(s).value = ''; });

    applyPbMode();
  } catch (e) {
    toast.error('Failed to load settings', e.message);
  }
}

function buildPayload() {
  const payload = {
    ai_endpoint: $('#cfg-ai-endpoint').value.trim(),
    base_llm: $('#cfg-base-llm').value.trim(),
    temperature: parseFloat($('#cfg-temperature').value) || 0.7,
    system_note: $('#cfg-system-note').value.trim(),
    theme: $('#cfg-theme').value.trim(),
    favicon: $('#cfg-favicon').value.trim(),
    routes: [],
    allow_registration: $('#cfg-allow-registration').checked,

    pb_mode: $('#cfg-pb-mode').value,
    pb_port: parseInt($('#cfg-pb-port').value, 10) || 8090,
    pb_public_url: $('#cfg-pb-public-url').value.trim(),
    pb_public_proxy: $('#cfg-pb-public-proxy').checked,
    pb_url: $('#cfg-pb-url').value.trim(),
    pb_admin_email: $('#cfg-pb-email').value.trim(),

    midtrans_merchant_id: $('#cfg-midtrans-merchant').value.trim(),
    midtrans_is_production: $('#cfg-midtrans-production').checked,
    midtrans_notification_url: $('#cfg-midtrans-notify').value.trim(),
    midtrans_order_prefix: $('#cfg-midtrans-order-prefix').value.trim() || 'ORD-',
    midtrans_user_collection: $('#cfg-midtrans-user-collection').value.trim() || 'users',
    midtrans_transaction_collection: $('#cfg-midtrans-txn-collection').value.trim() || 'transactions',
    midtrans_registration_collection: $('#cfg-midtrans-reg-collection').value.trim() || 'registrations',
  };

  // Write-only secrets: include only when a new value was typed.
  const pbPassword = $('#cfg-pb-password').value;
  if (pbPassword.trim()) payload.pb_admin_password = pbPassword;
  const aiKey = $('#cfg-ai-key').value.trim();
  if (aiKey) payload.ai_key = aiKey;
  const midtransKey = $('#cfg-midtrans-key').value.trim();
  if (midtransKey) payload.midtrans_server_key = midtransKey;

  return payload;
}

async function save() {
  if (busy) return;
  busy = true;
  const btn = $('#cfg-save');
  const saved = $('#cfg-saved');
  const origHtml = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Saving…';

  try {
    await api.post('/api/config/', buildPayload());
    toast.success('Settings saved');
    if (saved) {
      saved.classList.remove('hidden');
      setTimeout(() => saved.classList.add('hidden'), 2000);
    }
    ['#cfg-pb-password', '#cfg-midtrans-key', '#cfg-ai-key'].forEach(s => { $(s).value = ''; });
    refreshPbStatus();
  } catch (e) {
    toast.error('Could not save settings', e.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = origHtml;
    busy = false;
  }
}

export async function init(root) {
  $('#cfg-save')?.addEventListener('click', save);
  $('#cfg-pb-mode')?.addEventListener('change', applyPbMode);
  $('#cfg-pb-download')?.addEventListener('click', pbDownload);
  $('#cfg-pb-restart')?.addEventListener('click', pbRestart);
  $('#cfg-pb-reveal')?.addEventListener('click', pbReveal);
  $('#cfg-pb-reset')?.addEventListener('click', pbReset);
  $('#cfg-pb-test')?.addEventListener('click', pbTest);
  $('#cfg-favicon')?.addEventListener('input', syncFaviconPreview);
  $('#cfg-favicon-upload')?.addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try { await uploadFavicon(file); }
    catch (err) { toast.error('Upload failed', err.message); }
    finally { e.target.value = ''; }
  });
  $('#cfg-favicon-reset')?.addEventListener('click', () => {
    $('#cfg-favicon').value = '';
    syncFaviconPreview();
    toast.info('Favicon reset', 'Click Save settings to apply the default.');
  });

  await load();
}
