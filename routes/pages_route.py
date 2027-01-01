from fastapi import APIRouter, Depends, HTTPException, Response, status
from typing import List, Optional
from sqlalchemy.orm import Session

from data.database import get_db
from data import schemas
from data.schemas import CurrentUser
from services.pages import PageService
from services.users import UserService
from src import dependencies as dep
from src import policy
from src.audit import logger

# TODO: Figure out what the user can fetch *before* fetching from database for performance.

# --- Dependency Setup ---

def get_page_service(db: Session = Depends(get_db)) -> PageService:
    return PageService(db)

def get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(db)

router = APIRouter(prefix="/api/pages", tags=["Pages"])

# --- Helper Logic ---

def _prepare_labels(labels, user_service: UserService, permissions, old_labels=None):
    """
    Normalize -> enforce the sys-label rule -> strict grammar validation.
    Returns the cleaned list; raises 403/400 HTTP errors.
    """
    try:
        normalized = policy.normalize_labels(labels)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if old_labels is not None and not policy.can_manage_sys_labels(permissions):
        if policy.sys_labels(normalized) != policy.sys_labels(old_labels):
            raise HTTPException(status_code=403, detail="Only admins can change system labels.")

    try:
        return policy.validate_labels(normalized, user_service.get_all_roles().keys())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _list_visible(pages, user, user_service: UserService):
    permissions = user_service.get_user_permissions(user.username) if user else []
    return policy.filter_readable_pages(user, permissions, pages)

# ----------------------------------------------------
# 📄 PAGES CRUD (HTML only)
# ----------------------------------------------------

@router.post("/", response_model=schemas.Page, status_code=status.HTTP_201_CREATED)
def create_page(
    page_in: schemas.PageCreate,
    page_service: PageService = Depends(get_page_service),
    user_service: UserService = Depends(get_user_service),
    user: CurrentUser = Depends(dep.get_current_user),
):
    # 0. Enforce Default Type (pages are HTML-only; the schema rejects anything else)
    if not page_in.type:
        page_in.type = "html"

    permissions = user_service.get_user_permissions(user.username)

    # 1. Base Page Permission
    if not policy.has_permission(permissions, "page:create"):
        raise HTTPException(status_code=403, detail="You do not have permission to create pages.")

    # 2. Type Specific Permission
    if not policy.has_page_type_permission(permissions, page_in.type, "create"):
        raise HTTPException(
            status_code=403,
            detail=f"You do not have permission to create {page_in.type} pages."
        )

    # 3. Labels: sys-label rule + strict grammar
    page_in.labels = _prepare_labels(page_in.labels, user_service, permissions, old_labels=[])

    # 4. Seed 'custom' data from the optional default-page template
    default_page = page_service.find_page_by_slug("default-page")
    if default_page and default_page.custom:
        page_in.custom = default_page.custom

    page_in.author = user.username
    logger.info(f"User {user.username} creating {page_in.type} page: {page_in.slug}")
    return page_service.create_new_page(page_data=page_in)


@router.get("/list", response_model=List[schemas.PageData])
def list_pages(
    skip: int = 0,
    limit: int = 100,
    page_service: PageService = Depends(get_page_service),
    user_service: UserService = Depends(get_user_service),
    user: Optional[CurrentUser] = Depends(dep.optional_user),
):
    all_pages = page_service.get_all_pages(skip=skip, limit=limit)
    return _list_visible(all_pages, user, user_service)


@router.get("/list/{page_type}", response_model=List[schemas.PageData])
def list_pages_by_type(
    page_type: str,
    skip: int = 0,
    limit: int = 100,
    page_service: PageService = Depends(get_page_service),
    user_service: UserService = Depends(get_user_service),
    user: Optional[CurrentUser] = Depends(dep.optional_user),
):
    """List pages of one authored type: html, css or js."""
    if page_type not in schemas.ALLOWED_PAGE_TYPES:
        raise HTTPException(status_code=404, detail="Unknown page type.")
    typed_pages = page_service.list_page_by_type(page_type, skip=skip, limit=limit)
    return _list_visible(typed_pages, user, user_service)


@router.get("/{slug}", response_model=schemas.Page)
def get_page(
    slug: str,
    page_service: PageService = Depends(get_page_service),
    user_service: UserService = Depends(get_user_service),
    user: Optional[CurrentUser] = Depends(dep.optional_user),
):
    page = page_service.get_page_by_slug(slug)

    # 1. Public Access
    if policy.can_read_page(None, None, page):
        return page

    if not user:
        raise HTTPException(status_code=401, detail="Authentication required")

    user_permissions = user_service.get_user_permissions(user.username)

    # 2. Access Rights (read — or update, since the editor loads the page it edits)
    if policy.can_read_page(user, user_permissions, page):
        return page
    if policy.can_access_page(user, user_permissions, "update", page):
        return page

    raise HTTPException(status_code=404, detail="Page not found")


@router.put("/{slug}", response_model=schemas.Page)
def update_page(
    slug: str,
    page_update: schemas.PageUpdate,
    page_service: PageService = Depends(get_page_service),
    user_service: UserService = Depends(get_user_service),
    user: CurrentUser = Depends(dep.get_current_user),
):
    """
    Updates page metadata or content.
    Checks BOTH page ownership/labels AND page-type capability.
    """
    db_page = page_service.get_page_by_slug(slug)
    user_permissions = user_service.get_user_permissions(user.username)

    # 1. Access Rights (Can I touch this page?)
    if not policy.can_access_page(user, user_permissions, "update", db_page):
        raise HTTPException(status_code=403, detail="Permission denied for this page.")

    # 2. Capability Rights (Can I edit this page's type?)
    if not policy.has_page_type_permission(user_permissions, db_page.type, "update"):
        raise HTTPException(
            status_code=403,
            detail=f"You lack permission to update {db_page.type} content."
        )

    # 3. Type Change Check
    if page_update.type and page_update.type != db_page.type:
        if not policy.has_page_type_permission(user_permissions, page_update.type, "create"):
            raise HTTPException(
                status_code=403,
                detail=f"You lack permission to change page type to {page_update.type}."
            )

    # 4. Label rules
    if page_update.labels is not None and "labels" in page_update.model_fields_set:
        page_update.labels = _prepare_labels(
            page_update.labels, user_service, user_permissions,
            old_labels=policy.label_names(db_page),
        )

    logger.info(f"User '{user.username}' updating page '{slug}'")
    return page_service.update_existing_page(slug=slug, page_update_data=page_update)


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT)
def delete_page(
    slug: str,
    page_service: PageService = Depends(get_page_service),
    user_service: UserService = Depends(get_user_service),
    user: CurrentUser = Depends(dep.get_current_user),
):
    db_page = page_service.get_page_by_slug(slug)
    user_permissions = user_service.get_user_permissions(user.username)

    # 1. System pages cannot be deleted by non-admins
    if policy.sys_labels(policy.label_names(db_page)) and not policy.can_manage_sys_labels(user_permissions):
        raise HTTPException(status_code=403, detail="System pages cannot be deleted.")

    # 2. Access Rights
    if not policy.can_access_page(user, user_permissions, "delete", db_page):
        raise HTTPException(status_code=403, detail="Permission denied")

    # 3. Capability Rights
    if not policy.has_page_type_permission(user_permissions, db_page.type, "delete"):
        raise HTTPException(
            status_code=403,
            detail=f"You lack permission to delete {db_page.type} pages."
        )

    logger.info(f"User {user.username} deleted page: {slug}")
    page_service.delete_page_by_slug(slug)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

# ----------------------------------------------------
# ✏️ SPECIALIZED UPDATES
# ----------------------------------------------------

@router.put("/{slug}/source", response_model=schemas.Page)
@router.put("/{slug}/html", response_model=schemas.Page, include_in_schema=False)
def update_page_source(
    slug: str,
    page_update: schemas.PageUpdateHTML,
    page_service: PageService = Depends(get_page_service),
    user_service: UserService = Depends(get_user_service),
    user: CurrentUser = Depends(dep.get_current_user),
):
    """Update a page's authored source (html/css/js). `/html` is a legacy alias."""
    db_page = page_service.get_page_by_slug(slug)
    page_type = db_page.type

    user_permissions = user_service.get_user_permissions(user.username)

    # 1. Access Rights
    if not policy.can_access_page(user, user_permissions, "update", db_page):
        raise HTTPException(status_code=403, detail="Permission denied")

    # 2. Capability Rights (per page type: html:update / css:update / js:update)
    if not policy.has_page_type_permission(user_permissions, page_type, "update"):
        raise HTTPException(status_code=403, detail=f"Missing '{page_type}:update' permission.")

    # 3. Label rules
    if page_update.labels is not None and "labels" in page_update.model_fields_set:
        page_update.labels = _prepare_labels(
            page_update.labels, user_service, user_permissions,
            old_labels=policy.label_names(db_page),
        )

    return page_service.update_existing_page_html(slug=slug, page_update_data=page_update)
