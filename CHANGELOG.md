# Changelog

## 0.2.1 (unreleased)

- Sign videos: `speech_to_sign.studio(model=..., resolution=...)`: `echo-2.0` (720p or 1080p) or `echo-2.0-lite` (720p only). API prices are now per second.
- Speech to speech is removed: the API no longer offers it.
- Faster first avatar frame: `EchoFrameSource` starts downloading the idle clip as soon as its URL is known and
  shows the clip's first frame as a still while the rest downloads. Offline test (slow fake CDN, 0.15 s avatar
  lookup): 86 background frames (~2.9 s) before the avatar → 8 frames (~0.27 s). Works for faststart MP4s; for
  clips with `moov` at the end one small Range request for the tail is made.
- `EchoFrameSource.start()`: begin the idle lookup/download at session start (iteration calls it too).
- `EchoFrameSource(poster=...)`: image/clip bytes, an RGB array or a URL shown before the idle loop is ready.
- `talksign.video.first_frame()`: decode just the first frame of a clip or image.
- Fix: a clip reader closed while its worker thread was still decoding could crash the process (rare segfault).

## 0.2.0 (unreleased)

- `EchoFrameSource.aclose()` cancels clip downloads still in flight before closing its HTTP client (no more
  "Task exception was never retrieved" after an interrupt or shutdown); new `ClipCache.aclose()`.
- `client.tokens.create(expires_in=, allowed_origins=, scopes=)`: short-lived browser tokens (`tst_…`) for web pages.
- Avatars carry `idle` (signed idle-loop URL); `avatars.list/get` take `language=`.
- `echo.stream()` fetches the avatar's idle loop at start (one free call; `idle` event with `reason="ready"`), so
  players show the avatar before the first sentence. `fetch_idle=False` turns it off.
- `echo.stream(chunking="full")`: buffer until flush/close and sign in one call. Default stays `"sentence"`.
- `echo.stream(first_chunk_chars=40)` (default on): the first piece of a reply may be cut at a comma/clause, so
  signing starts sooner. `SentenceSplitter(first_chunk_chars=...)`.
- `EchoFrameSource(realtime=False)`: never emits idle/background filler while signing work is pending (offline
  renders were blank when clips were still downloading).
- `EchoStream.busy`, `EchoStream.wait_idle_fetched()`.
- LICENSE: removed the duplicated Apache appendix.

## 0.1.0 (unreleased)

- First release.
- `Talksign` and `AsyncTalksign` clients for the `/v1` REST API: speech-to-sign (realtime, studio, gloss, video),
  avatars, jobs (with `wait`), uploads, meetings, speech-to-speech, voice, models, warmup, usage and balance.
- Typed errors, automatic retries with backoff and `Retry-After`, automatic `Idempotency-Key` on POST.
- `client.echo.stream()`: live Echo 2.0 signing from streamed text (sentence splitter, prefetch, interrupt).
- `talksign.video.EchoFrameSource` (extra `video`): steady RGB frames for video pipelines and voice-agent plugins.
