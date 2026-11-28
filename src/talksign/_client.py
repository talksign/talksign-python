from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal, cast

import httpx

from . import _requests as r
from ._base import DEFAULT_MAX_RETRIES, AsyncHTTP, SyncHTTP
from ._echo import EchoStream
from ._resources import (
    AsyncAvatars,
    AsyncBalanceResource,
    AsyncJobs,
    AsyncMeetings,
    AsyncModels,
    AsyncSignToSpeech,
    AsyncSpeechToSign,
    AsyncSpeechToSpeech,
    AsyncTokens,
    AsyncUploads,
    AsyncUsageResource,
    AsyncVoiceResource,
    Avatars,
    BalanceResource,
    Jobs,
    Meetings,
    Models,
    SignToSpeech,
    SpeechToSign,
    SpeechToSpeech,
    Tokens,
    Uploads,
    UsageResource,
    VoiceResource,
)
from .types import Warmup

__all__ = ["AsyncTalksign", "Talksign"]


class Talksign(SyncHTTP):
    """Synchronous Talksign client.

    ``api_key`` defaults to the ``TALKSIGN_API_KEY`` environment variable and ``base_url`` to
    ``TALKSIGN_BASE_URL`` or ``https://api.talksign.co``. Retries 429/5xx/network errors ``max_retries`` times.
    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        default_headers: Mapping[str, str] | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
            default_headers=default_headers,
            http_client=http_client,
        )
        self.speech_to_sign = SpeechToSign(self)
        self.avatars = Avatars(self)
        self.sign_to_speech = SignToSpeech(self)
        self.speech_to_speech = SpeechToSpeech(self)
        self.voice = VoiceResource(self)
        self.jobs = Jobs(self)
        self.uploads = Uploads(self)
        self.meetings = Meetings(self)
        self.models = Models(self)
        self.usage = UsageResource(self)
        self.balance = BalanceResource(self)
        self.tokens = Tokens(self)
        self.echo = Echo(self)

    def warmup(self) -> Warmup:
        """Same as ``models.warmup()``."""
        return self.models.warmup()

    def openapi(self) -> dict[str, Any]:
        """The API's OpenAPI 3.1 document."""
        return cast(dict[str, Any], self.request(r.openapi()))

    def __enter__(self) -> Talksign:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class AsyncTalksign(AsyncHTTP):
    """Asynchronous Talksign client (same resources as :class:`Talksign`, methods are ``async``)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float | httpx.Timeout | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        default_headers: Mapping[str, str] | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
            default_headers=default_headers,
            http_client=http_client,
        )
        self.speech_to_sign = AsyncSpeechToSign(self)
        self.avatars = AsyncAvatars(self)
        self.sign_to_speech = AsyncSignToSpeech(self)
        self.speech_to_speech = AsyncSpeechToSpeech(self)
        self.voice = AsyncVoiceResource(self)
        self.jobs = AsyncJobs(self)
        self.uploads = AsyncUploads(self)
        self.meetings = AsyncMeetings(self)
        self.models = AsyncModels(self)
        self.usage = AsyncUsageResource(self)
        self.balance = AsyncBalanceResource(self)
        self.tokens = AsyncTokens(self)
        self.echo = AsyncEcho(self)

    async def warmup(self) -> Warmup:
        """Same as ``models.warmup()``."""
        return await self.models.warmup()

    async def openapi(self) -> dict[str, Any]:
        return cast(dict[str, Any], await self.request(r.openapi()))

    async def __aenter__(self) -> AsyncTalksign:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()


_STREAM_DOC = """Opens a live :class:`EchoStream`.

    Args:
        avatar: preset (``arthur``, ``amara``) or one of your custom avatar ids.
        language: sign language (``asl``; ``bsl`` when enabled for your account).
        max_chars: force a sentence cut after this many characters.
        idle_flush: force a cut after this many seconds without new text.
        prefetch: how many sentences to request ahead of the one being delivered.
        chunking: ``"sentence"`` (default: one call per sentence, lowest latency) or ``"full"`` (buffer
            everything until :meth:`EchoStream.flush` / close and sign it in one call).
        first_chunk_chars: in ``"sentence"`` mode, let the first piece of each reply be cut at a comma /
            clause boundary once it has this many characters, so the avatar starts sooner. ``0`` = off.
        fetch_idle: fetch the avatar's idle loop at start (one free ``GET /v1/avatars/{id}``), so a player
            can show the avatar before the first sentence. An ``idle`` event with ``reason="ready"`` follows.
"""


class AsyncEcho:
    def __init__(self, client: AsyncTalksign) -> None:
        self._client = client

    def stream(
        self,
        *,
        avatar: str = "arthur",
        language: str = "asl",
        model: str | None = None,
        config: Mapping[str, Any] | None = None,
        max_chars: int = 120,
        idle_flush: float = 1.2,
        prefetch: int = 1,
        chunking: Literal["sentence", "full"] = "sentence",
        first_chunk_chars: int = 40,
        fetch_idle: bool = True,
    ) -> EchoStream:
        return EchoStream(
            self._client.speech_to_sign,
            avatars=self._client.avatars if fetch_idle else None,
            chunking=chunking,
            first_chunk_chars=first_chunk_chars,
            avatar=avatar,
            language=language,
            model=model,
            config=config,
            max_chars=max_chars,
            idle_flush=idle_flush,
            prefetch=prefetch,
        )

    stream.__doc__ = _STREAM_DOC


class Echo:
    """Live signing for the sync client. The stream itself is async (it runs inside your event loop)."""

    def __init__(self, client: Talksign) -> None:
        self._client = client

    def stream(
        self,
        *,
        avatar: str = "arthur",
        language: str = "asl",
        model: str | None = None,
        config: Mapping[str, Any] | None = None,
        max_chars: int = 120,
        idle_flush: float = 1.2,
        prefetch: int = 1,
        chunking: Literal["sentence", "full"] = "sentence",
        first_chunk_chars: int = 40,
        fetch_idle: bool = True,
    ) -> EchoStream:
        c = self._client
        aclient = AsyncTalksign(
            api_key=c.api_key,
            base_url=c.base_url,
            timeout=c.timeout,
            max_retries=c.max_retries,
            default_headers=c._default_headers,
        )
        return EchoStream(
            aclient.speech_to_sign,
            avatars=aclient.avatars if fetch_idle else None,
            chunking=chunking,
            first_chunk_chars=first_chunk_chars,
            avatar=avatar,
            language=language,
            model=model,
            config=config,
            max_chars=max_chars,
            idle_flush=idle_flush,
            prefetch=prefetch,
            on_close=aclient.aclose,
        )

    stream.__doc__ = _STREAM_DOC
