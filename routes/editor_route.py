import os
import re
from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.responses import HTMLResponse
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
def render_template(file_path: str, context: dict = None):
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Editor template not found")

    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    if context:
        for key, value in context.items():
            pattern = re.compile(r"{{\s*" + re.escape(key) + r"\s*}}")
            content = pattern.sub(str(value), content)

    return HTMLResponse(content)


# --- ROUTES ---

@router.get("/editor/raw/{slug}", response_class=HTMLResponse)
async def raw_editor_view(
    slug: str,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    page_service: PageService = Depends(get_page_service),
    user_service: UserService = Depends(get_user_service),
):
    """Serves the raw (Ace) HTML editor — only for users who may edit the page."""
    page = page_service.get_page_by_slug(slug)
    permissions = user_service.get_user_permissions(user.username)

    may_edit = (
        policy.can_access_page(user, permissions, "update", page)
        and policy.has_page_type_permission(permissions, page.type, "update")
    )
    if not may_edit:
        raise HTTPException(status_code=403, detail="You do not have permission to edit this page.")

    response = render_template(RAW_INDEX_PATH, {"slug": slug})
    issue_csrf_cookie(request, response)
    return response
