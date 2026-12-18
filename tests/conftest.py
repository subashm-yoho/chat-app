import os
import tempfile

# Must be set before the app is imported; .env never overrides these.
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["APP_API_KEYS"] = "key-a,key-b"
os.environ["GEMINI_API_KEY"] = "fake"

import pytest
from fastapi.testclient import TestClient

from app import main
from app.db import Base, engine


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def fake_llm(monkeypatch):
    def fake(history, usage):
        usage.update(input=10, output=5)
        yield "Hello "
        yield "world"

    monkeypatch.setattr(main, "stream_reply", fake)
