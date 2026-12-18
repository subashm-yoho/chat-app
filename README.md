# AI Chat App

FastAPI + PostgreSQL + Gemini chat with streaming, per-session history and rate limiting.

## Architecture
Browser (`frontend/index.html`) → FastAPI (`app/`) → PostgreSQL and Gemini API.

- `main.py` routes and CORS, `auth.py` API key check
- `models.py` tables `sessions`, `messages`, `usage_log`
- `memory.py` sliding window, `llm.py` Gemini streaming with retries
- `ratelimit.py` 20 chat requests per API key per hour

## Setup
    python -m venv venv
    venv\Scripts\activate
    pip install -r requirements.txt
    createdb chatdb        # or create it in pgAdmin
    copy .env.example .env

`.env.example`:

    DATABASE_URL=postgresql+psycopg2://postgres:YOUR_PASSWORD@localhost:5432/chatdb
    APP_API_KEYS=change-me-key1,change-me-key2
    GEMINI_API_KEY=your-gemini-key
    # optional: GEMINI_MODEL, INPUT_PRICE, OUTPUT_PRICE (USD per 1M tokens)

## Run
    python -m uvicorn app.main:app --reload
    python -m http.server 5500 --bind 127.0.0.1 --directory frontend

Open http://127.0.0.1:5500

## Test
    pip install pytest pytest-cov
    python -m pytest --cov=app --cov-report=term-missing

## API (all need `X-API-Key`)
| Method | Path | Purpose |
|---|---|---|
| POST | /sessions | new session |
| GET | /sessions | list sessions |
| GET | /sessions/{id}/messages | history |
| DELETE | /sessions/{id} | delete session |
| POST | /sessions/{id}/chat | streamed reply |
| GET | /sessions/{id}/usage | tokens and cost for a session |
| GET | /usage | tokens and cost for your key |
