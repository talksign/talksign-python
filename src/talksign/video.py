"""Steady RGB frames from an :class:`~talksign.EchoStream` (``pip install "talksign[video]"``).

:class:`EchoFrameSource` is the building block of the voice-agent plugins: push text in, read
``numpy`` frames (``height x width x 3``, ``uint8``, RGB) out at a fixed frame rate. It loops the
avatar's idle clip when nothing is being signed, crossfades between clips, downloads clips with
bounded concurrency and a small LRU cache, and decodes video in a worker thread so the event loop
never blocks.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import threading
from collections import OrderedDict, deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import httpx

try:
    import av
    import numpy as np
except ImportError as e:  # pragma: no cover - exercised only without the extra
    raise ImportError('talksign.video needs the "video" extra: pip install "talksign[video]"') from e

from ._echo import ClipEvent, DoneEvent, EchoStream, IdleEvent, SentenceEvent
from .types import Clip

if TYPE_CHECKING:
    from numpy.typing import NDArray

    from ._client import AsyncTalksign

    Frame = NDArray[np.uint8]
else:
    Frame = Any

__all__ = ["ClipCache", "EchoFrameSource", "Frame", "decode_clip", "first_frame"]

_EPS = 1e-6
_BATCH = 6
_POSTER_STEP = 24 * 1024  # retry the first-frame decode every ~24 KB of a progressive idle download
_TAIL_BYTES = 256 * 1024  # Range-fetched tail of a non-faststart idle clip (holds its moov)


# ----------------------------------------------------------------------------
# Decoding (runs in a worker thread)
# ----------------------------------------------------------------------------
def _fit(frame: Any, width: int, height: int, background: tuple[int, int, int]) -> Frame:
    fw, fh = frame.width, frame.height
    scale = min(width / fw, height / fh)
    nw, nh = max(2, int(round(fw * scale))), max(2, int(round(fh * scale)))
    nw, nh = min(nw, width), min(nh, height)
    arr: Frame = frame.reformat(width=nw, height=nh, format="rgb24").to_ndarray()
    if nw == width and nh == height:
        return arr
    canvas: Frame = np.empty((height, width, 3), dtype=np.uint8)
    canvas[:, :] = background
    x, y = (width - nw) // 2, (height - nh) // 2
    canvas[y : y + nh, x : x + nw] = arr
    return canvas


def decode_clip(
    data: bytes,
    *,
    width: int,
    height: int,
    fps: float,
    start_s: float | None = None,
    end_s: float | None = None,
    speed: float = 1.0,
    background: tuple[int, int, int] = (255, 255, 255),
) -> Iterator[Frame]:
    """Yields the clip's frames resampled to ``fps`` (played at ``speed``) and fitted into ``width x height``.

    Only ``[start_s, end_s]`` of the source is used. Blocking: run it in a thread.
    """
    step = max(speed, 0.05) / fps
    target = max(0.0, start_s or 0.0)
    container = av.open(io.BytesIO(data), mode="r")
    try:
        stream = container.streams.video[0]
        rate = float(stream.average_rate or stream.guessed_rate or 30)
        prev: Any = None
        prev_t = 0.0
        prev_rgb: Frame | None = None
        index = 0
        for fr in container.decode(stream):
            t = float(fr.time) if fr.time is not None else index / rate
            index += 1
            if end_s is not None and t > end_s + _EPS:
                break
            while prev is not None and t > target + _EPS:
                if prev_rgb is None:
                    prev_rgb = _fit(prev, width, height, background)
                yield prev_rgb
                target += step
            prev, prev_rgb, prev_t = fr, None, t
        if prev is not None:
            last_end = end_s if end_s is not None else prev_t + 1.0 / rate
            while target < last_end - _EPS:
                if prev_rgb is None:
                    prev_rgb = _fit(prev, width, height, background)
                yield prev_rgb
                target += step
    finally:
        container.close()


def first_frame(
    data: bytes, *, width: int, height: int, background: tuple[int, int, int] = (255, 255, 255)
) -> Frame | None:
    """Decodes only the first frame of a clip or image (fitted into ``width x height``), or ``None``.

    Works on a partial download when the MP4's ``moov`` atom is at the front (``+faststart``). Blocking.
    """
    try:
        container = av.open(io.BytesIO(data), mode="r")
    except Exception:  # noqa: BLE001 - partial/unknown data: not decodable yet
        return None
    try:
        for fr in container.decode(video=0):
            return _fit(fr, width, height, background)
    except Exception:  # noqa: BLE001
        return None
    finally:
        with contextlib.suppress(Exception):
            container.close()
    return None


def _moov_at_end(head: bytes) -> bool:
    """True when the top-level MP4 boxes in ``head`` reach ``mdat`` before any ``moov`` (no faststart)."""
    pos = 0
    while pos + 8 <= len(head):
        size = int.from_bytes(head[pos : pos + 4], "big")
        kind = head[pos + 4 : pos + 8]
        if kind == b"moov":
            return False
        if kind == b"mdat":
            return True
        if size == 1 and pos + 16 <= len(head):
            size = int.from_bytes(head[pos + 8 : pos + 16], "big")
        if size < 8:
            return False
        pos += size
    return False


def _next_batch(it: Iterator[Frame], n: int) -> list[Frame]:
    out: list[Frame] = []
    for frame in it:
        out.append(frame)
        if len(out) >= n:
            break
    return out


class _Reader:
    """Pulls decoded frames from a clip, a few at a time, in a worker thread (always one batch ahead)."""

    def __init__(
        self, data: bytes, opts: dict[str, Any], *, start_s: float | None, end_s: float | None, speed: float
    ) -> None:
        self._it = decode_clip(data, start_s=start_s, end_s=end_s, speed=speed, **opts)
        self._buf: deque[Frame] = deque()
        self._task: asyncio.Task[list[Frame]] | None = None
        self._done = False
        self._lock = threading.Lock()  # the decoder is never touched by two threads at once

    def _batch(self) -> list[Frame]:
        with self._lock:
            if self._done:
                return []
            return _next_batch(self._it, _BATCH)

    def prime(self) -> None:
        if self._task is None and not self._done:
            self._task = asyncio.get_running_loop().create_task(asyncio.to_thread(self._batch))

    async def next(self) -> Frame | None:
        while not self._buf:
            if self._done:
                return None
            self.prime()
            assert self._task is not None
            batch = await self._task
            self._task = None
            if len(batch) < _BATCH:
                self._done = True
            self._buf.extend(batch)
        frame = self._buf.popleft()
        if len(self._buf) < _BATCH // 2:
            self.prime()
        return frame

    def close(self) -> None:
        self._done = True
        self._buf.clear()
        task, self._task = self._task, None
        it, lock = self._it, self._lock

        def _close() -> None:
            with lock, contextlib.suppress(Exception):
                it.close()  # type: ignore[attr-defined]

        if task is not None and not task.done():
            task.add_done_callback(lambda _t: asyncio.get_running_loop().run_in_executor(None, _close))
        else:
            with contextlib.suppress(RuntimeError):
                asyncio.get_running_loop().run_in_executor(None, _close)


# ----------------------------------------------------------------------------
# Downloads
# ----------------------------------------------------------------------------
def _consume_exception(fut: asyncio.Future[Any]) -> None:
    if not fut.cancelled():
        fut.exception()


class ClipCache:
    """Downloads clip URLs with bounded concurrency into a small LRU cache.

    Signed URLs change per call while the clip stays the same, so the cache key ignores the query string.
    """

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        max_concurrency: int = 3,
        max_items: int = 32,
        max_bytes: int = 128 * 1024 * 1024,
    ) -> None:
        self._http = http
        self._sem = asyncio.Semaphore(max(1, max_concurrency))
        self._lru: OrderedDict[str, bytes] = OrderedDict()
        self._inflight: dict[str, asyncio.Future[bytes]] = {}
        self.max_items = max_items
        self.max_bytes = max_bytes
        self._bytes = 0

    @staticmethod
    def key(url: str) -> str:
        return url.split("?", 1)[0]

    def __contains__(self, url: str) -> bool:
        return self.key(url) in self._lru

    def __len__(self) -> int:
        return len(self._lru)

    async def get(self, url: str) -> bytes:
        k = self.key(url)
        if k in self._lru:
            self._lru.move_to_end(k)
            return self._lru[k]
        fut = self._inflight.get(k)
        if fut is None:
            fut = asyncio.get_running_loop().create_task(self._download(url, k))
            fut.add_done_callback(_consume_exception)  # a prefetch nobody awaits (e.g. after interrupt) stays quiet
            self._inflight[k] = fut
        return await asyncio.shield(fut)

    async def aclose(self) -> None:
        """Cancels downloads still in flight (call before closing the HTTP client)."""
        pending = list(self._inflight.values())
        for fut in pending:
            fut.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    async def _download(self, url: str, k: str) -> bytes:
        try:
            async with self._sem:
                resp = await self._http.get(url)
                resp.raise_for_status()
                data = resp.content
            self._put(k, data)
            return data
        finally:
            self._inflight.pop(k, None)

    def _put(self, k: str, data: bytes) -> None:
        if len(data) > self.max_bytes:
            return
        self._lru[k] = data
        self._bytes += len(data)
        while self._lru and (len(self._lru) > self.max_items or self._bytes > self.max_bytes):
            _, old = self._lru.popitem(last=False)
            self._bytes -= len(old)


# ----------------------------------------------------------------------------
# Frame source
# ----------------------------------------------------------------------------
@dataclass
class _Segment:
    url: str
    start_s: float | None = None
    end_s: float | None = None
    speed: float = 1.0
    task: asyncio.Task[bytes] | None = None
    reader: _Reader | None = None


@dataclass
class _Word:
    clip: Clip
    segments: list[_Segment]
    seamless: bool  # has neutral-pose in/out clips: no crossfade needed
    pos: int = 0
    started: bool = field(default=False)


def _word_from_clip(clip: Clip) -> _Word:
    url = clip.get("url")
    assert url
    in_url, out_url = clip.get("in_url"), clip.get("out_url")
    if in_url and out_url:
        speed = float(clip.get("in_out_speed") or 1.0)
        segs = [
            _Segment(in_url, speed=speed),
            _Segment(url, start_s=clip.get("active_start_s"), end_s=clip.get("active_end_s")),
            _Segment(out_url, speed=speed),
        ]
        return _Word(clip, segs, seamless=True)
    return _Word(clip, [_Segment(url)], seamless=False)


class EchoFrameSource:
    """A steady stream of RGB frames for an :class:`~talksign.EchoStream`.

    ``async for frame in source`` yields one ``numpy`` array per frame (``height x width x 3`` ``uint8``) at
    ``fps`` frames per second (paced in real time when ``realtime=True``; as fast as possible otherwise).
    Text goes in with :meth:`push_text` / :meth:`flush`; :meth:`interrupt` stops signing at once and
    crossfades back to the idle loop.

    Start-up: call :meth:`start` (or just begin iterating) as early as possible. The idle clip is fetched as soon
    as its URL is known and its first frame is shown as a still while the rest downloads, so the avatar appears
    almost at once. ``poster`` (image/clip bytes, an RGB array, or a URL) is shown from the very first frame.
    Before any of that is known, frames show ``background``.
    """

    def __init__(
        self,
        stream: EchoStream,
        *,
        width: int = 1280,
        height: int = 720,
        fps: float = 30.0,
        crossfade_ms: float = 150.0,
        background: tuple[int, int, int] = (255, 255, 255),
        realtime: bool = True,
        max_downloads: int = 3,
        cache_items: int = 32,
        cache_bytes: int = 128 * 1024 * 1024,
        idle_url: str | None = None,
        poster: bytes | str | Frame | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        if width < 2 or height < 2 or fps <= 0:
            raise ValueError("width/height must be >= 2 and fps > 0")
        self.stream = stream
        self.width, self.height, self.fps = int(width), int(height), float(fps)
        self.background = background
        self.realtime = realtime
        self.crossfade_frames = max(0, int(round(crossfade_ms * self.fps / 1000.0)))
        self._own_http = http_client is None
        self._http = http_client or httpx.AsyncClient(timeout=30.0, follow_redirects=True)
        self.cache = ClipCache(self._http, max_concurrency=max_downloads, max_items=cache_items, max_bytes=cache_bytes)
        self._opts: dict[str, Any] = {
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "background": background,
        }
        self._queue: deque[_Word] = deque()
        self._word: _Word | None = None
        self._idle_url: str | None = idle_url
        self._idle_task: asyncio.Task[bytes] | None = None
        self._idle_reader: _Reader | None = None
        self._blank: Frame = np.empty((self.height, self.width, 3), dtype=np.uint8)
        self._blank[:, :] = background
        self._last: Frame = self._blank
        self._poster: Frame | None = None
        self._poster_task: asyncio.Task[None] | None = None
        self._poster_url: str | None = None
        if isinstance(poster, str):
            self._poster_url = poster
        elif isinstance(poster, (bytes, bytearray, memoryview)):
            self._poster = first_frame(bytes(poster), width=self.width, height=self.height, background=background)
        elif poster is not None:
            arr = np.asarray(poster, dtype=np.uint8)
            if arr.shape != (self.height, self.width, 3):
                raise ValueError(f"poster array must be {self.height}x{self.width}x3 RGB")
            self._poster = arr
        if self._poster is not None:
            self._last = self._poster
        self._fade_from: Frame | None = None
        self._fade_left = 0
        self._hold = 0
        self._events_task: asyncio.Task[None] | None = None
        self._stream_done = False
        self._closed = False
        self._t0: float | None = None
        self._n = 0

    @classmethod
    def from_client(
        cls, client: AsyncTalksign, *, avatar: str = "arthur", language: str = "asl", **kwargs: Any
    ) -> EchoFrameSource:
        """Shortcut: ``EchoFrameSource(client.echo.stream(avatar=..., language=...), **kwargs)``."""
        return cls(client.echo.stream(avatar=avatar, language=language), **kwargs)

    # -- control ---------------------------------------------------------------
    def start(self) -> None:
        """Starts the stream's idle-loop lookup and the idle clip download now (needs a running loop).

        Idempotent; iteration calls it too. Call it at session start, before the first reply.
        """
        if self._closed:
            return
        self._ensure_events()
        loop = asyncio.get_running_loop()
        if self._poster_url is not None and self._poster is None and self._poster_task is None:
            self._poster_task = loop.create_task(self._fetch_poster(self._poster_url))
        if self._idle_url is not None and self._idle_task is None:
            self._kick_idle()

    @property
    def is_signing(self) -> bool:
        """True while a word is playing or queued."""
        return self._word is not None or bool(self._queue)

    def push_text(self, chunk: str) -> None:
        self._ensure_events()
        self.stream.push_text(chunk)

    def flush(self) -> None:
        self._ensure_events()
        self.stream.flush()

    def interrupt(self) -> None:
        """Stops signing now and crossfades back to the idle loop."""
        self.stream.interrupt()
        self._drop_words()
        if self._word is not None:
            self._close_word(self._word)
            self._word = None
            self._start_fade()

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.stream.interrupt()
        await self.stream.aclose()
        if self._events_task is not None:
            self._events_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._events_task
        self._drop_words()
        if self._word is not None:
            self._close_word(self._word)
            self._word = None
        if self._idle_reader is not None:
            self._idle_reader.close()
        for t in (self._idle_task, self._poster_task):
            if t is not None:
                t.cancel()
                with contextlib.suppress(BaseException):
                    await t
        await self.cache.aclose()
        if self._own_http:
            await self._http.aclose()

    async def __aenter__(self) -> EchoFrameSource:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    # -- iteration -------------------------------------------------------------
    def __aiter__(self) -> EchoFrameSource:
        return self

    async def __anext__(self) -> Frame:
        if self._closed:
            raise StopAsyncIteration
        self.start()
        if self.realtime:
            await self._pace()
        frame = await self._next_frame()
        if self._fade_left > 0 and self._fade_from is not None:
            a = 1.0 - self._fade_left / (self.crossfade_frames + 1)
            frame = (self._fade_from.astype(np.float32) * (1.0 - a) + frame.astype(np.float32) * a).astype(np.uint8)
            self._fade_left -= 1
            if self._fade_left == 0:
                self._fade_from = None
        self._last = frame
        return frame

    async def _pace(self) -> None:
        loop = asyncio.get_running_loop()
        now = loop.time()
        if self._t0 is None:
            self._t0, self._n = now, 0
        target = self._t0 + self._n / self.fps
        if target > now:
            await asyncio.sleep(target - now)
        elif now - target > 0.25:  # fell behind (slow consumer): resync instead of bursting
            self._t0, self._n = now, 0
        self._n += 1

    # -- internals ---------------------------------------------------------------
    def _ensure_events(self) -> None:
        if self._events_task is None and not self._closed:
            self._events_task = asyncio.get_running_loop().create_task(self._consume())

    async def _consume(self) -> None:
        async for ev in self.stream:
            if isinstance(ev, SentenceEvent):
                idle = ev.idle
                if idle and idle.get("url"):
                    self._set_idle(idle["url"])
            elif isinstance(ev, ClipEvent):
                word = _word_from_clip(ev.clip)
                for seg in word.segments:
                    seg.task = asyncio.get_running_loop().create_task(self.cache.get(seg.url))
                self._queue.append(word)
            elif isinstance(ev, IdleEvent):
                if ev.idle and ev.idle.get("url"):
                    self._set_idle(ev.idle["url"])
            elif isinstance(ev, DoneEvent):
                self._stream_done = True

    def _set_idle(self, url: str) -> None:
        if self._idle_url is not None and ClipCache.key(self._idle_url) == ClipCache.key(url):
            self._idle_url = url  # fresh signature, same clip
            return
        self._idle_url = url
        if self._idle_task is not None:
            self._idle_task.cancel()
        self._idle_task = None
        if self._idle_reader is not None:
            self._idle_reader.close()
            self._idle_reader = None
        with contextlib.suppress(RuntimeError):  # no running loop: fetched lazily on the first frame
            asyncio.get_running_loop()
            self._kick_idle()

    def _kick_idle(self) -> None:
        if self._idle_url is not None and self._idle_task is None and not self._closed:
            task = asyncio.get_running_loop().create_task(self._fetch_idle(self._idle_url))
            task.add_done_callback(_consume_exception)
            self._idle_task = task

    def _want_poster(self) -> bool:
        return self._poster is None and self._poster_url is None

    def _set_poster(self, frame: Frame | None) -> None:
        if frame is not None and self._poster is None:
            self._poster = frame

    async def _fetch_poster(self, url: str) -> None:
        try:
            data = await self.cache.get(url)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - best effort
            return
        self._set_poster(await asyncio.to_thread(first_frame, data, **self._still_opts()))

    def _still_opts(self) -> dict[str, Any]:
        return {"width": self.width, "height": self.height, "background": self.background}

    async def _poster_from_tail(self, url: str, total: int, head: bytearray) -> None:
        try:
            start = max(0, total - _TAIL_BYTES)
            resp = await self._http.get(url, headers={"Range": f"bytes={start}-{total - 1}"})
            if resp.status_code != 206 or len(resp.content) != total - start:
                return
            tail = resp.content
            for _ in range(40):  # bounded: a moov bigger than the tail never decodes this way
                if not self._want_poster():
                    break
                sparse = bytearray(total)  # head + tail, zeros between: enough to decode frame one
                have = bytes(head)
                sparse[: len(have)] = have
                sparse[start:] = tail
                self._set_poster(await asyncio.to_thread(first_frame, bytes(sparse), **self._still_opts()))
                if self._want_poster():
                    await asyncio.sleep(0.05)  # head too short yet: retry as more arrives
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - best effort; the full download still lands
            return

    async def _fetch_idle(self, url: str) -> bytes:
        """Downloads the idle clip progressively; its first frame becomes the poster as soon as it decodes."""
        if url in self.cache:
            data = await self.cache.get(url)
            if self._want_poster():
                self._set_poster(await asyncio.to_thread(first_frame, data, **self._still_opts()))
            return data
        buf = bytearray()
        tried = 0
        tail_task: asyncio.Task[None] | None = None
        async with self._http.stream("GET", url) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            async for chunk in resp.aiter_bytes():
                buf += chunk
                if not self._want_poster() or len(buf) - tried < _POSTER_STEP:
                    continue
                tried = len(buf)
                if tail_task is None and total > len(buf) and _moov_at_end(bytes(buf)):
                    # moov at the end: one small Range request for the tail lets the head decode now
                    tail_task = asyncio.get_running_loop().create_task(self._poster_from_tail(url, total, buf))
                elif tail_task is None:
                    self._set_poster(await asyncio.to_thread(first_frame, bytes(buf), **self._still_opts()))
        if tail_task is not None and not tail_task.done():
            tail_task.cancel()
        data = bytes(buf)
        self.cache._put(ClipCache.key(url), data)
        if self._want_poster():  # moov at the end (no faststart): only decodable once complete
            self._set_poster(await asyncio.to_thread(first_frame, data, **self._still_opts()))
        return data

    def _drop_words(self) -> None:
        while self._queue:
            self._close_word(self._queue.popleft())

    @staticmethod
    def _close_word(word: _Word) -> None:
        for seg in word.segments:
            if seg.reader is not None:
                seg.reader.close()
                seg.reader = None
            if seg.task is not None and not seg.task.done():
                seg.task.cancel()

    def _start_fade(self) -> None:
        if self.crossfade_frames > 0:
            self._fade_from = self._last
            self._fade_left = self.crossfade_frames

    @staticmethod
    def _ready(seg: _Segment) -> bool | None:
        """True when downloaded, False while downloading, None when the download failed."""
        if seg.task is None or not seg.task.done():
            return False
        if seg.task.cancelled() or seg.task.exception() is not None:
            return None
        return True

    def _reader_for(self, seg: _Segment) -> _Reader:
        if seg.reader is None:
            assert seg.task is not None
            seg.reader = _Reader(seg.task.result(), self._opts, start_s=seg.start_s, end_s=seg.end_s, speed=seg.speed)
            seg.reader.prime()
        return seg.reader

    def _head_ready(self) -> bool:
        """Drops failed words at the head of the queue; True when the head word can start."""
        while self._queue:
            state = self._ready(self._queue[0].segments[0])
            if state is None:
                self._close_word(self._queue.popleft())
                continue
            return state
        return False

    def _prime_next(self) -> None:
        """Opens the decoder of what plays next, so switching never waits on a cold decoder."""
        nxt: _Segment | None = None
        if self._word is not None and self._word.pos + 1 < len(self._word.segments):
            nxt = self._word.segments[self._word.pos + 1]
        elif self._queue:
            nxt = self._queue[0].segments[0]
        if nxt is not None and self._ready(nxt):
            self._reader_for(nxt)

    async def _next_frame(self) -> Frame:
        for _ in range(64):  # bounded: each pass either returns a frame or advances state
            if self._word is None:
                if not self.realtime and not self._head_ready() and await self._wait_for_work():
                    continue
                if self._head_ready():
                    self._word = self._queue.popleft()
                    self._start_fade()  # idle -> signing
                    self._hold = 0
                elif self._queue and self._hold < self.fps:
                    # next word still downloading right after signing: hold the last frame briefly
                    if self._last is not self._blank and self._hold > 0:
                        self._hold += 1
                        return self._last
                    return await self._idle_frame()
                else:
                    return await self._idle_frame()
            word = self._word
            seg = word.segments[word.pos]
            state = self._ready(seg)
            if state is None:  # failed download: skip the word
                self._close_word(word)
                self._word = None
                continue
            if state is False:
                if not self.realtime:  # offline: wait for the download, never pad with filler
                    await self._await_seg(seg)
                    continue
                self._hold += 1
                return self._last
            reader = self._reader_for(seg)
            self._prime_next()
            frame = await reader.next()
            if frame is not None:
                return frame
            reader.close()
            seg.reader = None
            word.pos += 1
            if word.pos < len(word.segments):
                continue
            # word finished
            self._word = None
            if self._queue and self._head_ready():
                nxt = self._queue[0]
                self._word = self._queue.popleft()
                if not (word.seamless and nxt.seamless):
                    self._start_fade()
                continue
            if self._queue:
                if not self.realtime:
                    await self._await_seg(self._queue[0].segments[0])
                    continue
                self._hold = 1  # next word is downloading: hold
                return self._last
            self._start_fade()  # signing -> idle
            self._hold = 0
            continue
        return self._last

    @staticmethod
    async def _await_seg(seg: _Segment) -> None:
        if seg.task is not None and not seg.task.done():
            await asyncio.wait({seg.task})

    async def _wait_for_work(self) -> bool:
        """Offline mode: waits while sentences are in flight or the head word downloads.

        Returns True when there is a word to play (or a failed one to drop), False when nothing is pending."""
        while not self._closed:
            if self._queue:
                await self._await_seg(self._queue[0].segments[0])
                return True
            if self._stream_done or not self.stream.busy:
                return False
            await asyncio.sleep(0.005)  # the event consumer is turning responses into words
        return False

    async def _idle_frame(self) -> Frame:
        if self._idle_url is None and not self.realtime:
            idle = await self.stream.wait_idle_fetched()  # offline: show the avatar, not a blank, from frame 1
            if idle and idle.get("url") and self._idle_url is None:
                self._set_idle(idle["url"])
        if self._idle_url is None:
            return self._still()
        if self._idle_task is None:
            self._kick_idle()
        assert self._idle_task is not None
        if not self._idle_task.done():
            if not self.realtime:
                await asyncio.wait({self._idle_task})
                return await self._idle_frame()
            return self._still()
        if self._idle_task.cancelled() or self._idle_task.exception() is not None:
            self._idle_task = None
            self._idle_url = None
            return self._still()
        for _ in range(2):
            if self._idle_reader is None:
                self._idle_reader = _Reader(self._idle_task.result(), self._opts, start_s=None, end_s=None, speed=1.0)
            frame = await self._idle_reader.next()
            if frame is not None:
                return frame
            self._idle_reader.close()
            self._idle_reader = None  # loop the idle clip
        return self._last

    def _still(self) -> Frame:
        """What to show while the idle loop is not playable yet: the last frame, else the poster, else background."""
        if self._last is self._blank and self._poster is not None:
            return self._poster
        return self._last
