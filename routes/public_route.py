import hashlib
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from data.database import get_db
from data import schemas
from services.config import ConfigService
from services.pages import PageService
from services.pocketbase import resolve_public_pb_url

# --- Dependency Setup ---
def get_page_service(db: Session = Depends(get_db)) -> PageService:
    return PageService(db)

router = APIRouter(tags=["Public"])

# ==========================================
# 🖼️ HTML SERVING ROUTES (HTML pages only)
# ==========================================

@router.get("/", response_class=HTMLResponse)
def serve_home_page(page_service: PageService = Depends(get_page_service)):
    """Serves the page labeled as 'home'."""
    page = page_service.get_first_page_by_labels(['sys:home','any:read'])
    if not page:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Critical: Home page not configured, notify site owner.")

    return HTMLResponse(content=page.html, status_code=200)

# ==========================================
# 🚀 PUBLIC API ROUTES
# ==========================================

@router.get("/api/config/public")
def public_config(db: Session = Depends(get_db)):
    """Public runtime config for pages: the PocketBase base URL to talk to."""
    settings = ConfigService(db).get_all_settings()
    return {
        "pb_public_url": resolve_public_pb_url(settings),
        "pb_public_proxy": bool(settings.get("pb_public_proxy", False)),
    }

@router.get("/api/{slug}", response_model=schemas.Page)
def serve_generic_page(slug: str, page_service: PageService = Depends(get_page_service)):
    page = page_service.get_page_by_slug(slug)
    if not page.labels or not {'sys:head', 'any:read'}.issubset(label.name for label in page.labels):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found in this category.")
    return page

@router.get("/api/{main}/{slug}", response_model=schemas.Page)
def api_get_any_page(main:str, slug: str, page_service: PageService = Depends(get_page_service)):
    page = page_service.get_page_by_slug(slug)

    if not page.labels or not {f'main:{main}', 'any:read'}.issubset(label.name for label in page.labels):
         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found in this category.")

    return page

@router.get("/favicon.ico", include_in_schema=False)
async def get_favicon():
    return FileResponse("static/assets/favicon.ico", media_type="image/x-icon")


@router.get("/quiz", response_class=HTMLResponse)
def serve_quiz_page(request: Request):
    """Serves quiz page with PocketBase URL injected from CMS config."""
    service = ConfigService(next(get_db()))
    pb_url = service.get_setting_value("pb_url") or "http://localhost:8090"
    templates = Jinja2Templates(directory="static/competition")
    return templates.TemplateResponse(
        "index.html",
        {"request": request, "api_base": pb_url}
    )

# ==========================================
# 🚀 DYNAMIC ROUTES
# ==========================================

def _serve_html_page(page) -> HTMLResponse:
    """Public serving is HTML-only (Markdown/blog was detached in Phase 1B)."""
    if page.type != "html":
        raise HTTPException(status_code=404, detail="Page not found")
    return HTMLResponse(content=page.html, status_code=200)


_ASSET_CONTENT_TYPES = {
    "css": "text/css; charset=utf-8",
    "js": "text/javascript; charset=utf-8",
}


def _serve_asset_page(page, kind: str, request: Request) -> Response:
    """Serve a css/js page body: public iff labeled any:read, cached via ETag."""
    if page.type != kind:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found")
    if "any:read" not in {label.name for label in page.labels}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found")

    body = page.html or ""
    etag = '"' + hashlib.sha256(f"{page.updated}|{body}".encode("utf-8")).hexdigest()[:16] + '"'
    headers = {
        "ETag": etag,
        "Cache-Control": "public, max-age=60, must-revalidate",
        "X-Content-Type-Options": "nosniff",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(content=body, media_type=_ASSET_CONTENT_TYPES[kind], headers=headers)


@router.get("/css/{slug}")
def serve_css_asset(
    slug: str,
    request: Request,
    page_service: PageService = Depends(get_page_service),
):
    """Serve a CSS asset page at /css/{slug} (public when labeled any:read)."""
    return _serve_asset_page(page_service.get_page_by_slug(slug), "css", request)


@router.get("/js/{slug}")
def serve_js_asset(
    slug: str,
    request: Request,
    page_service: PageService = Depends(get_page_service),
):
    """Serve a JS asset page at /js/{slug} (public when labeled any:read)."""
    return _serve_asset_page(page_service.get_page_by_slug(slug), "js", request)


@router.get("/{slug}", response_class=HTMLResponse)
def serve_top_level_page(
    slug: str,
    page_service: PageService = Depends(get_page_service),
):
    page = page_service.get_page_by_slug(slug)

    label_names = {label.name for label in page.labels}
    required_labels = {"sys:head", "any:read"}

    if not required_labels.issubset(label_names):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found")

    return _serve_html_page(page)


@router.get("/{main}/{slug}", response_class=HTMLResponse)
def serve_any_post(slug: str, main:str, page_service: PageService = Depends(get_page_service)):
    """Serves a single HTML page under a main:* group."""
    if main == slug:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found.")

    # 1. Fetch the actual content page
    page = page_service.get_page_by_slug(slug)

    # 2. Security/Logic Check
    if not page.labels or not {f'main:{main}', 'any:read'}.issubset(label.name for label in page.labels):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found.")

    return _serve_html_page(page)
