import hashlib
import os
import secrets

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(key: str | None = Security(header)) -> str:
    """Return a hash of the caller's key, or raise 401."""
    valid = [k.strip() for k in os.getenv("APP_API_KEYS", "").split(",") if k.strip()]
    if key and any(secrets.compare_digest(key.encode(), v.encode()) for v in valid):
        return hashlib.sha256(key.encode()).hexdigest()
    raise HTTPException(status_code=401, detail="Invalid or missing API key")
