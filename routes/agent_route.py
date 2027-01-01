"""
Agent guide — a dedicated, machine-friendly route for AI agents.

GET /api/agent      -> markdown guide (how to build a site through the API)
GET /api/agent.json -> structured version of the same information
"""

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse, JSONResponse

router = APIRouter(tags=["Agent"])

AGENT_GUIDE = """# Anita Web Studio — Agent Guide

Anita is a self-hosted web development kit (FastAPI + SQLite + PocketBase).
You build a site by calling its JSON API: author HTML pages and CSS/JS asset
pages, then publish them.

URL map: **`/anita/*` is the back office** (Studio UI, auth, editor),
**`/api/*` is the JSON API**, and **the root belongs to your pages** (`/{slug}`,
`/{main}/{slug}`, `/css/{slug}`, `/js/{slug}`).

- OpenAPI schema: `GET /openapi.json`
- Machine-readable guide: `GET /api/agent.json`

## 1. Authentication & CSRF

Anita uses cookie sessions (`access_token`, JWT) and a signed double-submit CSRF cookie.

1. `GET /anita/auth/login` — sets the `csrftoken` cookie (do this first).
2. `POST /anita/auth/login` (form-encoded `username`, `password`) — sets `access_token`.
3. Every unsafe request (POST / PUT / PATCH / DELETE) must echo the cookie value
   in the `X-CSRFToken` header.

```sh
curl -c jar.txt http://127.0.0.1:5469/anita/auth/login -o /dev/null
curl -c jar.txt -b jar.txt -X POST -d "username=admin&password=secret" http://127.0.0.1:5469/anita/auth/login
CSRF=$(grep csrftoken jar.txt | awk '{print $7}')
curl -b jar.txt -H "X-CSRFToken: $CSRF" http://127.0.0.1:5469/api/pages/list
```

## 2. Pages

Page types: `html` (default), `css`, `js`.

- `GET  /api/pages/list` — all pages (visible to the caller)
- `GET  /api/pages/list/{type}` — `html` | `css` | `js`
- `POST /api/pages/` — `{ "title", "slug", "type", "labels": [...] }` (slug is immutable)
- `GET  /api/pages/{slug}` — page incl. `type`, `html` (body), `labels`, `custom`
- `PUT  /api/pages/{slug}` — metadata: `title`, `labels`, `custom`, (type change needs target `*:create`)
- `PUT  /api/pages/{slug}/source` — write the body (`{ "html": "<source>" }`) = DEPLOY
- `PUT  /api/pages/{slug}/html` — legacy alias of `/source`
- `DELETE /api/pages/{slug}`

### Draft vs deploy

- **Deploy**: `PUT /api/pages/{slug}/source` with `{ "html": "<full source>" }` writes the live body.
- **Draft**: `PUT /api/pages/{slug}/source` with `{ "custom": { "raw_builder": { "html": "<source>" } } }`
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
  -d '{"title":"Theme","slug":"theme","type":"css"}' http://127.0.0.1:5469/api/pages/
curl -b jar.txt -H "X-CSRFToken: $CSRF" -H "Content-Type: application/json" -X PUT \\
  -d '{"html":"body{color:#111}"}' http://127.0.0.1:5469/api/pages/theme/source
curl -b jar.txt -H "X-CSRFToken: $CSRF" -H "Content-Type: application/json" -X PUT \\
  -d '{"labels":["any:read"]}' http://127.0.0.1:5469/api/pages/theme
```

Link from HTML: `<link rel="stylesheet" href="/css/theme">` / `<script src="/js/app"></script>`.

## 4. Media (PocketBase-backed)

- `GET  /api/media/` — list files
- `POST /api/media/` — multipart form, field name `files` (one or more images; optimized to webp/jpg, 10 MB cap)
- `PATCH /api/media/{record_id}` — `{ "friendly_name", "description" }` (sanitized)
- `DELETE /api/media/{record_id}`
- `GET /media/{filename}` — public serve: local legacy file or 302 to PocketBase

Image URLs returned are absolute (`{pb_url}/api/files/...`).

## 5. Posts (headless blog, PocketBase-backed)

Reserved PB collection `posts` (ensured at startup like `media`): `title`, `slug` (unique),
`excerpt`, `body` (markdown), `cover`, `status` (`draft`/`published`), `published_at`,
`author`, `tags` (json). Public read only sees `status = "published"`; writes need `post:*`.

- `GET /api/posts?page=&perPage=` — published posts, newest first (no body)
- `GET /api/posts/{slug}` — published post: markdown `body` + server-rendered sanitized `html`
- `GET /api/posts/manage?status=` — all posts incl. drafts (`post:read`)
- `POST /api/posts/manage` — create (`post:create`); `{title, slug, status?, body?, ...}`
- `GET|PATCH|DELETE /api/posts/manage/{record_id}` — read (`post:read`), update (`post:update`), delete (`post:delete`)
- `POST /api/markdown/preview` — `{markdown}` → `{html}` (rendered + sanitized)
- No built-in public blog pages: site templates render posts from `/api/posts`.

## 6. PocketBase

Anita runs PocketBase (managed mode) or attaches to an existing one (external mode).
It is the source of truth for collections and records.

- `GET /api/config/public` — public `{ "pb_public_url": "...", "pb_public_proxy": bool, "favicon": "..." }`
  (pages call `{pb_public_url}/api/collections/...`; `favicon` is the configured site icon or `""` for the built-in default)
- Data API (needs `pb:access`):
  - `GET /api/pb/collections`
  - `GET /api/pb/collections/{collection}/records?page=&perPage=&sort=&filter=&expand=`
  - `POST /api/pb/collections/{collection}/records`
  - `GET|PATCH|DELETE /api/pb/collections/{collection}/records/{record_id}`
  - System collections (`_*`, incl. `_superusers`) are blocked; an optional
    `pb_allowed_collections` allowlist can restrict further.
- Schema API (needs `pb:schema`): `GET /api/pb/meta`, `POST /api/pb/collections`,
  `GET|PATCH|DELETE /api/pb/collections/{name}`.
- Runtime (needs `pb:access`): `GET /api/pb/status`, `POST /api/pb/test`,
  `POST /api/pb/download`, `POST /api/pb/restart`,
  `POST /api/pb/reveal-credentials`, `POST /api/pb/reset-credentials`

## 7. Users, roles, config

- `GET /api/users/`, `POST /api/users/`, `PUT /api/users/{username}`, `PUT /api/users/{username}/password`, `DELETE /api/users/{username}`
- `GET /api/users/roles`, `POST /api/users/roles` `{role_name, permissions}`, `DELETE /api/users/roles/{role_name}`
- `GET /api/users/permissions` — the permission registry
- `GET /api/config/` (secrets masked as `********`), `POST /api/config/` (empty/masked secrets keep stored values)
- `favicon` setting — root-relative path (`/media/<file>`) or `http(s)` URL; empty = built-in default. Served at `GET /favicon.ico` (302 to the configured icon, or the bundled file when empty); Studio/auth/editor shells also get `<link rel="icon">` injected server-side.

Permissions: `*`, `page:*`, `html:*`, `css:*`, `js:*`, `post:*`, `media:*`, `file:*`,
`config:*`, `user:*`, `role:*`, `pb:access`, `pb:schema`.

## 8. Rules & gotchas

- Reserved slugs: `api`, `anita`, `static`. Slugs are immutable.
- CSRF: missing/mismatched `X-CSRFToken` → `403 CSRF token missing.` / invalid.
- Errors are FastAPI-style: `{"detail": "..."}`; validation errors are 422 lists.
- `GET /api/pages/{slug}` works for users who can read *or update* the page (editors).
- Preview: `GET /anita/preview/{slug}` is HTML-only and requires login.
- Back office: Studio at `/anita/*`, auth at `/anita/auth/*`, editor at `/anita/editor/{slug}`.
  Legacy `/auth/*` and `/editor/*` GETs 301-redirect there.
- REST is plain JSON — no build step, no magic. Read `/openapi.json` for exact shapes.
"""

_routes = [
    {"method": "GET", "path": "/anita/auth/login", "note": "sets csrftoken cookie; login form"},
    {"method": "POST", "path": "/anita/auth/login", "note": "form username+password → access_token cookie"},
    {"method": "GET", "path": "/api/pages/list", "note": "list pages"},
    {"method": "GET", "path": "/api/pages/list/{type}", "note": "list pages by type: html|css|js"},
    {"method": "POST", "path": "/api/pages/", "note": "create page {title, slug, type, labels}"},
    {"method": "GET", "path": "/api/pages/{slug}", "note": "page incl. body, labels, custom"},
    {"method": "PUT", "path": "/api/pages/{slug}", "note": "update metadata (title, labels, custom, type)"},
    {"method": "PUT", "path": "/api/pages/{slug}/source", "note": "write body {html} = deploy; {custom} = draft/metadata"},
    {"method": "DELETE", "path": "/api/pages/{slug}", "note": "delete page"},
    {"method": "GET", "path": "/api/{slug}", "note": "public JSON for sys:head + any:read pages"},
    {"method": "GET", "path": "/css/{slug}", "note": "serve css asset page (any:read)"},
    {"method": "GET", "path": "/js/{slug}", "note": "serve js asset page (any:read)"},
    {"method": "GET", "path": "/{slug}", "note": "serve html page"},
    {"method": "GET", "path": "/{main}/{slug}", "note": "serve html page in main:<group>"},
    {"method": "GET", "path": "/api/posts", "note": "public published posts (headless blog, no body)"},
    {"method": "GET", "path": "/api/posts/{slug}", "note": "public single post: markdown body + sanitized html"},
    {"method": "GET", "path": "/api/posts/manage", "note": "all posts incl. drafts (post:read)"},
    {"method": "POST", "path": "/api/posts/manage", "note": "create post {title, slug, status, body} (post:create)"},
    {"method": "PATCH", "path": "/api/posts/manage/{record_id}", "note": "update post (post:update)"},
    {"method": "DELETE", "path": "/api/posts/manage/{record_id}", "note": "delete post (post:delete)"},
    {"method": "POST", "path": "/api/markdown/preview", "note": "render+sanitize markdown preview {markdown} -> {html}"},
    {"method": "GET", "path": "/api/media/", "note": "list media"},
    {"method": "POST", "path": "/api/media/", "note": "upload media (multipart field 'files')"},
    {"method": "PATCH", "path": "/api/media/{record_id}", "note": "update friendly_name/description"},
    {"method": "DELETE", "path": "/api/media/{record_id}", "note": "delete media"},
    {"method": "GET", "path": "/media/{filename}", "note": "public serve media file (local or 302 PocketBase)"},
    {"method": "GET", "path": "/api/config/public", "note": "public PocketBase URL + favicon for pages"},
    {"method": "GET", "path": "/favicon.ico", "note": "configured favicon (302 to icon) or built-in default"},
    {"method": "GET", "path": "/api/pb/collections", "note": "list PocketBase collections (pb:access)"},
    {"method": "GET", "path": "/api/pb/collections/{collection}/records", "note": "list records"},
    {"method": "POST", "path": "/api/pb/collections/{collection}/records", "note": "create record"},
    {"method": "GET", "path": "/api/pb/collections/{collection}/records/{record_id}", "note": "view record"},
    {"method": "PATCH", "path": "/api/pb/collections/{collection}/records/{record_id}", "note": "update record"},
    {"method": "DELETE", "path": "/api/pb/collections/{collection}/records/{record_id}", "note": "delete record"},
    {"method": "GET", "path": "/api/pb/status", "note": "PocketBase runtime status"},
    {"method": "POST", "path": "/api/pb/test", "note": "test PocketBase connection"},
    {"method": "GET", "path": "/api/users/", "note": "list users"},
    {"method": "POST", "path": "/api/users/", "note": "create user {username, display_name, role, password}"},
    {"method": "GET", "path": "/api/users/roles", "note": "list roles"},
    {"method": "POST", "path": "/api/users/roles", "note": "create/update role {role_name, permissions}"},
    {"method": "GET", "path": "/api/users/permissions", "note": "permission registry"},
    {"method": "GET", "path": "/api/config/", "note": "read settings (secrets masked)"},
    {"method": "POST", "path": "/api/config/", "note": "update settings"},
    {"method": "GET", "path": "/openapi.json", "note": "OpenAPI schema"},
    {"method": "GET", "path": "/api/agent", "note": "this guide (markdown)"},
    {"method": "GET", "path": "/api/agent.json", "note": "this guide (JSON)"},
]

AGENT_JSON = {
    "name": "Anita Web Studio",
    "guide": "/api/agent",
    "openapi": "/openapi.json",
    "url_map": {
        "back_office": "/anita/* (Studio, /anita/auth/*, /anita/editor/{slug})",
        "json_api": "/api/*",
        "public_pages": "/{slug}, /{main}/{slug}, /css/{slug}, /js/{slug}, /media/{filename}",
    },
    "auth": {
        "type": "cookie",
        "session_cookie": "access_token",
        "csrf_cookie": "csrftoken",
        "csrf_header": "X-CSRFToken",
        "login": {"method": "POST", "path": "/anita/auth/login", "content_type": "application/x-www-form-urlencoded", "fields": ["username", "password"]},
    },
    "page_types": ["html", "css", "js"],
    "reserved_slugs": ["api", "anita", "static"],
    "posts": {
        "collection": "posts",
        "public_list": "GET /api/posts",
        "public_single": "GET /api/posts/{slug} (body + sanitized html)",
        "note": "headless blog; no built-in public pages — templates render /api/posts",
    },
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
            "POST /api/pages/ {title, slug, type:'html'}",
            "PUT /api/pages/{slug}/source {html}",
            "PUT /api/pages/{slug} {labels:['sys:head','any:read']}",
        ],
        "publish_css_asset": [
            "POST /api/pages/ {title, slug, type:'css'}",
            "PUT /api/pages/{slug}/source {html:'...css...'}",
            "PUT /api/pages/{slug} {labels:['any:read']}",
        ],
        "publish_js_asset": [
            "POST /api/pages/ {title, slug, type:'js'}",
            "PUT /api/pages/{slug}/source {html:'...js...'}",
            "PUT /api/pages/{slug} {labels:['any:read']}",
        ],
        "upload_media": ["POST /api/media/ (multipart, field 'files')"],
        "query_pocketbase": ["GET /api/pb/collections/{collection}/records?filter=... (pb:access)"],
    },
    "routes": _routes,
}


@router.get("/api/agent", response_class=PlainTextResponse)
def agent_guide():
    """Markdown guide for AI agents building a site with Anita."""
    return PlainTextResponse(AGENT_GUIDE, media_type="text/markdown; charset=utf-8")


@router.get("/api/agent.json")
def agent_guide_json():
    """Structured guide for AI agents."""
    return JSONResponse(AGENT_JSON)
