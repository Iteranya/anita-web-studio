// js/structure.js — Structure view: groups by main:* label, label toggles, drag between groups.
import { $, api, esc, toast, publicUrl, typeBadge, on } from '../core.js';

const S = {
  pages: [],
  tree: {},
  openGroups: new Set(['uncategorized']),
  creating: false,
  drag: null,
};

function slugify(text) {
  return String(text || '').toLowerCase().trim()
    .replace(/[^\w\s-]/g, '').replace(/\s+/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '');
}

function findPage(slug) {
  return S.pages.find(p => p.slug === slug) || null;
}

function buildTree() {
  const tree = { uncategorized: [] };
  // Preserve empty user-created groups between reloads.
  for (const key of Object.keys(S.tree)) {
    if (key !== 'uncategorized' && S.tree[key].length === 0) tree[key] = [];
  }
  S.pages.forEach(page => {
    const mainLabel = (page.labels || []).find(l => l.startsWith('main:'));
    const group = mainLabel ? mainLabel.split(':')[1] : 'uncategorized';
    if (!tree[group]) tree[group] = [];
    tree[group].push(page);
  });

  const keys = Object.keys(tree).sort((a, b) => {
    if (a === 'uncategorized') return 1;
    if (b === 'uncategorized') return -1;
    return a.localeCompare(b);
  });
  const sorted = {};
  keys.forEach(k => {
    sorted[k] = tree[k];
    if (tree[k].length) S.openGroups.add(k);
  });
  S.tree = sorted;
}

function switchHtml(slug, label, text, cls, active) {
  return `<div class="toggle ${active ? 'on' : ''}" title="${text}">
    <button class="switch ${active ? 'on ' + cls : ''}" type="button" data-action="toggle"
            data-slug="${esc(slug)}" data-label="${label}"
            aria-pressed="${active}" aria-label="${text}"></button>
    <span>${text}</span>
  </div>`;
}

function render() {
  const container = $('#sm-tree');
  if (!container) return;

  let html = '';
  for (const [group, pages] of Object.entries(S.tree)) {
    const open = S.openGroups.has(group);
    html += `<section class="group">
      <button class="group-head" type="button" data-action="toggle-group" data-group="${esc(group)}">
        <span class="group-name">
          <i class="fas fa-${open ? 'folder-open' : 'folder'}"></i>
          <span>${esc(group)}</span>
          <span class="group-count">(${pages.length})</span>
        </span>
        <i class="fas fa-chevron-${open ? 'down' : 'right'}" style="color:var(--slate-400);font-size:0.75rem"></i>
      </button>`;

    if (open) {
      html += `<div class="group-body" data-drop="${esc(group)}">`;
      if (!pages.length) {
        html += `<div class="group-empty">Drop a page here</div>`;
      } else {
        html += pages.map(p => {
          const labels = p.labels || [];
          return `<div class="srow" draggable="true" data-slug="${esc(p.slug)}" data-group="${esc(group)}">
            <i class="fas fa-grip-vertical srow-handle"></i>
            <div class="srow-main">
              <div class="srow-title">${esc(p.title || '(untitled)')}</div>
              <div class="srow-url">${esc(publicUrl(p))}</div>
            </div>
            <div class="srow-toggles">
              ${switchHtml(p.slug, 'any:read', 'Public', 'public', labels.includes('any:read'))}
              ${switchHtml(p.slug, 'sys:home', 'Home', 'home', labels.includes('sys:home'))}
              ${switchHtml(p.slug, 'sys:head', 'Head', 'head', labels.includes('sys:head'))}
            </div>
            ${typeBadge(p.type)}
          </div>`;
        }).join('');
      }
      html += `</div>`;
    }
    html += `</section>`;
  }

  html += S.creating
    ? `<div class="new-group-row">
         <i class="fas fa-folder-plus" style="color:var(--amber)"></i>
         <input id="sm-new-group" class="input" type="text" placeholder="New group name…" autocomplete="off">
         <button class="btn btn-primary btn-sm" type="button" data-action="confirm-group">Save</button>
         <button class="btn btn-sm" type="button" data-action="cancel-group">Cancel</button>
       </div>`
    : `<button class="new-group-btn" type="button" data-action="new-group"><i class="fas fa-plus"></i> New group</button>`;

  container.innerHTML = html;
}

async function load() {
  try {
    const pages = await api.get('/api/pages/list');
    S.pages = Array.isArray(pages) ? pages : [];
    buildTree();
  } catch (e) {
    S.pages = [];
    S.tree = {};
    toast.error('Failed to load pages', e.message);
  }
  render();
}

async function savePage(page) {
  await api.put('/api/pages/' + encodeURIComponent(page.slug), page);
}

async function toggleLabel(slug, label) {
  const page = findPage(slug);
  if (!page) return;
  const labels = page.labels || [];
  page.labels = labels.includes(label) ? labels.filter(l => l !== label) : [...labels, label];
  render(); // optimistic
  try {
    await savePage(page);
    toast.success('Labels updated');
  } catch (e) {
    toast.error('Could not update labels', e.message);
    await load();
  }
}

async function movePage(slug, targetGroup) {
  const page = findPage(slug);
  if (!page) return;
  const labels = (page.labels || []).filter(l => !l.startsWith('main:'));
  if (targetGroup !== 'uncategorized') labels.push('main:' + targetGroup);
  page.labels = labels;
  render(); // optimistic
  try {
    await savePage(page);
    toast.success('Moved to ' + targetGroup);
  } catch (e) {
    toast.error('Could not move page', e.message);
    await load();
  }
}

export async function init(root) {
  const container = $('#sm-tree');
  if (!container) return;

  on(container, '[data-action]', 'click', async (e, btn) => {
    const action = btn.dataset.action;
    if (action === 'toggle-group') {
      const group = btn.dataset.group;
      if (S.openGroups.has(group)) S.openGroups.delete(group); else S.openGroups.add(group);
      render();
    } else if (action === 'toggle') {
      e.preventDefault();
      await toggleLabel(btn.dataset.slug, btn.dataset.label);
    } else if (action === 'new-group') {
      S.creating = true;
      render();
      $('#sm-new-group')?.focus();
    } else if (action === 'cancel-group') {
      S.creating = false;
      render();
    } else if (action === 'confirm-group') {
      const name = slugify($('#sm-new-group')?.value || '');
      S.creating = false;
      if (name && !Object.prototype.hasOwnProperty.call(S.tree, name)) {
        S.tree[name] = [];
        S.openGroups.add(name);
      }
      render();
    }
  });

  container.addEventListener('keydown', e => {
    if (e.target.id !== 'sm-new-group') return;
    if (e.key === 'Enter') { e.preventDefault(); container.querySelector('[data-action="confirm-group"]')?.click(); }
    if (e.key === 'Escape') { S.creating = false; render(); }
  });

  // Drag & drop rows between groups.
  container.addEventListener('dragstart', e => {
    const row = e.target.closest('.srow');
    if (!row) return;
    S.drag = { slug: row.dataset.slug, group: row.dataset.group };
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', S.drag.slug);
  });

  container.addEventListener('dragend', () => {
    S.drag = null;
    container.querySelectorAll('.drop-over').forEach(el => el.classList.remove('drop-over'));
  });

  container.addEventListener('dragover', e => {
    const body = e.target.closest('.group-body');
    if (!body || !S.drag) return;
    e.preventDefault();
    body.classList.add('drop-over');
  });

  container.addEventListener('dragleave', e => {
    const body = e.target.closest('.group-body');
    if (body && !body.contains(e.relatedTarget)) body.classList.remove('drop-over');
  });

  container.addEventListener('drop', async e => {
    const body = e.target.closest('.group-body');
    if (!body) return;
    e.preventDefault();
    body.classList.remove('drop-over');
    if (!S.drag) return;
    const { slug, group } = S.drag;
    S.drag = null;
    const targetGroup = body.dataset.drop;
    if (group === targetGroup) return;
    await movePage(slug, targetGroup);
  });

  await load();
}
