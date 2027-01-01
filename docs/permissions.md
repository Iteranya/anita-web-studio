# Anita — Permissions & Labels

The model has two layers:

- **RBAC** — a role has a list of permission names (`src/permissions.py`).
- **ABAC** — pages carry labels that grant or restrict access per object.

Both are evaluated by `src/policy.py`. Routes never hand-roll `"*" in perms or …`
anymore; they call `has_permission()`, `can_read_page()`, `can_access_page()`,
`has_page_type_permission()` or the combined `can_edit_page()` / `can_delete_page()`.

## Permission registry (`src/permissions.py`)

| Permission | Meaning |
|---|---|
| `*` | Superadmin — everything |
| `page:create` / `page:read` / `page:update` / `page:delete` | Page-level overrides (`page:read` bypasses labels) |
| `html:create` / `html:read` / `html:update` / `html:delete` | HTML page content capability (pages are HTML-only) |
| `media:read` / `media:create` / `media:update` / `media:delete` | Media library |
| `file:read` / `file:create` / `file:delete` | Legacy `/file/` uploads |
| `config:read` / `config:update` | System configuration (secrets are masked) |
| `user:read` / `user:create` / `user:update` / `user:delete` | User management |
| `role:read` / `role:write` | Role management |
| `pb:access` | PocketBase API proxy (records, media listing, schema meta) |
| `pb:schema` | Create/edit/delete PocketBase collections and (later) presets |

- Unknown permission names are rejected when a role is saved (400); `require_permission()` also refuses unknown names at import time.
- Legacy alias: `media:upload` → `media:create` (existing DB rows keep working; role listings are returned normalized).
- Retired with the Markdown/blog detach: `markdown:*`, `collection:*`, `submission:*`.

## Role presets (template reference)

| Role | Permissions |
|---|---|
| `admin` | `["*"]` |
| `editor` | `page:*`, `html:*`, `media:*` (create/read/update/delete) |
| `viewer` | `[]` |

## Page labels (ABAC grammar — strict)

- Charset: `a-z 0-9 _ : -`; input is lowercased and spaces become `_`.
- `sys:home`, `sys:head` — system labels. **Only admins (`*`) can add/remove them.** Neither a `sys:`-labeled page can be deleted by a non-admin.
- `any:read` — anybody may read; `any:update` — any authenticated editor may update.
- `<role>:read|update|delete|create` — the role must exist in the roles table.
- `main:<group>` — grouping (structure view); free labels (e.g. `free-label`) are allowed as taxonomy.

Invalid labels are rejected with **400** on save.

## Page evaluation rules

`GET /api/pages/{slug}` (and `/anita/preview/{slug}`) are readable when:
1. the page has `any:read`, or
2. the user has `*` / `page:read`, or
3. the page has `{user.role}:read`, or
4. the user is the page author.

Update requires access via `page:update` / `{role}:update` / `any:update` / author **and** the type capability (`html:update`, `css:update` or `js:update`).
Delete additionally requires the type capability (`html:delete`, `css:delete` or `js:delete`), and `sys:*` pages are admin-only.

Page types are `html`, `css` and `js`. CSS/JS pages are served as assets at `/css/{slug}` and `/js/{slug}` (see `docs/code-assets.md`) and are public when labeled `any:read`.

## Worked examples

- **Menu updater**: role `menu_updater` with `["html:update"]`; page gets label `menu_updater:update`. No `page:*` perms → can only edit pages that carry the label.
- **Blog writer**: not applicable — blog/Markdown will live in PocketBase later.
- **Public page**: label `sys:head` + `any:read` makes an HTML page reachable at `/{slug}`.

## Adding a permission

1. Add the name + description to `PERMISSIONS` in `src/permissions.py`.
2. Create a dependency in `src/dependencies.py` (`name = require_permission("...")`).
3. Use it (`Depends(...)`) or `has_permission()` in the route.
4. Add a test in `tests/test_permissions_registry.py` / `tests/test_policy.py`.
