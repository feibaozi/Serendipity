"""Read-only Datahubco gateway client for text sources.

This client is intentionally separate from the existing Tushare SDK client.
The gateway uses GET + X-API-Key and returns ``fields/items`` payloads, so it
must not be wired through ``tushare_client.py``.
"""

from __future__ import annotations

import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

DEFAULT_TIMEOUT_SECONDS = 30
DATAHUBCO_503_RETRIES = 2
DATAHUBCO_RETRYABLE_STATUS_CODES = {502, 503, 504}
DATAHUBCO_RETRY_BACKOFF_SECONDS = (1.0, 2.0)
DATAHUBCO_NON_RETRYABLE_503_ERRORS = {"data_source_unavailable", "unknown_api"}


class DatahubcoNewsError(RuntimeError):
    """Base error for the text gateway."""

    def __init__(self, message: str, *, kind: str = "gateway", retry_after: str | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after


@dataclass(frozen=True)
class DatahubcoPage:
    fields: list[str]
    items: list[list[Any]]
    request_id: str
    source: str | None
    cache: str | None
    count: int | None

    def records(self) -> list[dict[str, Any]]:
        return [
            {
                field: row[index] if index < len(row) else None
                for index, field in enumerate(self.fields)
            }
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


def datahubco_news_settings() -> dict[str, Any]:
    """Return non-secret settings for the text gateway."""

    _load_project_env()
    timeout_raw = os.getenv("DATAHUBCO_NEWS_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT_SECONDS)).strip()
    try:
        timeout = max(1, int(timeout_raw))
    except ValueError:
        timeout = DEFAULT_TIMEOUT_SECONDS
    return {
        "base_url": os.getenv("DATAHUBCO_NEWS_BASE_URL", "").strip().rstrip("/"),
        "api_key": os.getenv("DATAHUBCO_NEWS_API_KEY", "").strip(),
        "timeout": timeout,
    }


def _endpoint(base_url: str, api_name: str) -> str:
    safe_name = str(api_name or "").strip().strip("/")
    if not safe_name or "/" in safe_name:
        raise ValueError("api_name must be a single gateway endpoint name")
    if not base_url:
        raise ValueError("base_url must not be empty")
    return f"{base_url.rstrip('/')}/{safe_name}"


def _parse_page(response: requests.Response, *, request_id: str) -> DatahubcoPage:
    try:
        payload = response.json()
    except ValueError as exc:
        raise DatahubcoNewsError("Datahubco returned invalid JSON", kind="invalid_response") from exc

    if not isinstance(payload, dict):
        raise DatahubcoNewsError("Datahubco response must be a JSON object", kind="invalid_response")
    code = payload.get("code")
    if code not in (0, "0", None):
        message = str(payload.get("msg") or payload.get("message") or "gateway rejected request")
        kind = "permission" if code in (401, 403, "401", "403") else "provider"
        raise DatahubcoNewsError(message[:300], kind=kind)

    data = payload.get("data") or {}
    if not isinstance(data, dict):
        raise DatahubcoNewsError("Datahubco data must be an object", kind="invalid_response")
    fields = [str(value) for value in (data.get("fields") or [])]
    items = data.get("items") or []
    if not isinstance(items, list) or any(not isinstance(row, list) for row in items):
        raise DatahubcoNewsError("Datahubco data.items must be a list of rows", kind="invalid_response")
    count = payload.get("count") if isinstance(payload.get("count"), int) else data.get("count")
    return DatahubcoPage(
        fields=fields,
        items=items,
        request_id=str(response.headers.get("X-Request-Id") or request_id),
        source=response.headers.get("X-Data-Source"),
        cache=response.headers.get("X-Cache"),
        count=count if isinstance(count, int) else None,
    )


def fetch_datahubco_page(
    api_name: str,
    *,
    params: dict[str, Any] | None = None,
) -> DatahubcoPage:
    """Fetch one text page without touching the existing Tushare client."""

    settings = datahubco_news_settings()
    base_url = str(settings["base_url"])
    api_key = str(settings["api_key"])
    if not base_url:
        raise DatahubcoNewsError("DATAHUBCO_NEWS_BASE_URL is not configured", kind="configuration")
    if not api_key:
        raise DatahubcoNewsError("DATAHUBCO_NEWS_API_KEY is not configured", kind="configuration")

    request_id = f"serendipity-news-{uuid.uuid4().hex}"
    headers = {
        "Accept": "application/json",
        "X-API-Key": api_key,
        "X-Request-Id": request_id,
    }
    response = None
    for attempt in range(DATAHUBCO_503_RETRIES + 1):
        try:
            response = requests.get(
                _endpoint(base_url, api_name),
                params=dict(params or {}),
                headers=headers,
                timeout=int(settings["timeout"]),
                # These data gateways use direct HTTPS, not the host's LLM proxy.
                proxies={"http": None, "https": None, "all": None},
            )
        except requests.RequestException as exc:
            raise DatahubcoNewsError(f"Datahubco request failed: {exc.__class__.__name__}", kind="network") from exc
        if response.status_code not in DATAHUBCO_RETRYABLE_STATUS_CODES:
            break
        if response.status_code == 503:
            try:
                response_error = str((response.json() or {}).get("error") or "")
            except ValueError:
                response_error = ""
            if response_error in DATAHUBCO_NON_RETRYABLE_503_ERRORS:
                break
        if attempt >= DATAHUBCO_503_RETRIES:
            break
        time.sleep(DATAHUBCO_RETRY_BACKOFF_SECONDS[attempt])

    assert response is not None

    if response.status_code == 429:
        raise DatahubcoNewsError(
            "Datahubco rate limit reached",
            kind="rate_limit",
            retry_after=response.headers.get("Retry-After"),
        )
    if response.status_code in DATAHUBCO_RETRYABLE_STATUS_CODES:
        raise DatahubcoNewsError(
            f"Datahubco service unavailable ({response.status_code})",
            kind="unavailable",
            retry_after=response.headers.get("Retry-After"),
        )
    if response.status_code in (401, 403):
        raise DatahubcoNewsError("Datahubco authentication or permission denied", kind="permission")
    if response.status_code >= 400:
        raise DatahubcoNewsError(
            f"Datahubco HTTP error {response.status_code}",
            kind="http_error",
        )
    return _parse_page(response, request_id=request_id)


__all__ = [
    "DatahubcoNewsError",
    "DatahubcoPage",
    "datahubco_news_settings",
    "fetch_datahubco_page",
]
