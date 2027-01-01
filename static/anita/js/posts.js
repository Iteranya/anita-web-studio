// js/posts.js — Posts view: list PB posts + markdown editor with server-rendered preview.
import { $, $$, api, esc, toast, confirmDialog, debounce, fmtDate, on } from '../core.js';

const P = {
  posts: [],
  status: 'all',
  editingId: null,
  slugTouched: false,
};

// ── helpers ──────────────────────────────────────────────────────────

function slugify(text) {
  return String(text || '').toLowerCase().trim()
    .replace(/[^\w\s-]/g, '').replace(/\s+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '');
}

function currentUser() {
  return ($('#sidebar-user')?.textContent || '').trim();
}

function errorText(e) {
  const d = e?.detail ?? e?.message ?? String(e);
  if (d && typeof d === 'object' && !Array.isArray(d)) {
    const msg = d.message || 'Request failed';
    const fields = d.fields;
    if (fields && typeof fields === 'object') {
      const parts = Object.entries(fields).map(([k, v]) => {
        const text = v && typeof v === 'object' ? (v.message || v.code || JSON.stringify(v)) : String(v);
        return k + ': ' + text;
      });
      if (parts.length) return msg + ' — ' + parts.join('; ');
    }
    return msg;
  }
  if (Array.isArray(d)) return d.map(x => x.msg || JSON.stringify(x)).join('; ');
  return String(d);
}

function toLocalInput(iso) {
  if (!iso) return '';
  const d = new Date(String(iso).replace(' ', 'T'));
  return isNaN(d) ? '' : d.toISOString().slice(0, 16);
}

function fromLocalInput(value) {
  if (!value) return '';
  const d = new Date(value);
  return isNaN(d) ? '' : d.toISOString();
}

function showError(msg) {
  const box = $('#post-error');
  if (!box) return;
  $('#post-error-text').textContent = msg;
  box.classList.remove('hidden');
  box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function clearError() {
  $('#post-error')?.classList.add('hidden');
}

// ── list ─────────────────────────────────────────────────────────────

async function load() {
  const qs = P.status === 'all' ? '' : ('?status=' + encodeURIComponent(P.status));
  try {
    const data = await api.get('/api/posts/manage' + qs);
    P.posts = data.items || [];
  } catch (e) {
    P.posts = [];
    toast.error('Failed to load posts', errorText(e));
  }
  render();
}

function render() {
  const tbody = $('#posts-body');
  if (!tbody) return;
  if (!P.posts.length) {
    tbody.innerHTML = `<tr><td colspan="6"><div class="empty"><i class="fas fa-newspaper"></i>${
      P.status === 'all' ? 'No posts yet — write your first one.' : 'No ' + P.status + ' posts.'}</div></td></tr>`;
    return;
  }
  tbody.innerHTML = P.posts.map(p => {
    const badge = p.status === 'published'
      ? '<span class="badge badge-success">published</span>'
      : '<span class="badge badge-muted">draft</span>';
    return `<tr>
      <td class="title-cell">${esc(p.title || '(untitled)')}<span class="sub">/api/posts/${esc(p.slug || '')}</span></td>
      <td>${badge}</td>
      <td>${esc(p.author || '—')}</td>
      <td>${p.published_at ? esc(fmtDate(p.published_at)) : '—'}</td>
      <td>${esc(fmtDate(p.updated))}</td>
      <td class="right"><span class="actions">
        <button class="btn-link" type="button" data-edit="${esc(p.id)}">Edit</button>
        <button class="btn-link danger" type="button" data-del="${esc(p.id)}" data-title="${esc(p.title || p.slug || '')}">Delete</button>
      </span></td>
    </tr>`;
  }).join('');
}

// ── editor ───────────────────────────────────────────────────────────

function showList() {
  $('#posts-list-wrap')?.classList.remove('hidden');
  $('#post-editor')?.classList.add('hidden');
  P.editingId = null;
}

function showEditor() {
  $('#posts-list-wrap')?.classList.add('hidden');
  $('#post-editor')?.classList.remove('hidden');
  $('#post-editor')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function fillEditor(post) {
  const p = post || {};
  $('#post-editor-title').textContent = post ? 'Edit post' : 'New post';
  $('#post-title').value = p.title || '';
  $('#post-slug').value = p.slug || '';
  $('#post-excerpt').value = p.excerpt || '';
  $('#post-cover').value = p.cover || '';
  $('#post-author').value = p.author || (post ? '' : currentUser());
  $('#post-tags').value = Array.isArray(p.tags) ? p.tags.join(', ') : '';
  $('#post-status').value = p.status === 'published' ? 'published' : 'draft';
  $('#post-published').value = toLocalInput(p.published_at || '');
  $('#post-body').value = p.body || '';
  P.slugTouched = !!post;
  clearError();
  refreshPreview();
}

async function openEditor(id) {
  if (!id) {
    P.editingId = null;
    fillEditor(null);
    showEditor();
    $('#post-title')?.focus();
    return;
  }
  try {
    const post = await api.get('/api/posts/manage/' + encodeURIComponent(id));
    P.editingId = id;
    fillEditor(post);
    showEditor();
  } catch (e) {
    toast.error('Could not open post', errorText(e));
  }
}

function collectPayload(forcePublish = false) {
  const title = ($('#post-title').value || '').trim();
  if (!title) throw new Error('Title is required.');
  let slug = ($('#post-slug').value || '').trim();
  if (!slug) slug = slugify(title);
  if (!/^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/.test(slug)) {
    throw new Error('Slug must be lowercase letters, digits and dashes.');
  }
  const status = forcePublish ? 'published' : ($('#post-status').value || 'draft');
  let publishedAt = fromLocalInput($('#post-published').value);
  if (status === 'published' && !publishedAt) publishedAt = new Date().toISOString();

  return {
    title,
    slug,
    excerpt: ($('#post-excerpt').value || '').trim(),
    cover: ($('#post-cover').value || '').trim(),
    author: ($('#post-author').value || '').trim(),
    tags: ($('#post-tags').value || '').split(',').map(s => s.trim()).filter(Boolean),
    status,
    published_at: publishedAt,
    body: $('#post-body').value,
  };
}

async function save(publishNow = false) {
  clearError();
  let payload;
  try {
    payload = collectPayload(publishNow);
  } catch (e) {
    showError(e.message || String(e));
    return;
  }
  const btns = [$('#post-save'), $('#post-publish')];
  btns.forEach(b => { if (b) b.disabled = true; });
  try {
    if (P.editingId) {
      await api.patch('/api/posts/manage/' + encodeURIComponent(P.editingId), payload);
      toast.success(payload.status === 'published' ? 'Post published' : 'Post saved', payload.title);
    } else {
      const created = await api.post('/api/posts/manage', payload);
      P.editingId = created.id;
      toast.success(payload.status === 'published' ? 'Post published' : 'Draft saved', payload.title);
    }
    showList();
    await load();
  } catch (e) {
    showError(errorText(e));
  } finally {
    btns.forEach(b => { if (b) b.disabled = false; });
  }
}

async function deletePost(post) {
  const label = post.title || post.slug || post.id;
  const ok = await confirmDialog({
    title: 'Delete post?',
    message: `"${label}" will be permanently deleted from PocketBase.`,
    danger: true,
    okText: 'Delete',
  });
  if (!ok) return;
  try {
    await api.del('/api/posts/manage/' + encodeURIComponent(post.id));
    toast.success('Post deleted');
    if (P.editingId === post.id) showList();
    await load();
  } catch (e) {
    toast.error('Delete failed', errorText(e));
  }
}

// ── markdown preview + toolbar ───────────────────────────────────────

let previewSeq = 0;

async function refreshPreview() {
  const textarea = $('#post-body');
  const preview = $('#post-preview');
  if (!textarea || !preview) return;
  const markdown = textarea.value;
  if (!markdown.trim()) {
    preview.innerHTML = '<p class="hint">Preview appears here.</p>';
    return;
  }
  const seq = ++previewSeq;
  try {
    const res = await api.post('/api/markdown/preview', { markdown });
    if (seq !== previewSeq) return;
    preview.innerHTML = res.html || '<p class="hint">Nothing to preview.</p>';
  } catch (e) {
    if (seq !== previewSeq) return;
    preview.innerHTML = '<p class="hint">Preview unavailable.</p>';
  }
}

const debouncedPreview = debounce(refreshPreview, 300);

function surroundSelection(before, after, placeholder = 'text') {
  const ta = $('#post-body');
  if (!ta) return;
  const start = ta.selectionStart, end = ta.selectionEnd;
  const selected = ta.value.slice(start, end) || placeholder;
  ta.value = ta.value.slice(0, start) + before + selected + after + ta.value.slice(end);
  ta.focus();
  ta.selectionStart = start + before.length;
  ta.selectionEnd = start + before.length + selected.length;
  debouncedPreview();
}

function prefixLines(prefix) {
  const ta = $('#post-body');
  if (!ta) return;
  const start = ta.selectionStart, end = ta.selectionEnd;
  const value = ta.value;
  const lineStart = value.lastIndexOf('\n', start - 1) + 1;
  let lineEnd = value.indexOf('\n', end);
  if (lineEnd === -1) lineEnd = value.length;
  const block = value.slice(lineStart, lineEnd);
  const prefixed = block.split('\n').map(line => prefix + line).join('\n');
  ta.value = value.slice(0, lineStart) + prefixed + value.slice(lineEnd);
  ta.focus();
  ta.selectionStart = lineStart;
  ta.selectionEnd = lineStart + prefixed.length;
  debouncedPreview();
}

function applyMarkdownAction(action) {
  switch (action) {
    case 'h2': prefixLines('## '); break;
    case 'h3': prefixLines('### '); break;
    case 'bold': surroundSelection('**', '**', 'bold text'); break;
    case 'italic': surroundSelection('*', '*', 'italic text'); break;
    case 'link': surroundSelection('[', '](https://)', 'link text'); break;
    case 'ul': prefixLines('- '); break;
    case 'code': surroundSelection('\n```\n', '\n```\n', 'code'); break;
  }
}

// ── init ─────────────────────────────────────────────────────────────

export async function init(root) {
  $('#posts-refresh')?.addEventListener('click', () => load());
  $('#posts-new')?.addEventListener('click', () => openEditor(null));
  $('#post-cancel')?.addEventListener('click', showList);
  $('#post-save')?.addEventListener('click', () => save(false));
  $('#post-publish')?.addEventListener('click', () => save(true));

  $$('#posts-tabs [data-status]', root).forEach(tab => tab.addEventListener('click', () => {
    if (P.status === tab.dataset.status) return;
    P.status = tab.dataset.status;
    $$('#posts-tabs [data-status]', root).forEach(t => t.classList.toggle('active', t === tab));
    load();
  }));

  on(root, '[data-edit]', 'click', (e, btn) => openEditor(btn.dataset.edit));
  on(root, '[data-del]', 'click', (e, btn) => {
    const post = P.posts.find(p => p.id === btn.dataset.del);
    if (post) deletePost(post);
  });

  on($('#post-editor') || root, '[data-md]', 'click', (e, btn) => applyMarkdownAction(btn.dataset.md));

  $('#post-body')?.addEventListener('input', debouncedPreview);
  $('#post-title')?.addEventListener('input', e => {
    if (P.editingId || P.slugTouched) return;
    $('#post-slug').value = slugify(e.target.value);
  });
  $('#post-slug')?.addEventListener('input', () => { P.slugTouched = true; });
  $('#post-status')?.addEventListener('change', e => {
    if (e.target.value === 'published' && !$('#post-published').value) {
      $('#post-published').value = new Date().toISOString().slice(0, 16);
    }
    if (e.target.value === 'draft') $('#post-published').value = '';
  });

  await load();
}
