import json

import pandas as pd
import pytest
import requests

from app.data_sources import tushare_client


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    monkeypatch.setattr(tushare_client, "_load_project_env", lambda: None)
    monkeypatch.delenv("DATAHUBCO_NEWS_API_KEY", raising=False)
    monkeypatch.delenv("TUSHARE_RELAY_KEY", raising=False)
    monkeypatch.setenv("TUSHARE_TOKEN", "legacy-token")
    monkeypatch.setenv("TUSHARE_PROXY_TOKEN", "proxy-token")
    monkeypatch.delenv("TUSHARE_OFFICIAL_TOKEN", raising=False)
    monkeypatch.setenv("TUSHARE_API_URL", "https://proxy.example")
    monkeypatch.setenv("TUSHARE_FALLBACK_API_URL", "https://official.example")
    monkeypatch.setenv("TUSHARE_TIMEOUT_SECONDS", "17")


def response(items=(), status=200, payload=None):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(payload if payload is not None else {
        "code": 0, "data": {"fields": ["ts_code"], "items": list(items)}
    }).encode()
    result._content_consumed = True
    return result


def test_query_preserves_wire_contract_without_token_cache(monkeypatch):
    calls = []
    def post(url, **kwargs):
        calls.append((url, kwargs))
        return response([["000001.SZ"]])
    monkeypatch.setattr(requests, "post", post)
    frame = tushare_client.query_tushare_df(
        "daily", params={"ts_code": "000001.SZ"}, fields="ts_code")
    assert frame["ts_code"].tolist() == ["000001.SZ"]
    assert calls == [("https://proxy.example/daily", {
        "json": {"api_name": "daily", "token": "proxy-token",
                 "params": {"ts_code": "000001.SZ"}, "fields": "ts_code"},
        "timeout": 17})]


def test_valid_empty_primary_does_not_probe_other_channels(monkeypatch):
    monkeypatch.setenv("TUSHARE_OFFICIAL_TOKEN", "official-token")
    replies = iter([response(), response([["000001.SZ"]])])
    calls = []
    def post(url, **kwargs):
        calls.append((url, kwargs["json"]["token"]))
        return next(replies)
    monkeypatch.setattr(requests, "post", post)
    assert tushare_client.query_tushare_df("daily").empty
    assert calls == [("https://proxy.example/daily", "proxy-token")]


def test_failed_primary_failed_secondary_remains_failure(monkeypatch):
    monkeypatch.setenv("TUSHARE_OFFICIAL_TOKEN", "official-token")
    replies = iter([response(status=503), response(status=401)])
    monkeypatch.setattr(requests, "post", lambda *a, **kw: next(replies))
    with pytest.raises(RuntimeError, match="HTTP 401") as error:
        tushare_client.query_tushare_df("daily")
    assert not isinstance(error.value, tushare_client.TushareNoDataError)


def test_no_secondary_request_without_its_own_token(monkeypatch):
    calls = []
    def post(*args, **kwargs):
        calls.append(args)
        return response()
    monkeypatch.setattr(requests, "post", post)
    assert tushare_client.query_tushare_df("daily").empty
    assert len(calls) == 1


def test_settings_keep_credentials_separate(monkeypatch):
    monkeypatch.setenv("TUSHARE_OFFICIAL_TOKEN", "official-token")
    settings = tushare_client.tushare_settings()
    assert settings["token"] == "legacy-token"
    assert settings["proxy_token"] == "proxy-token"
    assert settings["official_token"] == "official-token"


def test_settings_never_send_proxy_token_as_official(monkeypatch):
    monkeypatch.delenv("TUSHARE_PROXY_TOKEN")
    settings = tushare_client.tushare_settings()
    assert settings["proxy_token"] == "legacy-token"
    assert settings["official_token"] == ""


@pytest.mark.parametrize("payload", [
    [], {}, {"code": 0}, {"code": 0, "data": {"fields": [], "items": None}},
    {"code": 0, "data": {"fields": ["id"], "items": [[1, 2]]}},
])
def test_invalid_success_envelope_is_not_empty_data(monkeypatch, payload):
    monkeypatch.setattr(requests, "post", lambda *a, **kw: response(payload=payload))
    with pytest.raises(RuntimeError, match="invalid"):
        tushare_client.query_tushare_df("daily")


def test_provider_error_redacts_credentials(monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *a, **kw: response(
        payload={"code": -1, "msg": "proxy-token rejected"}))
    with pytest.raises(RuntimeError, match="REDACTED") as error:
        tushare_client.query_tushare_df("daily")
    assert "proxy-token" not in str(error.value)


def test_redact_tushare_error_hides_all_role_tokens(monkeypatch):
    monkeypatch.setenv("TUSHARE_OFFICIAL_TOKEN", "official-token")
    message = tushare_client.redact_tushare_error(
        "legacy-token/proxy-token/official-token permission denied")
    assert message.count("[REDACTED]") == 3


def test_paginated_query_reads_until_short_page_and_deduplicates(monkeypatch):
    calls = []
    pages = {
        0: pd.DataFrame([{"id": 1}, {"id": 2}]),
        2: pd.DataFrame([{"id": 2}, {"id": 3}]),
        4: pd.DataFrame([{"id": 4}]),
        5: pd.DataFrame(),
    }

    def fake_query(api_name, *, params=None, fields="", route=None):
        calls.append((api_name, dict(params or {}), fields))
        return pages[int(params["offset"])]

    monkeypatch.setattr(tushare_client, "_query_route", fake_query)

    frame = tushare_client.query_tushare_df_paginated(
        "index_weight",
        params={"index_code": "000985.CSI"},
        fields="id",
        page_size=2,
        dedupe_keys=("id",),
        strict_complete=True,
    )

    assert frame["id"].tolist() == [1, 2, 3, 4]
    assert [call[1]["offset"] for call in calls] == [0, 2, 4, 5]
    assert all(call[1]["limit"] == 2 for call in calls)


def test_paginated_query_strict_mode_rejects_page_cap(monkeypatch):
    def fake_query(api_name, *, params=None, fields="", route=None):
        return pd.DataFrame([{"id": int(params["offset"])}])

    monkeypatch.setattr(tushare_client, "_query_route", fake_query)

    try:
        tushare_client.query_tushare_df_paginated(
            "index_weight",
            page_size=1,
            max_pages=2,
            strict_complete=True,
        )
    except RuntimeError as exc:
        assert "pagination incomplete" in str(exc)
    else:
        raise AssertionError("strict pagination should reject a capped result")
