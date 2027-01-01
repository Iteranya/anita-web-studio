# Anita Web Studio

A self-hosted web development kit for people who still believe a website is
something you *build*, not something you assemble from 400 npm packages.

Pages are plain HTML/CSS/JS. PocketBase holds the data, the media and the
blog. The Studio is plain HTML + plain CSS + vanilla JS — no bundler, no
node_modules, no build step, no "works on my machine" because there is nothing
to build.

- License: [AGPL-3.0](https://www.gnu.org/licenses/agpl-3.0)
- Stack: Python 3.11+ · FastAPI · SQLAlchemy · **PocketBase 0.40.6** · plain HTML/CSS/JS
- Status: Alpha — here be dragons 🐉

## What it is

Anita is **not a CMS for clients to poke at**, and it is definitely not a
dashboard with 47 "integrations". It is a delivery studio for the developer:
you build pages, wire up labels and rules, let PocketBase carry the data,
and hand over a fast, static-looking site. You know — the way the web used to
work, before someone sold you a hydration error.

| Piece | Lives in | Notes |
|---|---|---|
| Pages | SQLite (`anita.db`) | HTML at `/{slug}` / `/{main}/{slug}`; CSS/JS asset pages at `/css/{slug}` / `/js/{slug}` |
| Posts (blog) | **PocketBase** (`posts`) | raw markdown + a plain editor in the Studio; headless — your template renders `/api/posts` |
| Media | **PocketBase** (`media`) | re-encoded to webp/jpg on upload, served via PB, superuser-only writes |
| Collections & Records | **PocketBase** | schema builder + records browser right inside the Studio — no dashboard hopping required |
| Permissions | RBAC + label-based ABAC | roles → `page:*`, `html:*`, `css:*`, `js:*`, `post:*`, `media:*`, `pb:*` …; labels `any:read`, `sys:head`, `main:<group>`, `<role>:<verb>` |
| Studio UI | plain HTML/CSS/JS | `/anita/*` — Dashboard, Pages, Posts, Structure, Media, Collections, Records, Users & Roles, Settings |
| Favicon | Settings → Appearance | upload an image (goes to the media library) or paste a `/media/…` / `http(s)` URL; served at `/favicon.ico`, injected into Studio, auth & editor shells, exposed in `/api/config/public` |
| Auth & setup | plain forms + a 120-line JS file | `/anita/auth/*` — **no** Alpine, **no** HTMX, **no** hydration, **no** self-reload loop (looking at you, past me) |

### URL map (short version)

- **`/anita/*`** — back office: Studio views, `/anita/auth/*`, `/anita/editor/{slug}`, `/anita/preview/{slug}`
- **`/api/*`** — JSON API: `/api/pages/*`, `/api/posts*`, `/api/media/*`, `/api/users/*`, `/api/config/*`, `/api/pb/*`, `/api/agent(.json)`
- **`/…`** — the site itself: `/`, `/{slug}`, `/{main}/{slug}`, `/css/{slug}`, `/js/{slug}`, `/media/{filename}`, `/file/{filename}`
- Reserved page slugs: exactly **`api`, `anita`, `static`**. Go ahead, name a page `css`. It won't break anything.

Markdown *pages*, Aina, Asta and Hikarin are gone — detached and removed in v2.
Markdown *articles* are alive and well, living in PocketBase as `posts`
(headless `/api/posts`, drafts private, `nh3`-sanitized HTML rendered server-side).
That's the difference between a blog feature and an architecture.

## Documentation

- [`docs/blog.md`](docs/blog.md) — PocketBase-backed posts, the markdown editor, `/api/posts`
- [`docs/collections.md`](docs/collections.md) — collections (schema) + records browser + data API
- [`docs/pocketbase.md`](docs/pocketbase.md) — managed vs external mode, data API, media, security
- [`docs/code-assets.md`](docs/code-assets.md) — CSS / JS asset pages at `/css/{slug}` & `/js/{slug}`
- [`docs/permissions.md`](docs/permissions.md) — permission registry, label grammar, policy layer
- **Agent guide** — `GET /api/agent` (markdown) and `GET /api/agent.json` — because yes, the robots build sites here too, and we're polite about it
- [`anita-template/README`](anita-template/README) — the default site template: the Anita showcase blog (DB + PocketBase seed)
- [`PLEASE_README.md`](PLEASE_README.md) — legacy design writing from the 0.38 era (kept for posterity, like a fossil)

## Installation

Anita uses [uv](https://docs.astral.sh/uv/) — `uv.lock` is the source of truth.
Python 3.11+.

```bash
# 1. Clone
git clone https://github.com/Iteranya/anita-web-studio.git
cd anita-web-studio

# 2. Install dependencies (creates/uses .venv)
uv sync --frozen

# 3. Configuration (optional — main.py generates JWT_SECRET if you let it)
cp example.env .env

# 4. Run
uv run main.py
#   asks: Which port for CMS? [6001]
#         Which port for PocketBase? [7001]   (defaults to CMS + 1000)
# → http://127.0.0.1:6001/anita

# or non-interactive (CMS 6589, managed PocketBase automatically 7589):
uv run main.py 6589
```

**Port pairing.** One rule: **PocketBase = CMS + 1000**. `uv run main.py 6589` runs Anita on `6589` and configures + starts managed PocketBase on `7589` automatically. Interactive mode asks both (defaults `6001` / `7001`) and remembers the pair you chose. Both bind `127.0.0.1` only; the pair is stored in `anita.db` (`anita_port`, `pb_port`, `pb_url`). If either port is already in use Anita **errors out loudly and exits** — it never silently wanders to a random port. Multiple instances: `6001/7001`, `6002/7002`, … and Caddy only ever proxies to the CMS port.

First run, in order:

1. **Missing `anita.db`?** Anita copies `anita-template/anita-default.db` automatically — the **Anita showcase site** (home, headless blog index + article page, about, theme CSS). On first PocketBase boot its media + the four markdown posts are seeded from `anita-template/anita-default/`. Rename/delete `anita-default.db` if you'd rather pick another template from the menu.
2. **Open `/anita`.** You get redirected through `/anita/auth/setup` and asked for an admin account. Plain form. No loading spinner that never ends.
3. **PocketBase.** Managed mode is the default: on first CLI start Anita **downloads PocketBase 0.40.6 automatically** (sha256 verified — see `src/pb_manifest.py`) into `./pocketbase/`, launches it loopback-only on the paired port, stores data in `./pb_data/`, auto-creates/repairs the `media` and `posts` collections, and seeds the template's media + posts — so the first page load already has working images. If the download fails (offline/blocked), retry from **Settings → PocketBase → Download PocketBase**. Prefer your own PocketBase? Flip to external mode and point it at a URL.

Environment variables (see `example.env`):

| Variable | Purpose |
|---|---|
| `JWT_SECRET` | session signing secret (required; auto-generated into `.env` when missing) |
| `DATABASE_URL` | SQLAlchemy URL; defaults to `<repo>/anita.db` |
| `APP_ENV` | `production` enables `Secure` cookies |
| `ANITA_DISABLE_PB_RUNTIME` | `1` disables the managed PocketBase lifecycle (tests) |

### Tests

```bash
uv run pytest -q        # 437 tests, zero JavaScript framework required
```

## Frontend assets (offline-capable, like it's 1999)

| Asset | Where | How it's used |
|---|---|---|
| Studio CSS | `static/anita/anita.css` | plain semantic CSS, no Tailwind build needed for `/anita/*` |
| Auth-side Tailwind build | `static/vendor/anita.css` | compiled Tailwind v3.4.x for the auth cards & user pages; rebuild with `tools/build_studio_css.sh` |
| Fonts | `static/vendor/fonts.css` + `fonts/nunito/*.woff2` | self-hosted Nunito (variable), `font-display: swap` |
| Icons | `static/vendor/fontawesome/` | self-hosted Font Awesome 6.4.0 |
| Ace · Alpine | `static/vendor/` | Ace 1.32.7 (+ `ext-searchbox.js`) powers the raw editor with Ctrl-F search, Ctrl-H replace and soft wrap; Alpine 3.13.3 only boots that editor shell |
| Opt-in Tailwind for *your* pages | `static/vendor/tailwind/tailwind.js` | local Play script — link it and use utility classes with zero external requests (dev-grade, compiles in-browser) |

No HTMX — it isn't loaded by anything and the dead vendored file was removed.

`tools/` holds dev-only helpers (`build_studio_css.sh`, `tailwind.config.js`,
`tree.py`, `seedmakinghelper.py`).

## Performance & footprint

Measured on the dev machine (Windows 11, Python 3.12, FastAPI 0.170.9, PocketBase 0.40.6,
one uvicorn worker, loopback HTTP; median of 100 requests, 50 for API routes):

| Metric | Value |
|---|---|
| HTML page (`/`) | 3.0 ms median · p95 5.0 ms · ~300 req/s |
| Posts API (`/api/posts`) | 4.4 ms median · p95 6.3 ms · ~219 req/s (pooled PocketBase client) |
| Cold app import | 0.88 s |
| Server RSS | 88 MB Anita + ~35 MB PocketBase; site DB ~1.3 MB |
| Home page weight | 12.6 KB HTML · 14.5 KB theme CSS · 7 requests · 0 framework JS |
| Dependencies | 13 direct runtime Python deps · 34 packages in `uv.lock` · 0 npm · 437 tests pass |

## Roadmap (deliberately short)

- ~~DB templates & setup~~ — shipped: `anita-template/anita-default.db` is the **Anita showcase blog** (pages + theme CSS + posts + media seed) and fresh installs copy it automatically
- ~~First site template~~ — shipped: the showcase site you're looking at, with its PocketBase posts/media seeded on first boot
- Later — media picker in the editor, SSG export
- ~~Modular presets~~ — shelved. It didn't feel right, and we don't ship things that don't feel right.
- Never — React. Electron. Flutter. A 2 GB `node_modules` for a contact form.

## Q&A

**Q: Is this a CMS?**
A: *deep sigh* It's a web studio that happens to be manageable. Don't call it a CMS in public.

**Q: Can I use React with it?**
A: You *can* load React on a page. You *can* also put a jet engine on a bicycle. Both are technically possible, both miss the point.

**Q: Why does a page at `/home` return 404 while `/` works?**
A: Labels. The home page needs `sys:home` + `any:read` to sit at `/`; `sys:head` is what lets it answer at `/home`. Strict grammar, zero vibes-based routing.

**Q: Why is the blog headless? Where are the blog pages?**
A: In your template, where they belong. Anita gives you the `posts` collection, the editor and `/api/posts`; what the blog *looks* like is a design decision, not a default. We are not going to give every visitor the same blue gradient headline.

**Q: Does Anita store anything in SQLite that PocketBase should hold?**
A: Users, roles and your pages. Posts, media, collections and records live in PocketBase. The separation has been tested by a person who once made `css` a page slug on purpose.

**Q: Where are the AI and payment settings?**
A: Gone. A feature without an implementation doesn't get a settings card. AI lives in `/api/agent` (a text file), and payments are not our business.

**Q: Is the readme sassy?**
A: It's honest. The sass is just what honest sounds like when it's been awake since 0.38.

**Q: Is this ready for production?**
A: It's Alpha. Back up your data, don't run it on the school's domain without a helmet, and *please* change the default admin password.

**Q: Can I use this for…?**
A: Yes.

**Q: What if I…?**
A: No gatekeeping.

## License

AGPL-3.0 — free to use, no gatekeep allowed.
