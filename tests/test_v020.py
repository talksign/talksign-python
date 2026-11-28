"""0.2.0: browser tokens, avatar idle clip at start, chunking modes, first-chunk clause cut, offline frames."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
import respx

from talksign import AsyncTalksign, SentenceSplitter, Talksign

from .conftest import BASE, KEY

RT = BASE + "/v1/speech-to-sign/realtime"
IDLE = {"url": "https://cdn.example.invalid/idle.mp4?sig=1", "expires_at": "2026-12-01T00:00:00.000Z"}


def ok_realtime(log: list | None = None, delay: float = 0.0):
    async def handler(request: httpx.Request) -> httpx.Response:
        text = json.loads(request.content)["text"]
        if log is not None:
            log.append(text)
        await asyncio.sleep(delay)
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {"text": text, "playlist": [{"gloss": "X", "url": "https://cdn.example.invalid/x.mp4"}]},
            },
        )

    return handler


@respx.mock
def test_tokens_create_sync():
    route = respx.post(BASE + "/v1/tokens").mock(
        return_value=httpx.Response(
            201,
            json={
                "object": "token",
                "token": "tst_abc.def",
                "expires_at": "x",
                "expires_in": 300,
                "scopes": ["sign:realtime", "avatars:read"],
                "allowed_origins": ["https://app.example.com"],
            },
        )
    )
    with Talksign(api_key=KEY, base_url=BASE) as c:
        tok = c.tokens.create(expires_in=300, allowed_origins=["https://app.example.com"])
    assert tok["token"].startswith("tst_")
    body = json.loads(route.calls[0].request.content)
    assert body == {"expires_in": 300, "allowed_origins": ["https://app.example.com"]}
    assert route.calls[0].request.headers["authorization"] == f"Bearer {KEY}"


@respx.mock
async def test_avatars_get_language_and_idle():
    route = respx.get(BASE + "/v1/avatars/arthur").mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"id": "arthur", "idle": IDLE}})
    )
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        res = await c.avatars.get("arthur", language="asl")
    assert res["data"]["idle"]["url"] == IDLE["url"]
    assert route.calls[0].request.url.params["language"] == "asl"


@respx.mock
async def test_stream_fetches_idle_at_start():
    route = respx.get(BASE + "/v1/avatars/amara").mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"id": "amara", "idle": IDLE}})
    )
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        s = c.echo.stream(avatar="amara")
        ev = await asyncio.wait_for(s.__aiter__().__anext__(), 2)
        assert ev.type == "idle" and ev.reason == "ready" and ev.idle["url"] == IDLE["url"]
        assert s.idle == IDLE
        await s.aclose()
    assert route.call_count == 1


@respx.mock
async def test_stream_idle_fetch_failure_is_harmless_and_can_be_disabled():
    respx.get(BASE + "/v1/avatars/arthur").mock(return_value=httpx.Response(500, json={}))
    respx.post(RT).mock(side_effect=ok_realtime())
    async with AsyncTalksign(api_key=KEY, base_url=BASE, max_retries=0) as c:
        s = c.echo.stream()
        s.push_text("Hi.")
        await s.aclose()
        types = [e.type async for e in s]
        assert "sentence" in types and types[-1] == "done"
        s2 = c.echo.stream(fetch_idle=False)
        await s2.aclose()
        assert [e.type async for e in s2] == ["done"]


@respx.mock
async def test_chunking_full_sends_one_call():
    log: list = []
    respx.post(RT).mock(side_effect=ok_realtime(log))
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        s = c.echo.stream(chunking="full", fetch_idle=False, idle_flush=0.01)
        for chunk in ["Hello there. ", "How are ", "you today? ", "Fine."]:
            s.push_text(chunk)
        await asyncio.sleep(0.05)
        assert log == []  # nothing sent before flush / close, even after a pause
        await s.aclose()
        _ = [e async for e in s]
    assert log == ["Hello there. How are you today? Fine."]
    with pytest.raises(ValueError):
        AsyncTalksign(api_key=KEY, base_url=BASE).echo.stream(chunking="words")  # type: ignore[arg-type]


@respx.mock
async def test_first_chunk_cut_at_clause_by_default():
    log: list = []
    respx.post(RT).mock(side_effect=ok_realtime(log))
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        s = c.echo.stream(fetch_idle=False)
        s.push_text("Thanks for waiting so patiently with me today, here is what I found ")
        await asyncio.sleep(0.02)
        assert log == ["Thanks for waiting so patiently with me today,"]
        s.push_text("for you, and more, and more. Next one, ok.")
        await s.aclose()
        _ = [e async for e in s]
    assert log[1:] == ["here is what I found for you, and more, and more.", "Next one, ok."]


def test_splitter_first_chunk_option():
    s = SentenceSplitter(first_chunk_chars=10)
    assert s.push("One, two, three and four, five") == ["One, two, three and four,"]
    assert s.push(" six, seven") == []  # only the first piece of a turn
    assert s.flush() == "five six, seven"
    assert s.push("Again, a b c d e f, g") == ["Again, a b c d e f,"]  # flush started a new turn
    assert SentenceSplitter().push("Short, text, with, commas, and, more, and, more, words") == []
    assert SentenceSplitter(first_chunk_chars=5).push("It costs 1,000 dollars") == []  # no space after comma
    with pytest.raises(ValueError):
        SentenceSplitter(first_chunk_chars=-1)
