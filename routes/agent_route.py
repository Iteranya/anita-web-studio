"""
Agent guide — a dedicated, machine-friendly route for AI agents.

GET /agent      -> markdown guide (how to build a site through the API)
GET /agent.json -> structured version of the same information
"""

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse, JSONResponse

router = APIRouter(tags=["Agent"])

AGENT_GUIDE = """# Anita Web Studio — Agent Guide

Anita is a self-hosted web development kit (FastAPI + SQLite + PocketBase).
You build a site by calling its JSON API: author HTML pages and CSS/JS asset
pages, then publish them.

- OpenAPI schema: `GET /openapi.json`
- Machine-readable guide: `GET /agent.json`

## 1. Authentication & CSRF

Anita uses cookie sessions (`access_token`, JWT) and a signed double-submit CSRF cookie.

1. `GET /auth/login` — sets the `csrftoken` cookie (do this first).
2. `POST /auth/login` (form-encoded `username`, `password`) — sets `access_token`.
3. Every unsafe request (POST / PUT / PATCH / DELETE) must echo the cookie value
   in the `X-CSRFToken` header.

```sh
curl -c jar.txt http://127.0.0.1:5469/auth/login -o /dev/null
curl -c jar.txt -b jar.txt -X POST -d "username=admin&password=secret" http://127.0.0.1:5469/auth/login
CSRF=$(grep csrftoken jar.txt | awk '{print $7}')
curl -b jar.txt -H "X-CSRFToken: $CSRF" http://127.0.0.1:5469/page/list
```

## 2. Pages

Page types: `html` (default), `css`, `js`.

- `GET  /page/list` — all pages (visible to the caller)
- `GET  /page/list/{type}` — `html` | `css` | `js`
- `POST /page/` — `{ "title", "slug", "type", "labels": [...] }` (slug is immutable)
- `GET  /page/{slug}` — page incl. `type`, `html` (body), `labels`, `custom`
- `PUT  /page/{slug}` — metadata: `title`, `labels`, `custom`, (type change needs target `*:create`)
- `PUT  /page/{slug}/source` — write the body (`{ "html": "<source>" }`) = DEPLOY
- `PUT  /page/{slug}/html` — legacy alias of `/source`
- `DELETE /page/{slug}`

### Draft vs deploy

- **Deploy**: `PUT /page/{slug}/source` with `{ "html": "<full source>" }` writes the live body.
- **Draft**: `PUT /page/{slug}/source` with `{ "custom": { "raw_builder": { "html": "<source>" } } }`
  stores a working copy that does not affect the public page.
- Agents should simply deploy to the body.

### Serving & visibility

| Type | Public URL | Required labels | Content-Type |
|---|---|---|---|
| html | `/{slug}` or `/{main}/{slug}` | `sys:head` + `any:read` (grouped: `main:<group>` + `any:read`) | text/html |
| css | `/css/{slug}` | `any:read` | text/css; charset=utf-8 (ETag, nosniff) |
| js | `/js/{slug}` | `any:read` | text/javascript; charset=utf-8 (ETag, nosniff) |

### Labels

- `sys:home` — marks the homepage (`GET /` serves it; needs `any:read` too)
- `sys:head` — page is reachable at its HTML URL / in the public JSON API
- `any:read` — public read
- `any:update` — anybody with update permission may edit
- `main:<group>` — group a page (e.g. `main:blog` → `/blog/{slug}`)
- `<role>:read|update|delete|create` — role-scoped access
- `sys:*` labels can only be changed by an admin (`*`)

Grammar: lowercase `a-z 0-9 _ : -` only. Example: `["sys:head", "any:read"]`.

### Public JSON

`GET /api/{slug}` returns a page as JSON when it has `sys:head` + `any:read`
(`GET /api/{main}/{slug}` for `main:<group>` + `any:read`). The body is excluded.

## 3. Code assets (CSS / JS)

```sh
# create a css page, deploy it, make it public
curl -b jar.txt -H "X-CSRFToken: $CSRF" -H "Content-Type: application/json" \\
  -d '{"title":"Theme","slug":"theme","type":"css"}' http://127.0.0.1:5469/page/
curl -b jar.txt -H "X-CSRFToken: $CSRF" -H "Content-Type: application/json" -X PUT \\
  -d '{"html":"body{color:#111}"}' http://127.0.0.1:5469/page/theme/source
curl -b jar.txt -H "X-CSRFToken: $CSRF" -H "Content-Type: application/json" -X PUT \\
  -d '{"labels":["any:read"]}' http://127.0.0.1:5469/page/theme
```

Link from HTML: `<link rel="stylesheet" href="/css/theme">` / `<script src="/js/app"></script>`.

## 4. Media (PocketBase-backed)

- `GET  /media/` — list files
- `POST /media/` — multipart form, field name `files` (one or more images; optimized to webp/jpg, 10 MB cap)
- `PATCH /media/{record_id}` — `{ "friendly_name", "description" }` (sanitized)
- `DELETE /media/{record_id}`
- `GET /media/{filename}` — legacy local file or 302 to PocketBase

Image URLs returned are absolute (`{pb_url}/api/files/...`).

## 5. PocketBase

Anita runs PocketBase (managed mode) or attaches to an existing one (external mode).
It is the source of truth for collections and records.

- `GET /api/config/public` — public `{ "pb_public_url": "...", "pb_public_proxy": bool }`
  (pages call `{pb_public_url}/api/collections/...`)
- Data API (needs `pb:access`):
  - `GET /api/pb/collections`
  - `GET /api/pb/collections/{collection}/records?page=&perPage=&sort=&filter=&expand=`
  - `POST /api/pb/collections/{collection}/records`
  - `GET|PATCH|DELETE /api/pb/collections/{collection}/records/{record_id}`
  - System collections (`_*`, incl. `_superusers`) are blocked; an optional
    `pb_allowed_collections` allowlist can restrict further.
- Runtime (admin `*`): `GET /pb/status`, `POST /pb/test`, `POST /pb/download`,
  `POST /pb/restart`, `POST /pb/reveal-credentials`, `POST /pb/reset-credentials`

## 6. Users, roles, config

- `GET /users/`, `POST /users/`, `PUT /users/{username}`, `PUT /users/{username}/password`, `DELETE /users/{username}`
- `GET /users/roles`, `POST /users/roles` `{role_name, permissions}`, `DELETE /users/roles/{role_name}`
- `GET /users/permissions` — the permission registry
- `GET /config/` (secrets masked as `********`), `POST /config/` (empty/masked secrets keep stored values)

Permissions: `*`, `page:*`, `html:*`, `css:*`, `js:*`, `media:*`, `file:*`,
`config:*`, `user:*`, `role:*`, `pb:access`.

## 7. Rules & gotchas

- Reserved slugs: `admin`, `api`, `login`, `static`, `blog`, `anita`. Slugs are immutable.
- CSRF: missing/mismatched `X-CSRFToken` → `403 CSRF token missing.` / invalid.
- Errors are FastAPI-style: `{"detail": "..."}`; validation errors are 422 lists.
- `GET /page/{slug}` works for users who can read *or update* the page (editors).
- Preview: `GET /anita/preview/{slug}` is HTML-only and requires login.
- Studio UI lives at `/anita/*`; the raw editor at `/editor/raw/{slug}`.
- REST is plain JSON — no build step, no magic. Read `/openapi.json` for exact shapes.
"""

_routes = [
    {"method": "GET", "path": "/auth/login", "note": "sets csrftoken cookie; login form"},
    {"method": "POST", "path": "/auth/login", "note": "form username+password → access_token cookie"},
    {"method": "GET", "path": "/page/list", "note": "list pages"},
    {"method": "GET", "path": "/page/list/{type}", "note": "list pages by type: html|css|js"},
    {"method": "POST", "path": "/page/", "note": "create page {title, slug, type, labels}"},
    {"method": "GET", "path": "/page/{slug}", "note": "page incl. body, labels, custom"},
    {"method": "PUT", "path": "/page/{slug}", "note": "update metadata (title, labels, custom, type)"},
    {"method": "PUT", "path": "/page/{slug}/source", "note": "write body {html} = deploy; {custom} = draft/metadata"},
    {"method": "DELETE", "path": "/page/{slug}", "note": "delete page"},
    {"method": "GET", "path": "/api/{slug}", "note": "public JSON for sys:head + any:read pages"},
    {"method": "GET", "path": "/css/{slug}", "note": "serve css asset page (any:read)"},
    {"method": "GET", "path": "/js/{slug}", "note": "serve js asset page (any:read)"},
    {"method": "GET", "path": "/{slug}", "note": "serve html page"},
    {"method": "GET", "path": "/{main}/{slug}", "note": "serve html page in main:<group>"},
    {"method": "GET", "path": "/media/", "note": "list media"},
    {"method": "POST", "path": "/media/", "note": "upload media (multipart field 'files')"},
    {"method": "PATCH", "path": "/media/{record_id}", "note": "update friendly_name/description"},
    {"method": "DELETE", "path": "/media/{record_id}", "note": "delete media"},
    {"method": "GET", "path": "/api/config/public", "note": "public PocketBase URL for pages"},
    {"method": "GET", "path": "/api/pb/collections", "note": "list PocketBase collections (pb:access)"},
    {"method": "GET", "path": "/api/pb/collections/{collection}/records", "note": "list records"},
    {"method": "POST", "path": "/api/pb/collections/{collection}/records", "note": "create record"},
    {"method": "GET", "path": "/api/pb/collections/{collection}/records/{record_id}", "note": "view record"},
    {"method": "PATCH", "path": "/api/pb/collections/{collection}/records/{record_id}", "note": "update record"},
    {"method": "DELETE", "path": "/api/pb/collections/{collection}/records/{record_id}", "note": "delete record"},
    {"method": "GET", "path": "/pb/status", "note": "PocketBase runtime status"},
    {"method": "POST", "path": "/pb/test", "note": "test PocketBase connection"},
    {"method": "GET", "path": "/users/", "note": "list users"},
    {"method": "POST", "path": "/users/", "note": "create user {username, display_name, role, password}"},
    {"method": "GET", "path": "/users/roles", "note": "list roles"},
    {"method": "POST", "path": "/users/roles", "note": "create/update role {role_name, permissions}"},
    {"method": "GET", "path": "/users/permissions", "note": "permission registry"},
    {"method": "GET", "path": "/config/", "note": "read settings (secrets masked)"},
    {"method": "POST", "path": "/config/", "note": "update settings"},
    {"method": "GET", "path": "/openapi.json", "note": "OpenAPI schema"},
    {"method": "GET", "path": "/agent", "note": "this guide (markdown)"},
    {"method": "GET", "path": "/agent.json", "note": "this guide (JSON)"},
]

AGENT_JSON = {
    "name": "Anita Web Studio",
    "guide": "/agent",
    "openapi": "/openapi.json",
    "auth": {
        "type": "cookie",
        "session_cookie": "access_token",
        "csrf_cookie": "csrftoken",
        "csrf_header": "X-CSRFToken",
        "login": {"method": "POST", "path": "/auth/login", "content_type": "application/x-www-form-urlencoded", "fields": ["username", "password"]},
    },
    "page_types": ["html", "css", "js"],
    "serving": {
        "html": {"url": "/{slug}", "labels": ["sys:head", "any:read"]},
        "css": {"url": "/css/{slug}", "labels": ["any:read"]},
        "js": {"url": "/js/{slug}", "labels": ["any:read"]},
    },
    "labels": {
        "sys:home": "homepage",
        "sys:head": "reachable at its HTML URL / public JSON API",
        "any:read": "public read",
        "any:update": "public update",
        "main:<group>": "group a page under /{group}/{slug}",
        "<role>:read|update|delete|create": "role-scoped access",
    },
    "workflows": {
        "publish_html_page": [
            "POST /page/ {title, slug, type:'html'}",
            "PUT /page/{slug}/source {html}",
            "PUT /page/{slug} {labels:['sys:head','any:read']}",
        ],
        "publish_css_asset": [
            "POST /page/ {title, slug, type:'css'}",
            "PUT /page/{slug}/source {html:'...css...'}",
            "PUT /page/{slug} {labels:['any:read']}",
        ],
        "publish_js_asset": [
            "POST /page/ {title, slug, type:'js'}",
            "PUT /page/{slug}/source {html:'...js...'}",
            "PUT /page/{slug} {labels:['any:read']}",
        ],
        "upload_media": ["POST /media/ (multipart, field 'files')"],
        "query_pocketbase": ["GET /api/pb/collections/{collection}/records?filter=... (pb:access)"],
    },
    "routes": _routes,
}


@router.get("/agent", response_class=PlainTextResponse)
def agent_guide():
    """Markdown guide for AI agents building a site with Anita."""
    return PlainTextResponse(AGENT_GUIDE, media_type="text/markdown; charset=utf-8")


@router.get("/agent.json")
def agent_guide_json():
    """Structured guide for AI agents."""
    return JSONResponse(AGENT_JSON)
