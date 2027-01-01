// js/users.js — Users & Roles view: accounts with real role select + role permission editor.
import { $, $$, api, esc, toast, modal, confirmDialog, on } from '../core.js';

const U = { users: [], roles: [], perms: [], targetUser: null, targetRole: null };

// ── load ─────────────────────────────────────────────────────────────

async function loadUsers() {
  try {
    const data = await api.get('/api/users/');
    U.users = Array.isArray(data) ? data : [];
  } catch (e) {
    U.users = [];
    toast.error('Failed to load users', e.message);
  }
  renderUsers();
}

async function loadRoles() {
  try {
    const [roles, perms] = await Promise.all([
      api.get('/api/users/roles'),
      api.get('/api/users/permissions'),
    ]);
    U.roles = Array.isArray(roles) ? roles : [];
    U.perms = Array.isArray(perms?.items) ? perms.items : [];
  } catch (e) {
    toast.error('Failed to load roles', e.message);
  }
  renderRoles();
  renderRoleSelect();
}

// ── users ────────────────────────────────────────────────────────────

function renderUsers() {
  const tbody = $('#um-table-body');
  if (!tbody) return;
  if (!U.users.length) {
    tbody.innerHTML = '<tr><td colspan="4"><div class="empty"><i class="fas fa-user"></i>No users yet.</div></td></tr>';
    return;
  }
  tbody.innerHTML = U.users.map(u => `
    <tr>
      <td class="title-cell">${esc(u.username)}${u.disabled ? ' <span class="badge badge-danger">disabled</span>' : ''}</td>
      <td>${esc(u.display_name || '—')}</td>
      <td><span class="badge">${esc(u.role || '—')}</span></td>
      <td class="right"><span class="actions">
        <button class="btn-link muted" type="button" data-edit-user="${esc(u.username)}">Edit</button>
        <button class="btn-link muted" type="button" data-password-user="${esc(u.username)}">Password</button>
        <button class="btn-link danger" type="button" data-delete-user="${esc(u.username)}">Delete</button>
      </span></td>
    </tr>`).join('');
}

function renderRoleSelect(selected) {
  const sel = $('#um-user-role');
  if (!sel) return;
  const names = U.roles.map(r => r.role_name);
  if (selected && !names.includes(selected)) names.push(selected);
  if (!names.includes('viewer')) names.push('viewer');
  sel.innerHTML = names
    .sort((a, b) => (a === 'admin' ? -1 : b === 'admin' ? 1 : a.localeCompare(b)))
    .map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
  if (selected) sel.value = selected;
}

function openUserModal(user) {
  U.targetUser = user || null;
  const isEdit = !!user;
  $('#um-user-modal-title').textContent = isEdit ? 'Edit user' : 'New user';
  $('#um-user-username').value = user ? user.username : '';
  $('#um-user-username').disabled = isEdit;
  $('#um-user-display').value = user ? (user.display_name || '') : '';
  $('#um-user-password').value = '';
  $('#um-user-password-field').classList.toggle('hidden', isEdit);
  renderRoleSelect(user ? user.role : 'viewer');
  modal.open('um-user-modal');
}

async function saveUser(e) {
  e?.preventDefault?.();
  const isEdit = !!U.targetUser;
  const username = $('#um-user-username').value.trim();
  const display_name = $('#um-user-display').value.trim();
  const role = $('#um-user-role').value;
  const password = $('#um-user-password').value;

  if (!username) return toast.error('Username is required');
  if (!isEdit && (!password || password.length < 8)) return toast.error('Password must be at least 8 characters');

  const btn = $('#um-save-user');
  btn.disabled = true;
  try {
    if (isEdit) {
      await api.put('/api/users/' + encodeURIComponent(username), { display_name, role });
    } else {
      await api.post('/api/users/', { username, display_name, role, password });
    }
    modal.close('um-user-modal');
    toast.success(isEdit ? 'User updated' : 'User created');
    await loadUsers();
  } catch (err) {
    toast.error('Could not save user', err.message);
  } finally {
    btn.disabled = false;
  }
}

async function savePassword() {
  if (!U.targetUser) return;
  const pw = $('#um-pw-new').value;
  if (!pw || pw.length < 8) return toast.error('Password must be at least 8 characters');
  try {
    await api.put('/api/users/' + encodeURIComponent(U.targetUser.username) + '/password', { new_password: pw });
    modal.close('um-password-modal');
    toast.success('Password updated');
  } catch (e) {
    toast.error('Could not change password', e.message);
  }
}

async function deleteUser(user) {
  const ok = await confirmDialog({
    title: 'Delete user?',
    message: `"${user.username}" will be permanently deleted.`,
    danger: true,
    okText: 'Delete',
  });
  if (!ok) return;
  try {
    await api.del('/api/users/' + encodeURIComponent(user.username));
    toast.success('User deleted');
    await loadUsers();
  } catch (e) {
    toast.error('Delete failed', e.message);
  }
}

// ── roles ────────────────────────────────────────────────────────────

function renderRoles() {
  const tbody = $('#um-roles-body');
  if (!tbody) return;
  if (!U.roles.length) {
    tbody.innerHTML = '<tr><td colspan="3"><div class="empty"><i class="fas fa-user-tag"></i>No roles yet.</div></td></tr>';
    return;
  }
  tbody.innerHTML = U.roles.map(r => {
    const perms = r.permissions || [];
    let chips;
    if (perms.includes('*')) {
      chips = '<span class="chip">* (all permissions)</span>';
    } else if (!perms.length) {
      chips = '<span class="chip">no permissions</span>';
    } else {
      const shown = perms.slice(0, 6).map(p => `<span class="chip">${esc(p)}</span>`).join('');
      const more = perms.length > 6 ? `<span class="chip">+${perms.length - 6}</span>` : '';
      chips = `<span class="role-chips">${shown}${more}</span>`;
    }
    return `
      <tr>
        <td class="title-cell">${esc(r.role_name)}</td>
        <td>${chips}</td>
        <td class="right"><span class="actions">
          <button class="btn-link muted" type="button" data-edit-role="${esc(r.role_name)}">Edit</button>
          <button class="btn-link danger" type="button" data-delete-role="${esc(r.role_name)}">Delete</button>
        </span></td>
      </tr>`;
  }).join('');
}

function buildPermGroups(selected) {
  const box = $('#um-role-perms');
  if (!box) return;
  const selectedSet = new Set(selected || []);
  const groups = {};
  U.perms.filter(p => p.name !== '*').forEach(p => {
    const prefix = p.name.split(':')[0];
    (groups[prefix] ||= []).push(p);
  });
  box.innerHTML = Object.entries(groups).map(([prefix, items]) => `
    <div class="perm-group">
      <div class="perm-group-title">${esc(prefix)}</div>
      <div class="perm-grid">
        ${items.map(p => `
          <label class="perm-item" title="${esc(p.description || '')}">
            <input class="perm-check" type="checkbox" value="${esc(p.name)}" ${selectedSet.has(p.name) ? 'checked' : ''}>
            <code>${esc(p.name)}</code>
          </label>`).join('')}
      </div>
    </div>`).join('');
}

function applyRoleFormState() {
  const wildcard = $('#um-role-wildcard').checked;
  const name = ($('#um-role-name').value || '').trim().toLowerCase();
  const isAdmin = name === 'admin';
  if (isAdmin) {
    $('#um-role-wildcard').checked = true;
    $('#um-role-wildcard').disabled = true;
    $('#um-role-name').disabled = true;
  } else {
    $('#um-role-wildcard').disabled = false;
  }
  const frozen = $('#um-role-wildcard').checked;
  $$('.perm-check').forEach(cb => {
    cb.disabled = frozen;
    if (frozen) cb.checked = false;
  });
}

function openRoleModal(role) {
  U.targetRole = role || null;
  const perms = role?.permissions || [];
  $('#um-role-modal-title').textContent = role ? 'Edit role' : 'New role';
  $('#um-role-name').disabled = !!role;
  $('#um-role-name').value = role ? role.role_name : '';
  $('#um-role-wildcard').disabled = false;
  $('#um-role-wildcard').checked = perms.includes('*');
  buildPermGroups(perms);
  applyRoleFormState();
  modal.open('um-role-modal');
}

async function saveRole(e) {
  e?.preventDefault?.();
  const role_name = $('#um-role-name').value.trim().toLowerCase();
  if (!role_name) return toast.error('Role name is required');
  const wildcard = $('#um-role-wildcard').checked;
  const permissions = wildcard
    ? ['*']
    : $$('.perm-check').filter(cb => cb.checked).map(cb => cb.value);

  const btn = $('#um-save-role');
  btn.disabled = true;
  try {
    await api.post('/api/users/roles', { role_name, permissions });
    modal.close('um-role-modal');
    toast.success('Role saved');
    await loadRoles();
    await loadUsers(); // role badges / selects may reference the updated role
  } catch (err) {
    toast.error('Could not save role', err.message);
  } finally {
    btn.disabled = false;
  }
}

async function deleteRole(role) {
  const ok = await confirmDialog({
    title: 'Delete role?',
    message: `"${role.role_name}" will be removed. Users with this role lose its permissions.`,
    danger: true,
    okText: 'Delete',
  });
  if (!ok) return;
  try {
    await api.del('/api/users/roles/' + encodeURIComponent(role.role_name));
    toast.success('Role deleted');
    await loadRoles();
  } catch (e) {
    toast.error('Delete failed', e.message);
  }
}

// ── init ─────────────────────────────────────────────────────────────

export async function init(root) {
  $('#um-new-user')?.addEventListener('click', () => openUserModal(null));
  $('#um-user-form')?.addEventListener('submit', saveUser);
  $('#um-save-password')?.addEventListener('click', savePassword);
  $('#um-new-role')?.addEventListener('click', () => openRoleModal(null));
  $('#um-role-form')?.addEventListener('submit', saveRole);
  $('#um-role-wildcard')?.addEventListener('change', applyRoleFormState);
  $('#um-role-name')?.addEventListener('input', applyRoleFormState);

  $$('[data-close]', root).forEach(b => b.addEventListener('click', () => modal.close(b.dataset.close)));

  on(root, '[data-edit-user]', 'click', (e, btn) => {
    const user = U.users.find(u => u.username === btn.dataset.editUser);
    if (user) openUserModal(user);
  });
  on(root, '[data-password-user]', 'click', (e, btn) => {
    const user = U.users.find(u => u.username === btn.dataset.passwordUser);
    if (!user) return;
    U.targetUser = user;
    $('#um-pw-username').textContent = user.username;
    $('#um-pw-new').value = '';
    modal.open('um-password-modal');
  });
  on(root, '[data-delete-user]', 'click', (e, btn) => {
    const user = U.users.find(u => u.username === btn.dataset.deleteUser);
    if (user) deleteUser(user);
  });
  on(root, '[data-edit-role]', 'click', (e, btn) => {
    const role = U.roles.find(r => r.role_name === btn.dataset.editRole);
    if (role) openRoleModal(role);
  });
  on(root, '[data-delete-role]', 'click', (e, btn) => {
    const role = U.roles.find(r => r.role_name === btn.dataset.deleteRole);
    if (role) deleteRole(role);
  });

  await Promise.all([loadUsers(), loadRoles()]);
}
