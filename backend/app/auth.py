"""Auth module — migrated to centralised auth service.

JWT validation is handled by AuthMiddleware added to main.py.
Local in-memory USERS dict, token creation, and jose/passlib are removed.
"""
from fastapi import HTTPException, Request
from auth_client import AuthenticatedUser


async def get_current_user(request: Request) -> AuthenticatedUser:
    """Return the authenticated user from request state.

    AuthMiddleware validates the JWT and populates request.state.user.
    Returns AuthenticatedUser with .sub (UUID str) and .grants (list[str]).
    """
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user
