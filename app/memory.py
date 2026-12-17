from sqlalchemy import select

from app.models import Message

MAX_TOKENS = 2000


def count_tokens(text: str) -> int:
    return max(1, len(text) // 4)  # rough estimate


def sliding_window(messages: list[dict], max_tokens: int = MAX_TOKENS) -> list[dict]:
    """Keep the newest messages that fit; the latest one is always kept."""
    kept, total = [], 0
    for msg in reversed(messages):
        total += count_tokens(msg["content"])
        if kept and total > max_tokens:
            break
        kept.append(msg)
    return kept[::-1]


def load_context(db, session_id: str) -> list[dict]:
    """Full history from the DB, then trimmed. Call this before every LLM call."""
    rows = db.scalars(
        select(Message).where(Message.session_id == session_id).order_by(Message.id)
    )
    return sliding_window([{"role": m.role, "content": m.content} for m in rows])
