from __future__ import annotations

from typing import Any

import httpx

__all__ = [
    "APIConnectionError",
    "APIError",
    "APITimeoutError",
    "AuthenticationError",
    "BadRequestError",
    "InsufficientBalanceError",
    "NotFoundError",
    "PermissionDeniedError",
    "RateLimitError",
    "TalksignError",
]


class TalksignError(Exception):
    """Base class of every error raised by this SDK.

    HTTP errors carry the API's error envelope ``{ error: { code, message, type, param }, request_id }``.
    """

    status_code: int | None
    code: str | None
    type: str | None
    param: str | None
    request_id: str | None
    body: Any
    headers: httpx.Headers | None

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        type: str | None = None,  # noqa: A002
        param: str | None = None,
        request_id: str | None = None,
        body: Any = None,
        headers: httpx.Headers | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.type = type
        self.param = param
        self.request_id = request_id
        self.body = body
        self.headers = headers

    @property
    def status(self) -> int | None:
        """Alias of ``status_code`` (same name as the JavaScript SDK)."""
        return self.status_code

    def __str__(self) -> str:
        parts = [self.message]
        if self.status_code is not None:
            parts.insert(0, f"[{self.status_code}{' ' + self.code if self.code else ''}]")
        if self.request_id:
            parts.append(f"(request_id={self.request_id})")
        return " ".join(parts)


class APIError(TalksignError):
    """An HTTP error answered by the API (base of the status-specific errors; also 5xx and 501)."""


class APIConnectionError(TalksignError):
    """The request never got an HTTP answer (DNS, TLS, connection reset...)."""


class APITimeoutError(APIConnectionError):
    """The request timed out."""


class BadRequestError(APIError):
    """400 / 409 / 413 / 422: the request was refused (``code`` says why, ``param`` names the field)."""


class AuthenticationError(APIError):
    """401: missing, malformed, revoked or retired API key."""


class InsufficientBalanceError(APIError):
    """402: not enough wallet funds (``insufficient_credits``) or another billing block
    (``payment_method_required``, ``avatar_slot_inactive``). Nothing was charged."""


class PermissionDeniedError(APIError):
    """403: key scope, IP allow-list or account limit (``insufficient_scope``, ``ip_not_allowed`` ...)."""


class NotFoundError(APIError):
    """404: unknown endpoint, avatar, job, meeting or video."""


class RateLimitError(APIError):
    """429: too many requests. ``retry_after`` holds the server's ``Retry-After`` in seconds."""

    @property
    def retry_after(self) -> float | None:
        return _parse_retry_after(self.headers)


def _parse_retry_after(headers: httpx.Headers | None) -> float | None:
    if not headers:
        return None
    raw = headers.get("retry-after")
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        import datetime as _dt
        from email.utils import parsedate_to_datetime

        when = parsedate_to_datetime(raw)
        return max(0.0, (when - _dt.datetime.now(when.tzinfo)).total_seconds())
    except (TypeError, ValueError, IndexError):
        return None


def error_from_response(response: httpx.Response) -> TalksignError:
    status = response.status_code
    body: Any
    try:
        body = response.json()
    except ValueError:
        body = response.text
    err = body.get("error") if isinstance(body, dict) else None
    if not isinstance(err, dict):
        err = {}
    message = err.get("message") or (body.get("message") if isinstance(body, dict) else None)
    if not message:
        message = (body if isinstance(body, str) and body else None) or f"HTTP {status}"
    code = err.get("code") or (body.get("code") if isinstance(body, dict) else None)
    request_id = (body.get("request_id") if isinstance(body, dict) else None) or response.headers.get("x-request-id")
    cls: type[TalksignError]
    if status == 401:
        cls = AuthenticationError
    elif status == 402:
        cls = InsufficientBalanceError
    elif status == 403:
        cls = PermissionDeniedError
    elif status == 404:
        cls = NotFoundError
    elif status == 429:
        cls = RateLimitError
    elif status in (400, 405, 409, 413, 422):
        cls = BadRequestError
    else:
        cls = APIError
    return cls(
        str(message),
        status_code=status,
        code=code if isinstance(code, str) else None,
        type=err.get("type"),
        param=err.get("param"),
        request_id=request_id,
        body=body,
        headers=response.headers,
    )
