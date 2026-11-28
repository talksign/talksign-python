# Talksign Python SDK

The official Python library for the [Talksign](https://talksign.co) API: turn speech or text into
sign language video with **Echo 2.0**, in a few lines.

```sh
pip install talksign            # REST client + live stream
pip install "talksign[video]"   # + RGB frame decoder for video pipelines (PyAV, numpy)
```

Python 3.10+. Get an API key (`sk-live-…`) in the [Developer Console](https://developer.talksign.co)
and set it as `TALKSIGN_API_KEY`.

## REST quickstart

```python
from talksign import Talksign

client = Talksign()  # reads TALKSIGN_API_KEY

res = client.speech_to_sign.realtime("Hello, how are you?", avatar="arthur", language="asl")
for clip in res["data"]["playlist"]:
    print(clip["gloss"], clip["url"])
print("cost:", res["usage"]["costUsd"], "USD")

# One rendered MP4 instead of a clip playlist
video = client.speech_to_sign.studio("Welcome to our store", avatar="amara")
print(video["data"]["download_url"])

print(client.balance.retrieve()["available_usd"])
```

Async: use `AsyncTalksign` — same resources, `await` every call.

| Resource | Methods |
|---|---|
| `speech_to_sign` | `realtime`, `create`, `studio`, `gloss`, `video` |
| `avatars` | `list`, `get`, `create`, `delete`, `validate` |
| `jobs` | `create`, `get`, `list`, `cancel`, `wait` |
| `speech_to_speech` | `create` |
| `voice` | `create` (MP3 bytes), `create_json`, `voices` |
| `sign_to_speech` | `create` (not available in the API yet: raises `APIError` 501) |
| `uploads`, `meetings` | `create` / `create`, `get`, `stop` |
| `models` | `list`, `warmup` |
| `usage`, `balance` | `list`, `retrieve` |
| client | `openapi()` |

Responses are plain `dict`s typed with `TypedDict`s from `talksign.types`.

## Live signing from streamed text

`client.echo.stream()` turns text as it arrives (LLM tokens, TTS text) into an ordered stream of sign clips.
It cuts sentences, makes one realtime call per sentence with the next one prefetched, and can be interrupted.

```python
import asyncio
from talksign import AsyncTalksign


async def main():
    async with AsyncTalksign() as client:
        stream = client.echo.stream(avatar="arthur", language="asl")

        async def feed():
            for chunk in ["Hi there! ", "How can I ", "help you today?"]:
                stream.push_text(chunk)
            await stream.aclose()  # flush the rest, then "done"

        asyncio.create_task(feed())
        async for event in stream:
            if event.type == "sentence":
                print("signing:", event.text, event.glosses)
            elif event.type == "clip":
                print("  play", event.clip["gloss"], event.clip["url"])
            elif event.type == "idle":
                print("idle loop:", event.idle and event.idle["url"])


asyncio.run(main())
```

Events: `sentence` (has `glosses`, `usage`, `has_missing`), `clip` (in order; clips without a URL are skipped), `interrupted`, `idle` (nothing left, or after an interrupt), `error` (a sentence failed and was
skipped), `done`. Call `stream.interrupt()` when the user barges in: in-flight calls are aborted and the queue is dropped.

Each word's clip plays `in_url` → `url` from `active_start_s` to `active_end_s` → `out_url`; loop the `idle` clip in between.

## Video frames (for video pipelines and agent plugins)

```python
from talksign import AsyncTalksign
from talksign.video import EchoFrameSource

source = EchoFrameSource.from_client(AsyncTalksign(), avatar="arthur", width=1280, height=720, fps=30)
source.push_text("Nice to meet you.")
async for frame in source:  # numpy uint8 array (720, 1280, 3), RGB, at 30 FPS
    publish(frame)
```

It loops the idle clip while nothing is signing, crossfades between clips (150 ms), downloads clips with bounded
concurrency and an LRU cache, and decodes in a worker thread. `source.interrupt()` returns to idle at once.

## Errors and retries

All errors derive from `talksign.TalksignError` and carry `status_code`, `code`, `param` and `request_id`:
`APIError` (any HTTP error; base of) `AuthenticationError` (401), `InsufficientBalanceError` (402), `PermissionDeniedError` (403), `NotFoundError` (404),
`BadRequestError` (400/409/413/422), `RateLimitError` (429, `retry_after`), plus `APIConnectionError` / `APITimeoutError`. `status` is an alias of `status_code`.

429, 5xx and network errors are retried `max_retries` times (default 2) with exponential backoff, honouring `Retry-After`.
Every POST carries an `Idempotency-Key` (reused across retries), so a retried call is never charged twice. Pass your own
with `idempotency_key=`.

```python
client = Talksign(api_key="sk-live-…", base_url="https://api.talksign.co", timeout=30, max_retries=3)
```

## Licence

Apache-2.0. See [LICENSE](LICENSE).
