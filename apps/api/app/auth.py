"""Single-operator local API key; not a multi-user identity system."""
import secrets
from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader
from .core import settings

api_key = APIKeyHeader(name="X-AegisLab-Token", auto_error=False)


def require_api_token(request: Request, token: str | None = Security(api_key)):
    if request.url.path in ("/health", "/api/v1/health"):
        return
    if len(settings.api_token) < 24:
        raise HTTPException(503, "Set API_TOKEN to a random value of at least 24 characters before using the local API.")
    if not token or not secrets.compare_digest(token, settings.api_token):
        raise HTTPException(401, "A valid X-AegisLab-Token is required")
