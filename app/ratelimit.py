from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select, text

from app.models import UsageLog

LIMIT = 20
WINDOW = timedelta(hours=1)


def reserve_slot(db, key_hash: str, session_id: str) -> int:
    """Count this request against the hourly limit. Returns the usage_log id."""
    if db.bind.dialect.name == "postgresql":  # stops parallel requests slipping past
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key_hash})
    now = datetime.now(timezone.utc)
    times = db.scalars(
        select(UsageLog.created_at)
        .where(UsageLog.api_key_hash == key_hash, UsageLog.created_at > now - WINDOW)
        .order_by(UsageLog.created_at)
    ).all()
    if len(times) >= LIMIT:
        oldest = times[0] if times[0].tzinfo else times[0].replace(tzinfo=timezone.utc)
        wait = max(1, int((oldest + WINDOW - now).total_seconds()) + 1)
        raise HTTPException(429, "Rate limit exceeded", headers={"Retry-After": str(wait)})
    row = UsageLog(api_key_hash=key_hash, session_id=session_id, created_at=now)
    db.add(row)
    db.flush()
    return row.id
