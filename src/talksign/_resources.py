"""API resources. Each sync class has an async twin with the same methods (``async def``)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, cast

from . import _requests as r
from ._base import FileInput
from ._errors import TalksignError
from .types import (
    AvatarQualityResult,
    AvatarResponse,
    AvatarsResponse,
    Balance,
    BrowserToken,
    DeleteResponse,
    GlossResponse,
    Job,
    JobList,
    Meeting,
    ModelsResponse,
    RealtimeResponse,
    SpeechToSpeechResponse,
    StudioResponse,
    Upload,
    UsageList,
    VoiceJsonResponse,
    VoiceList,
    Warmup,
)

if TYPE_CHECKING:
    from ._base import AsyncHTTP, SyncHTTP


class JobWaitTimeout(TalksignError):
    """``jobs.wait`` gave up before the job finished (the job keeps running)."""


# ======================================================================
# Sync
# ======================================================================
class _Sync:
    def __init__(self, client: SyncHTTP) -> None:
        self._client = client


class SpeechToSign(_Sync):
    """Echo 2.0: text or speech to sign language video."""

    def realtime(
        self,
        text: str | None = None,
        *,
        audio: FileInput | None = None,
        language: str | None = None,
        avatar: str | None = None,
        model: str | None = None,
        duration_seconds: float | None = None,
        spoken_language: str | None = None,
        config: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> RealtimeResponse:
        """Playlist of short signed clip URLs for ``text`` (or transcribed ``audio``)."""
        return cast(
            RealtimeResponse,
            self._client.request(
                r.realtime(
                    text,
                    audio=audio,
                    language=language,
                    avatar=avatar,
                    model=model,
                    duration_seconds=duration_seconds,
                    spoken_language=spoken_language,
                    config=config,
                    idempotency_key=idempotency_key,
                    timeout=timeout,
                )
            ),
        )

    def create(
        self,
        text: str,
        *,
        mode: str | None = None,
        language: str | None = None,
        avatar: str | None = None,
        model: str | None = None,
        duration_seconds: float | None = None,
        config: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """``POST /speech-to-sign``: realtime playlist by default, a studio video with ``mode="studio"``."""
        return cast(
            dict[str, Any],
            self._client.request(
                r.create(
                    text,
                    mode=mode,
                    language=language,
                    avatar=avatar,
                    model=model,
                    duration_seconds=duration_seconds,
                    config=config,
                    idempotency_key=idempotency_key,
                    timeout=timeout,
                )
            ),
        )

    def studio(
        self,
        text: str,
        *,
        language: str | None = None,
        avatar: str | None = None,
        model: str | None = None,
        duration_seconds: float | None = None,
        config: Mapping[str, Any] | None = None,
        async_: bool = False,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> StudioResponse | Job:
        """One rendered MP4. With ``async_=True`` a :class:`Job` is returned; use ``jobs.wait``."""
        return cast(
            "StudioResponse | Job",
            self._client.request(
                r.studio(
                    text,
                    language=language,
                    avatar=avatar,
                    model=model,
                    duration_seconds=duration_seconds,
                    config=config,
                    async_=async_,
                    idempotency_key=idempotency_key,
                    timeout=timeout,
                )
            ),
        )

    def gloss(
        self,
        text: str,
        *,
        language: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> GlossResponse:
        """Sign language gloss tokens for ``text``."""
        return cast(
            GlossResponse,
            self._client.request(r.gloss(text, language=language, idempotency_key=idempotency_key, timeout=timeout)),
        )

    def video(self, request_id: str, *, timeout: float | None = None) -> bytes:
        """MP4 bytes of a studio render (kept 7 days)."""
        return cast(bytes, self._client.request(r.video(request_id, timeout=timeout)))


class Avatars(_Sync):
    def list(self, *, language: str | None = None) -> AvatarsResponse:
        """Every avatar you can use, each with ``idle`` (signed idle-loop URL or ``None``). Free."""
        return cast(AvatarsResponse, self._client.request(r.avatars_list(language)))

    def get(self, avatar_id: str, *, language: str | None = None) -> AvatarResponse:
        """One avatar (preset id like ``arthur`` or your custom id), with ``idle``. Free."""
        return cast(AvatarResponse, self._client.request(r.avatars_get(avatar_id, language)))

    def create(
        self,
        file: FileInput,
        *,
        name: str | None = None,
        strict: bool | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> AvatarResponse:
        """Upload a custom avatar photo/video. Adds a paid avatar slot when no free slot is owned."""
        return cast(
            AvatarResponse,
            self._client.request(
                r.avatars_create(file, name=name, strict=strict, idempotency_key=idempotency_key, timeout=timeout)
            ),
        )

    def delete(self, avatar_id: str) -> DeleteResponse:
        return cast(DeleteResponse, self._client.request(r.avatars_delete(avatar_id)))

    def validate(self, file: FileInput, *, timeout: float | None = None) -> AvatarQualityResult:
        """Free quality pre-check of an avatar photo/video (nothing stored)."""
        return cast(AvatarQualityResult, self._client.request(r.avatars_validate(file, timeout=timeout)))


class SignToSpeech(_Sync):
    """Palm (sign to speech). Not available in the API yet: the server answers 501 ``not_available``."""

    def create(self, video: FileInput | None = None, **fields: Any) -> dict[str, Any]:
        return cast(dict[str, Any], self._client.request(r.sign_to_speech(video, fields)))


class SpeechToSpeech(_Sync):
    def create(
        self,
        text: str,
        *,
        to_lang: str,
        from_lang: str | None = None,
        model: str | None = None,
        duration_seconds: float | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> SpeechToSpeechResponse:
        """Translate text between spoken languages."""
        return cast(
            SpeechToSpeechResponse,
            self._client.request(
                r.speech_to_speech(
                    text,
                    to_lang=to_lang,
                    from_lang=from_lang,
                    model=model,
                    duration_seconds=duration_seconds,
                    idempotency_key=idempotency_key,
                    timeout=timeout,
                )
            ),
        )


class VoiceResource(_Sync):
    def create(
        self,
        text: str,
        *,
        voice: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> bytes:
        """MP3 audio bytes for ``text``."""
        return cast(
            bytes,
            self._client.request(
                r.voice_create(
                    text, voice=voice, response_format=None, idempotency_key=idempotency_key, timeout=timeout
                )
            ),
        )

    def create_json(
        self,
        text: str,
        *,
        voice: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> VoiceJsonResponse:
        """Speech as JSON (base64 audio + usage)."""
        return cast(
            VoiceJsonResponse,
            self._client.request(
                r.voice_create(
                    text, voice=voice, response_format="json", idempotency_key=idempotency_key, timeout=timeout
                )
            ),
        )

    def voices(self) -> VoiceList:
        return cast(VoiceList, self._client.request(r.voice_voices()))


class Jobs(_Sync):
    def create(
        self,
        type: str,  # noqa: A002
        *,
        audio: FileInput | None = None,
        video: FileInput | None = None,
        photo: FileInput | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        **fields: Any,
    ) -> Job:
        """Queue an async job (``sign_video``, ``captions`` or ``sign_morph``). Other fields go in the body."""
        return cast(
            Job,
            self._client.request(
                r.jobs_create(
                    type,
                    files={"audio": audio, "video": video, "photo": photo},
                    fields=fields,
                    idempotency_key=idempotency_key,
                    timeout=timeout,
                )
            ),
        )

    def get(self, job_id: str) -> Job:
        return cast(Job, self._client.request(r.jobs_get(job_id)))

    def list(self, *, limit: int | None = None, starting_after: str | None = None) -> JobList:
        return cast(JobList, self._client.request(r.jobs_list(limit, starting_after)))

    def cancel(self, job_id: str) -> Job:
        return cast(Job, self._client.request(r.jobs_cancel(job_id)))

    def wait(self, job_id: str, *, poll_interval: float = 2.0, timeout: float = 900.0) -> Job:
        """Poll until the job is ``succeeded``, ``failed`` or ``canceled`` and return it."""
        deadline = time.monotonic() + timeout
        while True:
            job = self.get(job_id)
            if job.get("status") in r.TERMINAL_JOB_STATUSES:
                return job
            if time.monotonic() + poll_interval > deadline:
                raise JobWaitTimeout(
                    f"Job {job_id} still {job.get('status')} after {timeout:.0f}s.", code="wait_timeout"
                )
            time.sleep(poll_interval)


class Uploads(_Sync):
    def create(self, *, content_type: str, size_bytes: int) -> Upload:
        """Signed PUT link for a large source video (pass its ``id`` as ``video_upload_id``)."""
        return cast(Upload, self._client.request(r.uploads_create(content_type, size_bytes)))


class Meetings(_Sync):
    def create(
        self,
        meeting_url: str,
        *,
        disclosure_accepted: bool,
        avatar: str | None = None,
        background: str | None = None,
        idempotency_key: str | None = None,
    ) -> Meeting:
        return cast(
            Meeting,
            self._client.request(
                r.meetings_create(
                    meeting_url,
                    disclosure_accepted=disclosure_accepted,
                    avatar=avatar,
                    background=background,
                    idempotency_key=idempotency_key,
                )
            ),
        )

    def get(self, meeting_id: str) -> Meeting:
        return cast(Meeting, self._client.request(r.meetings_get(meeting_id)))

    def stop(self, meeting_id: str) -> Meeting:
        return cast(Meeting, self._client.request(r.meetings_stop(meeting_id)))


class Models(_Sync):
    def list(self) -> ModelsResponse:
        return cast(ModelsResponse, self._client.request(r.models_list()))

    def warmup(self) -> Warmup:
        """Wakes the signing engine (free). Call it when your user opens the interpreter view."""
        return cast(Warmup, self._client.request(r.warmup()))

    def __call__(self, **kwargs: Any) -> Any:
        """Shortcut for ``list()``."""
        return self.list(**kwargs)


class UsageResource(_Sync):
    def list(
        self,
        *,
        from_: str | int | None = None,
        to: str | int | None = None,
        limit: int | None = None,
        starting_after: str | None = None,
    ) -> UsageList:
        return cast(UsageList, self._client.request(r.usage_list(from_, to, limit, starting_after)))

    def __call__(self, **kwargs: Any) -> Any:
        """Shortcut for ``list()``."""
        return self.list(**kwargs)


class BalanceResource(_Sync):
    def retrieve(self) -> Balance:
        return cast(Balance, self._client.request(r.balance()))

    def __call__(self, **kwargs: Any) -> Any:
        """Shortcut for ``retrieve()``."""
        return self.retrieve(**kwargs)


class Tokens(_Sync):
    """Short-lived browser tokens (``tst_…``): mint on your server, hand to a web page."""

    def create(
        self,
        *,
        expires_in: int | None = None,
        allowed_origins: Sequence[str] | None = None,
        scopes: Sequence[str] | None = None,
    ) -> BrowserToken:
        """Mints a token (60–3600 s, default 600). Set ``allowed_origins`` in production. Free."""
        return cast(BrowserToken, self._client.request(r.tokens_create(expires_in, allowed_origins, scopes)))


# ======================================================================
# Async
# ======================================================================
class _Async:
    def __init__(self, client: AsyncHTTP) -> None:
        self._client = client


class AsyncSpeechToSign(_Async):
    """Echo 2.0: text or speech to sign language video."""

    async def realtime(
        self,
        text: str | None = None,
        *,
        audio: FileInput | None = None,
        language: str | None = None,
        avatar: str | None = None,
        model: str | None = None,
        duration_seconds: float | None = None,
        spoken_language: str | None = None,
        config: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> RealtimeResponse:
        return cast(
            RealtimeResponse,
            await self._client.request(
                r.realtime(
                    text,
                    audio=audio,
                    language=language,
                    avatar=avatar,
                    model=model,
                    duration_seconds=duration_seconds,
                    spoken_language=spoken_language,
                    config=config,
                    idempotency_key=idempotency_key,
                    timeout=timeout,
                )
            ),
        )

    async def create(
        self,
        text: str,
        *,
        mode: str | None = None,
        language: str | None = None,
        avatar: str | None = None,
        model: str | None = None,
        duration_seconds: float | None = None,
        config: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            await self._client.request(
                r.create(
                    text,
                    mode=mode,
                    language=language,
                    avatar=avatar,
                    model=model,
                    duration_seconds=duration_seconds,
                    config=config,
                    idempotency_key=idempotency_key,
                    timeout=timeout,
                )
            ),
        )

    async def studio(
        self,
        text: str,
        *,
        language: str | None = None,
        avatar: str | None = None,
        model: str | None = None,
        duration_seconds: float | None = None,
        config: Mapping[str, Any] | None = None,
        async_: bool = False,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> StudioResponse | Job:
        return cast(
            "StudioResponse | Job",
            await self._client.request(
                r.studio(
                    text,
                    language=language,
                    avatar=avatar,
                    model=model,
                    duration_seconds=duration_seconds,
                    config=config,
                    async_=async_,
                    idempotency_key=idempotency_key,
                    timeout=timeout,
                )
            ),
        )

    async def gloss(
        self,
        text: str,
        *,
        language: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> GlossResponse:
        return cast(
            GlossResponse,
            await self._client.request(
                r.gloss(text, language=language, idempotency_key=idempotency_key, timeout=timeout)
            ),
        )

    async def video(self, request_id: str, *, timeout: float | None = None) -> bytes:
        return cast(bytes, await self._client.request(r.video(request_id, timeout=timeout)))


class AsyncAvatars(_Async):
    async def list(self, *, language: str | None = None) -> AvatarsResponse:
        """Every avatar you can use, each with ``idle`` (signed idle-loop URL or ``None``). Free."""
        return cast(AvatarsResponse, await self._client.request(r.avatars_list(language)))

    async def get(self, avatar_id: str, *, language: str | None = None) -> AvatarResponse:
        """One avatar (preset id like ``arthur`` or your custom id), with ``idle``. Free."""
        return cast(AvatarResponse, await self._client.request(r.avatars_get(avatar_id, language)))

    async def create(
        self,
        file: FileInput,
        *,
        name: str | None = None,
        strict: bool | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> AvatarResponse:
        return cast(
            AvatarResponse,
            await self._client.request(
                r.avatars_create(file, name=name, strict=strict, idempotency_key=idempotency_key, timeout=timeout)
            ),
        )

    async def delete(self, avatar_id: str) -> DeleteResponse:
        return cast(DeleteResponse, await self._client.request(r.avatars_delete(avatar_id)))

    async def validate(self, file: FileInput, *, timeout: float | None = None) -> AvatarQualityResult:
        return cast(AvatarQualityResult, await self._client.request(r.avatars_validate(file, timeout=timeout)))


class AsyncSignToSpeech(_Async):
    async def create(self, video: FileInput | None = None, **fields: Any) -> dict[str, Any]:
        return cast(dict[str, Any], await self._client.request(r.sign_to_speech(video, fields)))


class AsyncSpeechToSpeech(_Async):
    async def create(
        self,
        text: str,
        *,
        to_lang: str,
        from_lang: str | None = None,
        model: str | None = None,
        duration_seconds: float | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> SpeechToSpeechResponse:
        return cast(
            SpeechToSpeechResponse,
            await self._client.request(
                r.speech_to_speech(
                    text,
                    to_lang=to_lang,
                    from_lang=from_lang,
                    model=model,
                    duration_seconds=duration_seconds,
                    idempotency_key=idempotency_key,
                    timeout=timeout,
                )
            ),
        )


class AsyncVoiceResource(_Async):
    async def create(
        self,
        text: str,
        *,
        voice: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> bytes:
        """MP3 audio bytes for ``text``."""
        return cast(
            bytes,
            await self._client.request(
                r.voice_create(
                    text, voice=voice, response_format=None, idempotency_key=idempotency_key, timeout=timeout
                )
            ),
        )

    async def create_json(
        self,
        text: str,
        *,
        voice: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> VoiceJsonResponse:
        """Speech as JSON (base64 audio + usage)."""
        return cast(
            VoiceJsonResponse,
            await self._client.request(
                r.voice_create(
                    text, voice=voice, response_format="json", idempotency_key=idempotency_key, timeout=timeout
                )
            ),
        )

    async def voices(self) -> VoiceList:
        return cast(VoiceList, await self._client.request(r.voice_voices()))


class AsyncJobs(_Async):
    async def create(
        self,
        type: str,  # noqa: A002
        *,
        audio: FileInput | None = None,
        video: FileInput | None = None,
        photo: FileInput | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        **fields: Any,
    ) -> Job:
        return cast(
            Job,
            await self._client.request(
                r.jobs_create(
                    type,
                    files={"audio": audio, "video": video, "photo": photo},
                    fields=fields,
                    idempotency_key=idempotency_key,
                    timeout=timeout,
                )
            ),
        )

    async def get(self, job_id: str) -> Job:
        return cast(Job, await self._client.request(r.jobs_get(job_id)))

    async def list(self, *, limit: int | None = None, starting_after: str | None = None) -> JobList:
        return cast(JobList, await self._client.request(r.jobs_list(limit, starting_after)))

    async def cancel(self, job_id: str) -> Job:
        return cast(Job, await self._client.request(r.jobs_cancel(job_id)))

    async def wait(self, job_id: str, *, poll_interval: float = 2.0, timeout: float = 900.0) -> Job:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            job = await self.get(job_id)
            if job.get("status") in r.TERMINAL_JOB_STATUSES:
                return job
            if loop.time() + poll_interval > deadline:
                raise JobWaitTimeout(
                    f"Job {job_id} still {job.get('status')} after {timeout:.0f}s.", code="wait_timeout"
                )
            await asyncio.sleep(poll_interval)


class AsyncUploads(_Async):
    async def create(self, *, content_type: str, size_bytes: int) -> Upload:
        return cast(Upload, await self._client.request(r.uploads_create(content_type, size_bytes)))


class AsyncMeetings(_Async):
    async def create(
        self,
        meeting_url: str,
        *,
        disclosure_accepted: bool,
        avatar: str | None = None,
        background: str | None = None,
        idempotency_key: str | None = None,
    ) -> Meeting:
        return cast(
            Meeting,
            await self._client.request(
                r.meetings_create(
                    meeting_url,
                    disclosure_accepted=disclosure_accepted,
                    avatar=avatar,
                    background=background,
                    idempotency_key=idempotency_key,
                )
            ),
        )

    async def get(self, meeting_id: str) -> Meeting:
        return cast(Meeting, await self._client.request(r.meetings_get(meeting_id)))

    async def stop(self, meeting_id: str) -> Meeting:
        return cast(Meeting, await self._client.request(r.meetings_stop(meeting_id)))


class AsyncModels(_Async):
    async def list(self) -> ModelsResponse:
        return cast(ModelsResponse, await self._client.request(r.models_list()))

    async def warmup(self) -> Warmup:
        return cast(Warmup, await self._client.request(r.warmup()))

    async def __call__(self, **kwargs: Any) -> Any:
        """Shortcut for ``list()``."""
        return await self.list(**kwargs)


class AsyncUsageResource(_Async):
    async def list(
        self,
        *,
        from_: str | int | None = None,
        to: str | int | None = None,
        limit: int | None = None,
        starting_after: str | None = None,
    ) -> UsageList:
        return cast(UsageList, await self._client.request(r.usage_list(from_, to, limit, starting_after)))

    async def __call__(self, **kwargs: Any) -> Any:
        """Shortcut for ``list()``."""
        return await self.list(**kwargs)


class AsyncBalanceResource(_Async):
    async def retrieve(self) -> Balance:
        return cast(Balance, await self._client.request(r.balance()))

    async def __call__(self, **kwargs: Any) -> Any:
        """Shortcut for ``retrieve()``."""
        return await self.retrieve(**kwargs)


class AsyncTokens(_Async):
    """Short-lived browser tokens (``tst_…``): mint on your server, hand to a web page."""

    async def create(
        self,
        *,
        expires_in: int | None = None,
        allowed_origins: Sequence[str] | None = None,
        scopes: Sequence[str] | None = None,
    ) -> BrowserToken:
        """Mints a token (60–3600 s, default 600). Set ``allowed_origins`` in production. Free."""
        return cast(BrowserToken, await self._client.request(r.tokens_create(expires_in, allowed_origins, scopes)))
