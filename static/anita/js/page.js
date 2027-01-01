// js/page.js — Pages view: list, filter, search, create, delete.
import { $, $$, api, esc, toast, modal, confirmDialog, debounce, fmtDate, publicUrl, typeBadge, on } from '../core.js';

const state = { filter: 'all', search: '', pages: [] };

function slugify(text) {
  return String(text || '').toLowerCase().trim()
    .replace(/[^\w\s-]/g, '').replace(/\s+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '');
}

async function load() {
  const url = state.filter === 'all' ? '/api/pages/list' : '/api/pages/list/' + state.filter;
  try {
    const pages = await api.get(url);
    state.pages = Array.isArray(pages) ? pages : [];
  } catch (e) {
    state.pages = [];
    toast.error('Failed to load pages', e.message);
  }
  render();
}

function render() {
  const tbody = $('#pg-body');
  if (!tbody) return;

  const q = state.search.toLowerCase();
  const rows = state.pages.filter(p =>
    !q || (p.title || '').toLowerCase().includes(q) || (p.slug || '').toLowerCase().includes(q));

  if (!rows.length) {
    tbody.innerHTML =
      `<tr><td colspan="5"><div class="empty"><i class="fas fa-file"></i>` +
      (state.search ? 'No pages match your search.' : 'No pages yet — create your first one.') +
      `</div></td></tr>`;
    return;
  }

  tbody.innerHTML = rows.map(p => `
    <tr>
      <td class="title-cell">${esc(p.title || '(untitled)')}<span class="sub">${esc(publicUrl(p))}</span></td>
      <td>${typeBadge(p.type)}</td>
      <td>${esc(p.author || '—')}</td>
      <td>${esc(fmtDate(p.updated))}</td>
      <td class="right"><span class="actions">
        <a class="btn-link" href="/anita/editor/${encodeURIComponent(p.slug)}">Edit</a>
        <button class="btn-link danger" type="button" data-del="${esc(p.slug)}" data-title="${esc(p.title || p.slug)}">Delete</button>
      </span></td>
    </tr>`).join('');
}

export async function init(root) {
  $$('[data-filter]', root).forEach(tab => tab.addEventListener('click', () => {
    if (state.filter === tab.dataset.filter) return;
    state.filter = tab.dataset.filter;
    $$('[data-filter]', root).forEach(t => t.classList.toggle('active', t === tab));
    load();
  }));

  $('#pg-search')?.addEventListener('input', debounce(e => {
    state.search = e.target.value.trim();
    render();
  }, 150));

  $('#pg-new')?.addEventListener('click', () => {
    $('#pg-form')?.reset();
    modal.open('pg-modal');
    $('#pg-title')?.focus();
  });

  $$('[data-close]', root).forEach(b => b.addEventListener('click', () => modal.close(b.dataset.close)));

  $('#pg-form')?.addEventListener('submit', async e => {
    e.preventDefault();
    const title = $('#pg-title').value.trim();
    if (!title) return;
    const slug = $('#pg-slug').value.trim() || slugify(title);
    const type = $('#pg-type').value;
    const btn = $('#pg-create-btn');

    btn.disabled = true;
    try {
      await api.post('/api/pages/', { title, slug, type });
      modal.close('pg-modal');
      toast.success('Page created', publicUrl({ slug, type }));
      window.location.href = '/anita/editor/' + encodeURIComponent(slug);
    } catch (err) {
      toast.error('Could not create page', err.message);
      btn.disabled = false;
    }
  });

  on(root, '[data-del]', 'click', async (e, btn) => {
    const slug = btn.dataset.del;
    const ok = await confirmDialog({
      title: 'Delete page?',
      message: `"${btn.dataset.title}" will be permanently deleted.`,
      danger: true,
      okText: 'Delete',
    });
    if (!ok) return;
    try {
      await api.del('/api/pages/' + encodeURIComponent(slug));
      toast.success('Page deleted');
      await load();
    } catch (err) {
      toast.error('Delete failed', err.message);
    }
  });

  await load();
}
