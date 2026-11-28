"""Live Echo 2.0 signing from streamed text (client side, built on ``/v1/speech-to-sign/realtime``)."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Union

from ._splitter import SentenceSplitter
from .types import Clip, IdleClip, RealtimeResponse, Usage

if TYPE_CHECKING:
    from ._resources import AsyncAvatars, AsyncSpeechToSign

__all__ = [
    "ClipEvent",
    "DoneEvent",
    "EchoEvent",
    "EchoStream",
    "ErrorEvent",
    "IdleEvent",
    "InterruptedEvent",
    "SentenceEvent",
]


@dataclass(frozen=True, kw_only=True)
class SentenceEvent:
    """A sentence was translated; its ``clip`` events follow, in order."""

    index: int
    text: str
    response: RealtimeResponse
    type: Literal["sentence"] = field(default="sentence", init=False)

    @property
    def glosses(self) -> list[str]:
        return list(self.response.get("data", {}).get("glosses", []))

    @property
    def usage(self) -> Usage | None:
        return self.response.get("usage")

    @property
    def idle(self) -> IdleClip | None:
        return self.response.get("data", {}).get("idle")

    @property
    def has_missing(self) -> bool:
        """True when some words had no clip (those clips are skipped)."""
        return bool(self.response.get("data", {}).get("has_missing"))


@dataclass(frozen=True, kw_only=True)
class ClipEvent:
    """One word to play. Play order: ``in_url`` -> ``url`` [active range] -> ``out_url``."""

    sentence_index: int
    index: int
    clip: Clip
    last: bool
    type: Literal["clip"] = field(default="clip", init=False)


@dataclass(frozen=True, kw_only=True)
class IdleEvent:
    """The avatar should show its idle loop.

    ``reason``: ``"ready"`` (the idle loop was fetched at start, before any sentence),
    ``"drained"`` (nothing left to sign) or ``"interrupt"``. ``idle`` is the latest rest-pose loop
    (``None`` when the avatar has none).
    """

    idle: IdleClip | None
    reason: Literal["ready", "drained", "interrupt"]
    type: Literal["idle"] = field(default="idle", init=False)


@dataclass(frozen=True, kw_only=True)
class InterruptedEvent:
    """:meth:`EchoStream.interrupt` was called: queued text and clips were dropped. An ``idle`` event follows."""

    type: Literal["interrupted"] = field(default="interrupted", init=False)


@dataclass(frozen=True, kw_only=True)
class ErrorEvent:
    """A sentence failed (it is skipped; the stream keeps going)."""

    error: BaseException
    sentence_index: int
    text: str
    type: Literal["error"] = field(default="error", init=False)


@dataclass(frozen=True, kw_only=True)
class DoneEvent:
    """The stream was closed and every queued sentence was delivered. Iteration ends after it."""

    type: Literal["done"] = field(default="done", init=False)


EchoEvent = Union[SentenceEvent, ClipEvent, IdleEvent, InterruptedEvent, ErrorEvent, DoneEvent]  # noqa: UP007

_END = object()


@dataclass
class _Item:
    index: int
    text: str
    task: asyncio.Task[RealtimeResponse] | None = None


class EchoStream:
    """Turns streamed text into an ordered stream of sign clips.

    Text pushed with :meth:`push_text` is cut into sentences (``. ! ? …`` / newline, ``max_chars``, or
    ``idle_flush`` seconds without new text). Each sentence is one ``/v1/speech-to-sign/realtime`` call;
    the next ``prefetch`` sentences are requested while the current one is in flight. Events come out in
    sentence order. :meth:`interrupt` aborts in-flight calls, drops everything queued and goes idle.

    Use it as an async iterator (``async for event in stream``) and/or an async context manager.
    Create it with ``client.echo.stream(...)``.
    """

    def __init__(
        self,
        speech_to_sign: AsyncSpeechToSign,
        *,
        avatar: str = "arthur",
        language: str = "asl",
        model: str | None = None,
        config: Mapping[str, Any] | None = None,
        max_chars: int = 120,
        idle_flush: float = 1.2,
        prefetch: int = 1,
        on_close: Callable[[], Awaitable[None]] | None = None,
        avatars: AsyncAvatars | None = None,
        chunking: Literal["sentence", "full"] = "sentence",
        first_chunk_chars: int = 40,
    ) -> None:
        if chunking not in ("sentence", "full"):
            raise ValueError('chunking must be "sentence" or "full"')
        self.avatar = avatar
        self.language = language
        self.model = model
        self.config = dict(config) if config else None
        self.idle_flush = idle_flush
        self.prefetch = max(0, int(prefetch))
        self._api = speech_to_sign
        self._on_close = on_close
        self.chunking = chunking
        self._avatars = avatars
        self._idle_task: asyncio.Task[None] | None = None
        self._full: list[str] = []
        self._splitter = SentenceSplitter(max_chars, max(0, int(first_chunk_chars or 0)))
        self._pending: deque[_Item] = deque()
        self._events: asyncio.Queue[object] = asyncio.Queue()
        self._wake = asyncio.Event()
        self._worker: asyncio.Task[None] | None = None
        self._timer: asyncio.TimerHandle | None = None
        self._next_index = 0
        self._closing = False
        self._closed = False
        self._finished = False
        self._idle: IdleClip | None = None

    # -- public API -------------------------------------------------------
    @property
    def idle(self) -> IdleClip | None:
        """Latest idle (rest-pose) loop of the avatar, once any sentence has been answered."""
        return self._idle

    @property
    def closed(self) -> bool:
        return self._closing

    @property
    def busy(self) -> bool:
        """True while signing work is pending: sentences in flight, undelivered events, or buffered text
        that the pause timer will send. (Unflushed text in ``chunking="full"`` mode does not count.)"""
        if self._finished and self._events.empty():
            return False
        buffered = self._timer is not None and bool(self._splitter.pending.strip())
        return bool(self._pending) or not self._events.empty() or buffered

    async def wait_idle_fetched(self) -> IdleClip | None:
        """Waits for the start-up idle-loop fetch (if any) and returns :attr:`idle`."""
        self._ensure_worker()
        if self._idle_task is not None and not self._idle_task.done():
            await asyncio.wait({self._idle_task})
        return self._idle

    def push_text(self, chunk: str) -> None:
        """Adds streamed text (any size: a token, a word, a paragraph). Must be called inside a running loop."""
        if self._closing:
            raise RuntimeError("EchoStream is closed")
        loop = asyncio.get_running_loop()
        self._ensure_worker()
        if self.chunking == "full":
            if chunk:
                self._full.append(chunk)
            return
        for sentence in self._splitter.push(chunk):
            self._enqueue(sentence)
        self._cancel_timer()
        if self._splitter.pending.strip():
            self._timer = loop.call_later(self.idle_flush, self._on_pause)

    def flush(self) -> None:
        """Sends any buffered partial sentence now (e.g. when the agent's turn ends).

        In ``chunking="full"`` mode this sends everything pushed since the last flush as one call.
        """
        self._cancel_timer()
        if self.chunking == "full":
            text, self._full = " ".join("".join(self._full).split()), []
            if any(c.isalnum() for c in text):
                self._ensure_worker()
                self._enqueue(text)
            return
        sentence = self._splitter.flush()
        if sentence:
            self._ensure_worker()
            self._enqueue(sentence)

    def interrupt(self) -> None:
        """Stops signing now: aborts in-flight requests, drops queued text and clips, emits ``idle``."""
        self._cancel_timer()
        self._splitter.clear()
        self._full = []
        for item in self._pending:
            if item.task is not None and not item.task.done():
                item.task.cancel()
        self._pending.clear()
        kept: list[object] = []
        while not self._events.empty():
            ev = self._events.get_nowait()
            if ev is _END or isinstance(ev, DoneEvent):
                kept.append(ev)
        for ev in kept:
            self._events.put_nowait(ev)
        if not self._finished:
            self._events.put_nowait(InterruptedEvent())
            self._events.put_nowait(IdleEvent(idle=self._idle, reason="interrupt"))
        self._wake.set()

    async def aclose(self) -> None:
        """Flushes buffered text, waits for queued sentences to be delivered, then emits ``done``.

        Call :meth:`interrupt` first for an immediate stop.
        """
        if self._closing:
            if self._worker is not None:
                await asyncio.wait({self._worker})
            return
        self.flush()
        self._closing = True
        self._wake.set()
        if self._worker is None:
            self._finish()
        else:
            await asyncio.wait({self._worker})
        if self._on_close is not None:
            cb, self._on_close = self._on_close, None
            await cb()

    async def __aenter__(self) -> EchoStream:
        return self

    async def __aexit__(self, *exc: object) -> None:
        if exc[0] is not None:
            self.interrupt()
        await self.aclose()

    def __aiter__(self) -> EchoStream:
        return self

    async def __anext__(self) -> EchoEvent:
        if self._closed:
            raise StopAsyncIteration
        self._ensure_worker()
        ev = await self._events.get()
        if ev is _END:
            self._closed = True
            raise StopAsyncIteration
        return ev  # type: ignore[return-value]

    # -- internals ----------------------------------------------------------
    def _ensure_worker(self) -> None:
        if self._worker is None and not self._closing:
            loop = asyncio.get_running_loop()
            if self._avatars is not None and self._idle_task is None:
                self._idle_task = loop.create_task(self._fetch_idle(), name="talksign-echo-idle")
            self._worker = loop.create_task(self._run(), name="talksign-echo-stream")

    async def _fetch_idle(self) -> None:
        """One free GET /v1/avatars/{id}: the idle loop, so players show the avatar before the first sentence."""
        try:
            assert self._avatars is not None
            res = await self._avatars.get(self.avatar, language=self.language)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - best effort; the first realtime answer also carries idle
            return
        idle = (res.get("data") or {}).get("idle") if isinstance(res, Mapping) else None
        if idle and idle.get("url") and self._idle is None and not self._finished:
            self._idle = idle
            self._events.put_nowait(IdleEvent(idle=idle, reason="ready"))

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _on_pause(self) -> None:
        self._timer = None
        sentence = self._splitter.flush()
        if sentence:
            self._enqueue(sentence)

    def _enqueue(self, text: str) -> None:
        self._pending.append(_Item(self._next_index, text))
        self._next_index += 1
        self._fill_prefetch()
        self._wake.set()

    def _fill_prefetch(self) -> None:
        for i, item in enumerate(self._pending):
            if i > self.prefetch:
                break
            if item.task is None:
                item.task = asyncio.get_running_loop().create_task(self._fetch(item.text))

    async def _fetch(self, text: str) -> RealtimeResponse:
        return await self._api.realtime(
            text, avatar=self.avatar, language=self.language, model=self.model, config=self.config
        )

    def _finish(self) -> None:
        if not self._finished:
            self._finished = True
            self._events.put_nowait(DoneEvent())
            self._events.put_nowait(_END)

    async def _run(self) -> None:
        try:
            while True:
                if not self._pending:
                    if self._closing:
                        return
                    self._wake.clear()
                    await self._wake.wait()
                    continue
                self._fill_prefetch()
                item = self._pending[0]
                assert item.task is not None
                await asyncio.wait({item.task})
                if not self._pending or self._pending[0] is not item:
                    continue  # interrupted while waiting
                self._pending.popleft()
                self._fill_prefetch()
                if item.task.cancelled():
                    continue
                exc = item.task.exception()
                if exc is not None:
                    self._events.put_nowait(ErrorEvent(error=exc, sentence_index=item.index, text=item.text))
                else:
                    self._deliver(item, item.task.result())
                if not self._pending and not self._splitter.pending.strip():
                    self._events.put_nowait(IdleEvent(idle=self._idle, reason="drained"))
        finally:
            for item in self._pending:
                if item.task is not None:
                    item.task.cancel()
            if self._idle_task is not None and not self._idle_task.done():
                self._idle_task.cancel()
            self._finish()

    def _deliver(self, item: _Item, response: RealtimeResponse) -> None:
        data = response.get("data") or {}
        idle = data.get("idle")
        if idle and idle.get("url"):
            self._idle = idle
        self._events.put_nowait(SentenceEvent(index=item.index, text=item.text, response=response))
        clips = [c for c in data.get("playlist") or [] if c.get("url")]
        for i, clip in enumerate(clips):
            self._events.put_nowait(ClipEvent(sentence_index=item.index, index=i, clip=clip, last=i == len(clips) - 1))
