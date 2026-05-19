"""Auth API — migrated to centralised auth service.

Local login endpoint removed. Users authenticate via AUTH_SERVICE_URL/auth/login.
"""
from fastapi import APIRouter, Depends
from app.auth import get_current_user
from auth_client import AuthenticatedUser

router = APIRouter()


@router.get("/me")
async def me(current_user: AuthenticatedUser = Depends(get_current_user)):
    return {"sub": current_user.sub, "grants": current_user.grants}


# NOTE: POST /login removed — authenticate via AUTH_SERVICE_URL/auth/login
