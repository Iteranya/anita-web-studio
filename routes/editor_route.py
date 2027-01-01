import os
from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from data.database import get_db
from data.schemas import CurrentUser
from services.pages import PageService
from services.users import UserService
from src import policy
from src.dependencies import get_current_user
from src.security import issue_csrf_cookie

router = APIRouter(tags=["Raw Editor"])

# --- CONFIG ---
RAW_INDEX_PATH = "static/raw/index.html"


def get_page_service(db: Session = Depends(get_db)) -> PageService:
    return PageService(db)


def get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(db)


# --- HELPER ---
def render_template(file_path: str):
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Editor template not found")
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()
    return HTMLResponse(content)


# --- ROUTES ---

@router.get("/anita/editor/{slug}", response_class=HTMLResponse)
async def raw_editor_view(
    slug: str,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    page_service: PageService = Depends(get_page_service),
    user_service: UserService = Depends(get_user_service),
):
    """Serves the Ace editor — html, css or js — only for users who may edit the page."""
    page = page_service.get_page_by_slug(slug)
    permissions = user_service.get_user_permissions(user.username)

    may_edit = (
        policy.can_access_page(user, permissions, "update", page)
        and policy.has_page_type_permission(permissions, page.type, "update")
    )
    if not may_edit:
        raise HTTPException(status_code=403, detail="You do not have permission to edit this page.")

    response = render_template(RAW_INDEX_PATH)
    issue_csrf_cookie(request, response)
    return response


# --- LEGACY REDIRECTS (old /editor/* → /anita/editor/*) ---

@router.get("/editor/{slug}")
async def legacy_editor_redirect(slug: str):
    return RedirectResponse(url=f"/anita/editor/{slug}", status_code=301)


@router.get("/editor/raw/{slug}")
async def legacy_raw_editor_redirect(slug: str):
    """Legacy URL from the old raw-vs-Aina split."""
    return RedirectResponse(url=f"/anita/editor/{slug}", status_code=301)
