from fastapi import Security, HTTPException, status
from fastapi.security import APIKeyHeader
from src.config import settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

def get_current_user_role(api_key: str = Security(api_key_header)) -> str:
    """
    Validates API key and returns assigned role ('admin' or 'viewer').
    """
    if not api_key:
        # Default public read-only viewer access for exploratory demo / dashboard
        return "viewer"

    if api_key == settings.admin_api_key:
        return "admin"
    elif api_key == settings.viewer_api_key:
        return "viewer"
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or unauthorized API key"
        )

def require_admin(role: str = Security(get_current_user_role)) -> str:
    if role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required for this operation"
        )
    return role
