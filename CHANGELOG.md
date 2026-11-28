# Changelog

## 0.1.0 (unreleased)

- First release.
- `Talksign` and `AsyncTalksign` clients for the `/v1` REST API: speech-to-sign (realtime, studio, gloss, video),
  avatars, jobs (with `wait`), uploads, meetings, speech-to-speech, voice, models, warmup, usage and balance.
- Typed errors, automatic retries with backoff and `Retry-After`, automatic `Idempotency-Key` on POST.
- `client.echo.stream()`: live Echo 2.0 signing from streamed text (sentence splitter, prefetch, interrupt).
- `talksign.video.EchoFrameSource` (extra `video`): steady RGB frames for video pipelines and voice-agent plugins.
