import html as html_lib
import os
from fastapi import APIRouter, HTTPException, Request, status, Response, Form, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from datetime import timedelta
from sqlalchemy.orm import Session
from data.database import get_db 
from data import schemas
from services.auth import AuthService
from services.users import UserService
from services.config import ConfigService
from src.audit import logger
from src.ratelimit import is_limited, record_failure, reset, retry_after
from src.security import issue_csrf_cookie

def get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(db)

def get_auth_service(user_service: UserService = Depends(get_user_service)) -> AuthService:
    return AuthService(user_service)

# --- Router Setup ---
router = APIRouter(tags=["Auth"])

AUTH_DIR = "static/auth"
SPA_VIEWS = {"login","setup","register"}

# --- HELPERS ---

def is_system_initialized(user_service: UserService) -> bool:
    return len(user_service.get_all_users()) > 0

def is_production() -> bool:
    """Simple check to determine if we should enforce HTTPS only cookies."""
    return os.getenv("APP_ENV", "dev").lower() in ["prod", "production"]

def render_auth_page(slug: str, favicon: str = "/favicon.ico"):
    """
    Server-side render: reads the shell HTML, injects the view partial for the
    requested slug, and returns one complete page. No HTMX, no client-side view
    loading — the same one-full-HTML-per-navigation model as the Studio shell.
    """
    shell_path = os.path.join(AUTH_DIR, "index.html")
    view_path = os.path.join(AUTH_DIR, "views", f"{slug}.html")

    if not os.path.exists(shell_path) or not os.path.exists(view_path):
        return HTMLResponse("View not found", status_code=404)

    with open(shell_path, "r", encoding="utf-8") as f:
        shell = f.read()
    with open(view_path, "r", encoding="utf-8") as f:
        view = f.read()

    html = shell.replace("<!-- AUTH_VIEW -->", view)
    fav_href = html_lib.escape(favicon or "/favicon.ico", quote=True)
    html = html.replace("<!-- FAVICON_LINK -->", f'<link rel="icon" href="{fav_href}">')
    response = HTMLResponse(html)
    response.headers["Cache-Control"] = "no-store, max-age=0"
    return response

# --- VIEWS ---

@router.get("/anita/auth")
async def serve_auth_page(user_service: UserService = Depends(get_user_service)):
    if not is_system_initialized(user_service):
        return RedirectResponse(url="/anita/auth/setup", status_code=status.HTTP_302_FOUND)
    
    return RedirectResponse("/anita/auth/login")

@router.get("/anita/auth/check-setup")
async def check_setup(user_service: UserService = Depends(get_user_service)):
    """
    Client-side helper to check if the app needs to run the setup flow.
    NOTE: must stay declared BEFORE /auth/{slug}, otherwise {slug} swallows it.
    """
    return {
        "initialized": is_system_initialized(user_service)
    }

@router.get("/anita/auth/{slug}", response_class=HTMLResponse)
async def auth_router(slug: str, request: Request, db: Session = Depends(get_db)):
    if slug not in SPA_VIEWS:
        raise HTTPException(status_code=404, detail="Page not found")

    favicon = (ConfigService(db).get_setting_value("favicon", "") or "").strip() or "/favicon.ico"
    response = render_auth_page(slug, favicon=favicon)
    issue_csrf_cookie(request, response)
    return response


# --- LEGACY REDIRECTS (old /auth/* → /anita/auth/*, GET pages only) ---

@router.get("/auth")
async def legacy_auth_root():
    return RedirectResponse(url="/anita/auth", status_code=301)


@router.get("/auth/{slug}")
async def legacy_auth_view(slug: str):
    if slug in SPA_VIEWS:
        return RedirectResponse(url=f"/anita/auth/{slug}", status_code=301)
    raise HTTPException(status_code=404, detail="Page not found")


# --- ROUTES ---

@router.post("/anita/auth/login")
async def login_for_access_token(
    request: Request,
    response: Response,
    username: str = Form(...),
    password: str = Form(...),
    remember_me: bool = Form(False),
    auth_service: AuthService = Depends(get_auth_service)
):
    # 0. Rate limit failed attempts per (client ip, username)
    client_ip = request.client.host if request.client else "unknown"
    limit_key = f"{client_ip}|{username.strip().lower()}"
    if is_limited(limit_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
            headers={"Retry-After": str(retry_after(limit_key))},
        )

    # 1. Authenticate using the AuthService
    user = auth_service.authenticate_user(username, password)
    if not user:
        record_failure(limit_key)
        logger.warn(f"Login failed for user '{username}' from {client_ip}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )

    reset(limit_key)
    logger.info(f"Login succeeded for user '{username}' from {client_ip}")

    # 2. Define Expiry based on "Remember Me"
    # The default expiry is handled within the AuthService, so we only need to
    # provide a value if we want to override it.
    expires_in = timedelta(days=7) if remember_me else None
    
    # 3. Create Token using the AuthService
    # The service now takes the Pydantic User model directly
    access_token = auth_service.create_access_token(
        user=user, 
        expires_delta=expires_in
    )

    # Calculate max_age for the cookie
    if expires_in:
        max_age = int(expires_in.total_seconds())
    else:
        # Use the default from the auth service
        max_age = auth_service.ACCESS_TOKEN_EXPIRE_MINUTES * 60

    # 4. Set Secure Cookie
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=is_production(), 
        samesite="lax",
        max_age=max_age,
    )
    
    return {"status": "success", "role": user.role}

@router.post("/anita/auth/logout")
async def logout(response: Response):
    response.delete_cookie("access_token")
    return {"status": "success"}


@router.post("/anita/auth/setup")
async def setup_admin_account(
    username: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...),
    user_service: UserService = Depends(get_user_service)
):
    # Security: Double-check prevents overwriting if multiple people hit the endpoint
    if is_system_initialized(user_service):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System is already initialized. Please login."
        )

    # Defensive: make sure the built-in roles exist (covers DBs created before seeding)
    from services.users import ensure_default_roles
    ensure_default_roles(user_service.db)
    
    # Input Validation
    if password != confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passwords do not match"
        )
    
    if len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters"
        )

    # Create the first user (Admin) using the UserService
    # The service handles password hashing and validation.
    admin_user_data = schemas.UserCreateWithPassword(
        username=username,
        password=password,
        role="admin", 
        display_name="System Admin",
        # other fields can have defaults in the Pydantic model
    )
    
    # The create_user method in the service will handle potential
    # username conflicts and other business logic.
    user_service.create_user(admin_user_data)
    
    return {
        "status": "success",
        "message": "Admin account created successfully. You may now login."
    }



@router.post("/anita/auth/register", status_code=status.HTTP_201_CREATED)
async def register_user(
    username: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(...),
    display_name: str = Form(None), # Optional
    user_service: UserService = Depends(get_user_service),
    db: Session = Depends(get_db),
):
    """
    Public endpoint to register a new account — only when the admin has
    enabled `allow_registration` in the system config. Role is enforced as 'viewer'.
    """
    # 0. Registration switch (off by default)
    if not ConfigService(db).get_setting_value("allow_registration", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registration is disabled.",
        )

    # 1. Input Validation
    if password != confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passwords do not match"
        )

    if len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters"
        )

    # 2. Prepare Data
    new_user_data = schemas.UserCreateWithPassword(
        username=username,
        password=password,
        role="viewer", 
        display_name=display_name or username
    )

    # 3. Call Service
    # The service handles hashing and username uniqueness checks
    try:
        created_user = user_service.create_user(new_user_data)
    except HTTPException as e:
        # Pass through service-level exceptions (like Username taken)
        raise e

    return {
        "status": "success",
        "message": "User registered successfully",
        "username": created_user.username
    }
