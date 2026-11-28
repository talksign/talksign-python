"""Official Python SDK for the Talksign API."""

from ._base import DEFAULT_BASE_URL, FileInput
from ._client import AsyncTalksign, Talksign
from ._echo import (
    ClipEvent,
    DoneEvent,
    EchoEvent,
    EchoStream,
    ErrorEvent,
    IdleEvent,
    InterruptedEvent,
    SentenceEvent,
)
from ._errors import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    InsufficientBalanceError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    TalksignError,
)
from ._resources import JobWaitTimeout
from ._splitter import SentenceSplitter
from ._version import __version__

__all__ = [
    "DEFAULT_BASE_URL",
    "APIConnectionError",
    "APIError",
    "APITimeoutError",
    "AsyncTalksign",
    "AuthenticationError",
    "BadRequestError",
    "ClipEvent",
    "DoneEvent",
    "EchoEvent",
    "EchoStream",
    "ErrorEvent",
    "FileInput",
    "IdleEvent",
    "InterruptedEvent",
    "InsufficientBalanceError",
    "JobWaitTimeout",
    "NotFoundError",
    "PermissionDeniedError",
    "RateLimitError",
    "SentenceEvent",
    "SentenceSplitter",
    "Talksign",
    "TalksignError",
    "__version__",
]
