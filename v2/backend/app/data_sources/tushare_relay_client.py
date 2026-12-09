"""Read-only client for the authenticated Tushare Relay text endpoints.

This is intentionally separate from the project's Tushare SDK client.  Relay
uses HTTPS GET requests with ``X-API-Key`` and a fields/items JSON envelope.
"""

from __future__ import annotations

import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests


DEFAULT_BASE_URL = "https://pcd.mobcvb.cn/tushare/pro"
DEFAULT_TIMEOUT_SECONDS = 30
RETRYABLE_STATUS_CODES = {502, 503, 504}
RETRY_BACKOFF_SECONDS = (1.0, 2.0)
NON_RETRYABLE_503_ERRORS = {"data_source_unavailable", "unknown_api"}
TEXT_ENDPOINTS = frozenset({"news", "major_news", "cctv_news", "express_news", "anns_d", "report_rc"})


class TushareRelayError(RuntimeError):
    """A Relay request could not produce a trustworthy response."""

    def __init__(self, message: str, *, kind: str = "gateway", retry_after: str | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after


@dataclass(frozen=True)
class TushareRelayPage:
    fields: list[str]
    items: list[list[Any]]
    request_id: str
    api_name: str
    cache: str | None
    count: int | None

    def records(self) -> list[dict[str, Any]]:
        return [
            {field: row[index] if index < len(row) else None for index, field in enumerate(self.fields)}
            for row in self.items
        ]


def _load_project_env() -> None:
    root = Path(__file__).resolve().parents[4]
    env_path = root / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(dotenv_path=env_path, override=True)
    except Exception:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ[key.strip()] = value.strip()


def tushare_relay_settings() -> dict[str, Any]:
    """Return non-secret Relay settings."""

    _load_project_env()
    timeout_raw = os.getenv("TUSHARE_RELAY_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT_SECONDS)).strip()
    try:
        timeout = max(1, int(timeout_raw))
    except ValueError:
        timeout = DEFAULT_TIMEOUT_SECONDS
    return {
        "base_url": os.getenv("TUSHARE_RELAY_BASE_URL", DEFAULT_BASE_URL).strip().rstrip("/"),
        "api_key": os.getenv("TUSHARE_RELAY_KEY", "").strip(),
        "timeout": timeout,
    }


def _endpoint(base_url: str, api_name: str) -> str:
    safe_name = str(api_name or "").strip().strip("/")
    if safe_name not in TEXT_ENDPOINTS:
        raise ValueError(f"unsupported Relay text endpoint: {safe_name}")
    if not base_url:
        raise ValueError("Relay base_url must not be empty")
    return f"{base_url}/{safe_name}"


def _response_error(response: requests.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("error") or payload.get("msg") or payload.get("message") or "").strip()


def _parse_page(response: requests.Response, *, request_id: str, api_name: str) -> TushareRelayPage:
    try:
        payload = response.json()
    except ValueError as exc:
        raise TushareRelayError("Tushare Relay returned invalid JSON", kind="invalid_response") from exc
    if isinstance(payload, str) and payload.strip() == '404 Not Found!':
        raise TushareRelayError(
            f"Tushare Relay endpoint not found ({api_name}); verify provider service address",
            kind="endpoint_not_found",
        )
    if not isinstance(payload, dict):
        raise TushareRelayError("Tushare Relay response must be a JSON object", kind="invalid_response")
    code = payload.get("code")
    if code not in (0, "0", None):
        message = str(payload.get("msg") or payload.get("message") or "Relay rejected request")
        kind = "permission" if code in (401, 403, "401", "403") else "provider"
        raise TushareRelayError(message[:300], kind=kind)
    data = payload.get("data") or {}
    if not isinstance(data, dict):
        raise TushareRelayError("Tushare Relay data must be an object", kind="invalid_response")
    fields = [str(value) for value in (data.get("fields") or [])]
    items = data.get("items") or []
    if not isinstance(items, list) or any(not isinstance(row, list) for row in items):
        raise TushareRelayError("Tushare Relay data.items must be a list of rows", kind="invalid_response")
    count = payload.get("count")
    return TushareRelayPage(
        fields=fields,
        items=items,
        request_id=str(response.headers.get("X-Request-ID") or payload.get("request_id") or request_id),
        api_name=api_name,
        cache=response.headers.get("X-Cache"),
        count=count if isinstance(count, int) else None,
    )


def fetch_tushare_relay_page(api_name: str, *, params: dict[str, Any] | None = None) -> TushareRelayPage:
    """Fetch one bounded text response without using the Tushare SDK client."""

    settings = tushare_relay_settings()
    api_key = str(settings["api_key"])
    if not api_key:
        raise TushareRelayError("TUSHARE_RELAY_KEY is not configured", kind="configuration")
    request_id = f"serendipity-relay-{uuid.uuid4().hex}"
    headers = {"Accept": "application/json", "X-API-Key": api_key, "X-Request-ID": request_id}
    response: requests.Response | None = None
    for attempt in range(len(RETRY_BACKOFF_SECONDS) + 1):
        try:
            response = requests.get(
                _endpoint(str(settings["base_url"]), api_name),
                params={key: value for key, value in dict(params or {}).items() if value is not None},
                headers=headers,
                proxies={"http": None, "https": None, "all": None},
                timeout=int(settings["timeout"]),
            )
        except requests.RequestException as exc:
            raise TushareRelayError(f"Tushare Relay request failed: {exc.__class__.__name__}", kind="network") from exc
        if response.status_code not in RETRYABLE_STATUS_CODES:
            break
        error = _response_error(response)
        if response.status_code == 503 and error in NON_RETRYABLE_503_ERRORS:
            break
        if attempt >= len(RETRY_BACKOFF_SECONDS):
            break
        time.sleep(RETRY_BACKOFF_SECONDS[attempt])

    assert response is not None
    if response.status_code == 429:
        raise TushareRelayError("Tushare Relay rate limit reached", kind="rate_limit", retry_after=response.headers.get("Retry-After"))
    if response.status_code in RETRYABLE_STATUS_CODES:
        raise TushareRelayError(
            f"Tushare Relay service unavailable ({response.status_code})",
            kind="unavailable",
            retry_after=response.headers.get("Retry-After"),
        )
    if response.status_code in (401, 403):
        raise TushareRelayError("Tushare Relay authentication or permission denied", kind="permission")
    if response.status_code == 404:
        raise TushareRelayError(
            f"Tushare Relay endpoint not found ({api_name}); verify provider service address",
            kind="endpoint_not_found",
        )
    if response.status_code >= 400:
        raise TushareRelayError(f"Tushare Relay HTTP error {response.status_code}", kind="http_error")
    return _parse_page(response, request_id=request_id, api_name=api_name)


__all__ = [
    "TEXT_ENDPOINTS",
    "TushareRelayError",
    "TushareRelayPage",
    "fetch_tushare_relay_page",
    "tushare_relay_settings",
]
