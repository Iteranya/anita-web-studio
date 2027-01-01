// js/media.js — Media view: grid, upload, details, delete.
import { $, $$, api, esc, toast, modal, confirmDialog, debounce, on } from '../core.js';

const ICONS = {
  jpg: 'fa-image', jpeg: 'fa-image', png: 'fa-image', gif: 'fa-image', webp: 'fa-image',
  svg: 'fa-image', avif: 'fa-image', bmp: 'fa-image', mp4: 'fa-video', webm: 'fa-video',
  mov: 'fa-video', avi: 'fa-video', mkv: 'fa-video', mp3: 'fa-music', wav: 'fa-music',
  ogg: 'fa-music', flac: 'fa-music', aac: 'fa-music', pdf: 'fa-file-pdf',
  doc: 'fa-file-word', docx: 'fa-file-word', xls: 'fa-file-excel', xlsx: 'fa-file-excel',
  ppt: 'fa-file-powerpoint', pptx: 'fa-file-powerpoint', zip: 'fa-file-archive',
  rar: 'fa-file-archive', '7z': 'fa-file-archive', tar: 'fa-file-archive', gz: 'fa-file-archive',
  txt: 'fa-file-alt', csv: 'fa-file-csv',
};
const IMG = new Set(['jpg', 'jpeg', 'png', 'gif', 'webp', 'svg', 'avif', 'bmp']);
const VID = new Set(['mp4', 'webm', 'mov', 'avi', 'mkv']);
const AUD = new Set(['mp3', 'wav', 'ogg', 'flac', 'aac']);

const M = { files: [], tab: 'all', search: '', page: 1, perPage: 24, target: null, picked: [] };

function ext(filename) {
  if (!filename) return 'file';
  const p = String(filename).split('.');
  return p.length > 1 ? p.pop().toLowerCase() : 'file';
}
const icon = f => ICONS[ext(f)] || 'fa-file';
const isImg = f => IMG.has(ext(f));
const sizeStr = n => !n ? '?' : (n < 1048576 ? (n / 1024).toFixed(1) + ' KB' : (n / 1048576).toFixed(1) + ' MB');

function category(f) {
  const e = ext(f);
  if (IMG.has(e)) return 'images';
  if (VID.has(e)) return 'video';
  if (AUD.has(e)) return 'audio';
  return 'document';
}

function visibleFiles() {
  const q = M.search.toLowerCase();
  return M.files.filter(f => {
    if (M.tab !== 'all' && category(f.filename) !== M.tab) return false;
    if (!q) return true;
    return [f.display, f.filename, f.description].some(s => String(s || '').toLowerCase().includes(q));
  });
}

function render() {
  const grid = $('#mm-grid');
  const pager = $('#mm-pagination');
  if (!grid) return;

  const all = visibleFiles();
  const totalPages = Math.max(1, Math.ceil(all.length / M.perPage));
  if (M.page > totalPages) M.page = totalPages;
  const start = (M.page - 1) * M.perPage;
  const rows = all.slice(start, start + M.perPage);

  if (!rows.length) {
    grid.innerHTML = `<div class="empty" style="grid-column:1/-1"><i class="fas fa-folder-open"></i>${M.files.length ? 'No media matches.' : 'No media yet — upload your first file.'}</div>`;
  } else {
    grid.innerHTML = rows.map(f => `
      <div class="media-card" data-file="${esc(f.id)}" tabindex="0" role="button">
        ${isImg(f.filename)
          ? `<img class="media-thumb" src="${esc(f.url)}" alt="${esc(f.display)}" loading="lazy">`
          : `<div class="media-thumb-icon"><i class="fas ${icon(f.filename)}"></i></div>`}
        <div class="media-meta">
          <p class="media-name" title="${esc(f.display)}">${esc(f.display)}</p>
          <p class="media-sub">${esc(f.format || '?')} · ${esc(sizeStr(f.size))}</p>
        </div>
      </div>`).join('');
  }

  if (pager) {
    if (totalPages <= 1) { pager.innerHTML = ''; return; }
    let h = '';
    for (let p = 1; p <= totalPages; p++) {
      h += `<button class="tab ${p === M.page ? 'active' : ''}" type="button" data-page="${p}">${p}</button>`;
    }
    pager.innerHTML = h;
    $$('[data-page]', pager).forEach(b => b.addEventListener('click', () => { M.page = +b.dataset.page; render(); }));
  }
}

async function load() {
  try {
    const data = await api.get('/api/media/');
    const items = Array.isArray(data) ? data : (data?.files || data?.items || []);
    M.files = items.map(item => {
      const display = item.friendly_name || item.original_name || String(item.filename || '').split('.')[0] || '?';
      return {
        id: item.id,
        filename: item.filename || '',
        original_name: item.original_name || '',
        friendly_name: item.friendly_name || '',
        description: item.description || '',
        format: item.format || ext(item.filename),
        size: Number(item.size) || 0,
        url: item.url || `/media/${item.filename}`,
        display,
      };
    });
  } catch (e) {
    M.files = [];
    toast.error('Failed to load media', e.message);
  }
  render();
}

// ── upload ──

function openUpload() {
  M.picked = [];
  $('#mm-upload-form')?.reset?.();
  ['#mm-upload-title', '#mm-upload-desc'].forEach(s => { const el = $(s); if (el) el.value = ''; });
  const input = $('#mm-files');
  if (input) input.value = '';
  const picked = $('#mm-picked');
  if (picked) picked.textContent = 'Click to choose files (images are optimized automatically)';
  modal.open('mm-upload-modal');
}

function onPicked() {
  const files = Array.from($('#mm-files')?.files || []);
  M.picked = files;
  const picked = $('#mm-picked');
  if (picked) picked.textContent = files.length
    ? files.map(f => f.name).join(', ')
    : 'Click to choose files (images are optimized automatically)';
}

async function doUpload() {
  const files = M.picked.length ? M.picked : Array.from($('#mm-files')?.files || []);
  const btn = $('#mm-do-upload');
  if (!files.length) return toast.error('No files selected', 'Choose at least one file first.');

  btn.disabled = true;
  btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Uploading…';
  try {
    const fd = new FormData();
    files.forEach(f => fd.append('files', f));
    const result = await api.upload('/api/media/', fd);
    const reports = result?.files || [];
    const title = $('#mm-upload-title').value.trim();
    const desc = $('#mm-upload-desc').value.trim();

    let ok = 0, fail = 0;
    const firstError = [];
    for (const rep of reports) {
      if (rep.error) { fail++; firstError.push(rep.error); continue; }
      ok++;
      if (rep.record_id && (title || desc)) {
        const body = {};
        if (title) body.friendly_name = title;
        if (desc) body.description = desc;
        try { await api.patch('/api/media/' + encodeURIComponent(rep.record_id), body); } catch { /* metadata is best-effort */ }
      }
    }

    modal.close('mm-upload-modal');
    await load();
    if (fail) toast.error(`${ok} uploaded, ${fail} failed`, firstError[0] || '');
    else toast.success(`${ok} file${ok === 1 ? '' : 's'} uploaded`);
  } catch (e) {
    toast.error('Upload failed', e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Upload';
  }
}

// ── details ──

function openDetails(file) {
  M.target = file;
  $('#mm-detail-title').value = file.friendly_name || file.display || '';
  $('#mm-detail-desc').value = file.description || '';
  $('#mm-detail-filename').textContent = file.filename || '?';
  $('#mm-detail-size').textContent = sizeStr(file.size);
  $('#mm-detail-format').textContent = file.format || '?';

  const preview = $('#mm-detail-preview');
  if (preview) {
    if (isImg(file.filename)) { preview.src = file.url; preview.classList.remove('hidden'); }
    else { preview.classList.add('hidden'); preview.removeAttribute('src'); }
  }
  modal.open('mm-details-modal');
}

async function saveDetails() {
  if (!M.target?.id) return;
  try {
    await api.patch('/api/media/' + encodeURIComponent(M.target.id), {
      friendly_name: $('#mm-detail-title').value.trim(),
      description: $('#mm-detail-desc').value.trim(),
    });
    modal.close('mm-details-modal');
    toast.success('Metadata saved');
    await load();
  } catch (e) {
    toast.error('Could not save', e.message);
  }
}

async function deleteTarget() {
  if (!M.target) return;
  const name = M.target.display || M.target.filename;
  const ok = await confirmDialog({
    title: 'Delete media?',
    message: `"${name}" will be permanently deleted.`,
    danger: true,
    okText: 'Delete',
  });
  if (!ok) return;
  try {
    const id = M.target.id || M.target.filename;
    await api.del('/api/media/' + encodeURIComponent(id));
    modal.close('mm-details-modal');
    M.target = null;
    toast.success('File deleted');
    await load();
  } catch (e) {
    toast.error('Delete failed', e.message);
  }
}

async function copyLink() {
  if (!M.target?.url) return;
  try {
    await navigator.clipboard.writeText(M.target.url);
    toast.success('URL copied');
  } catch {
    toast.error('Could not copy', M.target.url);
  }
}

export async function init(root) {
  $$('[data-tab]', root).forEach(tab => tab.addEventListener('click', () => {
    M.tab = tab.dataset.tab;
    M.page = 1;
    $$('[data-tab]', root).forEach(t => t.classList.toggle('active', t === tab));
    render();
  }));

  $('#mm-search')?.addEventListener('input', debounce(e => {
    M.search = e.target.value.trim();
    M.page = 1;
    render();
  }, 150));

  $('#mm-upload-btn')?.addEventListener('click', openUpload);
  $('#mm-dropzone')?.addEventListener('click', () => $('#mm-files')?.click());
  $('#mm-files')?.addEventListener('change', onPicked);
  $('#mm-do-upload')?.addEventListener('click', doUpload);
  $('#mm-save-details')?.addEventListener('click', saveDetails);
  $('#mm-delete')?.addEventListener('click', deleteTarget);
  $('#mm-copy-link')?.addEventListener('click', copyLink);

  $$('[data-close]', root).forEach(b => b.addEventListener('click', () => modal.close(b.dataset.close)));

  on(root, '.media-card', 'click', (e, card) => {
    const file = M.files.find(f => f.id === card.dataset.file);
    if (file) openDetails(file);
  });
  on(root, '.media-card', 'keydown', (e, card) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    e.preventDefault();
    const file = M.files.find(f => f.id === card.dataset.file);
    if (file) openDetails(file);
  });

  // Drag & drop onto dropzone.
  const dz = $('#mm-dropzone');
  if (dz) {
    dz.addEventListener('dragover', e => e.preventDefault());
    dz.addEventListener('drop', e => {
      e.preventDefault();
      const files = Array.from(e.dataTransfer?.files || []);
      if (files.length) {
        M.picked = files;
        const picked = $('#mm-picked');
        if (picked) picked.textContent = files.map(f => f.name).join(', ');
      }
    });
  }

  await load();
}
