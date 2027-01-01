from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from typing import List
from sqlalchemy.orm import Session

# --- Service, Schema, and Auth Imports ---
from data.database import get_db
from data import schemas
from services.users import UserService, hash_password
from src.dependencies import get_current_user, role_read, role_write, user_read, user_create, user_update, user_delete
from data.schemas import CurrentUser

# --- Dependency Setup ---

def get_user_service(db: Session = Depends(get_db)) -> UserService:
    """Dependency provider for the UserService."""
    return UserService(db)

# --- Router Definition ---
router = APIRouter(prefix="/api/users", tags=["User & Role Management"])

# --- Pydantic Model for Password Resets ---
class PasswordReset(BaseModel):
    new_password: str

# ==========================================
# ROLE MANAGEMENT
# ==========================================

@router.get("/permissions")
def list_permissions(
    admin: CurrentUser = Depends(role_read),
):
    """Return the permission registry (single source of truth for role editors)."""
    from src.permissions import PERMISSIONS

    return {"items": [{"name": name, "description": desc} for name, desc in sorted(PERMISSIONS.items())]}


@router.get("/roles", response_model=List[schemas.Role]) 
def get_roles(
    user_service: UserService = Depends(get_user_service),
    admin: CurrentUser = Depends(role_read),
):
    """List all available roles."""
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this page."
        )
    
    # Get the Dict[str, List[str]] from service
    roles_dict = user_service.get_all_roles()
    
    # Convert Dict to List[Role Object] for the frontend
    return [
        schemas.Role(role_name=k, permissions=v) 
        for k, v in roles_dict.items()
    ]

@router.get("/role_name", response_model=List[str]) # Should be safe??? Eh, it's fine, too much paranoia isn't good for you.
def get_role_name(
    user_service: UserService = Depends(get_user_service),
    user: CurrentUser = Depends(get_current_user),
):
    """List all available role names."""
    if not user:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this page."
        )
    
    roles_dict = user_service.get_all_roles()
    
    return list(roles_dict.keys())


@router.post("/roles", response_model=schemas.Role)
def create_or_update_role(
    role_data: schemas.RoleCreate,
    user_service: UserService = Depends(get_user_service),
    admin: CurrentUser = Depends(role_write),
):
    """
    Create a new role or update permissions for an existing one.
    The service layer handles protection of the 'admin' role.
    """
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this page."
        )
    return user_service.save_role(role_data)

@router.delete("/roles/{role_name}", status_code=status.HTTP_204_NO_CONTENT)
def delete_role(
    role_name: str,
    user_service: UserService = Depends(get_user_service),
    admin: CurrentUser = Depends(role_write),
):
    """
    Delete a role. The service layer protects core roles from deletion.
    """
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this page."
        )
    user_service.delete_role(role_name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ==========================================
# USER MANAGEMENT
# ==========================================

@router.get("/", response_model=List[schemas.User])
def list_users(
    user_service: UserService = Depends(get_user_service),
    admin: CurrentUser = Depends(user_read),
):
    """Returns a list of all users. The password hash is automatically excluded by the Pydantic model."""
    return user_service.get_all_users()

@router.post("/", response_model=schemas.User, status_code=status.HTTP_201_CREATED)
def register_new_user(
    new_user: schemas.UserCreateWithPassword,
    user_service: UserService = Depends(get_user_service),
    admin: CurrentUser = Depends(user_create),
):
    """Admin-only endpoint to create a new user. The service handles validation. Public register exists in auth route"""
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this page."
        )
    
    return user_service.create_user(new_user)

@router.put("/{target_username}", response_model=schemas.User)
def update_user(
    target_username: str,
    update_data: schemas.UserUpdate,
    user_service: UserService = Depends(get_user_service),
    admin: CurrentUser = Depends(user_update),
):
    """
    Update a user's details (role, display name, etc.).
    Note: This endpoint does NOT handle password changes.
    """
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this page."
        )
    return user_service.update_user(username=target_username, user_update=update_data)

@router.put("/{target_username}/password")
def change_user_password(
    target_username: str,
    password_data: PasswordReset,
    user_service: UserService = Depends(get_user_service),
    admin: CurrentUser = Depends(user_update),
):
    """
    Admin-only endpoint to set a new password for any user.
    """
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this page."
        )
    if len(password_data.new_password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters long."
        )

    db_user = user_service.get_user_by_username(target_username)
    db_user.hashed_password = hash_password(password_data.new_password)
    user_service.db.commit()

    return {"message": f"Password for user '{target_username}' has been updated."}

@router.delete("/{target_username}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    target_username: str,
    user_service: UserService = Depends(get_user_service),
    admin: CurrentUser = Depends(user_delete),
):
    """Deletes a user. You cannot delete your own account."""
    # Authorization: Prevent an admin from deleting their own account via the API.
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view this page."
        )
    if target_username == admin.username:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot delete your own account while logged in."
        )
        
    user_service.delete_user(target_username)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

