import asyncio
import os
import socket
import sys
import shutil
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, APIRouter, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# --- Configuration & Environment Loading ---
BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

# Load environment variables
load_dotenv(ENV_PATH)

sys.path.append(str(BASE_DIR))

# Import database (after path setup)
from data import database

# Import all route modules
from routes import (
    admin_route,
    auth_route,
    file_route,
    media_route,
    pages_route, 
    public_route,
    roles_route,
    config_route,
    pb_route,
    collections_route,
    editor_route,
    posts_route,
    agent_route,
)

from src.security import csrf_protect_dependency

# --- Port pairing ------------------------------------------------------------
# Convention: CMS port in the 6xxx band, managed PocketBase = CMS + 1000.
DEFAULT_CMS_PORT = 6001
PB_PORT_OFFSET = 1000
_MIN_PORT = 1024
_MAX_PORT = 65535
_MAX_CMS_PORT = _MAX_PORT - PB_PORT_OFFSET  # leaves room for CMS + 1000


def _parse_port_value(value, label: str) -> int:
    try:
        port = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number, got {value!r}.")
    if not (_MIN_PORT <= port <= _MAX_PORT):
        raise ValueError(f"{label} must be between {_MIN_PORT} and {_MAX_PORT}, got {port}.")
    return port


def is_port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def resolve_ports(argv=None, saved=None, ask=None, out=None):
    """Resolve the (CMS port, PocketBase port) pair.

    - ``main.py 6589`` -> (6589, 7589), no prompts.
    - ``main.py`` -> ask both ports; CMS default is the remembered ``anita_port``
      (or 6001), PocketBase default is CMS + 1000 (7001 for the default CMS).
    - ``saved`` is the DB settings dict used for remembered defaults.
    """
    argv = list(sys.argv if argv is None else argv)
    saved = saved or {}
    ask = ask or input
    out = out or print

    if len(argv) > 1:
        cms = _parse_port_value(argv[1], "CMS port")
        if cms > _MAX_CMS_PORT:
            raise ValueError(
                f"CMS port must be <= {_MAX_CMS_PORT} so PocketBase can use CMS + {PB_PORT_OFFSET} ({cms + PB_PORT_OFFSET} is out of range)."
            )
        return cms, cms + PB_PORT_OFFSET

    saved_cms = saved.get("anita_port")
    try:
        default_cms = _parse_port_value(saved_cms, "CMS port")
        if default_cms > _MAX_CMS_PORT:
            raise ValueError
    except ValueError:
        default_cms = DEFAULT_CMS_PORT

    while True:
        raw = ask(f"\n🖥️  Which port for CMS? [{default_cms}]: ").strip()
        if raw == "":
            cms = default_cms
            break
        try:
            cms = _parse_port_value(raw, "CMS port")
            if cms > _MAX_CMS_PORT:
                raise ValueError(f"CMS port must be <= {_MAX_CMS_PORT} so PocketBase can use CMS + {PB_PORT_OFFSET}.")
            break
        except ValueError as exc:
            out(f"❌ {exc}")

    saved_pb = saved.get("pb_port")
    default_pb = cms + PB_PORT_OFFSET
    if str(saved_cms) == str(cms):
        try:
            parsed_saved_pb = _parse_port_value(saved_pb, "PocketBase port")
            if parsed_saved_pb != cms:
                default_pb = parsed_saved_pb
        except ValueError:
            pass
    if default_pb > _MAX_PORT:
        default_pb = cms + PB_PORT_OFFSET

    while True:
        raw = ask(f"📦  Which port for PocketBase? [{default_pb}]: ").strip()
        if raw == "":
            pb = default_pb
        else:
            try:
                pb = _parse_port_value(raw, "PocketBase port")
            except ValueError as exc:
                out(f"❌ {exc}")
                continue
        if pb == cms:
            out(f"❌ CMS and PocketBase cannot share the same port ({cms}). Pick another PocketBase port.")
            continue
        break
    return cms, pb


def apply_port_settings(db, cms_port: int, pb_port: int) -> bool:
    """Persist the CMS/PocketBase port pair. Returns True when managed PB is active."""
    from data import crud

    settings = crud.get_all_settings(db)
    managed = (settings.get("pb_mode") or "managed") != "external"
    crud.save_setting(db, "anita_port", cms_port)
    if managed:
        crud.save_setting(db, "pb_port", pb_port)
        crud.save_setting(db, "pb_url", f"http://127.0.0.1:{pb_port}")
    return managed


def load_saved_ports() -> dict:
    try:
        from data import crud
        db = database.SessionLocal()
        try:
            settings = crud.get_all_settings(db)
            return {"anita_port": settings.get("anita_port"), "pb_port": settings.get("pb_port")}
        finally:
            db.close()
    except Exception:
        return {}


def check_ports_available(cms_port: int, pb_port: int, managed: bool, out=None) -> bool:
    out = out or print
    ok = True
    if is_port_in_use(cms_port):
        out(f"❌ CMS port {cms_port} is already in use. Stop the conflicting process or pick another port.")
        ok = False
    if managed and is_port_in_use(pb_port):
        out(f"❌ PocketBase port {pb_port} is already in use. Stop the conflicting process or pick another port.")
        ok = False
    return ok


def ensure_pocketbase_binary(managed: bool = True, out=None) -> bool:
    """Download the pinned PocketBase binary during CLI setup when managed mode has none.

    Keeps first-run installs self-contained: PocketBase is up before the app serves
    a page, so the template's media + posts get seeded immediately.
    """
    out = out or print
    if not managed:
        return True
    from services import pb_runtime
    if pb_runtime.is_binary_present():
        return True
    key = pb_runtime.pb_manifest.platform_key()
    if not key:
        out("❌ No pinned PocketBase build exists for this platform — download it manually into ./pocketbase/.")
        return False
    out(f"📦 PocketBase binary missing — downloading PocketBase {pb_runtime.pb_manifest.PB_VERSION} ({key})...")
    try:
        result = asyncio.run(pb_runtime.download_binary())
    except Exception as exc:
        out(f"❌ PocketBase download failed: {exc}")
        out("   Retry later from Settings → PocketBase → Download PocketBase.")
        return False
    out(f"✅ PocketBase {result.get('version') or pb_runtime.pb_manifest.PB_VERSION} installed ({result.get('path')}).")
    return True


# --- Interactive Setup Helper ---
def interactive_setup():
    """
    Handles initial setup:
    1. Selects a database template (Theme) if anita.db is missing.
    2. Generates JWT_SECRET if missing from .env.
    """
    
    # 1. Database / Theme Selection
    db_path = BASE_DIR / "anita.db"
    templates_dir = BASE_DIR / "anita-template"

    if not db_path.exists():
        print("\n⚠️  No database found (anita.db).")
        
        # Find .db files in templates folder
        if not templates_dir.exists():
            os.makedirs(templates_dir)
            
        default_template = templates_dir / "anita-default.db"
        if default_template.is_file():
            print(f"📦 Default template found — installing '{default_template.name}' (Anita showcase site)...")
            shutil.copy(default_template, db_path)
            print("✅ Database initialized with the default template.\n")
        else:
            available_templates = sorted(templates_dir.glob("*.db"))

            if not available_templates:
                print("❌ No database templates found in /anita-template folder!")
                print("Please place your template .db files there and restart.")
                sys.exit(1)
            print("🏗️  Welcome to Anita CMS Setup!")
            print("   We need to initialize your database.")
            print("   Since this is a new installation, please select a Starter Template.")
            print("   (This will configure your initial pages, roles, and settings)")

            print("\n📂 Available Starter Templates:")
            for idx, temp in enumerate(available_templates, 1):
                print(f"   [{idx}] {temp.name}")

            selected_index = -1
            while selected_index < 0 or selected_index >= len(available_templates):
                try:
                    choice = input("\nEnter the number of your choice: ")
                    selected_index = int(choice) - 1
                except ValueError:
                    pass

            selected_template = available_templates[selected_index]
            print(f"🔄 Copying '{selected_template.name}' to 'anita.db'...")
            shutil.copy(selected_template, db_path)
            print("✅ Database initialized successfully.\n")
    
    # 2. JWT Secret Generation
    # Reload env in case it was created/modified externally since script start
    load_dotenv(ENV_PATH, override=True)
    
    if not os.getenv("JWT_SECRET"):
        print("🔑 JWT_SECRET not found in .env.")
        gen_choice = input("Generate a secure random secret now? [Y/n]: ").strip().lower()
        
        if gen_choice in ["", "y", "yes", "Y"]:
            secret = secrets.token_hex(32)
            
            # Read current .env content
            content = ""
            if ENV_PATH.exists():
                with open(ENV_PATH, "r") as f:
                    content = f.read()
            
            # Append new secret
            prefix = "\n" if content and not content.endswith("\n") else ""
            with open(ENV_PATH, "a") as f:
                f.write(f"{prefix}JWT_SECRET={secret}\n")
            
            print("✅ Generated new JWT_SECRET and saved to .env.")
            # Reload environment to apply the change immediately
            load_dotenv(ENV_PATH, override=True)
        else:
            print("❌ Cannot proceed without JWT_SECRET. Exiting.")
            sys.exit(1)

# --- Database Lifespan ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    # This code runs on startup
    print("🚀 Application starting up...")
    
    # Ensure tables exist (Safety check, though the copied DB should have them)
    database.Base.metadata.create_all(bind=database.engine)

    # Seed built-in roles (admin/editor/viewer) when the DB has none — a fresh
    # DB created by create_all would otherwise fail first-run setup with
    # "Role 'admin' does not exist".
    try:
        from services.users import ensure_default_roles
        _seed_db = database.SessionLocal()
        try:
            ensure_default_roles(_seed_db)
        finally:
            _seed_db.close()
    except Exception as exc:
        print(f"[Setup] could not seed default roles: {exc}")

    # Managed PocketBase runtime (skipped in tests / when explicitly disabled)
    managed_pb = False
    if os.getenv("ANITA_DISABLE_PB_RUNTIME") != "1":
        try:
            from services import pb_runtime
            db = database.SessionLocal()
            try:
                result = await pb_runtime.start_managed(db)
            finally:
                db.close()
            managed_pb = bool(result.get("started"))
            if not managed_pb:
                print(f"[PocketBase] managed runtime not started: {result.get('reason')}")
        except Exception as exc:
            print(f"❌ [PocketBase] managed runtime failed to start: {exc}")
            raise

    yield # The application runs here

    # This code runs on shutdown
    print("👋 Application shutting down...")
    try:
        from services.pocketbase import aclose_cached_clients
        await aclose_cached_clients()
    except Exception:
        pass
    if managed_pb:
        try:
            from services import pb_runtime
            pb_runtime.stop_managed()
        except Exception:
            pass


# --- FastAPI App Initialization ---
app = FastAPI(
    title="Anita CMS",
    version="1.0.0",
    lifespan=lifespan,
    redirect_slashes=True
)

# --- Middleware ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5469" 
    ],
    allow_credentials=True, 
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=[
        "Content-Type",
        "Authorization",
    ],
)

# --- Static Files ---
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static-directory")
app.mount("/uploads", StaticFiles(directory=BASE_DIR / "uploads"), name="uploads-directory")

# --- API Router Organization ---
api_router = APIRouter(dependencies=[Depends(csrf_protect_dependency)])

# Auth goes before admin so /anita/auth beats the /anita/{slug} view catch-all.
api_router.include_router(auth_route.router, tags=["Authentication"])
api_router.include_router(admin_route.router, tags=["Admin"])
api_router.include_router(editor_route.router, tags=["Editor"])
api_router.include_router(config_route.router, tags=["Config"])
api_router.include_router(pb_route.router, tags=["PocketBase"])
api_router.include_router(pb_route.data_router, tags=["PocketBase Data"])
api_router.include_router(collections_route.router, tags=["PocketBase Schema"])
api_router.include_router(media_route.router, tags=["Media"])
api_router.include_router(media_route.public_router, tags=["Media Public"])
api_router.include_router(file_route.router, tags=["Files"])
api_router.include_router(file_route.public_router, tags=["File Public"])
api_router.include_router(roles_route.router, tags=["Users & Roles"])
api_router.include_router(pages_route.router, tags=["Pages"])
api_router.include_router(posts_route.router, tags=["Posts"])
api_router.include_router(agent_route.router, tags=["Agent"])
api_router.include_router(public_route.router, tags=["Public"])

app.include_router(api_router)
# Anonymous PocketBase pass-through lives outside the CSRF-protected API router.
app.include_router(pb_route.public_router, tags=["PocketBase Public"])


# --- Main Entry Point ---
if __name__ == "__main__":
    # Run the interactive setup (DB template / JWT Gen)
    interactive_setup()

    # Port pair: `main.py 6589` -> CMS 6589 + PocketBase 7589; no arg -> prompt (defaults 6001 / 7001)
    try:
        cms_port, pb_port = resolve_ports(sys.argv, saved=load_saved_ports())
    except ValueError as exc:
        print(f"❌ {exc}")
        sys.exit(1)

    db = database.SessionLocal()
    try:
        managed = apply_port_settings(db, cms_port, pb_port)
    finally:
        db.close()

    if not check_ports_available(cms_port, pb_port, managed):
        sys.exit(1)

    # Fresh install: fetch PocketBase during CLI setup so the first page load already has working media.
    ensure_pocketbase_binary(managed)

    if managed:
        print(f"Starting server on http://127.0.0.1:{cms_port} (managed PocketBase: 127.0.0.1:{pb_port})")
    else:
        print(f"Starting server on http://127.0.0.1:{cms_port} (external PocketBase mode)")
    uvicorn.run("main:app", host="127.0.0.1", port=cms_port, reload=False)