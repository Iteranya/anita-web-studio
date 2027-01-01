// static/auth/main.js — vanilla auth form handling.
// Plain ES module: the server injects the view partial into the shell and
// this module wires the plain <form> to the JSON API in api.js.
import { authApi } from './api.js';

const $ = (sel, root = document) => root.querySelector(sel);

function showError(message) {
    const box = $('#auth-error');
    const text = $('#auth-error-text');
    if (!box) return;
    if (text) text.textContent = message;
    box.classList.remove('hidden');
    $('#auth-success')?.classList.add('hidden');
}

function showSuccess() {
    $('#auth-error')?.classList.add('hidden');
    $('#auth-success')?.classList.remove('hidden');
}

function setBusy(busy) {
    const btn = $('#auth-submit');
    if (!btn) return;
    btn.disabled = busy;
    const idle = $('[data-idle]', btn);
    const spin = $('[data-busy]', btn);
    if (idle) idle.classList.toggle('hidden', busy);
    if (spin) spin.classList.toggle('hidden', !busy);
}

function field(form, name) {
    const el = form.elements.namedItem(name);
    return el ? el.value : '';
}

function bindSetup(form) {
    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
            await authApi.setupAdmin(
                field(form, 'username').trim(),
                field(form, 'password'),
                field(form, 'confirm_password'),
            );
            showSuccess();
            setBusy(true);
            setTimeout(() => { window.location.href = '/anita/auth/login'; }, 700);
            return;
        } catch (err) {
            showError(err?.message || 'Setup failed');
        }
        setBusy(false);
    });
}

function bindLogin(form) {
    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
            await authApi.login(
                field(form, 'username').trim(),
                field(form, 'password'),
                !!form.elements.namedItem('remember_me')?.checked,
            );
            setBusy(true);
            setTimeout(() => { window.location.href = '/anita/dashboard'; }, 500);
            return;
        } catch (err) {
            showError(err?.message || 'Invalid credentials');
            const pw = form.elements.namedItem('password');
            if (pw) pw.value = '';
        }
        setBusy(false);
    });
}

function bindRegister(form) {
    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
            await authApi.register(
                field(form, 'username').trim(),
                field(form, 'password'),
                field(form, 'confirm_password'),
                field(form, 'display_name').trim() || null,
            );
            showSuccess();
            setBusy(true);
            setTimeout(() => { window.location.href = '/anita/auth/login'; }, 700);
            return;
        } catch (err) {
            showError(err?.message || 'Registration failed');
        }
        setBusy(false);
    });
}

async function boot() {
    const view = document.querySelector('[data-auth-view]')?.dataset.authView;
    const form = $('#auth-form');
    if (!view || !form) return;

    if (view === 'setup') bindSetup(form);
    else if (view === 'login') bindLogin(form);
    else if (view === 'register') bindRegister(form);

    // Sanity redirect: setup when already initialized → login; login/register
    // when not initialized → setup. (Server redirects handle the common paths.)
    try {
        const res = await authApi.checkSetup();
        if (view === 'setup' && res.initialized) {
            window.location.replace('/anita/auth/login');
        } else if (view !== 'setup' && !res.initialized) {
            window.location.replace('/anita/auth/setup');
        }
    } catch (err) {
        console.error('Setup check failed', err);
    }
}

boot();
