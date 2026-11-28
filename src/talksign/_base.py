"""HTTP core shared by the sync and async clients: request building, retries, error mapping."""

from __future__ import annotations

import asyncio
import os
import random
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any, Union

import httpx

from ._errors import (
    APIConnectionError,
    APITimeoutError,
    TalksignError,
    _parse_retry_after,
    error_from_response,
)
from ._version import __version__

DEFAULT_BASE_URL = "https://api.talksign.co"
DEFAULT_TIMEOUT = 60.0
DEFAULT_MAX_RETRIES = 2
MAX_RETRY_DELAY = 60.0
USER_AGENT = f"talksign-python/{__version__}"

FileContent = Union[bytes, IO[bytes]]  # noqa: UP007
FileInput = Union[str, "os.PathLike[str]", bytes, IO[bytes], tuple[str, FileContent], tuple[str, FileContent, str]]
"""A file argument: a path, raw bytes, an open binary file, or ``(filename, content[, content_type])``."""

_RETRY_STATUS = {408, 429, 500, 502, 503, 504}


@dataclass
class Req:
    method: str
    path: str
    params: Mapping[str, Any] | None = None
    json: Any = None
    data: Mapping[str, Any] | None = None
    files: Mapping[str, FileInput] | None = None
    binary: bool = False
    idempotency_key: str | None = None
    timeout: float | None = None
    headers: dict[str, str] = field(default_factory=dict)


def _file_tuple(name: str, value: FileInput) -> tuple[str, bytes, str] | tuple[str, bytes]:
    """Reads a file argument into memory once, so retries can resend it."""
    if isinstance(value, tuple):
        filename, content = value[0], value[1]
        raw = content if isinstance(content, bytes) else content.read()
        return (filename, raw, value[2]) if len(value) > 2 else (filename, raw)
    if isinstance(value, (str, os.PathLike)):
        p = Path(value)
        return (p.name, p.read_bytes())
    if isinstance(value, bytes):
        return (name, value)
    raw = value.read()
    filename = os.path.basename(str(getattr(value, "name", "") or name))
    return (filename, raw)


def _form_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def clean(d: Mapping[str, Any]) -> dict[str, Any]:
    """Drops ``None`` values (optional arguments the caller left out)."""
    return {k: v for k, v in d.items() if v is not None}


class BaseClient:
    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str | None,
        timeout: float | httpx.Timeout | None,
        max_retries: int,
        default_headers: Mapping[str, str] | None,
    ) -> None:
        key = api_key if api_key is not None else os.environ.get("TALKSIGN_API_KEY")
        if not key:
            raise TalksignError("No API key. Pass api_key=... or set the TALKSIGN_API_KEY environment variable.")
        self.api_key = key
        self.base_url = (base_url or os.environ.get("TALKSIGN_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout if timeout is not None else DEFAULT_TIMEOUT
        self.max_retries = max(0, int(max_retries))
        self._default_headers = dict(default_headers or {})

    # -- request building -------------------------------------------------
    def _url(self, path: str) -> str:
        return f"{self.base_url}/v1{path}"

    def _headers(self, req: Req) -> dict[str, str]:
        h = {
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            **self._default_headers,
            **req.headers,
        }
        if req.method == "POST" and req.idempotency_key:
            h["Idempotency-Key"] = req.idempotency_key
        return h

    @staticmethod
    def _prepare(req: Req) -> None:
        # One key per logical call, reused by every retry, so a retried POST is never charged twice.
        if req.method == "POST" and not req.idempotency_key:
            req.idempotency_key = f"talksign-python-{uuid.uuid4()}"

    def _build(self, client: httpx.Client | httpx.AsyncClient, req: Req) -> httpx.Request:
        kwargs: dict[str, Any] = {"headers": self._headers(req)}
        if req.params:
            kwargs["params"] = {k: _form_value(v) for k, v in clean(req.params).items()}
        if req.files:
            kwargs["files"] = {k: _file_tuple(k, v) for k, v in req.files.items()}
            if req.data:
                kwargs["data"] = {k: _form_value(v) for k, v in clean(req.data).items()}
        elif req.json is not None:
            kwargs["json"] = req.json
        timeout = req.timeout if req.timeout is not None else self.timeout
        kwargs["timeout"] = timeout
        return client.build_request(req.method, self._url(req.path), **kwargs)

    # -- retry policy -----------------------------------------------------
    @staticmethod
    def _should_retry(response: httpx.Response) -> bool:
        if response.headers.get("x-should-retry") == "false":
            return False
        if response.status_code in _RETRY_STATUS:
            return True
        if response.status_code == 409:
            # An Idempotency-Key request still running: retrying replays the stored result.
            try:
                body = response.json()
            except ValueError:
                return False
            err = body.get("error") if isinstance(body, dict) else None
            return isinstance(err, dict) and err.get("code") == "idempotency_in_progress"
        return False

    @staticmethod
    def _retry_delay(attempt: int, response: httpx.Response | None) -> float:
        if response is not None:
            after = _parse_retry_after(response.headers)
            if after is not None:
                return min(after, MAX_RETRY_DELAY)
        base: float = min(0.5 * (2**attempt), 8.0)
        return base * (0.75 + random.random() * 0.5)

    @staticmethod
    def _parse(response: httpx.Response, req: Req) -> Any:
        if response.status_code >= 400:
            raise error_from_response(response)
        if req.binary and not response.headers.get("content-type", "").startswith("application/json"):
            return response.content
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            return response.content


class SyncHTTP(BaseClient):
    def __init__(self, *, http_client: httpx.Client | None = None, **kw: Any) -> None:
        super().__init__(**kw)
        self._owns_http = http_client is None
        self._http = http_client or httpx.Client()

    def request(self, req: Req) -> Any:
        self._prepare(req)
        attempt = 0
        while True:
            try:
                response = self._http.send(self._build(self._http, req))
            except httpx.TimeoutException as e:
                if attempt < self.max_retries:
                    time.sleep(self._retry_delay(attempt, None))
                    attempt += 1
                    continue
                raise APITimeoutError(f"Request timed out: {e}") from e
            except httpx.TransportError as e:
                if attempt < self.max_retries:
                    time.sleep(self._retry_delay(attempt, None))
                    attempt += 1
                    continue
                raise APIConnectionError(f"Connection error: {e}") from e
            if attempt < self.max_retries and self._should_retry(response):
                response.close()
                time.sleep(self._retry_delay(attempt, response))
                attempt += 1
                continue
            return self._parse(response, req)

    def close(self) -> None:
        if self._owns_http:
            self._http.close()


class AsyncHTTP(BaseClient):
    def __init__(self, *, http_client: httpx.AsyncClient | None = None, **kw: Any) -> None:
        super().__init__(**kw)
        self._owns_http = http_client is None
        self._http = http_client or httpx.AsyncClient()

    async def request(self, req: Req) -> Any:
        self._prepare(req)
        attempt = 0
        while True:
            try:
                response = await self._http.send(self._build(self._http, req))
            except httpx.TimeoutException as e:
                if attempt < self.max_retries:
                    await asyncio.sleep(self._retry_delay(attempt, None))
                    attempt += 1
                    continue
                raise APITimeoutError(f"Request timed out: {e}") from e
            except httpx.TransportError as e:
                if attempt < self.max_retries:
                    await asyncio.sleep(self._retry_delay(attempt, None))
                    attempt += 1
                    continue
                raise APIConnectionError(f"Connection error: {e}") from e
            if attempt < self.max_retries and self._should_retry(response):
                await response.aclose()
                await asyncio.sleep(self._retry_delay(attempt, response))
                attempt += 1
                continue
            return self._parse(response, req)

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()
