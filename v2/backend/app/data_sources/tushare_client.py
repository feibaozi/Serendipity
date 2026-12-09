"""Shared Tushare Pro HTTP client configuration for the V2 backend."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import pandas as pd
import requests

DEFAULT_TUSHARE_API_URL = "https://fastapic.stockai888.top"
DEFAULT_TUSHARE_FALLBACK_API_URL = "http://api.waditu.com/dataapi"
DEFAULT_TUSHARE_TIMEOUT_SECONDS = 30
logger = logging.getLogger(__name__)


class TushareNoDataError(RuntimeError):
    """The primary source returned no rows for the requested scope."""


def redact_tushare_error(error: BaseException | str | None) -> str:
    """Remove configured Tushare credentials from an error message."""

    message = str(error or "")
    for variable in ("TUSHARE_TOKEN", "TUSHARE_PROXY_TOKEN", "TUSHARE_OFFICIAL_TOKEN",
                     "DATAHUBCO_NEWS_API_KEY", "TUSHARE_RELAY_KEY"):
        secret = os.getenv(variable, "").strip()
        if secret:
            message = message.replace(secret, "[REDACTED]")
    return message[:500]


def _load_project_env() -> None:
    """Load the repository .env file when the backend is run directly."""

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


def tushare_settings() -> dict[str, Any]:
    """Return non-secret runtime settings for the Tushare SDK."""

    _load_project_env()
    token = os.getenv("TUSHARE_TOKEN", "").strip()
    # The legacy variable remains a proxy-token fallback.  An official
    # fallback must have its own credential; a proxy token is not valid there.
    proxy_token = os.getenv("TUSHARE_PROXY_TOKEN", "").strip() or token
    official_token = os.getenv("TUSHARE_OFFICIAL_TOKEN", "").strip()
    api_url = os.getenv("TUSHARE_API_URL", DEFAULT_TUSHARE_API_URL).strip()
    fallback_api_url = os.getenv(
        "TUSHARE_FALLBACK_API_URL", DEFAULT_TUSHARE_FALLBACK_API_URL
    ).strip()
    timeout_raw = os.getenv(
        "TUSHARE_TIMEOUT_SECONDS", str(DEFAULT_TUSHARE_TIMEOUT_SECONDS)
    ).strip()
    try:
        timeout = max(1, int(timeout_raw))
    except ValueError:
        timeout = DEFAULT_TUSHARE_TIMEOUT_SECONDS
    return {
        "token": token,
        "proxy_token": proxy_token,
        "official_token": official_token,
        "api_url": api_url or DEFAULT_TUSHARE_API_URL,
        "fallback_api_url": fallback_api_url or DEFAULT_TUSHARE_FALLBACK_API_URL,
        "timeout": timeout,
    }


def tushare_routes() -> list[dict[str, Any]]:
    """One explicit market-data order; every route owns its credential."""
    settings = tushare_settings()
    routes = []
    for source, base, key in (
        ("datahubco", os.getenv("DATAHUBCO_NEWS_BASE_URL", ""), os.getenv("DATAHUBCO_NEWS_API_KEY", "")),
        ("tushare_relay", os.getenv("TUSHARE_RELAY_BASE_URL", "https://pcd.mobcvb.cn/tushare/pro"), os.getenv("TUSHARE_RELAY_KEY", "")),
        ("tushare_proxy", settings["api_url"], settings["proxy_token"]),
        ("tushare_official", settings["fallback_api_url"], settings["official_token"]),
    ):
        if str(base).strip() and str(key).strip():
            routes.append({"source": source, "base_url": str(base).strip().rstrip("/"),
                "api_key": str(key).strip(), "timeout": settings["timeout"],
                "protocol": "get" if source in ("datahubco", "tushare_relay") else "post"})
    return routes


def request_tushare_page(api_name, *, route, params, fields, session=None):
    if not api_name or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in api_name):
        raise ValueError("Invalid Tushare endpoint name")
    url = f"{route['base_url']}/{api_name}"
    if route["protocol"] == "get":
        if session is None:
            raise ValueError("GET gateway requires a direct session")
        return session.get(url, params={**params, "fields": fields},
            headers={"X-API-Key": route["api_key"], "Accept": "application/json"},
            timeout=route["timeout"], allow_redirects=False,
            proxies={"http": None, "https": None, "all": None})
    post = session.post if session is not None else requests.post
    return post(url, json={"api_name": api_name, "token": route["api_key"],
        "params": params, "fields": fields}, timeout=route["timeout"])


def _query_route(api_name: str, *, route: dict, params: dict, fields: str,
                 session=None) -> pd.DataFrame:
    response = request_tushare_page(api_name, route=route, params=params, fields=fields, session=session)
    with response:
        if not 200 <= response.status_code < 300:
            raise RuntimeError(f"Tushare endpoint={api_name} HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError:
            raise RuntimeError(f"Tushare endpoint={api_name} returned invalid JSON") from None
        if not isinstance(payload, dict) or "code" not in payload:
            raise RuntimeError(f"Tushare endpoint={api_name} returned invalid envelope")
        if payload["code"] != 0:
            message = redact_tushare_error(payload.get("msg") or "provider rejected request")
            raise RuntimeError(f"Tushare endpoint={api_name}: {message}")
        data = payload.get("data")
        if (not isinstance(data, dict) or not isinstance(data.get("fields"), list)
                or not isinstance(data.get("items"), list)):
            raise RuntimeError(f"Tushare endpoint={api_name} returned invalid data")
        columns, items = data["fields"], data["items"]
        if (any(not isinstance(c, str) for c in columns) or len(set(columns)) != len(columns)
                or any(not isinstance(row, list) or len(row) != len(columns) for row in items)):
            raise RuntimeError(f"Tushare endpoint={api_name} returned invalid rows")
        requested = [f.strip() for f in fields.split(",") if f.strip()]
        if items and not set(requested).issubset(columns):
            raise RuntimeError(f"Tushare endpoint={api_name} missing requested fields")
        frame = pd.DataFrame(items, columns=columns or requested)
        frame.attrs = {"source_id": f"{route['source']}/{api_name}",
                       "transport": "gateway_get_v1" if route["protocol"] == "get" else "tushare_post_v1"}
        return frame


def _query_gateway_window(api_name, *, route, params, fields):
    """Fulfil the caller's window without treating a short gateway page as EOF."""
    query = dict(params)
    limit = query.pop("limit", None)
    remaining = int(limit) if limit is not None else None
    offset = int(query.pop("offset", 0))
    if offset < 0 or (remaining is not None and remaining <= 0):
        raise ValueError("Invalid Tushare pagination window")
    frames, signatures = [], set()
    with requests.Session() as session:
        session.trust_env = False
        for _ in range(1000):
            size = min(remaining, 5000) if remaining is not None else 5000
            frame = _query_route(api_name, route=route,
                params={**query, "limit": size, "offset": offset}, fields=fields, session=session)
            if frame.empty:
                break
            signature = tuple(pd.util.hash_pandas_object(frame, index=False).tolist())
            if len(frame) > size or signature in signatures:
                raise RuntimeError(f"Tushare endpoint={api_name} invalid or repeated page")
            if frames and list(frame.columns) != list(frames[0].columns):
                raise RuntimeError(f"Tushare endpoint={api_name} changed page fields")
            signatures.add(signature)
            frames.append(frame)
            offset += len(frame)
            if remaining is not None:
                remaining -= len(frame)
                if remaining == 0:
                    break
        else:
            raise RuntimeError(f"Tushare endpoint={api_name} pagination page cap reached")
    if not frames:
        return frame
    result = pd.concat(frames, ignore_index=True)
    result.attrs = dict(frames[0].attrs)
    return result


def query_tushare_df(
    api_name: str,
    *,
    params: dict[str, Any] | None = None,
    fields: str = "",
) -> pd.DataFrame:
    """Use existing configured routes; only valid successful pages can be empty."""

    routes = tushare_routes()
    if not routes:
        raise RuntimeError("No Tushare market route is configured")

    query_params = dict(params or {})
    query_params.pop("fields", None)
    last_error: Exception | None = None
    for route in routes:
        try:
            query = _query_gateway_window if route["protocol"] == "get" else _query_route
            frame = query(api_name, route=route, fields=fields, params=query_params)
            return frame
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Tushare endpoint failed: %s (%s, role=%s): %s",
                route["base_url"],
                api_name,
                route["source"],
                redact_tushare_error(exc),
            )

    if last_error is not None:
        raise RuntimeError(redact_tushare_error(last_error)) from None
    return pd.DataFrame()


def _query_paginated_route(
    api_name: str,
    *,
    params: dict[str, Any] | None = None,
    fields: str = "",
    page_size: int = 7000,
    max_pages: int = 100,
    dedupe_keys: tuple[str, ...] = (),
    strict_complete: bool = False,
    route: dict,
) -> pd.DataFrame:
    """Read a Tushare result through its standard ``limit``/``offset`` window.

    Tushare endpoints may return a successful but truncated page when the
    result exceeds the endpoint limit.  This helper keeps pagination explicit,
    removes repeated rows, and stops if a provider ignores ``offset``.  A
    caller that needs a complete historical result can enable
    ``strict_complete`` so a page-cap or repeated-page condition becomes an
    error instead of a silently partial DataFrame.
    """

    safe_page_size = max(1, min(int(page_size), 10000))
    safe_max_pages = max(1, min(int(max_pages), 1000))
    base_params = dict(params or {})
    base_params.pop("limit", None)
    base_params.pop("offset", None)
    frames: list[pd.DataFrame] = []
    seen_pages: set[tuple[Any, ...]] = set()
    complete = False
    stop_reason = "page_cap"
    offset = 0

    for page_number in range(safe_max_pages):
        page_params = dict(base_params)
        page_params["limit"] = safe_page_size
        page_params["offset"] = offset
        query = _query_gateway_window if route["protocol"] == "get" else _query_route
        frame = query(api_name, route=route, params=page_params, fields=fields)
        if frame.empty:
            complete = True
            stop_reason = "empty_page"
            break

        first_values = tuple(str(value) for value in frame.iloc[0].tolist())
        last_values = tuple(str(value) for value in frame.iloc[-1].tolist())
        page_signature = (len(frame), first_values, last_values)
        if page_signature in seen_pages:
            stop_reason = "repeated_page"
            break
        seen_pages.add(page_signature)
        frames.append(frame)
        offset += len(frame)

    if not complete and strict_complete:
        raise RuntimeError(
            f"Tushare {api_name} pagination incomplete: {stop_reason}; "
            f"pages={len(frames)}, page_size={safe_page_size}"
        )
    if not complete:
        logger.warning(
            "Tushare paginated result may be partial: api=%s reason=%s pages=%s page_size=%s",
            api_name,
            stop_reason,
            len(frames),
            safe_page_size,
        )
    if not frames:
        return frame

    result = pd.concat(frames, ignore_index=True)
    result.attrs = dict(frames[0].attrs)
    result.attrs['pagination_complete'] = complete
    usable_keys = [key for key in dedupe_keys if key in result.columns]
    result = result.drop_duplicates(subset=usable_keys or None, keep="first")
    return result.reset_index(drop=True)


def query_tushare_df_paginated(
    api_name: str, *, params: dict[str, Any] | None = None, fields: str = "",
    page_size: int = 7000, max_pages: int = 100,
    dedupe_keys: tuple[str, ...] = (), strict_complete: bool = False,
) -> pd.DataFrame:
    routes = tushare_routes()
    errors = []
    for route in routes:
        try:
            return _query_paginated_route(api_name, route=route, params=params, fields=fields,
                page_size=page_size, max_pages=max_pages, dedupe_keys=dedupe_keys,
                strict_complete=strict_complete)
        except Exception as exc:
            errors.append(f"{route['source']}: {redact_tushare_error(exc)}")
    raise RuntimeError('; '.join(errors) or 'No Tushare market route is configured')


def dataframe_payload(frame: pd.DataFrame) -> dict[str, list[Any]]:
    """Convert a DataFrame into the payload shape used by existing V2 code."""

    fields = [str(column) for column in frame.columns]
    items: list[list[Any]] = []
    for row in frame.astype(object).where(frame.notna(), None).itertuples(
        index=False, name=None
    ):
        normalized: list[Any] = []
        for value in row:
            if hasattr(value, "item"):
                try:
                    value = value.item()
                except Exception:
                    pass
            normalized.append(value)
        items.append(normalized)
    return {"fields": fields, "items": items}
