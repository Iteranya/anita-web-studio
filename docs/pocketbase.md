# PocketBase Integration

Anita Web Studio uses [PocketBase](https://pocketbase.io/) as its data and media
backend. PocketBase is the **single source of truth** for collections and
records — Anita mirrors no collection metadata in SQLite. You can add, rename,
or delete fields directly in the PocketBase dashboard at any time without
breaking Anita.

There are two modes, chosen in **Settings → PocketBase**:

| Mode | What it does |
|---|---|
| `managed` (default) | Anita downloads, runs and provisions its own local PocketBase. Binary lives in `./pocketbase/`, data in `./pb_data/`, loopback only (`127.0.0.1:<pb_port>`). The port is paired with the CMS port: **PocketBase = CMS + 1000** (default pair `6001` / `7001`; `uv run main.py 6589` → PB on `7589`). A busy port is a loud startup error, not a silent random fallback. |
| `external` | Anita connects to a PocketBase you already run, using URL + superuser credentials. Existing deployments keep working unchanged. |

## Managed mode

1. Fresh installs default to `pb_mode=managed` but **no binary is bundled**.
   On first CLI startup (`uv run main.py …`) Anita automatically downloads the
   pinned PocketBase build (`src/pb_manifest.py`), verifies its sha256 before
   installing it, and starts it — a mismatch or download failure aborts the
   install / prints a clear error. **Settings → PocketBase → Download PocketBase**
   remains as the retry button when offline.
2. On startup Anita generates a service superuser
   (`anita@anita.local` + random password), stores it in settings and runs
   `pocketbase superuser upsert … --dir pb_data` before serving.
3. The FastAPI lifespan starts `pocketbase serve --http=127.0.0.1:<port> --dir pb_data`,
   waits for health, then ensures the reserved `media` collection exists.
   Tests set `ANITA_DISABLE_PB_RUNTIME=1`, which skips all of this.
4. **Reveal credentials** (`POST /api/pb/reveal-credentials`, admin only, audited)
   shows the service email/password so you can log in to the PocketBase
   dashboard. **Open dashboard** links to `{pb_url}/_/`.
5. **Reset credentials** rotates the service password (stop → CLI upsert →
   restart). **Restart** bounces the process.

The service superuser token is cached server-side and never sent to the
browser except through the explicit reveal call.

## External mode

Enter the PocketBase URL, superuser email and password under External in
Settings. The password is write-only: `GET /api/config/` masks it as `********`
and posting an empty string or the mask keeps the stored value.

## Data API (`/api/pb/*`)

A scoped, authenticated facade over PocketBase's records API. Every call
requires the `pb:access` permission (admins have it via `*`).

| Method | Path | Maps to |
|---|---|---|
| GET | `/api/pb/collections` | list collections (system `_*` hidden) |
| GET | `/api/pb/collections/{collection}/records` | list (`page`, `perPage`, `sort`, `filter`, `expand`) |
| POST | `/api/pb/collections/{collection}/records` | create |
| GET | `/api/pb/collections/{collection}/records/{id}` | view |
| PATCH / PUT | `/api/pb/collections/{collection}/records/{id}` | update |
| DELETE | `/api/pb/collections/{collection}/records/{id}` | delete |

Guards:

- Collection names must match `^[A-Za-z0-9_]+$`; anything starting with `_`
  (including `_superusers`) is always 404.
- `pb_allowed_collections` (optional list, default empty = all non-system
  collections) can restrict the facade further.
- PocketBase errors map cleanly: 404 → 404, unreachable / not configured →
  503, other PB errors → 502.

## Pages talking to PocketBase

Public pages fetch their PocketBase base URL from the unauthenticated endpoint:

```http
GET /api/config/public
→ { "pb_public_url": "https://db.example.com", "pb_public_proxy": false }
```

Resolution order: explicit `pb_public_url` → `/pb-public` when
`pb_public_proxy=true` → `pb_url`. Pages call `{pb_public_url}/api/...`.

- **Direct (recommended for production):** expose PocketBase itself at a
  public URL and set `pb_public_url`. PocketBase's own API rules decide who
  can read/write what.
- **Proxy (`pb_public_proxy=true`):** Anita forwards anonymous requests from
  `/pb-public/*` to PocketBase. Only paths under `/api/*` are proxied — the
  dashboard (`/_/`) is never reachable through it. Client headers (including
  `Authorization`) are forwarded, Anita cookies are stripped, and the service
  superuser token is **never** attached. This route sits outside the CSRF
  middleware because it is a transparent pass-through to PocketBase's own
  rules.

## Media

Uploads go to the reserved `media` collection via the shared PocketBase
client:

- Upload cap 10 MB, pixel cap 50M (`PIL.Image.MAX_IMAGE_PIXELS`).
- Stored filename is opaque (`<uuid>.webp` or `.jpg`); the original filename
  is kept as `original_name` metadata.
- `friendly_name` / `description` are sanitized (nh3) before PATCH.
- The `media` collection has `listRule=""` (images are publicly readable so
  pages can display them); create/update/delete are admin-only in PB and go
  through Anita with `media:*` permission.
- If someone edits the `media` collection in the PocketBase dashboard and a
  field goes missing, Anita's startup repair **only adds missing fields** —
  it never deletes or rewrites existing ones.

Legacy local files in `uploads/media/` are still served by `GET /media/{filename}`;
otherwise Anita 302-redirects to the PocketBase file URL.

## Security notes

- Managed PocketBase binds `127.0.0.1` only. Never expose it directly unless
  you put it behind TLS.
- The service superuser is for Anita; give real editors their own PocketBase
  users/roles.
- Backups = `anita.db` + `pb_data/` (managed) or whatever your external
  PocketBase uses. Both `pocketbase/` and `pb_data/` are gitignored.
- Binary downloads are pinned by version + sha256
  (`src/pb_manifest.py`); updating PocketBase means updating that manifest.
