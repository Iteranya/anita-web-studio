# Template cleanup list (deferred)

`anita-template/anita-default.db` (and `tests/fixtures/anita-default.db`) are **not modified yet** — Phase 1B only detaches Markdown/blog in code. When the new template is built (after the upgrade work), apply this list:

## Pages

Remove:
- `hello-world` (markdown)
- `default-page` (markdown)
- `blog-template` (html, blog template)
- `blog` (html, blog home)

Keep:
- `anita-home` (html) — labels: `sys:home`, `any:read` (drop `sys:theme`)
- `example` (html)

## Labels (table)

Remove (unused after cleanup):
- `sys:theme` (never read by code — zombie label)
- `sys:template` (markdown SSR template — detached)
- `main:blog`
- `editor:create`, `editor:delete`, `editor:read`, `editor:update` (none attached to kept pages)

Keep / recreate on demand:
- `any:read`
- `sys:home`
- `sys:head`

## Roles

| role | permissions (new preset) |
|---|---|
| `admin` | `["*"]` |
| `editor` | `["page:create","page:read","page:update","page:delete","html:create","html:read","html:update","html:delete","media:read","media:create","media:update","media:delete"]` |
| `viewer` | `[]` |

Currently the template still has `editor: ["media:upload", "page:create"]` (`media:upload` is handled by the alias `media:create`, but the preset is stale).

## Schema note

`pages.markdown` column: legacy, untouched (no destructive migration). Detached from all API schemas; drop it with the Phase 3 migration runner.

## Old installs

- Pages with `type = 'markdown'` remain in old DBs but are no longer served or previewed (404) and cannot be edited through the API.
- Labels `sys:theme` / `sys:template` still stored on old pages will be rejected on the next label save (strict grammar) — remove them before re-saving.
