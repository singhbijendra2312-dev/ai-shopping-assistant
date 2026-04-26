"""
app/core/dependencies.py
─────────────────────────
Reusable FastAPI dependencies.

  require_api_key  — validates X-API-Key header, returns client_id
  require_admin    — validates X-Admin-Secret header
"""

from fastapi import Header, HTTPException, status
from app.core.config import settings
from app.services import auth_service


async def require_api_key(x_api_key: str = Header(..., description="Your API key (sk-...)")) -> str:
    """
    Dependency: validate the X-API-Key header.
    Returns the client_id associated with the key.
    Raises 401 if the key is missing, invalid, or belongs to an inactive client.
    """
    client_id = auth_service.validate_api_key(x_api_key)
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key. Pass your key in the X-API-Key header.",
        )
    return client_id


async def require_admin(x_admin_secret: str = Header(..., description="Admin secret")) -> None:
    """
    Dependency: validate the X-Admin-Secret header against ADMIN_SECRET in .env.
    Raises 403 if the secret doesn't match.
    """
    if not settings.ADMIN_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin endpoints are disabled. Set ADMIN_SECRET in your .env to enable them.",
        )
    if x_admin_secret != settings.ADMIN_SECRET:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid admin secret.",
        )
