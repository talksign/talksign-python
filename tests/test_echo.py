from __future__ import annotations

import asyncio
import json

import httpx
import pytest
import respx

from talksign import AsyncTalksign, InsufficientBalanceError, Talksign

from .conftest import BASE, KEY

RT = BASE + "/v1/speech-to-sign/realtime"


def fake_realtime(delays: dict[str, float] | None = None, fail: set[str] | None = None, log: list | None = None):
    delays = delays or {}
    fail = fail or set()
    state = {"active": 0, "max": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        text = json.loads(request.content)["text"]
        state["active"] += 1
        state["max"] = max(state["max"], state["active"])
        if log is not None:
            log.append(("start", text))
        try:
            await asyncio.sleep(delays.get(text, 0.0))
        finally:
            state["active"] -= 1
        if text in fail:
            return httpx.Response(
                402,
                json={
                    "error": {"code": "insufficient_credits", "message": "no funds", "type": "billing_error"},
                    "request_id": "req_x",
                },
            )
        words = text.rstrip(".!?").split()
        playlist = [{"gloss": w.upper(), "url": f"https://cdn.example.invalid/{w}.mp4?sig=1"} for w in words]
        playlist.append({"gloss": "MISSING", "url": None})
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "text": text,
                    "glosses": [w.upper() for w in words],
                    "playlist": playlist,
                    "has_missing": True,
                    "idle": {"url": "https://cdn.example.invalid/idle.mp4?sig=1", "expires_at": "x"},
                },
                "usage": {"type": "speech-to-sign/realtime", "durationSeconds": 1, "costUsd": 0.01},
            },
        )

    return handler, state


async def collect(stream):
    return [ev async for ev in stream]


@respx.mock
async def test_ordering_prefetch_and_events():
    handler, state = fake_realtime(delays={"One two.": 0.15, "Three.": 0.0, "Four five.": 0.0})
    route = respx.post(RT).mock(side_effect=handler)
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        s = c.echo.stream(avatar="amara", language="asl")
        for chunk in ["One ", "two. Thr", "ee. Four", " five."]:
            s.push_text(chunk)
        await s.aclose()
        events = await collect(s)
    types = [e.type for e in events]
    sentences = [e for e in events if e.type == "sentence"]
    assert [e.text for e in sentences] == ["One two.", "Three.", "Four five."]
    assert [e.index for e in sentences] == [0, 1, 2]
    assert sentences[0].has_missing and sentences[0].glosses == ["ONE", "TWO"] and sentences[0].usage["costUsd"] == 0.01
    clips = [(e.sentence_index, e.clip["gloss"]) for e in events if e.type == "clip"]
    assert clips == [(0, "ONE"), (0, "TWO"), (1, "THREE"), (2, "FOUR"), (2, "FIVE")]  # null-url clip skipped
    assert [e.last for e in events if e.type == "clip"] == [False, True, True, False, True]
    assert types[-1] == "done" and types[-2] == "idle"
    assert route.call_count == 3
    assert state["max"] == 2  # current + one prefetched, never more
    body = json.loads(route.calls[0].request.content)
    assert body["avatar"] == "amara" and body["language"] == "asl"


@respx.mock
async def test_idle_flush_after_pause():
    handler, _ = fake_realtime()
    respx.post(RT).mock(side_effect=handler)
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        s = c.echo.stream(idle_flush=0.05)
        s.push_text("no terminator here")
        it = s.__aiter__()
        ev = await asyncio.wait_for(it.__anext__(), 2)
        assert ev.type == "sentence" and ev.text == "no terminator here"
        await s.aclose()


@respx.mock
async def test_interrupt_aborts_and_clears():
    log: list = []
    handler, _ = fake_realtime(delays={"Slow one.": 5.0, "Slow two.": 5.0}, log=log)
    respx.post(RT).mock(side_effect=handler)
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        s = c.echo.stream()
        s.push_text("Slow one. Slow two. Slow three. partial")
        await asyncio.sleep(0.05)
        assert log == [("start", "Slow one."), ("start", "Slow two.")]  # third not started (prefetch=1)
        s.interrupt()
        s.push_text("Fast.")
        events = []
        async for ev in s:
            events.append(ev)
            if ev.type == "idle" and ev.reason == "drained":
                break
        await asyncio.wait_for(s.aclose(), 2)
    types = [e.type for e in events]
    assert types[:2] == ["interrupted", "idle"]
    texts = [e.text for e in events if e.type == "sentence"]
    assert texts == ["Fast."]
    assert ("start", "Slow three.") not in log and ("start", "partial") not in log


@respx.mock
async def test_interrupt_drops_undelivered_clips():
    handler, _ = fake_realtime()
    respx.post(RT).mock(side_effect=handler)
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        s = c.echo.stream()
        s.push_text("a b c d.")
        await asyncio.sleep(0.05)  # response delivered into the queue, not yet read
        s.interrupt()
        await s.aclose()
        types = [e.type for e in await collect(s)]
    assert "clip" not in types and types == ["interrupted", "idle", "done"]


@respx.mock
async def test_error_is_reported_and_stream_continues():
    handler, _ = fake_realtime(fail={"Bad."})
    respx.post(RT).mock(side_effect=handler)
    async with AsyncTalksign(api_key=KEY, base_url=BASE, max_retries=0) as c:
        s = c.echo.stream()
        s.push_text("Bad. Good.")
        await s.aclose()
        events = await collect(s)
    err = next(e for e in events if e.type == "error")
    assert isinstance(err.error, InsufficientBalanceError) and err.text == "Bad." and err.sentence_index == 0
    assert [e.text for e in events if e.type == "sentence"] == ["Good."]


async def test_empty_close_and_closed_push():
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        s = c.echo.stream()
        await s.aclose()
        assert [e.type for e in await collect(s)] == ["done"]
        with pytest.raises(RuntimeError):
            s.push_text("x")


@respx.mock
async def test_sync_client_stream_owns_async_client():
    handler, _ = fake_realtime()
    respx.post(RT).mock(side_effect=handler)
    c = Talksign(api_key=KEY, base_url=BASE)
    s = c.echo.stream()
    s.push_text("Hi.")
    await s.aclose()
    assert [e.type for e in await collect(s)] == ["sentence", "clip", "idle", "done"]
