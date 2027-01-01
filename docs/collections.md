# Collections & records

Anita manages PocketBase **collections** (schema) and their **records** (rows) through
the JSON API and the Studio views **Collections** (`/anita/collections`) and
**Records** (`/anita/records`). PocketBase is the source of truth — Anita keeps
no schema mirror; every screen reads the live collection list.

Pinned PocketBase: **v0.40.6** (see `src/pb_manifest.py`). All payload shapes below
were verified against that binary.

## Permissions

| Permission | Grants |
|---|---|
| `pb:access` | list collections, data API (records CRUD), Records view |
| `pb:schema` | create/edit/delete collections (Collections builder + schema API) |

Superuser (`*`) has both.

## Schema API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/pb/meta` | field types + rule presets (builder metadata) |
| POST | `/api/pb/collections` | create a collection |
| GET | `/api/pb/collections` | live collection list (`_*` hidden; allowlist respected) |
| GET | `/api/pb/collections/{name}` | one collection |
| PATCH | `/api/pb/collections/{name}` | additive merge update |
| DELETE | `/api/pb/collections/{name}` | delete (`?force=1` required for the reserved `media` collection) |

### Create payload

```json
{
  "name": "cafe_menu",
  "type": "base",
  "fields": [
    {"name": "title", "type": "text", "required": true},
    {"name": "price", "type": "number", "onlyInt": true},
    {"name": "status", "type": "select", "values": ["available", "sold_out"], "maxSelect": 1},
    {"name": "cat", "type": "relation", "collection": "categories", "maxSelect": 1}
  ],
  "rules": {"list": "public", "view": "public", "create": "admin", "update": "owner", "delete": "admin"},
  "ownerField": "owner",
  "indexes": ["CREATE INDEX `idx_cafe_menu_title` ON `cafe_menu` (`title`)"]
}
```

- **Types**: `base`, `auth` (login accounts), `view` (`viewQuery` instead of `fields`; fields are derived by PocketBase).
- **Field types** (flat PB 0.40 shape): `text`, `number`, `bool`, `email`, `url`, `date`, `select`, `file`, `relation`, `json`, `autodate`. Relation input takes a **collection name**; Anita resolves it to `collectionId`.
- **`created` / `updated` are appended automatically** for `base`/`auth` collections when omitted (the PB dashboard template adds them; the API does not — verified). Views never get them.
- **Rules are human words** (extend by adding a dict entry in `services/pb_schema.py` `RULE_PRESETS`):
  - `admin` → `null` (superuser only)
  - `public` → `""` (anyone)
  - `public_create` → `""` (same expression, authorial intent for create/update slots)
  - `owner` → `@request.auth.id != "" && {ownerField} = @request.auth.id` (default `owner`; the field must exist — pre-validated before calling PB)
  - `{"custom": "<PB expression>"}` → passed through; PocketBase validates it on write.

### PATCH semantics (additive)

PocketBase replaces the whole `fields` array on PATCH, so Anita:

1. starts from the live field list (keeps field `id`s, system fields, external edits),
2. updates fields by name, appends new ones,
3. never drops a field unless listed in `removeFields` (`id`, `created`, `updated` are protected),
4. refuses field type changes (remove + re-add instead),
5. adds indexes only when new; view PATCH sends the existing `fields` array plus the new `viewQuery`.

### Errors

PB validation errors (400) are passed through as
`{"detail": {"message": "...", "fields": {"<rule or field>": {"code", "message"}}}}`.
Deleting a collection referenced by a view/relation surfaces PB's
`Failed to delete collection.` — Anita never cascades.

## Records browser (`/anita/records?c=<collection>`)

- Columns and form inputs are generated from the **live schema** (`id` + non-system fields, minus `autodate`/`file` in forms).
- Pagination (`perPage` 10/25/50/100), header-click sorting (PB `sort=field` / `-field`), and a raw **PocketBase filter** box (`title ~ "menu" && price > 100`).
- **New / Edit** records: type-aware inputs (text/email/url, number, bool, select incl. multi, date → ISO, json with client-side validation, relation as record id(s)). PATCH sends only changed fields.
- **JSON** action shows the raw record; **Delete** asks for confirmation.
- `file` fields are read-only here (upload via Media or the PB dashboard); `view` collections are read-only.
- Guards: `pb:access`, `_*` collections blocked, optional `pb_allowed_collections` allowlist, CSRF on writes.

## Data API (used by the Records view)

| Method | Path |
|---|---|
| GET | `/api/pb/collections` |
| GET | `/api/pb/collections/{c}/records?page=&perPage=&sort=&filter=&expand=` |
| POST | `/api/pb/collections/{c}/records` |
| GET | `/api/pb/collections/{c}/records/{id}` |
| PATCH / PUT | `/api/pb/collections/{c}/records/{id}` |
| DELETE | `/api/pb/collections/{c}/records/{id}` |

Responses are PocketBase's native shapes (`{items, page, perPage, totalItems, totalPages}` for lists).

## Runtime endpoints (`pb:access`, admin for some)

`GET /api/pb/status`, `POST /api/pb/test`, `POST /api/pb/download`,
`POST /api/pb/restart`, `POST /api/pb/reveal-credentials`,
`POST /api/pb/reset-credentials` — see `docs/pocketbase.md`.
