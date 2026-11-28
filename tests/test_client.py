from __future__ import annotations

import json

import httpx
import pytest
import respx

import talksign
from talksign import (
    APIConnectionError,
    APIError,
    AsyncTalksign,
    AuthenticationError,
    BadRequestError,
    InsufficientBalanceError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    Talksign,
    TalksignError,
)

from .conftest import BASE, KEY

V1 = BASE + "/v1"


def envelope(status: int, code: str, message: str = "nope", type_: str = "invalid_request_error", **extra: object):
    return httpx.Response(
        status,
        json={
            "error": {"code": code, "message": message, "type": type_, "param": extra.get("param")},
            "request_id": "req_abc",
            "success": False,
            "message": message,
        },
        headers=extra.get("headers") or {},  # type: ignore[arg-type]
    )


@pytest.fixture
def client():
    with Talksign(api_key=KEY, base_url=BASE) as c:
        yield c


def test_requires_api_key():
    with pytest.raises(TalksignError):
        Talksign()


def test_env_config(monkeypatch):
    monkeypatch.setenv("TALKSIGN_API_KEY", KEY)
    monkeypatch.setenv("TALKSIGN_BASE_URL", BASE + "/")
    c = Talksign()
    assert c.api_key == KEY and c.base_url == BASE
    monkeypatch.delenv("TALKSIGN_BASE_URL")
    assert Talksign().base_url == "https://api.talksign.co"


@respx.mock
def test_headers_and_idempotency(client):
    route = respx.post(V1 + "/speech-to-sign/gloss").respond(200, json={"success": True, "data": {"gloss": "HELLO"}})
    res = client.speech_to_sign.gloss("hello", language="asl")
    assert res["data"]["gloss"] == "HELLO"
    req = route.calls.last.request
    assert req.headers["authorization"] == f"Bearer {KEY}"
    assert req.headers["user-agent"] == f"talksign-python/{talksign.__version__}"
    assert req.headers["idempotency-key"].startswith("talksign-python-")
    assert json.loads(req.content) == {"text": "hello", "language": "asl"}
    client.speech_to_sign.gloss("hello", idempotency_key="mine-1")
    assert route.calls.last.request.headers["idempotency-key"] == "mine-1"


@respx.mock
def test_get_has_no_idempotency_key(client):
    route = respx.get(V1 + "/balance").respond(200, json={"object": "balance", "available_usd": 4.5})
    assert client.balance.retrieve()["available_usd"] == 4.5
    assert client.balance()["object"] == "balance"
    assert "idempotency-key" not in route.calls.last.request.headers


@respx.mock
def test_speech_to_sign_resources(client):
    rt = respx.post(V1 + "/speech-to-sign/realtime").respond(
        200,
        json={
            "success": True,
            "data": {"playlist": [{"gloss": "HI", "url": "https://cdn.invalid/a.mp4"}]},
            "usage": {"type": "speech-to-sign/realtime", "costUsd": 0.01},
        },
    )
    res = client.speech_to_sign.realtime("Hi", avatar="arthur", language="asl", duration_seconds=2, config={"x": 1})
    assert res["usage"]["costUsd"] == 0.01
    assert json.loads(rt.calls.last.request.content) == {
        "text": "Hi",
        "language": "asl",
        "avatar": "arthur",
        "durationSeconds": 2,
        "config": {"x": 1},
    }

    client.speech_to_sign.realtime(audio=("a.wav", b"RIFF....", "audio/wav"), spoken_language="en-US")
    req = rt.calls.last.request
    assert req.headers["content-type"].startswith("multipart/form-data")
    assert b'name="audio"; filename="a.wav"' in req.content and b"en-US" in req.content
    with pytest.raises(ValueError):
        client.speech_to_sign.realtime()

    cr = respx.post(V1 + "/speech-to-sign").respond(200, json={"success": True, "data": {}})
    client.speech_to_sign.create("Hi", mode="studio")
    assert json.loads(cr.calls.last.request.content)["mode"] == "studio"

    st = respx.post(V1 + "/speech-to-sign/studio").respond(202, json={"id": "job_1", "object": "job"})
    assert client.speech_to_sign.studio("Hi", async_=True)["id"] == "job_1"
    assert st.calls.last.request.url.params["async"] == "true"

    respx.get(V1 + "/speech-to-sign/video/req_1").respond(
        200, content=b"\x00mp4", headers={"content-type": "video/mp4"}
    )
    assert client.speech_to_sign.video("req_1") == b"\x00mp4"


@respx.mock
def test_avatars(client, tmp_path):
    respx.get(V1 + "/avatars").respond(200, json={"success": True, "data": {"total": 2}})
    respx.get(V1 + "/avatars/arthur").respond(200, json={"success": True, "data": {"id": "arthur"}})
    cr = respx.post(V1 + "/avatars").respond(201, json={"success": True, "data": {"id": "a1"}, "warnings": []})
    va = respx.post(V1 + "/avatars/validate").respond(200, json={"ok": True, "checks": []})
    de = respx.delete(V1 + "/avatars/a%2F1").respond(200, json={"success": True})
    assert client.avatars.list()["data"]["total"] == 2
    assert client.avatars.get("arthur")["data"]["id"] == "arthur"
    photo = tmp_path / "me.jpg"
    photo.write_bytes(b"\xff\xd8jpeg")
    assert client.avatars.create(photo, name="Me", strict=True)["data"]["id"] == "a1"
    body = cr.calls.last.request.content
    assert b'filename="me.jpg"' in body and b"jpeg" in body and b"true" in body
    with open(photo, "rb") as f:
        assert client.avatars.validate(f)["ok"] is True
    assert b'filename="me.jpg"' in va.calls.last.request.content
    assert client.avatars.delete("a/1")["success"] is True
    assert de.called


@respx.mock
def test_other_resources(client):
    respx.post(V1 + "/speech-to-speech").respond(200, json={"success": True, "data": {"translatedText": "Hola"}})
    r = client.speech_to_speech.create("Hello", to_lang="es", from_lang="en")
    assert r["data"]["translatedText"] == "Hola"

    vo = respx.post(V1 + "/voice").mock(
        side_effect=lambda req: (
            httpx.Response(200, json={"data": {"audio_base64": "AA=="}})
            if b'"json"' in req.content
            else httpx.Response(200, content=b"ID3mp3", headers={"content-type": "audio/mpeg"})
        )
    )
    assert client.voice.create("Hi") == b"ID3mp3"
    assert client.voice.create_json("Hi")["data"]["audio_base64"] == "AA=="
    assert vo.call_count == 2
    respx.get(V1 + "/voice/voices").respond(200, json={"object": "list", "data": [{"id": "v1"}]})
    assert client.voice.voices()["data"][0]["id"] == "v1"

    respx.get(V1 + "/models").respond(200, json={"success": True, "data": {"speech-to-sign": {"default": "echo-2.0"}}})
    assert client.models.list()["data"]["speech-to-sign"]["default"] == "echo-2.0"
    respx.post(V1 + "/warmup").respond(200, json={"warm": True, "ms": 5})
    assert client.models.warmup()["warm"] is True and client.warmup()["ms"] == 5

    us = respx.get(V1 + "/usage").respond(200, json={"object": "list", "data": [], "has_more": False})
    client.usage.list(from_="2026-11-01", limit=5)
    assert dict(us.calls.last.request.url.params) == {"from": "2026-11-01", "limit": "5"}

    respx.post(V1 + "/uploads").respond(201, json={"id": "upl_1", "object": "upload"})
    assert client.uploads.create(content_type="video/mp4", size_bytes=10)["id"] == "upl_1"

    mc = respx.post(V1 + "/meetings").respond(201, json={"id": "m1", "object": "meeting"})
    client.meetings.create("https://meet.example/abc", disclosure_accepted=True, avatar="arthur")
    assert json.loads(mc.calls.last.request.content)["disclosure_accepted"] is True
    respx.get(V1 + "/meetings/m1").respond(200, json={"id": "m1", "status": "live"})
    respx.post(V1 + "/meetings/m1/stop").respond(200, json={"id": "m1", "status": "ended"})
    assert client.meetings.get("m1")["status"] == "live"
    assert client.meetings.stop("m1")["status"] == "ended"

    respx.post(V1 + "/sign-to-speech").mock(return_value=envelope(501, "not_available", type_="api_error"))
    with pytest.raises(APIError) as ei:
        client.sign_to_speech.create(video=b"x")
    assert ei.value.status == 501 and ei.value.code == "not_available"

    respx.get(V1 + "/openapi.json").respond(200, json={"openapi": "3.1.0"})
    assert client.openapi()["openapi"] == "3.1.0"


@respx.mock
def test_jobs(client, monkeypatch):
    jc = respx.post(V1 + "/jobs").respond(202, json={"id": "job_1", "object": "job", "status": "queued"})
    client.jobs.create("sign_video", text="Hi", avatar="amara")
    assert json.loads(jc.calls.last.request.content) == {"type": "sign_video", "text": "Hi", "avatar": "amara"}
    client.jobs.create(
        "captions", video=("v.mp4", b"vid"), captions=[{"start": 0, "end": 1, "text": "a"}], burn_in=False
    )
    body = jc.calls.last.request.content
    assert b'name="video"; filename="v.mp4"' in body and b'"start": 0' in body and b"false" in body

    respx.get(V1 + "/jobs").respond(200, json={"object": "list", "data": [], "has_more": False})
    assert client.jobs.list(limit=3)["object"] == "list"
    respx.post(V1 + "/jobs/job_1/cancel").respond(200, json={"id": "job_1", "status": "canceled"})
    assert client.jobs.cancel("job_1")["status"] == "canceled"

    states = iter(["queued", "processing", "succeeded"])
    respx.get(V1 + "/jobs/job_1").mock(
        side_effect=lambda req: httpx.Response(200, json={"id": "job_1", "status": next(states)})
    )
    monkeypatch.setattr("talksign._resources.time.sleep", lambda s: None)
    assert client.jobs.wait("job_1", poll_interval=0.01)["status"] == "succeeded"

    respx.get(V1 + "/jobs/job_2").respond(200, json={"id": "job_2", "status": "processing"})
    with pytest.raises(talksign.JobWaitTimeout):
        client.jobs.wait("job_2", poll_interval=1, timeout=0.5)


@pytest.mark.parametrize(
    "status,code,cls",
    [
        (400, "missing_parameter", BadRequestError),
        (401, "invalid_api_key", AuthenticationError),
        (402, "insufficient_credits", InsufficientBalanceError),
        (403, "insufficient_scope", PermissionDeniedError),
        (404, "avatar_not_found", NotFoundError),
        (413, "text_too_long", BadRequestError),
        (422, "idempotency_key_reused", BadRequestError),
        (429, "rate_limit_exceeded", RateLimitError),
        (500, "internal_error", APIError),
    ],
)
@respx.mock
def test_error_mapping(status, code, cls):
    c = Talksign(api_key=KEY, base_url=BASE, max_retries=0)
    respx.post(V1 + "/speech-to-sign/realtime").mock(return_value=envelope(status, code, param="text"))
    with pytest.raises(cls) as ei:
        c.speech_to_sign.realtime("Hi")
    e = ei.value
    assert isinstance(e, APIError) and isinstance(e, TalksignError)
    assert (e.status_code, e.code, e.param, e.request_id, e.message) == (status, code, "text", "req_abc", "nope")
    assert "req_abc" in str(e)


@respx.mock
def test_non_json_error():
    c = Talksign(api_key=KEY, base_url=BASE, max_retries=0)
    respx.get(V1 + "/balance").respond(502, text="Bad gateway", headers={"x-request-id": "req_hdr"})
    with pytest.raises(APIError) as ei:
        c.balance.retrieve()
    assert ei.value.message == "Bad gateway" and ei.value.request_id == "req_hdr"


@respx.mock
def test_retries_5xx_then_success_same_idempotency_key(client):
    route = respx.post(V1 + "/speech-to-sign/gloss").mock(
        side_effect=[
            envelope(503, "service_unavailable"),
            envelope(500, "internal_error"),
            httpx.Response(200, json={"ok": 1}),
        ]
    )
    assert client.speech_to_sign.gloss("hi") == {"ok": 1}
    keys = {call.request.headers["idempotency-key"] for call in route.calls}
    assert route.call_count == 3 and len(keys) == 1


@respx.mock
def test_retry_gives_up(client):
    route = respx.get(V1 + "/balance").mock(return_value=envelope(503, "service_unavailable"))
    with pytest.raises(APIError):
        client.balance.retrieve()
    assert route.call_count == 3  # 1 + max_retries(2)


@respx.mock
def test_no_retry_on_4xx_and_501(client):
    r1 = respx.get(V1 + "/balance").mock(return_value=envelope(400, "invalid_request"))
    with pytest.raises(BadRequestError):
        client.balance.retrieve()
    r2 = respx.post(V1 + "/sign-to-speech").mock(return_value=envelope(501, "not_available"))
    with pytest.raises(APIError):
        client.sign_to_speech.create()
    assert r1.call_count == 1 and r2.call_count == 1


@respx.mock
def test_retry_409_only_when_in_progress(client):
    r = respx.post(V1 + "/speech-to-speech").mock(
        side_effect=[envelope(409, "idempotency_in_progress"), httpx.Response(200, json={"ok": 1})]
    )
    assert client.speech_to_speech.create("a", to_lang="es") == {"ok": 1}
    assert r.call_count == 2
    r2 = respx.post(V1 + "/meetings").mock(return_value=envelope(409, "meeting_already_interpreted"))
    with pytest.raises(BadRequestError):
        client.meetings.create("https://meet.example/x", disclosure_accepted=True)
    assert r2.call_count == 1


@respx.mock
def test_rate_limit_retry_after(monkeypatch):
    from talksign._base import BaseClient

    delays: list[float] = []
    real = BaseClient.__dict__["_retry_delay"]
    monkeypatch.undo()  # restore the real backoff for this test
    monkeypatch.delenv("TALKSIGN_API_KEY", raising=False)
    monkeypatch.setattr("talksign._base.time.sleep", lambda s: delays.append(s))
    c = Talksign(api_key=KEY, base_url=BASE)
    respx.get(V1 + "/balance").mock(
        side_effect=[
            envelope(429, "rate_limit_exceeded", headers={"Retry-After": "3"}),
            httpx.Response(200, json={"ok": 1}),
        ]
    )
    assert c.balance.retrieve() == {"ok": 1}
    assert delays == [3.0]
    respx.get(V1 + "/usage").mock(return_value=envelope(429, "rate_limit_exceeded", headers={"Retry-After": "1"}))
    c0 = Talksign(api_key=KEY, base_url=BASE, max_retries=0)
    with pytest.raises(RateLimitError) as ei:
        c0.usage.list()
    assert ei.value.retry_after == 1.0
    assert real is not None
    # exponential backoff without Retry-After grows and stays capped
    d = [BaseClient._retry_delay(i, None) for i in range(8)]
    assert d[0] <= 0.625 and d[3] > d[0] and max(d) <= 10.0
    huge = httpx.Response(429, headers={"Retry-After": "9999"})
    assert BaseClient._retry_delay(0, huge) == 60.0


@respx.mock
def test_network_errors_retried_then_raised(client):
    route = respx.get(V1 + "/balance").mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(APIConnectionError):
        client.balance.retrieve()
    assert route.call_count == 3
    respx.get(V1 + "/models").mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(talksign.APITimeoutError):
        client.models.list()


@respx.mock
async def test_async_client_resources():
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        respx.get(V1 + "/balance").respond(200, json={"available_usd": 1.0})
        respx.post(V1 + "/speech-to-sign/realtime").mock(
            side_effect=[envelope(502, "service_unavailable"), httpx.Response(200, json={"success": True})]
        )
        respx.get(V1 + "/avatars").respond(200, json={"success": True, "data": {"total": 0}})
        respx.post(V1 + "/voice").respond(200, content=b"mp3", headers={"content-type": "audio/mpeg"})
        states = iter(["processing", "failed"])
        respx.get(V1 + "/jobs/j").mock(side_effect=lambda r: httpx.Response(200, json={"status": next(states)}))
        respx.post(V1 + "/warmup").respond(200, json={"warm": True})
        assert (await c.balance.retrieve())["available_usd"] == 1.0
        assert (await c.balance())["available_usd"] == 1.0
        assert (await c.speech_to_sign.realtime("hi"))["success"] is True
        assert (await c.avatars.list())["data"]["total"] == 0
        assert await c.voice.create("x") == b"mp3"
        assert (await c.jobs.wait("j", poll_interval=0.001))["status"] == "failed"
        assert (await c.warmup())["warm"] is True
        respx.get(V1 + "/models").mock(return_value=envelope(401, "invalid_api_key"))
        with pytest.raises(AuthenticationError):
            await c.models.list()
