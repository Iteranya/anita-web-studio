/**
 * ConfigManager — Vanilla JS, zero dependencies.
 * Loads system config from /config/ and saves changes.
 */
(function () {
  'use strict';

  const Q = (s, c) => (c || document).querySelector(s);
  const QA = (s, c) => (c || document).querySelectorAll(s); 
  const C = {
    loading: false,
    saving: false,

    async init() {
      Q('#cfg-save')?.addEventListener('click', () => C.save());
      Q('#cfg-pb-mode')?.addEventListener('change', () => C._applyPbMode());
      Q('#cfg-pb-download')?.addEventListener('click', () => C.pbDownload());
      Q('#cfg-pb-restart')?.addEventListener('click', () => C.pbRestart());
      Q('#cfg-pb-reveal')?.addEventListener('click', () => C.pbReveal());
      Q('#cfg-pb-reset')?.addEventListener('click', () => C.pbReset());
      Q('#cfg-pb-test')?.addEventListener('click', () => C.pbTest());
      await C.load();
    },

    // ── PocketBase helpers ─────────────────────────────────────────────

    _applyPbMode() {
      const mode = Q('#cfg-pb-mode')?.value || 'managed';
      const managed = Q('#cfg-pb-managed');
      const external = Q('#cfg-pb-external');
      if (managed) managed.classList.toggle('hidden', mode !== 'managed');
      if (external) external.classList.toggle('hidden', mode !== 'external');
      if (mode === 'managed') C.refreshPbStatus();
    },

    async refreshPbStatus() {
      const dot = Q('#cfg-pb-status-dot');
      const text = Q('#cfg-pb-status-text');
      const ver = Q('#cfg-pb-version');
      const dl = Q('#cfg-pb-download');
      const open = Q('#cfg-pb-open');
      if (!text) return;
      try {
        const r = await csrfFetch('/pb/status');
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const s = await r.json();

        let color = 'bg-red-400';
        let label = s.mode === 'managed' ? 'Tidak berjalan' : 'External';
        if (s.reachable) { color = 'bg-green-500'; label = 'Connected'; }
        else if (s.binary_present === false) { color = 'bg-amber-400'; label = 'Binary belum terpasang'; }
        else if (s.running) { color = 'bg-amber-400'; label = 'Berjalan (belum merespons)'; }

        if (dot) dot.className = 'inline-block h-2.5 w-2.5 rounded-full ' + color;
        text.textContent = label + (s.url ? ' · ' + s.url : '');
        if (ver) ver.textContent = (s.version ? 'v' + s.version : '') + (s.superuser_email ? ' · ' + s.superuser_email : '');
        if (dl) dl.classList.toggle('hidden', !!s.binary_present);
        if (open) open.href = (s.url || 'http://127.0.0.1:8090').replace(/\/$/, '') + '/_/';
      } catch (e) {
        text.textContent = 'Status tidak tersedia';
        if (dot) dot.className = 'inline-block h-2.5 w-2.5 rounded-full bg-gray-300';
      }
    },

    async _pbPost(url, btn, busyLabel) {
      const orig = btn ? btn.textContent : '';
      if (btn) { btn.disabled = true; btn.textContent = busyLabel || 'Memproses...'; }
      try {
        const r = await csrfFetch(url, { method: 'POST' });
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.detail || ('HTTP ' + r.status));
        return data;
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = orig; }
      }
    },

    async pbDownload() {
      const btn = Q('#cfg-pb-download');
      try {
        const data = await C._pbPost('/pb/download', btn, 'Mengunduh...');
        C._toast('success', 'PocketBase ' + (data.version || '') + ' terpasang~');
        C.refreshPbStatus();
      } catch (e) { C._toast('error', 'Download gagal: ' + e.message); }
    },

    async pbRestart() {
      const btn = Q('#cfg-pb-restart');
      try {
        await C._pbPost('/pb/restart', btn, 'Restarting...');
        C._toast('success', 'PocketBase direstart~');
        C.refreshPbStatus();
      } catch (e) { C._toast('error', 'Restart gagal: ' + e.message); }
    },

    async pbReveal() {
      const box = Q('#cfg-pb-revealed');
      try {
        const data = await C._pbPost('/pb/reveal-credentials', Q('#cfg-pb-reveal'), '...');
        if (box) {
          box.textContent = 'Email: ' + data.email + '\nPassword: ' + data.password;
          box.classList.remove('hidden');
        }
      } catch (e) { C._toast('error', 'Gagal: ' + e.message); }
    },

    async pbReset() {
      if (!confirm('Reset service credentials PocketBase? Password baru akan dibuat dan PocketBase direstart.')) return;
      const btn = Q('#cfg-pb-reset');
      try {
        await C._pbPost('/pb/reset-credentials', btn, 'Resetting...');
        C._toast('success', 'Credentials baru disimpan. Klik Reveal untuk melihat.');
        Q('#cfg-pb-revealed')?.classList.add('hidden');
        C.refreshPbStatus();
      } catch (e) { C._toast('error', 'Reset gagal: ' + e.message); }
    },

    async pbTest() {
      const out = Q('#cfg-pb-test-result');
      if (out) out.textContent = 'Menguji...';
      try {
        const data = await C._pbPost('/pb/test', Q('#cfg-pb-test'), 'Menguji...');
        if (out) out.textContent = data.ok ? ('✓ OK (' + data.collections + ' collections)') : ('✗ ' + (data.error || 'gagal'));
      } catch (e) { if (out) out.textContent = '✗ ' + e.message; }
    },

    async load() {
      C.loading = true;
      C._setFormDisabled(true);

      try {
        const r = await csrfFetch('/config/');
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();

        // ── AI / General ──
        Q('#cfg-ai-endpoint').value = data.ai_endpoint || '';
        Q('#cfg-base-llm').value = data.base_llm || '';
        Q('#cfg-temperature').value = data.temperature !== undefined ? data.temperature : 0.7;
        Q('#cfg-system-note').value = data.system_note || '';
        Q('#cfg-theme').value = data.theme || 'default';
        Q('#cfg-allow-registration').checked = data.allow_registration || false;

        // ── PocketBase ──
        Q('#cfg-pb-url').value = data.pb_url || '';
        Q('#cfg-pb-email').value = data.pb_admin_email || '';
        Q('#cfg-pb-password').value = '';        // never populate
        Q('#cfg-pb-mode').value = data.pb_mode || 'managed';
        Q('#cfg-pb-port').value = data.pb_port || 8090;
        Q('#cfg-pb-public-url').value = data.pb_public_url || '';
        Q('#cfg-pb-public-proxy').checked = !!data.pb_public_proxy;
        C._applyPbMode();

        // ── Midtrans ──
        // ── Midtrans ──
        Q('#cfg-midtrans-key').value = '';        // never populate (write-only secret)
        Q('#cfg-midtrans-merchant').value = data.midtrans_merchant_id || '';
        Q('#cfg-midtrans-production').checked = data.midtrans_is_production || false;
        Q('#cfg-midtrans-notify').value = data.midtrans_notification_url || '';

        // ── Midtrans — Payment Pipeline ──
        Q('#cfg-midtrans-order-prefix').value = data.midtrans_order_prefix || 'ORD-';
        Q('#cfg-midtrans-user-collection').value = data.midtrans_user_collection || 'users';
        Q('#cfg-midtrans-txn-collection').value = data.midtrans_transaction_collection || 'transactions';
        Q('#cfg-midtrans-reg-collection').value = data.midtrans_registration_collection || 'registrations';

        // ── AI Key (never populate) ──
        Q('#cfg-ai-key').value = '';

      } catch (e) {
        console.error('Config load failed:', e);
        C._toast('error', 'Gagal memuat konfigurasi');
      } finally {
        C.loading = false;
        C._setFormDisabled(false);
      }
    },

    async save() {
      C.saving = true;
      const btn = Q('#cfg-save');
      const origText = btn.textContent;
      btn.textContent = 'Menyimpan...';
      btn.disabled = true;

      const payload = {
        // ── AI / General ──
        ai_endpoint:   Q('#cfg-ai-endpoint').value.trim(),
        base_llm:      Q('#cfg-base-llm').value.trim(),
        temperature:   parseFloat(Q('#cfg-temperature').value) || 0.7,
        system_note:   Q('#cfg-system-note').value.trim(),
        theme:         Q('#cfg-theme').value.trim(),
        routes:        [],   // managed elsewhere or keep as-is
        allow_registration: Q('#cfg-allow-registration').checked,

        // ── PocketBase ──
        pb_mode:          Q('#cfg-pb-mode').value,
        pb_port:          parseInt(Q('#cfg-pb-port').value, 10) || 8090,
        pb_public_url:    Q('#cfg-pb-public-url').value.trim(),
        pb_public_proxy:  Q('#cfg-pb-public-proxy').checked,
        pb_url:           Q('#cfg-pb-url').value.trim(),
        pb_admin_email:   Q('#cfg-pb-email').value.trim(),
        pb_admin_password: Q('#cfg-pb-password').value,
        // ── Midtrans ──
        midtrans_server_key:       Q('#cfg-midtrans-key').value.trim(),
        midtrans_merchant_id:      Q('#cfg-midtrans-merchant').value.trim(),
        midtrans_is_production:    Q('#cfg-midtrans-production').checked,
        midtrans_notification_url: Q('#cfg-midtrans-notify').value.trim(),

        // ── Midtrans — Payment Pipeline ──
        midtrans_order_prefix:              Q('#cfg-midtrans-order-prefix').value.trim() || 'ORD-',
        midtrans_user_collection:           Q('#cfg-midtrans-user-collection').value.trim() || 'users',
        midtrans_transaction_collection:    Q('#cfg-midtrans-txn-collection').value.trim() || 'transactions',
        midtrans_registration_collection:   Q('#cfg-midtrans-reg-collection').value.trim() || 'registrations',
      };

      // Strip empty secrets so backend keeps existing values
      if (!payload.ai_key || !payload.ai_key.trim()) {
        delete payload.ai_key;
      } else {
        payload.ai_key = Q('#cfg-ai-key').value.trim();
      }

      // ai_key wasn't in the payload — add it if filled
      const aiKey = Q('#cfg-ai-key').value.trim();
      if (aiKey) payload.ai_key = aiKey;

      if (!payload.pb_admin_password || !payload.pb_admin_password.trim()) {
        delete payload.pb_admin_password;
      }

      if (!payload.midtrans_server_key || !payload.midtrans_server_key.trim()) {
        delete payload.midtrans_server_key;
      }

      try {
        const r = await csrfFetch('/config/', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        if (!r.ok) throw new Error('HTTP ' + r.status);

        // Success feedback
        btn.textContent = '✓ Tersimpan!';
        btn.classList.add('bg-green-600');
        setTimeout(() => {
          btn.textContent = origText;
          btn.classList.remove('bg-green-600');
          btn.disabled = false;
        }, 2000);

        C._toast('success', 'Konfigurasi disimpan~');

        // Clear secret fields
        Q('#cfg-pb-password').value = '';
        Q('#cfg-midtrans-key').value = '';
        Q('#cfg-ai-key').value = '';

      } catch (e) {
        console.error('Config save failed:', e);
        C._toast('error', 'Gagal menyimpan: ' + e.message);
        btn.textContent = origText;
        btn.disabled = false;
      } finally {
        C.saving = false;
      }
    },

    _setFormDisabled(disabled) {
      const fields = QA('input, textarea, select, button', Q('#cfg-form'));
      fields.forEach(f => { f.disabled = disabled; });
    },

    _toast(type, msg) {
      window.dispatchEvent(new CustomEvent('anita:toast', { detail: { type, message: msg } }));
    }
  };

  document.addEventListener('DOMContentLoaded', () => C.init());
  window.ConfigManager = C;
})();
