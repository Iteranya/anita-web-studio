# file: routes/admin_route.py

import html as html_lib
import os
import re
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from data.database import get_db
from data.schemas import CurrentUser
from services.config import ConfigService
from services.pages import PageService
from services.users import UserService
from src import dependencies as dep
from src.policy import can_view_page
from src.security import issue_csrf_cookie

router = APIRouter(tags=["Anita"])
ADMIN_DIR = "static/anita"


def get_page_service(db: Session = Depends(get_db)) -> PageService:
    return PageService(db)


def get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(db)


VIEW_SLUG_RE = re.compile(r"^[a-z0-9_-]+$")


def render_admin_page(view_slug: str, user=None, favicon: str = "/favicon.ico") -> HTMLResponse:
    """
    Reads the shell HTML, injects the view partial server-side, and returns a
    complete page. No HTMX, no client-side routing — one full HTML page per navigation.
    """
    shell_path = os.path.join(ADMIN_DIR, "index.html")
    view_path = os.path.join(ADMIN_DIR, "views", f"{view_slug}.html")

    if not os.path.exists(shell_path):
        return HTMLResponse("Studio shell not found", status_code=500)

    with open(shell_path, "r", encoding="utf-8") as f:
        shell = f.read()
    with open(view_path, "r", encoding="utf-8") as f:
        view_content = f.read()

    display_name = ""
    if user is not None:
        display_name = getattr(user, "display_name", None) or user.username

    html = shell.replace("<!-- VIEW_CONTENT -->", view_content)
    html = html.replace("<!-- ACTIVE_TAB -->", html_lib.escape(view_slug))
    html = html.replace("<!-- USER_NAME -->", html_lib.escape(display_name))
    fav_href = html_lib.escape(favicon or "/favicon.ico", quote=True)
    html = html.replace("<!-- FAVICON_LINK -->", f'<link rel="icon" href="{fav_href}">')

    return HTMLResponse(html)


@router.get("/anita")
async def admin_root():
    return RedirectResponse("/anita/dashboard")


@router.get("/anita/{slug}")
async def admin_page(
    slug: str,
    request: Request,
    user_service: UserService = Depends(get_user_service),
    user: Optional[CurrentUser] = Depends(dep.optional_user),
    db: Session = Depends(get_db),
):
    # Auth gate
    if not user:
        return RedirectResponse(url="/anita/auth", status_code=302)

    # A view is valid iff its partial exists (slug charset blocks path traversal).
    if not VIEW_SLUG_RE.match(slug):
        raise HTTPException(status_code=404, detail="Content not available")
    view_path = os.path.join(ADMIN_DIR, "views", f"{slug}.html")
    if not os.path.exists(view_path):
        raise HTTPException(status_code=404, detail="Content not available")

    favicon = (ConfigService(db).get_setting_value("favicon", "") or "").strip() or "/favicon.ico"
    response = render_admin_page(slug, user, favicon=favicon)
    issue_csrf_cookie(request, response)
    return response


@router.get("/anita/preview/{slug}", response_class=HTMLResponse)
def serve_any_post(
    slug: str,
    page_service: PageService = Depends(get_page_service),
    user_service: UserService = Depends(get_user_service),
    user: Optional[CurrentUser] = Depends(dep.optional_user),
):
    if not user:
        return RedirectResponse(url="/anita/auth", status_code=302)

    page = page_service.get_page_by_slug(slug)

    permissions = user_service.get_user_permissions(user.username)
    if not can_view_page(user, permissions, page):
        raise HTTPException(status_code=404, detail="Page not found")

    # Pages are HTML-only (Markdown/blog was detached in Phase 1B)
    if page.type != "html":
        raise HTTPException(status_code=404, detail="Page not found")

    return HTMLResponse(content=page.html, status_code=200)
