# Changelog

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
