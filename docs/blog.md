# Posts (headless blog, PocketBase-backed)

Anita ships a **reserved PocketBase collection `posts`** and a Studio editor for
markdown articles. There are **no built-in public blog pages** — the visitor-facing
blog is part of your site template; Anita only provides the data and the authoring UI.

## Collection `posts`

Ensured at startup like `media` (`services/posts.py:ensure_posts_collection`),
additive repair only, name reserved in the schema API (`media`, `posts`).

| Field | Type | Notes |
|---|---|---|
| `title` | text | required |
| `slug` | text | required, unique index (`idx_posts_slug`) |
| `excerpt` | text | short summary |
| `body` | text | raw markdown |
| `cover` | text | optional URL/path |
| `status` | select | `draft` / `published` |
| `published_at` | date | set on publish |
| `author` | text | display name |
| `tags` | json | array of strings |
| `created` / `updated` | autodate | automatic |

Rules: `listRule` / `viewRule` = `status = "published"`; `create` / `update` /
`delete` = `null` (superuser only → writes happen through Anita). Records live in
PocketBase only — nothing is stored in `anita.db`.

## Headless public API

| Method | Path | Auth | Returns |
|---|---|---|---|
| GET | `/api/posts?page=&perPage=` | public | published posts, newest first — `items[]` with `slug,title,excerpt,cover,published_at,author,tags` (no body) + `page/perPage/totalItems/totalPages` |
| GET | `/api/posts/{slug}` | public | one published post: metadata + markdown `body` + **sanitized rendered `html`** |
| POST | `/api/markdown/preview` | login with `post:read|create|update` | `{ "html": "..." }` for the editor preview |

Drafts never appear here (`404`). `perPage` max 100.

## Studio → Posts (`/anita/posts`)

- List with All / Published / Drafts tabs; status badge, author, published/updated dates, Edit/Delete.
- Editor: title (slug auto-derived until edited), slug, excerpt, cover URL, author (defaults to
  the logged-in user), comma-separated tags, status select, `published_at`, and a plain
  **markdown textarea** with a tiny toolbar (H2/H3, bold, italic, link, bullet list, code)
  plus a **live preview** powered by `POST /api/markdown/preview`.
- **Save** respects the status select; **Publish** forces `status=published` and stamps
  `published_at` if empty. **Back** returns to the list without saving.
- Management API (all `post:*` permissions, drafts included):
  `GET /api/posts/manage?status=draft|published`, `POST /api/posts/manage`,
  `GET|PATCH|DELETE /api/posts/manage/{record_id}`.
  Create requires `title` + `slug`; slug is `^[a-z0-9][a-z0-9-]*$`; status must be
  `draft`/`published`; tags are deduped; PATCH whitelists only post fields.
  Permissions: `post:read`, `post:create`, `post:update`, `post:delete` (built-in
  `editor` role gets all four; admin `*` has everything).

## Rendering

`services/posts.py:render_markdown()` = Python-Markdown (`extra`, `sane_lists`) →
`nh3.clean()` (no scripts/handlers/`javascript:` URLs). Both the public single-post
response and the editor preview use it, so templates can inject `html` directly
without a client-side markdown parser.

## Using it from a template page

```html
<ul id="post-list"></ul>
<script>
fetch('/api/posts').then(r => r.json()).then(d => {
  document.getElementById('post-list').innerHTML = d.items.map(p =>
    `<li><a href="/article?slug=${encodeURIComponent(p.slug)}">${p.title}</a> — ${p.excerpt}</li>`
  ).join('');
});
</script>
```

A single article page can read `?slug=` and inject the server-rendered HTML:

```js
const slug = new URLSearchParams(location.search).get('slug');
fetch('/api/posts/' + encodeURIComponent(slug))
  .then(r => r.ok ? r.json() : Promise.reject(r.status))
  .then(p => { document.getElementById('post').innerHTML = p.html; });
```

(Content is sanitized server-side, so the `html` field is safe to inject.)
