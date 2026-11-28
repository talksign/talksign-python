"""Request builders: one function per endpoint, shared by the sync and async resources."""

from __future__ import annotations

import json as _json
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import quote

from ._base import FileInput, Req, clean


def _p(value: str) -> str:
    if not value:
        raise ValueError("id must be a non-empty string")
    return quote(str(value), safe="")


def _sign_body(
    text: str | None,
    language: str | None,
    avatar: str | None,
    model: str | None,
    duration_seconds: float | None,
    config: Mapping[str, Any] | None,
) -> dict[str, Any]:
    return clean(
        {
            "text": text,
            "language": language,
            "avatar": avatar,
            "model": model,
            "durationSeconds": duration_seconds,
            "config": dict(config) if config is not None else None,
        }
    )


def realtime(
    text: str | None,
    *,
    audio: FileInput | None,
    language: str | None,
    avatar: str | None,
    model: str | None,
    duration_seconds: float | None,
    spoken_language: str | None,
    config: Mapping[str, Any] | None,
    idempotency_key: str | None,
    timeout: float | None,
) -> Req:
    if audio is not None:
        if text is not None:
            raise ValueError("Pass either text or audio, not both.")
        return Req(
            "POST",
            "/speech-to-sign/realtime",
            files={"audio": audio},
            data=clean({"language": language, "avatar": avatar, "spokenLanguage": spoken_language}),
            idempotency_key=idempotency_key,
            timeout=timeout,
        )
    if not text:
        raise ValueError("text (or audio) is required.")
    return Req(
        "POST",
        "/speech-to-sign/realtime",
        json=_sign_body(text, language, avatar, model, duration_seconds, config),
        idempotency_key=idempotency_key,
        timeout=timeout,
    )


def create(
    text: str,
    *,
    mode: str | None,
    language: str | None,
    avatar: str | None,
    model: str | None,
    duration_seconds: float | None,
    config: Mapping[str, Any] | None,
    idempotency_key: str | None,
    timeout: float | None,
) -> Req:
    body = _sign_body(text, language, avatar, model, duration_seconds, config)
    if mode is not None:
        body["mode"] = mode
    return Req("POST", "/speech-to-sign", json=body, idempotency_key=idempotency_key, timeout=timeout)


def studio(
    text: str,
    *,
    language: str | None,
    avatar: str | None,
    model: str | None,
    duration_seconds: float | None,
    config: Mapping[str, Any] | None,
    async_: bool,
    idempotency_key: str | None,
    timeout: float | None,
) -> Req:
    return Req(
        "POST",
        "/speech-to-sign/studio",
        params={"async": True} if async_ else None,
        json=_sign_body(text, language, avatar, model, duration_seconds, config),
        idempotency_key=idempotency_key,
        timeout=timeout,
    )


def gloss(text: str, *, language: str | None, idempotency_key: str | None, timeout: float | None) -> Req:
    return Req(
        "POST",
        "/speech-to-sign/gloss",
        json=clean({"text": text, "language": language}),
        idempotency_key=idempotency_key,
        timeout=timeout,
    )


def video(request_id: str, *, timeout: float | None) -> Req:
    return Req("GET", f"/speech-to-sign/video/{_p(request_id)}", binary=True, timeout=timeout)


# -- avatars --------------------------------------------------------------
def avatars_list(language: str | None = None) -> Req:
    return Req("GET", "/avatars", params=clean({"language": language}) or None)


def avatars_get(avatar_id: str, language: str | None = None) -> Req:
    return Req("GET", f"/avatars/{_p(avatar_id)}", params=clean({"language": language}) or None)


def avatars_create(
    file: FileInput, *, name: str | None, strict: bool | None, idempotency_key: str | None, timeout: float | None
) -> Req:
    return Req(
        "POST",
        "/avatars",
        files={"file": file},
        data=clean({"name": name, "strict": strict}),
        idempotency_key=idempotency_key,
        timeout=timeout,
    )


def avatars_delete(avatar_id: str) -> Req:
    return Req("DELETE", f"/avatars/{_p(avatar_id)}")


def avatars_validate(file: FileInput, *, timeout: float | None) -> Req:
    return Req("POST", "/avatars/validate", files={"file": file}, timeout=timeout)


# -- other services ---------------------------------------------------------
def sign_to_speech(video: FileInput | None, fields: Mapping[str, Any]) -> Req:
    if video is not None:
        return Req("POST", "/sign-to-speech", files={"video": video}, data=dict(fields))
    return Req("POST", "/sign-to-speech", json=dict(fields))


def speech_to_speech(
    text: str,
    *,
    to_lang: str,
    from_lang: str | None,
    model: str | None,
    duration_seconds: float | None,
    idempotency_key: str | None,
    timeout: float | None,
) -> Req:
    return Req(
        "POST",
        "/speech-to-speech",
        json=clean(
            {
                "text": text,
                "toLang": to_lang,
                "fromLang": from_lang,
                "model": model,
                "durationSeconds": duration_seconds,
            }
        ),
        idempotency_key=idempotency_key,
        timeout=timeout,
    )


def voice_create(
    text: str, *, voice: str | None, response_format: str | None, idempotency_key: str | None, timeout: float | None
) -> Req:
    return Req(
        "POST",
        "/voice",
        json=clean({"text": text, "voice": voice, "response_format": response_format}),
        binary=response_format != "json",
        idempotency_key=idempotency_key,
        timeout=timeout,
        headers={"Accept": "application/json" if response_format == "json" else "audio/mpeg, application/json"},
    )


def voice_voices() -> Req:
    return Req("GET", "/voice/voices")


# -- jobs -------------------------------------------------------------------
def jobs_create(
    type: str,  # noqa: A002
    *,
    files: Mapping[str, FileInput | None],
    fields: Mapping[str, Any],
    idempotency_key: str | None,
    timeout: float | None,
) -> Req:
    present = {k: v for k, v in files.items() if v is not None}
    body = clean({"type": type, **fields})
    if present:
        form = {k: (_json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in body.items()}
        return Req("POST", "/jobs", files=present, data=form, idempotency_key=idempotency_key, timeout=timeout)
    return Req("POST", "/jobs", json=body, idempotency_key=idempotency_key, timeout=timeout)


def jobs_get(job_id: str) -> Req:
    return Req("GET", f"/jobs/{_p(job_id)}")


def jobs_list(limit: int | None, starting_after: str | None) -> Req:
    return Req("GET", "/jobs", params=clean({"limit": limit, "starting_after": starting_after}))


def jobs_cancel(job_id: str) -> Req:
    return Req("POST", f"/jobs/{_p(job_id)}/cancel")


def uploads_create(content_type: str, size_bytes: int) -> Req:
    return Req("POST", "/uploads", json={"content_type": content_type, "size_bytes": int(size_bytes)})


# -- meetings ---------------------------------------------------------------
def meetings_create(
    meeting_url: str,
    *,
    disclosure_accepted: bool,
    avatar: str | None,
    background: str | None,
    idempotency_key: str | None,
) -> Req:
    return Req(
        "POST",
        "/meetings",
        json=clean(
            {
                "meeting_url": meeting_url,
                "disclosure_accepted": disclosure_accepted,
                "avatar": avatar,
                "background": background,
            }
        ),
        idempotency_key=idempotency_key,
    )


def meetings_get(meeting_id: str) -> Req:
    return Req("GET", f"/meetings/{_p(meeting_id)}")


def meetings_stop(meeting_id: str) -> Req:
    return Req("POST", f"/meetings/{_p(meeting_id)}/stop")


# -- account / meta ---------------------------------------------------------
def models_list() -> Req:
    return Req("GET", "/models")


def warmup() -> Req:
    return Req("POST", "/warmup")


def usage_list(from_: str | int | None, to: str | int | None, limit: int | None, starting_after: str | None) -> Req:
    return Req(
        "GET", "/usage", params=clean({"from": from_, "to": to, "limit": limit, "starting_after": starting_after})
    )


def tokens_create(expires_in: int | None, allowed_origins: Sequence[str] | None, scopes: Sequence[str] | None) -> Req:
    body = clean(
        {
            "expires_in": expires_in,
            "allowed_origins": list(allowed_origins) if allowed_origins is not None else None,
            "scopes": list(scopes) if scopes is not None else None,
        }
    )
    return Req("POST", "/tokens", json=body)


def balance() -> Req:
    return Req("GET", "/balance")


def openapi() -> Req:
    return Req("GET", "/openapi.json")


TERMINAL_JOB_STATUSES: Sequence[str] = ("succeeded", "failed", "canceled")
