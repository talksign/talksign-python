"""Typed shapes of Talksign API responses.

They are ``TypedDict``\\ s: responses are plain ``dict`` objects (exactly the JSON the API sent),
so new fields added by the API never break your code, and type checkers still know the keys.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

__all__ = [
    "Avatar",
    "AvatarQualityCheck",
    "AvatarQualityResult",
    "AvatarResponse",
    "AvatarsData",
    "AvatarsResponse",
    "Balance",
    "BalanceLot",
    "BrowserToken",
    "Clip",
    "ClipTransition",
    "DeleteResponse",
    "GlossData",
    "GlossResponse",
    "IdleClip",
    "Job",
    "JobError",
    "JobList",
    "JobResult",
    "JobStatus",
    "JobType",
    "JobUsage",
    "Meeting",
    "ModelOption",
    "ModelsResponse",
    "RealtimeData",
    "RealtimeResponse",
    "SpeechToSpeechData",
    "SpeechToSpeechResponse",
    "StudioData",
    "StudioResponse",
    "Upload",
    "Usage",
    "UsageList",
    "UsageRecord",
    "Voice",
    "VoiceJsonData",
    "VoiceJsonResponse",
    "VoiceList",
    "Warmup",
    "Warning",
]

JobType = Literal["sign_video", "captions", "sign_morph"]
JobStatus = Literal["queued", "processing", "succeeded", "failed", "canceled"]


class Usage(TypedDict, total=False):
    """Charge for one call (every paid response carries it)."""

    type: str
    durationSeconds: float
    costUsd: float
    walletRemainingUsd: float | None


class ClipTransition(TypedDict, total=False):
    effect: str
    duration_ms: int


class Clip(TypedDict, total=False):
    """One word of a realtime playlist.

    Play order: ``in_url`` (at ``in_out_speed``) -> ``url`` from ``active_start_s`` to ``active_end_s``
    -> ``out_url`` (at ``in_out_speed``). When ``in_url``/``out_url`` are ``None``, play ``url`` in full.
    """

    gloss: str
    group: int | str | None
    letter: str | None
    url: str | None
    alphaUrl: str | None
    tier: str
    transition: ClipTransition
    in_url: str | None
    out_url: str | None
    in_alpha_url: str | None
    out_alpha_url: str | None
    active_start_s: float | None
    active_end_s: float | None
    in_out_speed: float | None


class IdleClip(TypedDict, total=False):
    url: str
    expires_at: str


class RealtimeData(TypedDict, total=False):
    language: str
    avatar: str
    text: str
    glosses: list[str]
    playlist: list[Clip]
    idle: IdleClip | None
    expires_at: str
    transition: ClipTransition
    has_missing: bool
    notice: str
    requested_avatar: str
    model_notice: str
    input: str
    transcript: str


class RealtimeResponse(TypedDict, total=False):
    success: bool
    data: RealtimeData
    usage: Usage


class StudioData(TypedDict, total=False):
    videoUrl: str
    video_url: str
    download_url: str | None
    expires_at: str | None
    requestId: str | None
    durationSeconds: float
    avatar: str
    language: str


class StudioResponse(TypedDict, total=False):
    success: bool
    data: StudioData
    usage: Usage


class GlossData(TypedDict, total=False):
    text: str
    language: str
    gloss: str
    glosses: list[str]
    proper_nouns: list[str]


class GlossResponse(TypedDict, total=False):
    success: bool
    data: GlossData
    usage: Usage


class Warning(TypedDict, total=False):  # noqa: A001 - mirrors the API field name
    code: str
    message: str


class Avatar(TypedDict, total=False):
    id: str
    name: str
    is_preset: bool
    languages: list[str]
    status: Literal["pending", "processing", "ready", "failed", "rejected_quality"]
    quality_reasons: list[Warning]
    moderationStatus: Literal["pending", "approved", "rejected"]
    progress: int
    progress_label: str | None
    estimated_ready_at: str | None
    preview_url: str | None
    paused: bool
    preparing_languages: list[str]
    idle: IdleClip | None
    """The avatar's idle loop (signed URL, short-lived) or ``None``. Show it before the first sentence."""
    coming_soon: bool


class AvatarsData(TypedDict, total=False):
    system_avatars: list[Avatar]
    custom_avatars: list[Avatar]
    total: int


class AvatarsResponse(TypedDict, total=False):
    success: bool
    data: AvatarsData


class AvatarResponse(TypedDict, total=False):
    success: bool
    data: Avatar
    warnings: list[Warning]


class BrowserToken(TypedDict, total=False):
    object: Literal["token"]
    token: str
    expires_at: str
    expires_in: int
    scopes: list[str]
    allowed_origins: list[str] | None


class AvatarQualityCheck(TypedDict, total=False):
    code: str
    # "pass" is a Python keyword; read it as check["pass"].
    severity: Literal["hard", "soft"]
    message: str


class AvatarQualityResult(TypedDict, total=False):
    ok: bool
    checks: list[AvatarQualityCheck]
    warnings: list[Warning]


class DeleteResponse(TypedDict, total=False):
    success: bool
    message: str


class SpeechToSpeechData(TypedDict, total=False):
    translatedText: str
    fromLang: str | None
    toLang: str


class SpeechToSpeechResponse(TypedDict, total=False):
    success: bool
    data: SpeechToSpeechData
    usage: Usage


class ModelOption(TypedDict, total=False):
    id: str
    label: str
    description: str


class ModelsResponse(TypedDict, total=False):
    success: bool
    data: dict[str, Any]


class Warmup(TypedDict, total=False):
    warm: bool
    ms: int


class JobResult(TypedDict, total=False):
    download_url: str | None
    expires_at: str | None
    video_url: str | None
    requestId: str | None
    durationSeconds: float
    avatar: str
    language: str
    srt_url: str | None
    vtt_url: str | None
    lines: int
    transcript: str
    input: str
    quality: str
    billedSeconds: float


class JobError(TypedDict, total=False):
    code: str
    message: str


class JobUsage(TypedDict, total=False):
    type: str
    durationSeconds: float | None
    costUsd: float


class Job(TypedDict, total=False):
    id: str
    object: Literal["job"]
    type: JobType
    status: JobStatus
    created_at: str
    started_at: str | None
    finished_at: str | None
    result: JobResult | None
    error: JobError | None
    usage: JobUsage | None


class JobList(TypedDict, total=False):
    object: Literal["list"]
    data: list[Job]
    has_more: bool


class Upload(TypedDict, total=False):
    id: str
    object: Literal["upload"]
    upload_url: str
    method: Literal["PUT"]
    headers: dict[str, str]
    expires_at: str


class Meeting(TypedDict, total=False):
    id: str
    object: Literal["meeting"]
    status: Literal["requested", "joining", "waiting_room", "live", "ended", "failed"]
    platform: Literal["meet", "zoom", "teams"]
    meeting_url: str
    avatar: str
    background: str | None
    created_at: str
    joined_at: str | None
    ended_at: str | None
    end_reason: str | None
    paused: bool
    billed_seconds: float
    cost_usd: float | None
    reserved_usd: float


class Voice(TypedDict, total=False):
    id: str
    name: str
    default: bool


class VoiceList(TypedDict, total=False):
    object: Literal["list"]
    data: list[Voice]


class VoiceJsonData(TypedDict, total=False):
    audio_base64: str
    content_type: str
    characters: int


class VoiceJsonResponse(TypedDict, total=False):
    data: VoiceJsonData
    usage: Usage


class UsageRecord(TypedDict, total=False):
    id: str
    object: Literal["usage_record"]
    created_at: str
    endpoint: str
    status: int
    product: str | None
    quantity: float | None
    unit: str | None
    cost_usd: float
    api_key_id: str | None


class UsageList(TypedDict, total=False):
    object: Literal["list"]
    data: list[UsageRecord]
    has_more: bool


class BalanceLot(TypedDict, total=False):
    remaining_usd: float
    expires_at: str
    label: str
    """``"Welcome credit"`` for the one-time welcome credit."""


class Balance(TypedDict, total=False):
    object: Literal["balance"]
    currency: Literal["usd"]
    available_usd: float
    reserved_usd: float
    credit_lots_usd: float
    lots: list[BalanceLot]
