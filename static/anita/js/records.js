// js/records.js — Records browser: list/create/edit/delete rows in a PocketBase collection.
// Uses the existing data API under /api/pb/collections/{c}/records (pb:access).
import { $, $$, api, esc, toast, modal, confirmDialog, fmtDate, on } from '../core.js';

const R = {
  cols: [],
  col: '',          // selected collection name
  records: [],
  page: 1,
  perPage: 25,
  totalItems: 0,
  totalPages: 1,
  sort: '',
  filter: '',
  editing: null,    // record being edited, or null for a new record
  baseline: {},     // field name -> canonical value at modal open
};

const HIDDEN_FIELDS = new Set(['id', 'created', 'updated', 'password', 'tokenKey']);

// ── helpers ──────────────────────────────────────────────────────────

function colObj() {
  return R.cols.find(c => c.name === R.col) || null;
}

function isReadOnly() {
  return (colObj()?.type || 'base') === 'view';
}

function tableFields() {
  const fields = colObj()?.fields || [];
  return fields.filter(f => !f.system && !HIDDEN_FIELDS.has(f.name) && f.type !== 'autodate');
}

function formFields() {
  return tableFields().filter(f => f.type !== 'file');
}

function trunc(s, n) {
  s = String(s ?? '');
  return s.length > n ? s.slice(0, n - 1) + '…' : s;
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

function canonical(f, value) {
  if (f.type === 'date') {
    if (!value) return '';
    try { return new Date(value).toISOString().slice(0, 16); } catch { return String(value); }
  }
  return JSON.stringify(value ?? null);
}

// ── loading ──────────────────────────────────────────────────────────

async function loadCollections() {
  const sel = $('#rec-collection');
  try {
    const data = await api.get('/api/pb/collections');
    R.cols = (data.items || []).filter(c => c.name && !String(c.name).startsWith('_'));
  } catch (e) {
    R.cols = [];
    sel.innerHTML = '<option value="">—</option>';
    renderHead(0);
    showTableMessage('Failed to load collections — ' + errorText(e));
    return;
  }

  if (!R.cols.length) {
    sel.innerHTML = '<option value="">No collections</option>';
    $('#rec-collection-meta').textContent = '';
    renderHead(0);
    showTableMessage('No collections yet — create one in Collections.');
    renderPager();
    return;
  }

  sel.innerHTML = R.cols.map(c =>
    `<option value="${esc(c.name)}">${esc(c.name)} (${esc(c.type || 'base')})</option>`).join('');

  const wanted = new URLSearchParams(location.search).get('c');
  if (wanted && R.cols.some(c => c.name === wanted)) R.col = wanted;
  else if (!R.col || !R.cols.some(c => c.name === R.col)) R.col = R.cols[0].name;
  sel.value = R.col;
  updateCollectionMeta();
}

async function loadRecords() {
  if (!R.col) return;
  const qs = new URLSearchParams({ page: String(R.page), perPage: String(R.perPage) });
  if (R.sort) qs.set('sort', R.sort);
  if (R.filter) qs.set('filter', R.filter);

  try {
    const data = await api.get(`/api/pb/collections/${encodeURIComponent(R.col)}/records?${qs}`);
    R.records = data.items || [];
    R.totalItems = data.totalItems ?? R.records.length;
    R.totalPages = data.totalPages ?? 1;
    R.page = data.page ?? R.page;
    renderHead();
    renderRows();
    renderPager();
  } catch (e) {
    R.records = [];
    R.totalItems = 0;
    R.totalPages = 1;
    renderHead();
    showTableMessage('Could not load records — ' + errorText(e) + (R.filter ? ' · check the filter syntax (PocketBase filter expressions)' : ''));
    renderPager();
  }
}

function updateCollectionMeta() {
  const c = colObj();
  const meta = $('#rec-collection-meta');
  const newBtn = $('#rec-new');
  if (!c) {
    meta.textContent = '';
    newBtn.disabled = true;
    return;
  }
  const all = (c.fields || []).length;
  meta.textContent = `${c.type || 'base'} · id ${c.id || '?'} · ${all} field${all === 1 ? '' : 's'}${isReadOnly() ? ' · read-only' : ''}`;
  newBtn.disabled = isReadOnly();
  newBtn.title = isReadOnly() ? 'View collections are read-only' : '';
}

function renderTableMessage(msg) {
  const colspan = tableFields().length + 2;
  const body = $('#rec-body');
  if (body) body.innerHTML = `<tr><td colspan="${colspan}"><div class="empty"><i class="fas fa-table"></i>${esc(msg)}</div></td></tr>`;
}

function showTableMessage(msg) { renderTableMessage(msg); }

// ── table rendering ──────────────────────────────────────────────────

function arrow(name) {
  if (R.sort === name) return ' <span class="arrow">▲</span>';
  if (R.sort === '-' + name) return ' <span class="arrow">▼</span>';
  return '';
}

function renderHead() {
  const fields = tableFields();
  const ths = [`<th><button class="th-sort" type="button" data-sort="id">id${arrow('id')}</button></th>`]
    .concat(fields.map(f =>
      `<th><button class="th-sort" type="button" data-sort="${esc(f.name)}">${esc(f.name)}${arrow(f.name)}</button></th>`))
    .concat([`<th class="right">Actions</th>`]);
  $('#rec-head').innerHTML = '<tr>' + ths.join('') + '</tr>';
}

function cellHtml(f, v) {
  if (v === null || v === undefined || v === '') return '<span class="hint">—</span>';
  if (typeof v === 'boolean') return v ? '<span class="cell-bool-yes">✓</span>' : '<span class="cell-bool-no">✗</span>';
  if (Array.isArray(v)) {
    const text = v.map(x => (typeof x === 'object' ? JSON.stringify(x) : String(x))).join(', ');
    return `<span title="${esc(text)}">${esc(trunc(text, 60))}</span>`;
  }
  if (typeof v === 'object') {
    const text = JSON.stringify(v);
    return `<span class="cell-mono" title="${esc(text)}">${esc(trunc(text, 60))}</span>`;
  }
  if (f.type === 'date') return `<span title="${esc(v)}">${esc(fmtDate(v))}</span>`;
  return `<span title="${esc(String(v))}">${esc(trunc(String(v), 80))}</span>`;
}

function renderRows() {
  const fields = tableFields();
  const body = $('#rec-body');
  if (!body) return;
  if (!R.records.length) {
    renderTableMessage(R.filter ? 'No records match this filter.' : 'No records yet — click "New record" to add one.');
    return;
  }
  const ro = isReadOnly();
  body.innerHTML = R.records.map(rec => {
    const id = String(rec.id ?? '');
    const cells = fields.map(f => `<td>${cellHtml(f, rec[f.name])}</td>`).join('');
    const actions = [
      `<button class="btn-link muted" type="button" data-json="${esc(id)}">JSON</button>`,
      ro ? '' : `<button class="btn-link" type="button" data-edit="${esc(id)}">Edit</button>`,
      ro ? '' : `<button class="btn-link danger" type="button" data-del="${esc(id)}">Delete</button>`,
    ].join('');
    return `<tr>
      <td class="cell-mono" title="${esc(id)}">${esc(trunc(id, 12))}</td>
      ${cells}
      <td class="right"><span class="actions">${actions}</span></td>
    </tr>`;
  }).join('');
}

function renderPager() {
  const pager = $('#rec-pager');
  if (!pager) return;
  if (!R.col) { pager.innerHTML = ''; $('#rec-summary').textContent = ''; return; }
  $('#rec-summary').textContent =
    `${R.totalItems} record${R.totalItems === 1 ? '' : 's'}` +
    (R.filter ? ' (filtered)' : '') +
    ` · page ${R.page} of ${R.totalPages}`;
  if (R.totalPages <= 1) {
    pager.innerHTML = '';
    return;
  }
  pager.innerHTML =
    `<span class="hint">Page ${R.page} of ${R.totalPages}</span>` +
    `<span class="pager-btns">` +
      `<button class="btn btn-sm" type="button" data-page="${R.page - 1}" ${R.page <= 1 ? 'disabled' : ''}><i class="fas fa-chevron-left"></i> Prev</button>` +
      `<button class="btn btn-sm" type="button" data-page="${R.page + 1}" ${R.page >= R.totalPages ? 'disabled' : ''}>Next <i class="fas fa-chevron-right"></i></button>` +
    `</span>`;
}

// ── record modal ─────────────────────────────────────────────────────

function inputHtml(f, value) {
  const id = 'rf-' + f.name;
  const req = f.required ? ' *' : '';
  const hint = `<span class="hint">${esc(f.type)}${f.required ? ' · required' : ''}</span>`;
  const label = `<label for="${id}">${esc(f.name)} ${hint}</label>`;

  if (f.type === 'bool') {
    return `<div class="field"><label class="check"><input type="checkbox" id="${id}" data-rf="${esc(f.name)}" data-rtype="bool" ${value === true ? 'checked' : ''}> ${esc(f.name)} ${hint}</label></div>`;
  }
  if (f.type === 'select') {
    const multi = (f.maxSelect || 1) > 1;
    const vals = f.values || [];
    const cur = multi ? (Array.isArray(value) ? value : [value].filter(v => v != null && v !== '')) : [value];
    const opts = (multi ? '' : '<option value=""></option>') +
      vals.map(v => `<option value="${esc(v)}" ${cur.includes(v) ? 'selected' : ''}>${esc(v)}</option>`).join('');
    const size = multi ? `multiple size="${Math.min(Math.max(vals.length, 2), 6)}"` : '';
    return `<div class="field">${label}<select id="${id}" class="select" data-rf="${esc(f.name)}" data-rtype="select" ${size}>${opts}</select>${multi ? '<p class="hint">Hold Ctrl/Cmd to select multiple</p>' : ''}</div>`;
  }
  if (f.type === 'number') {
    return `<div class="field">${label}<input id="${id}" class="input" type="number" step="${f.onlyInt ? '1' : 'any'}" data-rf="${esc(f.name)}" data-rtype="number" value="${esc(value ?? '')}"></div>`;
  }
  if (f.type === 'date') {
    let v = '';
    if (value) {
      const d = new Date(value);
      if (!isNaN(d)) v = d.toISOString().slice(0, 16);
    }
    return `<div class="field">${label}<input id="${id}" class="input" type="datetime-local" data-rf="${esc(f.name)}" data-rtype="date" value="${esc(v)}"></div>`;
  }
  if (f.type === 'json') {
    const v = value === undefined || value === null ? '' : JSON.stringify(value, null, 2);
    return `<div class="field">${label}<textarea id="${id}" class="textarea" rows="3" data-rf="${esc(f.name)}" data-rtype="json" placeholder='{"key": "value"}'>${esc(v)}</textarea></div>`;
  }
  if (f.type === 'relation') {
    const multi = (f.maxSelect || 1) > 1;
    const v = Array.isArray(value) ? value.join(', ') : (value || '');
    return `<div class="field">${label}<input id="${id}" class="input" type="text" data-rf="${esc(f.name)}" data-rtype="relation" value="${esc(v)}" placeholder="record id" autocomplete="off">` +
      `<p class="hint">Related record id${multi ? 's (comma-separated for multiple)' : ''}</p></div>`;
  }
  const t = f.type === 'email' ? 'email' : f.type === 'url' ? 'url' : 'text';
  return `<div class="field">${label}<input id="${id}" class="input" type="${t}" data-rf="${esc(f.name)}" data-rtype="text" value="${esc(value ?? '')}"></div>`;
}

function findInput(name) {
  return $$('#rec-fields [data-rf]').find(el => el.dataset.rf === name) || null;
}

function readInput(el, f) {
  const t = el.dataset.rtype;
  if (t === 'bool') return el.checked;
  if (t === 'select' && el.multiple) return Array.from(el.selectedOptions).map(o => o.value);
  if (t === 'select') return el.value;
  if (t === 'number') {
    const raw = el.value.trim();
    if (raw === '') return null;
    const n = Number(raw);
    if (Number.isNaN(n)) throw new Error(`${f.name}: not a number`);
    return n;
  }
  if (t === 'date') {
    if (!el.value) return '';
    const d = new Date(el.value);
    if (isNaN(d)) throw new Error(`${f.name}: invalid date`);
    return d.toISOString();
  }
  if (t === 'json') {
    const raw = el.value.trim();
    if (!raw) return null;
    try { return JSON.parse(raw); } catch { throw new Error(`${f.name}: invalid JSON`); }
  }
  if (t === 'relation') {
    const parts = el.value.split(',').map(s => s.trim()).filter(Boolean);
    const multi = (f.maxSelect || 1) > 1;
    if (!parts.length) return multi ? [] : '';
    return multi ? parts : parts[0];
  }
  return el.value;
}

function showFormError(msg) {
  const box = $('#rec-error');
  if (!box) return;
  $('#rec-error-text').textContent = msg;
  box.classList.remove('hidden');
}

function highlightFields(e) {
  const fields = e?.detail?.fields;
  $$('#rec-fields [data-rf]').forEach(el => el.classList.remove('input-error'));
  if (!fields || typeof fields !== 'object') return;
  Object.keys(fields).forEach(name => {
    const el = findInput(name);
    if (el) el.classList.add('input-error');
  });
}

function openRecordModal(record) {
  R.editing = record || null;
  R.baseline = {};

  $('#rec-modal-title').textContent = record ? 'Edit record' : 'New record';
  $('#rec-error').classList.add('hidden');

  const fields = formFields();
  const rec = record || {};
  let html = fields.map(f => inputHtml(f, rec[f.name])).join('');

  const fileFields = tableFields().filter(f => f.type === 'file');
  if (fileFields.length) {
    const rows = fileFields.map(f => {
      const v = rec[f.name];
      const names = Array.isArray(v) ? v.join(', ') : (v || '—');
      return `<div>${esc(f.name)}: <span class="cell-mono">${esc(names)}</span></div>`;
    }).join('');
    html += `<div class="field"><label>Files <span class="hint">read-only here</span></label>` +
      `<div class="rec-file-note"><p class="hint" style="margin-bottom:0.35rem">File fields can't be changed in the records browser — upload via Media or the PocketBase dashboard.</p>${rows}</div></div>`;
  }

  $('#rec-fields').innerHTML = html ||
    '<p class="hint">This collection has no editable fields (only system, autodate or file fields).</p>';

  if (record) {
    fields.forEach(f => {
      const el = findInput(f.name);
      if (!el) return;
      try { R.baseline[f.name] = canonical(f, readInput(el, f)); } catch { R.baseline[f.name] = null; }
    });
  }
  modal.open('rec-modal');
}

function collectPayload() {
  const fields = formFields();
  const payload = {};
  for (const f of fields) {
    const el = findInput(f.name);
    if (!el) continue;
    const value = readInput(el, f);
    if (R.editing) {
      if (R.baseline[f.name] === canonical(f, value)) continue;
      payload[f.name] = value;
      continue;
    }
    // new record: skip clearly-empty values so PocketBase defaults / required validation apply
    if (value === null || value === undefined) continue;
    if (typeof value === 'string' && value === '') continue;
    if (Array.isArray(value) && !value.length) continue;
    if (value === false) continue;
    payload[f.name] = value;
  }
  return payload;
}

async function saveRecord() {
  let payload;
  try {
    payload = collectPayload();
  } catch (e) {
    showFormError(e.message || String(e));
    return;
  }
  if (R.editing && !Object.keys(payload).length) {
    toast.info('No changes', 'Nothing to save.');
    modal.close('rec-modal');
    return;
  }

  const btn = $('#rec-save-btn');
  const orig = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Saving…';
  const base = `/api/pb/collections/${encodeURIComponent(R.col)}/records`;
  try {
    if (R.editing) await api.patch(`${base}/${encodeURIComponent(R.editing.id)}`, payload);
    else await api.post(base, payload);
    toast.success(R.editing ? 'Record updated' : 'Record created', R.col);
    modal.close('rec-modal');
    await loadRecords();
  } catch (e) {
    showFormError(errorText(e));
    highlightFields(e);
  } finally {
    btn.disabled = false;
    btn.innerHTML = orig;
  }
}

function openJsonModal(rec) {
  $('#rec-json-title').textContent = `Record ${String(rec.id ?? '').slice(0, 12)} — ${R.col}`;
  $('#rec-json').textContent = JSON.stringify(rec, null, 2);
  modal.open('rec-json-modal');
}

async function deleteRecord(rec) {
  const label = rec.title || rec.name || String(rec.id || '');
  const ok = await confirmDialog({
    title: 'Delete record?',
    message: `"${label}" will be permanently deleted from ${R.col}.`,
    danger: true,
    okText: 'Delete',
  });
  if (!ok) return;
  try {
    await api.del(`/api/pb/collections/${encodeURIComponent(R.col)}/records/${encodeURIComponent(rec.id)}`);
    toast.success('Record deleted');
    if (R.records.length === 1 && R.page > 1) R.page -= 1;
    await loadRecords();
  } catch (e) {
    toast.error('Delete failed', errorText(e));
  }
}

// ── init ─────────────────────────────────────────────────────────────

export async function init(root) {
  $('#rec-collection')?.addEventListener('change', async e => {
    R.col = e.target.value;
    R.page = 1;
    R.sort = '';
    R.filter = '';
    $('#rec-filter').value = '';
    history.replaceState(null, '', '/anita/records?c=' + encodeURIComponent(R.col));
    updateCollectionMeta();
    renderHead();
    await loadRecords();
  });

  $('#rec-refresh')?.addEventListener('click', async () => {
    await loadCollections();
    updateCollectionMeta();
    renderHead();
    await loadRecords();
  });

  $('#rec-new')?.addEventListener('click', () => {
    if (!R.col) return toast.error('Pick a collection first');
    if (isReadOnly()) return toast.error('Read-only collection', 'View collections cannot be modified.');
    openRecordModal(null);
  });

  $('#rec-apply-filter')?.addEventListener('click', () => {
    R.filter = ($('#rec-filter').value || '').trim();
    R.page = 1;
    loadRecords();
  });
  $('#rec-filter')?.addEventListener('keydown', e => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    R.filter = (e.target.value || '').trim();
    R.page = 1;
    loadRecords();
  });
  $('#rec-clear-filter')?.addEventListener('click', () => {
    $('#rec-filter').value = '';
    R.filter = '';
    R.page = 1;
    loadRecords();
  });

  $('#rec-perpage')?.addEventListener('change', e => {
    R.perPage = parseInt(e.target.value, 10) || 25;
    R.page = 1;
    loadRecords();
  });

  on($('#rec-head'), 'button[data-sort]', 'click', (e, btn) => {
    const name = btn.dataset.sort;
    if (R.sort === name) R.sort = '-' + name;
    else if (R.sort === '-' + name) R.sort = '';
    else R.sort = name;
    R.page = 1;
    loadRecords();
  });

  on($('#rec-pager'), '[data-page]', 'click', (e, btn) => {
    const p = parseInt(btn.dataset.page, 10);
    if (!p || p < 1 || p > R.totalPages) return;
    R.page = p;
    loadRecords();
  });

  on(root, '[data-json]', 'click', (e, btn) => {
    const rec = R.records.find(r => String(r.id) === btn.dataset.json);
    if (rec) openJsonModal(rec);
  });
  on(root, '[data-edit]', 'click', (e, btn) => {
    const rec = R.records.find(r => String(r.id) === btn.dataset.edit);
    if (rec) openRecordModal(rec);
  });
  on(root, '[data-del]', 'click', (e, btn) => {
    const rec = R.records.find(r => String(r.id) === btn.dataset.del);
    if (rec) deleteRecord(rec);
  });
  $$('[data-close]', root).forEach(b => b.addEventListener('click', () => modal.close(b.dataset.close)));

  $('#rec-form')?.addEventListener('submit', e => {
    e.preventDefault();
    saveRecord();
  });

  await loadCollections();
  if (!R.col) return;
  renderHead();
  await loadRecords();
}
