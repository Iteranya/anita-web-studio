// js/collections.js — Collections view: live PocketBase collections + PB-lite builder.
import { $, $$, api, esc, toast, confirmDialog, on } from '../core.js';

const C = {
  live: [],
  meta: null,
  status: null,
  editing: null,   // existing collection being edited (or null)
  fields: [],      // working field rows
  removed: [],     // field names queued for removal on PATCH
  rules: {},       // slot -> { preset, custom }
};

// ── small helpers ────────────────────────────────────────────────────

function ownerField() {
  return ($('#col-owner-field')?.value || '').trim() || 'owner';
}

function ruleFieldToSlot(fieldName) {
  return (C.meta?.ruleSlots || []).find(s => s.field === fieldName)?.slot || null;
}

function classifyRule(value, slot) {
  if (value === null || value === undefined) return 'admin';
  if (value === '') return 'public';
  if (typeof value === 'string' && value.includes('@request.auth.id') && value.includes('@request.auth.id')) return 'owner';
  return 'custom';
}

function inferPreset(value, slot, ownerF) {
  if (value === null || value === undefined) return 'admin';
  if (value === '') return (slot === 'create' || slot === 'update') ? 'public_create' : 'public';
  const expr = `@request.auth.id != "" && ${ownerF} = @request.auth.id`;
  if (value === expr || value === `@request.auth.id != "" && owner = @request.auth.id`) return 'owner';
  return 'custom';
}

function errorText(e) {
  const d = e?.detail ?? e?.message ?? String(e);
  if (d && typeof d === 'object' && !Array.isArray(d)) {
    const msg = d.message || 'Request failed';
    const fields = d.fields || d.data;
    if (fields && typeof fields === 'object' && !Array.isArray(fields)) {
      const parts = Object.entries(fields).map(([k, v]) => {
        const slot = ruleFieldToSlot(k);
        const text = v && typeof v === 'object' ? (v.message || v.code || JSON.stringify(v)) : String(v);
        return (slot ? slot + ' rule' : k) + ': ' + text;
      });
      if (parts.length) return msg + ' — ' + parts.join('; ');
    }
    return msg;
  }
  if (Array.isArray(d)) return d.map(x => x.msg || JSON.stringify(x)).join('; ');
  return String(d);
}

// ── load & list ──────────────────────────────────────────────────────

async function load() {
  const [meta, cols, status] = await Promise.allSettled([
    api.get('/api/pb/meta'),
    api.get('/api/pb/collections'),
    api.get('/api/pb/status'),
  ]);

  if (meta.status === 'fulfilled') C.meta = meta.value;
  else { C.meta = null; toast.error('Failed to load schema metadata', meta.reason?.message || ''); }

  if (cols.status === 'fulfilled') C.live = cols.value?.items || [];
  else { C.live = []; toast.error('Failed to load collections', cols.reason?.message || 'PocketBase unavailable'); }

  const link = $('#col-pb-link');
  if (status.status === 'fulfilled' && link) {
    C.status = status.value;
    link.href = (C.status.url || 'http://127.0.0.1:8090').replace(/\/$/, '') + '/_/';
    link.classList.remove('hidden');
  } else if (link) {
    link.classList.add('hidden');
  }

  renderList();
}

function ruleChips(c) {
  const slots = C.meta?.ruleSlots || [];
  return '<span class="rule-chips">' + slots.map(({ slot, field }) => {
    const value = c[field];
    const cls = classifyRule(value, slot);
    const title = value === null || value === undefined ? 'null (superuser only)' : (value === '' ? 'anyone' : value);
    return `<span class="rule-chip ${esc(cls)}" title="${esc(title)}">${esc(slot)}·${esc(cls)}</span>`;
  }).join('') + '</span>';
}

function renderList() {
  const tbody = $('#col-body');
  if (!tbody) return;
  const cols = C.live.filter(c => c.name && !c.name.startsWith('_'));

  if (!cols.length) {
    tbody.innerHTML = '<tr><td colspan="5"><div class="empty"><i class="fas fa-database"></i>No collections yet — create one above.</div></td></tr>';
    return;
  }

  tbody.innerHTML = cols.map(c => {
    const fcount = (c.fields || []).length;
    return `
      <tr>
        <td class="title-cell">${esc(c.name)}<span class="sub">${esc(c.id || '')}</span></td>
        <td><span class="badge badge-${esc(c.type || 'base')}">${esc(c.type || 'base')}</span></td>
        <td>${fcount}${c.type === 'view' ? ' <span class="hint">(derived)</span>' : ''}</td>
        <td>${ruleChips(c)}</td>
        <td class="right"><span class="actions">
          <a class="btn-link" href="/anita/records?c=${encodeURIComponent(c.name)}">Records</a>
          <button class="btn-link muted" type="button" data-copy="${esc(c.name)}">Copy name</button>
          <button class="btn-link" type="button" data-edit="${esc(c.name)}">Edit</button>
          <button class="btn-link danger" type="button" data-del="${esc(c.name)}">Delete</button>
        </span></td>
      </tr>`;
  }).join('');
}

// ── field rows ───────────────────────────────────────────────────────

function typeOptions(current) {
  const types = C.meta?.fieldTypes || {};
  const names = Object.keys(types);
  if (current && !names.includes(current)) names.push(current);
  return names.map(t => `<option value="${esc(t)}" ${t === current ? 'selected' : ''}>${esc(types[t]?.label || t)}</option>`).join('');
}

function rowFromExisting(f) {
  const row = {
    name: f.name || '',
    type: f.type || 'text',
    required: !!f.required,
    values: Array.isArray(f.values) ? f.values.join(', ') : '',
    maxSelect: f.maxSelect || 1,
    collection: '',
    maxSizeMB: f.maxSize ? (f.maxSize / 1048576) : '',
    onlyInt: !!f.onlyInt,
    onCreate: f.onCreate !== false,
    onUpdate: f.onUpdate !== false,
    existing: true,
  };
  if (row.type === 'relation') {
    const target = C.live.find(c => c.id === f.collectionId);
    row.collection = target ? target.name : (f.collectionId || '');
  }
  return row;
}

function extraOptionsHtml(f, idx) {
  const t = f.type;
  if (t === 'select') {
    return `<input class="input" data-fk="values" value="${esc(f.values || '')}" placeholder="value1, value2" title="Comma-separated option values">
            <input class="input bf-num" data-fk="maxSelect" type="number" min="1" value="${esc(f.maxSelect || 1)}" title="maxSelect">`;
  }
  if (t === 'relation') {
    const opts = C.live.filter(c => c.name && !c.name.startsWith('_'))
      .map(c => `<option value="${esc(c.name)}" ${c.name === f.collection ? 'selected' : ''}>${esc(c.name)}</option>`).join('');
    return `<select class="select" data-fk="collection" title="Target collection">${opts}</select>
            <input class="input bf-num" data-fk="maxSelect" type="number" min="1" value="${esc(f.maxSelect || 1)}" title="maxSelect">`;
  }
  if (t === 'file') {
    return `<input class="input bf-num" data-fk="maxSelect" type="number" min="1" value="${esc(f.maxSelect || 1)}" title="maxSelect">
            <input class="input bf-num" data-fk="maxSizeMB" type="number" min="0" step="0.5" value="${esc(f.maxSizeMB || '')}" placeholder="MB" title="Max size in MB (blank = PocketBase default)">`;
  }
  if (t === 'number') {
    return `<label class="check"><input type="checkbox" data-fk="onlyInt" ${f.onlyInt ? 'checked' : ''}> Integer</label>`;
  }
  if (t === 'autodate') {
    return `<label class="check"><input type="checkbox" data-fk="onCreate" ${f.onCreate ? 'checked' : ''}> onCreate</label>
            <label class="check"><input type="checkbox" data-fk="onUpdate" ${f.onUpdate ? 'checked' : ''}> onUpdate</label>`;
  }
  return '';
}

function renderFields() {
  const box = $('#col-fields');
  if (!box) return;
  if (!C.fields.length) {
    box.innerHTML = '<div class="hint" style="margin-bottom:0.5rem">No custom fields yet — add one, or leave empty (only created/updated will exist).</div>';
    return;
  }
  box.innerHTML = C.fields.map((f, i) => `
    <div class="bf-row" data-idx="${i}">
      <input class="input bf-name" data-fk="name" type="text" value="${esc(f.name)}" placeholder="field_name" autocomplete="off">
      <select class="select bf-type" data-fk="type">${typeOptions(f.type)}</select>
      <label class="check"><input type="checkbox" data-fk="required" ${f.required ? 'checked' : ''}> Req</label>
      ${extraOptionsHtml(f, i)}
      ${f.existing ? '<span class="badge badge-muted">existing</span>' : ''}
      <button type="button" class="btn btn-sm btn-danger" data-remove="${i}" title="Remove field"><i class="fas fa-times"></i></button>
    </div>`).join('');
}

function renderRemovedNote() {
  const note = $('#col-removed-note');
  if (!note) return;
  if (C.removed.length) {
    note.textContent = 'Will be removed on save (destructive — PocketBase drops the column data): ' + C.removed.join(', ');
    note.classList.remove('hidden');
  } else {
    note.classList.add('hidden');
  }
}

function syncRowFromDom(rowEl) {
  const idx = +rowEl.dataset.idx;
  const row = C.fields[idx];
  if (!row) return null;
  rowEl.querySelectorAll('[data-fk]').forEach(el => {
    const k = el.dataset.fk;
    if (el.type === 'checkbox') row[k] = el.checked;
    else row[k] = el.value;
  });
  return row;
}

function syncAllRows() {
  $$('.bf-row', $('#col-fields')).forEach(syncRowFromDom);
}

function buildSpec(row) {
  const spec = { name: row.name.trim(), type: row.type };
  if (row.required) spec.required = true;
  if (row.type === 'select') {
    spec.values = String(row.values || '').split(',').map(s => s.trim()).filter(Boolean);
    spec.maxSelect = parseInt(row.maxSelect, 10) || 1;
  }
  if (row.type === 'relation') {
    spec.collection = row.collection;
    spec.maxSelect = parseInt(row.maxSelect, 10) || 1;
  }
  if (row.type === 'file') {
    spec.maxSelect = parseInt(row.maxSelect, 10) || 1;
    const mb = parseFloat(row.maxSizeMB);
    if (mb > 0) spec.maxSize = Math.round(mb * 1048576);
  }
  if (row.type === 'number' && row.onlyInt) spec.onlyInt = true;
  if (row.type === 'autodate') {
    spec.onCreate = !!row.onCreate;
    spec.onUpdate = !!row.onUpdate;
  }
  return spec;
}

// ── rules ────────────────────────────────────────────────────────────

function previewFor(slot) {
  const r = C.rules[slot] || { preset: 'admin' };
  const meta = C.meta?.rulePresets?.[r.preset];
  if (!meta) return '';
  if (r.preset === 'custom') return r.custom ? r.custom : '(empty — same as public)';
  if (meta.expression === null) return 'null — superuser only';
  if (meta.expression === '') return '"" — anyone';
  if (meta.usesOwnerField) return meta.expression.replace('{ownerField}', ownerField());
  return meta.expression;
}

function updateRulePreviews() {
  (C.meta?.ruleSlots || []).forEach(({ slot }) => {
    const el = $('#rule-preview-' + slot);
    if (!el) return;
    const r = C.rules[slot] || { preset: 'admin' };
    const meta = C.meta.rulePresets?.[r.preset];
    el.textContent = previewFor(slot);
    el.className = 'rule-preview' + (meta?.expression === null && r.preset !== 'custom' ? ' null' : '') +
      (meta?.expression === '' ? ' public' : '');
  });
  toggleOwnerField();
}

function toggleOwnerField() {
  const usesOwner = (C.meta?.ruleSlots || []).some(({ slot }) => {
    const preset = C.rules[slot]?.preset;
    return C.meta?.rulePresets?.[preset]?.usesOwnerField;
  });
  $('#col-owner-field-wrap')?.classList.toggle('hidden', !usesOwner);
}

function renderRules() {
  const box = $('#col-rules');
  if (!box || !C.meta) return;
  box.innerHTML = C.meta.ruleSlots.map(({ slot }) => {
    const r = C.rules[slot] || { preset: 'admin', custom: '' };
    const opts = Object.entries(C.meta.rulePresets).map(([name, m]) =>
      `<option value="${esc(name)}" ${name === r.preset ? 'selected' : ''}>${esc(m.label)}</option>`).join('');
    const customInput = r.preset === 'custom'
      ? `<input class="input" data-rule-custom="${esc(slot)}" type="text" value="${esc(r.custom || '')}" placeholder="@request.auth.id != '' && owner = @request.auth.id" autocomplete="off">`
      : '';
    return `<div class="rule-row">
      <span class="label">${esc(slot)}</span>
      <div class="rule-cell">
        <select class="select" data-rule-slot="${esc(slot)}">${opts}</select>
        ${customInput}
      </div>
      <code class="rule-preview" id="rule-preview-${esc(slot)}"></code>
    </div>`;
  }).join('');
  updateRulePreviews();
}

// ── builder ──────────────────────────────────────────────────────────

function applyTypeVisibility() {
  const type = $('#col-type').value;
  $('#col-view-wrap')?.classList.toggle('hidden', type !== 'view');
  $('#col-fields-wrap')?.classList.toggle('hidden', type === 'view');
}

function openBuilder(existing) {
  C.editing = existing || null;
  C.removed = [];
  const isEdit = !!existing;

  $('#col-builder-title').textContent = isEdit ? 'Edit collection: ' + existing.name : 'New collection';
  $('#col-builder-sub').innerHTML = isEdit
    ? 'Saves via a full merged fields list — field ids and any fields edited elsewhere in PocketBase are preserved.'
    : 'Creates a PocketBase collection. <code>created</code> / <code>updated</code> autodate fields are added automatically.';

  $('#col-name').value = existing ? existing.name : '';
  $('#col-name').disabled = isEdit;
  $('#col-type').value = existing ? existing.type : 'base';
  $('#col-type').disabled = isEdit;
  $('#col-view-query').value = existing?.type === 'view' ? (existing.viewQuery || '') : '';
  $('#col-owner-field').value = 'owner';
  $('#col-indexes').value = isEdit ? (existing.indexes || []).join('\n') : '';
  $('#col-indexes-hint').textContent = isEdit ? '(add-only — existing indexes are kept)' : '(optional — one SQL CREATE INDEX per line)';

  C.fields = [];
  C.rules = {};

  if (isEdit) {
    const editable = (existing.fields || []).filter(f => !f.system && !['id', 'created', 'updated'].includes(f.name));
    C.fields = editable.map(rowFromExisting);
    (C.meta?.ruleSlots || []).forEach(({ slot, field }) => {
      const value = existing[field];
      const preset = inferPreset(value, slot, ownerField());
      C.rules[slot] = preset === 'custom' ? { preset, custom: value == null ? '' : String(value) } : { preset };
    });
  } else {
    C.fields = [{ name: '', type: 'text', required: false, values: '', maxSelect: 1, collection: '', maxSizeMB: '', onlyInt: false, onCreate: true, onUpdate: true, existing: false }];
    (C.meta?.ruleSlots || []).forEach(({ slot }) => { C.rules[slot] = { preset: 'admin' }; });
  }

  applyTypeVisibility();
  renderFields();
  renderRules();
  renderRemovedNote();

  $('#col-builder').classList.remove('hidden');
  $('#col-builder').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function closeBuilder() {
  C.editing = null;
  C.removed = [];
  $('#col-builder')?.classList.add('hidden');
}

async function save() {
  if (!C.meta) return toast.error('Schema metadata not loaded yet');
  syncAllRows();

  const name = ($('#col-name').value || '').trim();
  const type = $('#col-type').value;
  if (!name) return toast.error('Collection name is required', 'e.g. cafe_menu');

  const rules = {};
  (C.meta.ruleSlots || []).forEach(({ slot }) => {
    const r = C.rules[slot] || { preset: 'admin' };
    rules[slot] = r.preset === 'custom' ? { custom: (r.custom || '').trim() } : r.preset;
  });

  const body = { name, type, rules, ownerField: ownerField() };
  const indexLines = ($('#col-indexes').value || '').split('\n').map(s => s.trim()).filter(Boolean);
  if (indexLines.length) body.indexes = indexLines;

  if (type === 'view') {
    body.viewQuery = ($('#col-view-query').value || '').trim();
  } else {
    const specs = [];
    for (const row of C.fields) {
      const n = (row.name || '').trim();
      if (!n) return toast.error('Every field needs a name', 'Remove the empty row or give it a name.');
      specs.push(buildSpec({ ...row, name: n }));
    }
    const seen = new Set();
    for (const s of specs) {
      if (seen.has(s.name)) return toast.error('Duplicate field name', s.name);
      seen.add(s.name);
    }
    body.fields = specs;
    if (C.editing && C.removed.length) {
      const rm = C.removed.filter(rn => !seen.has(rn));
      if (rm.length) body.removeFields = rm;
    }
  }

  const btn = $('#col-save-btn');
  const orig = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Saving…';
  try {
    if (C.editing) await api.patch('/api/pb/collections/' + encodeURIComponent(C.editing.name), body);
    else await api.post('/api/pb/collections', body);
    toast.success(C.editing ? 'Collection updated' : 'Collection created', name);
    closeBuilder();
    await load();
  } catch (e) {
    toast.error('Could not save collection', errorText(e));
  } finally {
    btn.disabled = false;
    btn.innerHTML = orig;
  }
}

async function deleteCollection(name) {
  const extra = name === 'media' ? ' (the reserved media collection)' : '';
  const ok = await confirmDialog({
    title: 'Delete collection?',
    message: `"${name}"${extra} and ALL its records will be permanently deleted. PocketBase refuses if another collection references it.`,
    danger: true,
    okText: 'Delete',
  });
  if (!ok) return;
  try {
    await api.del('/api/pb/collections/' + encodeURIComponent(name) + (name === 'media' ? '?force=1' : ''));
    toast.success('Collection deleted', name);
    await load();
  } catch (e) {
    toast.error('Delete failed', errorText(e));
  }
}

// ── init ─────────────────────────────────────────────────────────────

export async function init(root) {
  $('#col-refresh')?.addEventListener('click', () => load());
  $('#col-new')?.addEventListener('click', () => openBuilder(null));
  $('#col-builder-close')?.addEventListener('click', closeBuilder);
  $('#col-builder-cancel')?.addEventListener('click', closeBuilder);
  $('#col-save-btn')?.addEventListener('click', save);
  $('#col-type')?.addEventListener('change', applyTypeVisibility);

  $('#col-add-field')?.addEventListener('click', () => {
    syncAllRows();
    C.fields.push({ name: '', type: 'text', required: false, values: '', maxSelect: 1, collection: '', maxSizeMB: '', onlyInt: false, onCreate: true, onUpdate: true, existing: false });
    renderFields();
    const rows = $$('.bf-row', $('#col-fields'));
    rows[rows.length - 1]?.querySelector('.bf-name')?.focus();
  });

  // field row events
  const fieldsBox = $('#col-fields');
  if (fieldsBox) {
    fieldsBox.addEventListener('input', e => {
      const rowEl = e.target.closest('.bf-row');
      if (rowEl) syncRowFromDom(rowEl);
    });
    fieldsBox.addEventListener('change', e => {
      const rowEl = e.target.closest('.bf-row');
      if (!rowEl) return;
      syncRowFromDom(rowEl);
      if (e.target.dataset.fk === 'type') renderFields();
    });
    on(fieldsBox, '[data-remove]', 'click', (e, btn) => {
      syncAllRows();
      const idx = +btn.dataset.remove;
      const row = C.fields[idx];
      if (!row) return;
      if (row.existing && row.name) C.removed.push(row.name);
      C.fields.splice(idx, 1);
      renderFields();
      renderRemovedNote();
    });
  }

  // rules events
  const rulesBox = $('#col-rules');
  if (rulesBox) {
    rulesBox.addEventListener('change', e => {
      const sel = e.target.closest('[data-rule-slot]');
      if (!sel) return;
      const slot = sel.dataset.ruleSlot;
      C.rules[slot] = C.rules[slot] || { preset: 'admin', custom: '' };
      C.rules[slot].preset = sel.value;
      renderRules();
    });
    rulesBox.addEventListener('input', e => {
      const inp = e.target.closest('[data-rule-custom]');
      if (!inp) return;
      const slot = inp.dataset.ruleCustom;
      C.rules[slot].custom = inp.value;
      updateRulePreviews();
    });
  }
  $('#col-owner-field')?.addEventListener('input', updateRulePreviews);

  // list actions
  on(root, '[data-edit]', 'click', (e, btn) => {
    const col = C.live.find(c => c.name === btn.dataset.edit);
    if (col) openBuilder(col);
  });
  on(root, '[data-del]', 'click', (e, btn) => deleteCollection(btn.dataset.del));
  on(root, '[data-copy]', 'click', async (e, btn) => {
    try { await navigator.clipboard.writeText(btn.dataset.copy); toast.success('Copied', btn.dataset.copy); }
    catch { toast.error('Could not copy', btn.dataset.copy); }
  });

  await load();
}
