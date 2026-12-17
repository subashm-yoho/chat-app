import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.auth import require_api_key
from app.db import Base, SessionLocal, engine, get_db
from app.llm import cost_usd, stream_reply
from app.memory import count_tokens, load_context
from app.models import ChatSession, Message, UsageLog
from app.ratelimit import reserve_slot

log = logging.getLogger("chat")
FRIENDLY_ERROR = "Sorry, the AI service is unavailable right now. Please try again."


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="AI Chat App", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5500", "http://127.0.0.1:5500"],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["X-API-Key", "Content-Type"],
    expose_headers=["Retry-After"],
)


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


@app.get("/sessions")
def list_sessions(db: Session = Depends(get_db),
                  key_hash: str = Depends(require_api_key)):
    rows = db.scalars(select(ChatSession)
                      .where(ChatSession.api_key_hash == key_hash)
                      .order_by(ChatSession.created_at.desc()))
    return [{"id": c.id, "created_at": c.created_at} for c in rows]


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


@app.post("/sessions/{session_id}/chat")
def chat_stream(body: ChatRequest, chat: ChatSession = Depends(get_owned_session),
                db: Session = Depends(get_db)):
    session_id = chat.id
    usage_id = reserve_slot(db, chat.api_key_hash, session_id)  # may raise 429
    db.add(Message(session_id=session_id, role="user", content=body.message,
                   tokens=count_tokens(body.message)))
    db.commit()
    history = load_context(db, session_id)

    def generate():
        parts, usage = [], {}
        try:
            for piece in stream_reply(history, usage):
                parts.append(piece)
                yield piece
        except Exception:
            log.exception("LLM call failed")
            yield FRIENDLY_ERROR
        finally:
            save_reply(session_id, usage_id, "".join(parts), usage)

    return StreamingResponse(generate(), media_type="text/plain; charset=utf-8")


def save_reply(session_id: str, usage_id: int, answer: str, usage: dict):
    with SessionLocal() as db:
        row = db.get(UsageLog, usage_id)
        row.input_tokens = usage.get("input", 0)
        row.output_tokens = usage.get("output", 0)
        row.cost_usd = cost_usd(row.input_tokens, row.output_tokens)
        if answer and db.get(ChatSession, session_id):
            db.add(Message(session_id=session_id, role="assistant", content=answer,
                           tokens=usage.get("output") or count_tokens(answer)))
        db.commit()


def usage_totals(db: Session, condition) -> dict:
    n, i, o, c = db.execute(
        select(func.count(UsageLog.id), func.sum(UsageLog.input_tokens),
               func.sum(UsageLog.output_tokens), func.sum(UsageLog.cost_usd))
        .where(condition)
    ).one()
    return {"requests": n, "input_tokens": i or 0, "output_tokens": o or 0,
            "cost_usd": round(c or 0, 6)}


@app.get("/sessions/{session_id}/usage")
def session_usage(chat: ChatSession = Depends(get_owned_session),
                  db: Session = Depends(get_db)):
    return usage_totals(db, UsageLog.session_id == chat.id)


@app.get("/usage")
def key_usage(db: Session = Depends(get_db), key_hash: str = Depends(require_api_key)):
    return usage_totals(db, UsageLog.api_key_hash == key_hash)
