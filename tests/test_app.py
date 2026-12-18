from types import SimpleNamespace

import httpx

from app import llm, main
from app.memory import sliding_window

A = {"X-API-Key": "key-a"}
B = {"X-API-Key": "key-b"}


def new_session(client, headers=A):
    return client.post("/sessions", headers=headers).json()["id"]


def say(client, sid, text="hi", headers=A):
    return client.post(f"/sessions/{sid}/chat", json={"message": text}, headers=headers)


def history(client, sid):
    return client.get(f"/sessions/{sid}/messages", headers=A).json()


def test_auth(client):
    assert client.post("/sessions").status_code == 401
    assert client.get("/sessions", headers={"X-API-Key": "bad"}).status_code == 401


def test_session_isolation(client, fake_llm):
    one, two = new_session(client), new_session(client)
    say(client, one, "secret")
    assert history(client, two) == []
    assert client.get(f"/sessions/{one}/messages", headers=B).status_code == 404
    assert say(client, one, headers=B).status_code == 404
    assert client.get("/sessions", headers=B).json() == []


def test_streaming_saves_reply_and_usage(client, fake_llm):
    sid = new_session(client)
    assert say(client, sid).text == "Hello world"
    assert [m["role"] for m in history(client, sid)] == ["user", "assistant"]
    usage = client.get(f"/sessions/{sid}/usage", headers=A).json()
    assert (usage["requests"], usage["input_tokens"], usage["output_tokens"]) == (1, 10, 5)
    assert client.get("/usage", headers=A).json()["cost_usd"] > 0


def test_rate_limit_survives_delete(client, fake_llm):
    sid = new_session(client)
    for _ in range(20):
        assert say(client, sid).status_code == 200
    assert client.delete(f"/sessions/{sid}", headers=A).status_code == 204
    res = say(client, new_session(client))
    assert res.status_code == 429
    assert res.json() == {"detail": "Rate limit exceeded"}
    assert int(res.headers["Retry-After"]) > 0
    assert say(client, new_session(client, B), headers=B).status_code == 200


def test_llm_down(client, monkeypatch):
    def broken(history, usage):
        raise RuntimeError("down")
        yield

    monkeypatch.setattr(main, "stream_reply", broken)
    sid = new_session(client)
    assert say(client, sid).text == main.FRIENDLY_ERROR
    assert [m["role"] for m in history(client, sid)] == ["user"]


def test_stream_reply_retries_then_streams(monkeypatch):
    calls = []

    def generate(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise httpx.ConnectError("boom")
        meta = SimpleNamespace(prompt_token_count=3, candidates_token_count=2,
                               thoughts_token_count=None)
        return [SimpleNamespace(text="ok", usage_metadata=meta),
                SimpleNamespace(text=None, usage_metadata=None)]

    fake = SimpleNamespace(models=SimpleNamespace(generate_content_stream=generate))
    monkeypatch.setattr(llm, "get_client", lambda: fake)
    monkeypatch.setattr(llm._open_stream.retry, "sleep", lambda s: None)
    usage = {}
    turns = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]
    assert list(llm.stream_reply(turns, usage)) == ["ok"]
    assert usage == {"input": 3, "output": 2}
    assert len(calls) == 2


def test_sliding_window():
    msgs = [{"role": "user", "content": "x" * 400} for _ in range(5)]
    assert len(sliding_window(msgs, max_tokens=250)) == 2
    assert len(sliding_window(msgs, max_tokens=1)) == 1
