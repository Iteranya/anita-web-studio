# Code Asset Pages (html / css / js)

Anita pages have a `type`: `html` (the default), `css`, or `js`. HTML pages are
served at `/{slug}` and `/{main}/{slug}`; CSS and JS pages are served as real
assets at `/css/{slug}` and `/js/{slug}` — so a site can host its own
stylesheets and scripts ("libraries") without external CDNs.

## URLs and content types

| Page type | Public URL | Content-Type |
|---|---|---|
| `html` | `/{slug}` or `/{main}/{slug}` | `text/html` |
| `css` | `/css/{slug}` | `text/css; charset=utf-8` |
| `js` | `/js/{slug}` | `text/javascript; charset=utf-8` |

- Asset responses carry `X-Content-Type-Options: nosniff`, an `ETag` (derived
  from `updated` + body), `Cache-Control: public, max-age=60, must-revalidate`,
  and answer `If-None-Match` with `304`.
- HTML routes are strict: a `css`/`js` page is **never** served as text/html
  (and vice versa: `/css/{slug}` only serves `css` pages).
- Public visibility uses the same rule as pages: the page must carry the
  `any:read` label. Without it the asset 404s (no existence leak).
- Preview (`/anita/preview/{slug}`) is HTML-only; asset pages 404 there.

Usage from an HTML page:

```html
<link rel="stylesheet" href="/css/site-theme">
<script src="/js/app" defer></script>
```

## Authoring

- Create pages with type CSS / JS in **Studio → Pages** (type selector in the
  create modal; filter chips `All | HTML | CSS | JS`).
- The raw editor (`/anita/editor/{slug}`) picks the Ace mode from the page type
  (`html` / `css` / `javascript`), hides the preview pane for assets, and saves
  via `PUT /api/pages/{slug}/source`. Drafts still live in `custom.raw_builder.html`;
  for asset pages the editor falls back to the deployed body if there is no
  draft.
- Deploy (`PUT /api/pages/{slug}/source`) writes the `html` column — the body column
  is shared by all page types.
- `PUT /api/pages/{slug}/html` remains as a legacy alias for `/source`.

## Permissions

In addition to `page:*` object-level checks, each type has its own capability:

- `css:create` / `css:read` / `css:update` / `css:delete`
- `js:create` / `js:read` / `js:update` / `js:delete`

Changing a page's type requires the target type's `*:create` capability.
Admins hold `*` and pass everything; existing editor roles must be granted the
new permissions explicitly.

## Related endpoints

- `GET /api/pages/list/{type}` — list pages of one type (`html`, `css`, `js`; other
  values return 404).
- `GET /api/pages/{slug}` — page metadata (includes `type` and body).

## Offline-friendly libraries

Combine this with the self-hosted assets already in `static/vendor/` — e.g.
link `/static/vendor/tailwind/tailwind.js` directly, or copy a library's code
into a `js`/`css` page to keep everything inside the CMS.
