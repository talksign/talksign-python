from __future__ import annotations

import asyncio

import httpx
import numpy as np
import pytest
import respx

from talksign import AsyncTalksign
from talksign.video import ClipCache, EchoFrameSource, decode_clip, first_frame

from .conftest import BASE, KEY

CDN = "https://cdn.example.invalid"
RT = BASE + "/v1/speech-to-sign/realtime"


def color_of(frame: np.ndarray) -> str:
    r, g, b = frame[frame.shape[0] // 2, frame.shape[1] // 2].astype(int)
    if r > 150 and g < 100 and b < 100:
        return "red"
    if b > 150 and r < 100 and g < 100:
        return "blue"
    if g > 100 and r < 100 and b < 100:
        return "green"
    if r < 40 and g < 40 and b < 40:
        return "black"
    if r > 200 and g > 200 and b > 200:
        return "white"
    return "mix"


def test_decode_clip_resample_range_speed(clips):
    frames = list(decode_clip(clips["test"], width=32, height=32, fps=30))
    assert len(frames) == 10 and frames[0].shape == (32, 32, 3) and frames[0].dtype == np.uint8
    assert len(list(decode_clip(clips["test"], width=32, height=24, fps=15))) == 5
    assert len(list(decode_clip(clips["test"], width=32, height=24, fps=30, speed=2.0))) == 5
    part = list(decode_clip(clips["test"], width=32, height=24, fps=30, start_s=0.1, end_s=0.2))
    assert 2 <= len(part) <= 4
    # letterboxing keeps the aspect ratio and fills with the background colour
    boxed = next(decode_clip(clips["red"], width=64, height=96, fps=30, background=(0, 0, 255)))
    assert tuple(boxed[0, 0]) == (0, 0, 255) and color_of(boxed) == "red"


async def test_clip_cache_lru_and_dedupe():
    calls = []

    def handler(req):
        calls.append(str(req.url))
        return httpx.Response(200, content=b"x" * 10)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        cache = ClipCache(http, max_items=2)
        a, b = await asyncio.gather(cache.get(CDN + "/a.mp4?sig=1"), cache.get(CDN + "/a.mp4?sig=2"))
        assert a == b and len(calls) == 1
        await cache.get(CDN + "/b.mp4")
        await cache.get(CDN + "/c.mp4")
        assert len(cache) == 2 and (CDN + "/a.mp4") not in cache
        await cache.get(CDN + "/c.mp4?sig=9")
        assert len(calls) == 3


def mock_cdn(clips, seen=None):
    def handler(req):
        name = req.url.path.strip("/").removesuffix(".mp4")
        if seen is not None:
            seen.append((name, "authorization" in req.headers))
        return httpx.Response(200, content=clips[name])

    respx.get(url__startswith=CDN).mock(side_effect=handler)


def realtime_response(words, *, in_out=False, delay=0.0):
    async def handler(req):
        await asyncio.sleep(delay)
        playlist = []
        for w in words:
            clip = {"gloss": w.upper(), "url": f"{CDN}/{w}.mp4?sig=1"}
            if in_out:
                clip.update(
                    in_url=f"{CDN}/green.mp4?s=1",
                    out_url=f"{CDN}/green.mp4?s=2",
                    active_start_s=0.0,
                    active_end_s=0.1,
                    in_out_speed=2.0,
                )
            playlist.append(clip)
        return httpx.Response(
            200, json={"success": True, "data": {"playlist": playlist, "idle": {"url": f"{CDN}/idle.mp4?sig=1"}}}
        )

    return handler


async def take(source, n):
    out = []
    async for f in source:
        out.append(f)
        if len(out) >= n:
            break
    return out


@respx.mock
async def test_frame_source_signs_then_idles(clips):
    seen: list = []
    mock_cdn(clips, seen)
    respx.post(RT).mock(side_effect=realtime_response(["red", "blue"]))
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        source = EchoFrameSource.from_client(c, width=48, height=32, fps=30, crossfade_ms=100, realtime=False)
        assert source.crossfade_frames == 3
        first = await take(source, 2)
        assert all(color_of(f) == "white" for f in first)  # background before anything is known
        source.push_text("red blue.")
        frames = []
        for _ in range(400):
            frames.append(await source.__anext__())
            if len(frames) > 20 and color_of(frames[-1]) == "black":
                break
            await asyncio.sleep(0)
        await source.aclose()
    colors = [color_of(f) for f in frames]
    seq = [c for i, c in enumerate(colors) if c != "mix" and (i == 0 or colors[i - 1] != c)]
    assert "red" in seq and "blue" in seq and seq.index("red") < seq.index("blue") and seq[-1] == "black"
    assert colors.count("red") >= 3 and colors.count("blue") >= 3
    assert "mix" in colors  # crossfades happened
    assert all(f.shape == (32, 48, 3) for f in frames)
    assert seen and not any(auth for _, auth in seen)  # clip downloads never carry the API key


@respx.mock
async def test_frame_source_in_out_segments_seamless(clips):
    mock_cdn(clips)
    respx.post(RT).mock(side_effect=realtime_response(["red"], in_out=True))
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        source = EchoFrameSource(c.echo.stream(), width=32, height=32, crossfade_ms=0, realtime=False)
        source.push_text("red.")
        colors = []
        for _ in range(400):
            colors.append(color_of(await source.__anext__()))
            if "red" in colors and colors[-1] == "black":
                break
            await asyncio.sleep(0)
        await source.aclose()
    runs = [c for i, c in enumerate(colors) if i == 0 or colors[i - 1] != c]
    assert runs[-4:] == ["green", "red", "green", "black"]
    # in/out at 2x speed: 6 source frames -> 3 output frames each
    assert colors.count("green") == 6 and 3 <= colors.count("red") <= 4


@respx.mock
async def test_frame_source_interrupt_returns_to_idle(clips):
    mock_cdn(clips)
    respx.post(RT).mock(side_effect=realtime_response(["red"] * 20))
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        source = EchoFrameSource(c.echo.stream(), width=32, height=32, crossfade_ms=0, realtime=False)
        source.push_text(" ".join(["red"] * 20) + ".")
        colors = []
        for _ in range(400):
            colors.append(color_of(await source.__anext__()))
            if colors.count("red") >= 4:
                break
            await asyncio.sleep(0)
        assert source.is_signing
        source.interrupt()
        assert not source.is_signing
        after = [color_of(f) for f in await take(source, 10)]
        await source.aclose()
    assert "red" not in after and after[-1] == "black"


@respx.mock
async def test_frame_source_realtime_pacing(clips):
    mock_cdn(clips)
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        source = EchoFrameSource(
            c.echo.stream(), width=16, height=16, fps=50, realtime=True, idle_url=f"{CDN}/idle.mp4"
        )
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        await take(source, 11)
        elapsed = loop.time() - t0
        await source.aclose()
    assert 0.15 <= elapsed < 1.5  # 10 intervals at 50 FPS = 0.2 s


def test_bad_args():
    with pytest.raises(ValueError):
        EchoFrameSource(None, fps=0)  # type: ignore[arg-type]


@respx.mock
async def test_offline_waits_for_signing_never_pads_with_filler(clips):
    """realtime=False (offline render): no idle/background frames while a sentence is in flight."""
    mock_cdn(clips)
    respx.get(BASE + "/v1/avatars/arthur").mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"idle": {"url": f"{CDN}/idle.mp4?sig=1"}}})
    )
    respx.post(RT).mock(side_effect=realtime_response(["red", "blue"], delay=0.3))
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        source = EchoFrameSource(c.echo.stream(), width=32, height=32, crossfade_ms=0, realtime=False)
        source.push_text("red blue.")
        source.flush()
        frames = [color_of(f) for f in await take(source, 12)]
        await source.aclose()
    assert frames[0] == "red", frames  # waited for the clip instead of emitting filler
    assert "white" not in frames and frames.count("red") == 6 and frames.count("blue") == 6


@respx.mock
async def test_offline_idle_from_avatar_before_any_text(clips):
    mock_cdn(clips)
    respx.get(BASE + "/v1/avatars/arthur").mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"idle": {"url": f"{CDN}/idle.mp4?sig=1"}}})
    )
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        source = EchoFrameSource(c.echo.stream(), width=32, height=32, crossfade_ms=0, realtime=False)
        frames = [color_of(f) for f in await take(source, 3)]
        await source.aclose()
    assert frames == ["black"] * 3  # the avatar's idle loop from frame 1, no paid call


# -- fast first avatar frame (0.2.1) ------------------------------------------------
def _slow_cdn(data: bytes, *, chunk: int = 8192, delay: float = 0.03, ranges: list | None = None):
    async def body():
        for i in range(0, len(data), chunk):
            await asyncio.sleep(delay)
            yield data[i : i + chunk]

    def handler(req):
        rg = req.headers.get("range")
        if rg and ranges is not None:
            a, b = map(int, rg.split("=")[1].split("-"))
            ranges.append((a, b))
            return httpx.Response(206, content=data[a : b + 1])
        return httpx.Response(200, stream=body(), headers={"content-length": str(len(data))})

    respx.get(url__startswith=CDN).mock(side_effect=handler)


@pytest.fixture(scope="module")
def big_idle(tmp_path_factory):
    import subprocess

    d = tmp_path_factory.mktemp("big")
    end, fs = d / "end.mp4", d / "fs.mp4"
    base = ["nice", "-n", "19", "ffmpeg", "-loglevel", "error", "-y"]
    subprocess.run(
        base
        + [
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x160:rate=30",
            "-t",
            "2",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-b:v",
            "1500k",
            "-threads",
            "1",
            str(end),
        ],
        check=True,
    )
    subprocess.run(base + ["-i", str(end), "-c", "copy", "-movflags", "+faststart", str(fs)], check=True)
    return {"end": end.read_bytes(), "fs": fs.read_bytes()}


async def _blank_frames_before_avatar(data, ranges=None, **kw):
    _slow_cdn(data, ranges=ranges)
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        source = EchoFrameSource(
            c.echo.stream(), width=32, height=32, fps=30, realtime=True, idle_url=f"{CDN}/idle.mp4?sig=1", **kw
        )
        source.start()
        n = 0
        async for f in source:
            if not (f > 250).all():
                break
            n += 1
            assert n < 300
        await source.aclose()
    return n, f


@pytest.mark.parametrize("kind", ["fs", "end"])
@respx.mock
async def test_idle_first_frame_shows_before_download_finishes(big_idle, kind):
    data = big_idle[kind]
    ranges: list = []
    full_s = (len(data) / 8192) * 0.03
    n, frame = await _blank_frames_before_avatar(data, ranges=ranges)
    assert n / 30 < full_s / 3, (n, full_s)  # far sooner than the whole clip arrives
    ref = first_frame(data, width=32, height=32)
    assert ref is not None and np.abs(frame.astype(int) - ref.astype(int)).mean() < 8  # it is frame one
    assert bool(ranges) == (kind == "end")  # tail Range request only when moov is at the end


@respx.mock
async def test_poster_bytes_shown_from_first_frame(clips):
    _slow_cdn(clips["idle"], delay=0.5)
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        source = EchoFrameSource(c.echo.stream(), width=32, height=32, realtime=True, poster=clips["red"])
        first = await take(source, 1)
        await source.aclose()
    assert color_of(first[0]) == "red"


@respx.mock
async def test_realtime_first_frame_not_blank_when_idle_cached(clips):
    mock_cdn(clips)
    async with AsyncTalksign(api_key=KEY, base_url=BASE) as c:
        source = EchoFrameSource(c.echo.stream(), width=32, height=32, realtime=True, idle_url=f"{CDN}/idle.mp4")
        source.start()
        await asyncio.sleep(0.2)  # session start -> first frame: the idle fetch already ran
        first = await take(source, 1)
        await source.aclose()
    assert color_of(first[0]) == "black"
