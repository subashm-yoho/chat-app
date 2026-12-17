"""Add sample messages to the newest session (for the Task 1 screenshot)."""
from sqlalchemy import select

from app.db import SessionLocal
from app.memory import count_tokens, load_context
from app.models import ChatSession, Message

with SessionLocal() as db:
    chat = db.scalars(select(ChatSession).order_by(ChatSession.created_at.desc())).first()
    if chat is None:
        raise SystemExit("Create a session first: POST /sessions")
    for role, text in [("user", "Hi, my name is Subash"),
                       ("assistant", "Hello Subash! How can I help?")]:
        db.add(Message(session_id=chat.id, role=role, content=text,
                       tokens=count_tokens(text)))
    db.commit()
    print("Context for LLM:", load_context(db, chat.id))
