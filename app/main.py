from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import require_api_key
from app.db import Base, engine, get_db
from app.models import ChatSession, Message


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="AI Chat App", lifespan=lifespan)


def get_owned_session(session_id: str, db: Session = Depends(get_db),
                      key_hash: str = Depends(require_api_key)) -> ChatSession:
    chat = db.get(ChatSession, session_id)
    if chat is None or chat.api_key_hash != key_hash:
        raise HTTPException(status_code=404, detail="Session not found")
    return chat


@app.post("/sessions", status_code=201)
def create_session(db: Session = Depends(get_db),
                   key_hash: str = Depends(require_api_key)):
    chat = ChatSession(api_key_hash=key_hash)
    db.add(chat)
    db.commit()
    return {"id": chat.id, "created_at": chat.created_at}


@app.get("/sessions/{session_id}/messages")
def get_messages(chat: ChatSession = Depends(get_owned_session),
                 db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Message).where(Message.session_id == chat.id).order_by(Message.id)
    )
    return [{"id": m.id, "role": m.role, "content": m.content,
             "tokens": m.tokens, "created_at": m.created_at} for m in rows]


@app.delete("/sessions/{session_id}", status_code=204)
def delete_session(chat: ChatSession = Depends(get_owned_session),
                   db: Session = Depends(get_db)):
    db.execute(delete(Message).where(Message.session_id == chat.id))
    db.execute(delete(ChatSession).where(ChatSession.id == chat.id))
    db.commit()
