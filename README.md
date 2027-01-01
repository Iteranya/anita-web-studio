# Anita Web Studio

A self-hosted web development kit for freelancers — HTML pages you author in a
small Studio, PocketBase as the data/media backend, and zero build step at
runtime.

- License: [AGPL-3.0](https://www.gnu.org/licenses/agpl-3.0)
- Stack: FastAPI · SQLAlchemy · PocketBase · plain HTML/JS (Alpine + HTMX)
- Status: Alpha — here be dragons.

## What it is

Anita is **not a CMS for clients to poke at**. It is a delivery studio for the
developer: you create pages, wire access rules, and hand over a fast, static-looking
site. Everything about the editing surface is yours.

| Piece | Runs on | Notes |
|---|---|---|
| Pages | SQLite (`anita.db`) | HTML pages at `/{slug}` / `/{main}/{slug}`; CSS/JS asset pages at `/css/{slug}` / `/js/{slug}` |
| Data & media | **PocketBase** | managed (Anita runs a local binary) or external (your own instance) |
| Permissions | RBAC + label-based ABAC | roles → `page:*`, `html:*`, `media:*`, `pb:*` …; pages carry labels (`any:read`, `sys:head`, `main:<group>`, `<role>:<verb>`) |
| Studio UI | Vanilla JS + hand-written CSS (no framework/build step) | served from `/anita/*`, `/anita/auth/*` and `/anita/editor/{slug}` |
| Static assets | self-hosted | Tailwind compiled to one CSS file, Nunito + Font Awesome fonts, Alpine/HTMX/Ace vendored under `static/vendor/` — the Studio shells make **zero network requests** |

Markdown/blog/Aina/Asta/Hikarin were detached and removed in v2. Data shapes and
media live in PocketBase; pages are HTML only.

## Documentation

- [`docs/code-assets.md`](docs/code-assets.md) — CSS / JS asset pages, `/css/{slug}` & `/js/{slug}`
- **Agent guide** — `GET /api/agent` (markdown) and `GET /api/agent.json` for AI agents building a site through the API
- [`docs/permissions.md`](docs/permissions.md) — permission registry, label grammar, policy layer
- [`docs/pocketbase.md`](docs/pocketbase.md) — managed vs external mode, data API, media, security
- [`docs/blog.md`](docs/blog.md) — PocketBase-backed posts + markdown editor (headless `/api/posts`)
- [`docs/collections.md`](docs/collections.md) — PocketBase collections & records browser
- [`docs/TEMPLATE_CLEANUP.md`](docs/TEMPLATE_CLEANUP.md) — what still needs trimming from the starter template
- [`PLEASE_README.md`](PLEASE_README.md) — legacy design writing from the 0.38 era (kept for posterity)

## Installation

Anita uses [uv](https://docs.astral.sh/uv/) — `uv.lock` is the source of truth.

```bash
# 1. Clone
git clone https://github.com/Iteranya/anita-web-studio.git
cd anita-web-studio

# 2. Install dependencies (creates/uses .venv)
uv sync --frozen

# 3. Configuration (optional — main.py generates JWT_SECRET interactively)
cp example.env .env

# 4. Run
uv run python main.py
# → http://127.0.0.1:5469/admin
```

Environment variables (see `example.env`):

| Variable | Purpose |
|---|---|
| `JWT_SECRET` | session signing secret (required) |
| `DATABASE_URL` | SQLAlchemy URL; defaults to `<repo>/anita.db` |
| `APP_ENV` | `production` enables `Secure` cookies |
| `ANITA_DISABLE_PB_RUNTIME` | `1` disables the managed PocketBase lifecycle (tests) |

First run copies a starter database from `anita-template/` if `anita.db` is
missing.

### PocketBase in managed mode

Fresh installs default to `pb_mode=managed`, but no binary is bundled: open
**Settings → PocketBase** and press **Download PocketBase** (pinned version +
sha256 verified, see `src/pb_manifest.py`). Anita then runs it loopback-only in
`./pocketbase/` with data in `./pb_data/`.

## Frontend assets (offline-capable)

| Asset | Where | How it's used |
|---|---|---|
| Studio CSS | `static/vendor/anita.css` | compiled Tailwind (v3.4.x) — rebuild with `tools/build_studio_css.sh` if you add classes |
| Fonts | `static/vendor/fonts.css` + `fonts/nunito/*.woff2` | self-hosted Nunito (variable), `font-display: swap` |
| Icons | `static/vendor/fontawesome/` | self-hosted Font Awesome 6.4.0 (solid/regular) |
| Alpine / HTMX / Ace | `static/vendor/` | pinned versions, see `static/vendor/VERSIONS.md` |
| Opt-in Tailwind for *your* pages | `static/vendor/tailwind/tailwind.js` | local Tailwind Play script — link it in a page to use utility classes with no external request (dev-grade: compiles in the browser) |

`tools/` holds dev-only helpers (`build_studio_css.sh`, `tailwind.config.js`,
`tree.py`, `seedmakinghelper.py`).

## Roadmap (high level)

- Phase 4 — Collections 2.0 + first-class Presets (schema blueprints with rules, export/import)
- Later — SSG export, template rebuild, event bus

## Q&A

Q: Is this a CMS?
A: *deep sigh* It used to be, but no, not anymore.

Q: Is this project ready for production?
A: No.

Q: Can I use this for…?
A: Yes.

Q: What if I…?
A: No gatekeeping.

## License

AGPL-3.0 — free to use, no gatekeep allowed.
