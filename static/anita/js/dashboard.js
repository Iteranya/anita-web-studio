// js/dashboard.js — Dashboard view: pages, PocketBase, media, recent pages.
// Every card loads and degrades independently (a 403 shows "No access", not a toast).
import { $, api, esc, fmtDate, publicUrl, typeBadge } from '../core.js';

function noAccess(cardId, message) {
  const el = $(cardId);
  if (el) el.innerHTML = `<div class="empty"><i class="fas fa-lock"></i>${esc(message)}</div>`;
}

function renderPages(pages) {
  const body = $('#dash-pages-body');
  const counts = { html: 0, css: 0, js: 0 };
  pages.forEach(p => { counts[p.type || 'html'] = (counts[p.type || 'html'] || 0) + 1; });

  body.innerHTML =
    `<div class="stat-row">` +
      `<div class="stat"><span class="stat-num">${pages.length}</span><span class="stat-label">Total pages</span></div>` +
    `</div>` +
    `<div class="stat-chips">` +
      `<span class="badge badge-html">html · ${counts.html}</span>` +
      `<span class="badge badge-css">css · ${counts.css}</span>` +
      `<span class="badge badge-js">js · ${counts.js}</span>` +
    `</div>`;
}

function renderRecent(pages) {
  const body = $('#dash-recent-body');
  if (!pages.length) {
    body.innerHTML = '<div class="empty"><i class="fas fa-file"></i>No pages yet — create your first one.</div>';
    return;
  }
  const recent = [...pages]
    .sort((a, b) => String(b.updated || '').localeCompare(String(a.updated || '')))
    .slice(0, 5);

  body.innerHTML =
    `<div class="table-wrap" style="border:0;box-shadow:none">` +
    `<table class="table"><thead><tr><th>Page</th><th>Type</th><th>Updated</th><th class="right">Actions</th></tr></thead><tbody>` +
    recent.map(p =>
      `<tr>` +
        `<td class="title-cell">${esc(p.title || '(untitled)')}<span class="sub">${esc(publicUrl(p))}</span></td>` +
        `<td>${typeBadge(p.type)}</td>` +
        `<td>${esc(fmtDate(p.updated))}</td>` +
        `<td class="right"><span class="actions"><a class="btn-link" href="/anita/editor/${encodeURIComponent(p.slug)}">Edit</a></span></td>` +
      `</tr>`
    ).join('') +
    `</tbody></table></div>`;
}

function renderMedia(files) {
  const body = $('#dash-media-body');
  if (!files.length) {
    body.innerHTML = '<div class="empty"><i class="fas fa-images"></i>No media uploaded yet.</div>';
    return;
  }
  const recent = files.slice(0, 4);
  const thumbs = recent.map(f => {
    const isImg = /\.(jpe?g|png|gif|webp|svg|avif|bmp)$/i.test(f.filename || '');
    return isImg
      ? `<div class="mini-thumb" title="${esc(f.friendly_name || f.filename)}"><img src="${esc(f.url)}" alt="${esc(f.friendly_name || f.filename)}" loading="lazy"></div>`
      : `<div class="mini-thumb" title="${esc(f.friendly_name || f.filename)}"><i class="fas fa-file"></i></div>`;
  }).join('');

  body.innerHTML =
    `<div class="stat-row"><div class="stat"><span class="stat-num">${files.length}</span><span class="stat-label">Files</span></div></div>` +
    `<div class="mini-thumbs">${thumbs}</div>`;
}

function renderPb(s) {
  const body = $('#dash-pb-body');
  let dot = 'err', label = 'Not running';
  if (s.reachable) { dot = 'ok'; label = 'Connected'; }
  else if (s.binary_present === false) { dot = 'warn'; label = 'Binary not installed'; }
  else if (s.running) { dot = 'warn'; label = 'Running (not responding)'; }
  else if (s.mode === 'external') { dot = 'warn'; label = 'External — unreachable'; }

  const open = s.url ? `<a class="btn-link" href="${esc(String(s.url).replace(/\/$/, ''))}/_/" target="_blank" rel="noopener">Open dashboard ↗</a>` : '';
  const err = s.error ? `<div class="alert alert-warn" style="margin-top:0.7rem"><i class="fas fa-exclamation-triangle"></i><span>${esc(s.error)}</span></div>` : '';

  body.innerHTML =
    `<div class="pb-status-line"><span class="status-dot ${dot}"></span>${esc(label)}</div>` +
    `<dl class="kv" style="margin-top:0.8rem">` +
      `<dt>Mode</dt><dd>${esc(s.mode || 'managed')}</dd>` +
      `<dt>Version</dt><dd>${esc(s.version ? 'v' + s.version : '—')}</dd>` +
      `<dt>URL</dt><dd>${esc(s.url || '—')}</dd>` +
    `</dl>` +
    `<div style="margin-top:0.7rem">${open}</div>` +
    err;
}

export async function init() {
  const [pagesRes, mediaRes, pbRes] = await Promise.allSettled([
    api.get('/api/pages/list'),
    api.get('/api/media/'),
    api.get('/api/pb/status'),
  ]);

  if (pagesRes.status === 'fulfilled') {
    const pages = Array.isArray(pagesRes.value) ? pagesRes.value : [];
    renderPages(pages);
    renderRecent(pages);
  } else {
    noAccess('#dash-pages-body', 'No access to pages.');
    noAccess('#dash-recent-body', 'No access to pages.');
  }

  if (mediaRes.status === 'fulfilled') {
    const files = Array.isArray(mediaRes.value) ? mediaRes.value : (mediaRes.value?.files || []);
    renderMedia(files);
  } else {
    noAccess('#dash-media-body', 'No access to media.');
  }

  if (pbRes.status === 'fulfilled') {
    renderPb(pbRes.value || {});
  } else {
    noAccess('#dash-pb-body', 'PocketBase status unavailable (needs pb:access).');
  }
}
