from pathlib import Path
from types import ModuleType, SimpleNamespace
from types import SimpleNamespace

import pandas as pd
from fastapi.testclient import TestClient

from app.db import connection
from app.main import app
from app.market_universe.sector_sources import audit_akshare_sector_membership_source


def _fake_akshare(monkeypatch, *, members=None, names=None):
    import sys

    fake = SimpleNamespace(
        stock_board_concept_name_em=lambda: pd.DataFrame(names or [{"板块名称": "AI Hardware"}]),
        stock_board_concept_cons_em=lambda symbol: pd.DataFrame(
            members or [{"代码": "000001", "名称": "Ping An Bank"}]
        ),
        stock_board_industry_name_em=lambda: pd.DataFrame(names or [{"板块名称": "Solar PV"}]),
        stock_board_industry_cons_em=lambda symbol: pd.DataFrame(
            members or [{"代码": "600519", "名称": "Kweichow Moutai"}]
        ),
    )
    monkeypatch.setitem(sys.modules, "akshare", fake)


def test_sector_source_audit_passed_sample_does_not_write(monkeypatch):
    _fake_akshare(monkeypatch)

    result = audit_akshare_sector_membership_source(sector_type="concept", sample_limit=1)

    assert result["status"] == "passed"
    assert result["usable_row_count"] == 1
    assert result["sample"][0]["stock_code"] == "000001"
    assert result["writes_performed"] is False


def test_sector_source_audit_fails_when_code_is_missing(monkeypatch):
    _fake_akshare(monkeypatch, members=[{"名称": "No Code"}])

    result = audit_akshare_sector_membership_source(
        sector_type="concept", sector_name="AI Hardware"
    )

    assert result["status"] == "failed"
    assert result["error_type"] == "missing_stock_code"
    assert result["writes_performed"] is False


def test_sector_source_audit_api_is_read_only(monkeypatch, tmp_path: Path):
    _fake_akshare(monkeypatch)
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "sector_audit.db")
    client = TestClient(app)

    response = client.post(
        "/api/v2/universe/sectors/source-audit",
        json={"sector_type": "industry", "sector_name": "Solar PV", "sample_limit": 1},
    )
    history = client.get("/api/v2/universe/sectors/source-audit?adapter_id=akshare_eastmoney&status=passed")

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "passed"
    assert response.json()["data"]["writes_performed"] is False
    assert response.json()["data"]["audit_id"]
    assert response.json()["data"]["adapter_id"] == "akshare_eastmoney"
    assert response.json()["data"]["requested_at"] <= response.json()["data"]["completed_at"]
    assert history.json()["data"]["audits"][0]["audit_id"] == response.json()["data"]["audit_id"]
    assert history.json()["data"]["audits"][0]["writes_performed"] is False


def test_choice_sector_catalog_lookup_returns_canonical_name():
    client = TestClient(app)

    response = client.get(
        "/api/v2/universe/sectors/choice-catalog",
        params={"sector_type": "industry", "sector_code": "004001"},
    )

    assert response.status_code == 200
    assert response.json()["data"]["sector"] == {
        "board_code": "004001",
        "board_name": "农林牧渔",
        "kind": "industry_l1",
        "level": 1,
        "parent_code": None,
    }

def test_tushare_sector_source_normalizes_named_members(monkeypatch):
    import app.market_universe.sector_sources as sector_sources

    def fake_post(api_name, params, fields):
        if api_name == "ths_index":
            assert params == {"type": "N"}
            return {"fields": ["ts_code", "name"], "items": [["885800.TI", "AI Hardware"]]}
        assert api_name == "ths_member"
        assert params == {"ts_code": "885800.TI"}
        return {"fields": ["con_code", "con_name", "in_date"], "items": [["000001.SZ", "Ping An Bank", "20260801"]]}

    monkeypatch.setattr(sector_sources, "_post_tushare", fake_post)

    result = sector_sources.audit_sector_membership_source(
        source_id="tushare/ths_member",
        sector_type="concept",
        sector_name="AI Hardware",
        sample_limit=1,
    )

    assert result["status"] == "passed"
    assert result["sector_code"] == "885800.TI"
    assert result["sample"][0]["stock_code"] == "000001.SZ"
    assert result["sample"][0]["stock_name"] == "Ping An Bank"
    assert result["latest_date"] == "20260801"
    assert result["writes_performed"] is False


def test_choice_sector_source_audit_is_read_only_and_reports_mapping(monkeypatch, tmp_path: Path):
    import app.market_universe.choice_sector_import as choice_import
    import app.market_universe.sector_sources as sector_sources

    sdk_root = tmp_path / "choice-sdk"
    sdk_root.mkdir()
    (sdk_root / "EmQuantAPI.py").write_text("", encoding="ascii")

    class FakeChoiceClient:
        def __init__(self):
            self.stopped = False

        def start(self, options):
            assert "ForceLogin=1" in options
            return SimpleNamespace(ErrorCode=0, ErrorMsg="success")

        def sector(self, code, trade_date, options):
            assert (code, trade_date, options) == ("004001", "2026-09-07", "Ispandas=0")
            return SimpleNamespace(
                ErrorCode=0,
                ErrorMsg="success",
                Data=["000001", "Ping An Bank", "600519", "Kweichow Moutai", "200505", "B Share"],
            )

        def stop(self):
            self.stopped = True

    fake_client = FakeChoiceClient()
    fake_module = ModuleType("EmQuantAPI")
    fake_module.c = fake_client
    monkeypatch.setitem(__import__("sys").modules, "EmQuantAPI", fake_module)
    monkeypatch.setenv("CHOICE_QUANTAPI_PYTHON3", str(sdk_root))
    monkeypatch.setattr(
        choice_import,
        "load_stock_master",
        lambda: {
            "000001": {"stock_code": "000001", "canonical_name": "Ping An Bank"},
            "600519": {"stock_code": "600519", "canonical_name": "Kweichow Moutai"},
        },
    )

    result = sector_sources.audit_sector_membership_source(
        source_id="choice/sector",
        sector_type="industry",
        sector_name="农林牧渔",
        sector_code="004001",
        as_of_date="2026-09-07",
        sample_limit=2,
    )

    assert result["status"] == "passed"
    assert result["adapter_id"] == "choice/sector"
    assert result["row_count"] == 3
    assert result["usable_row_count"] == 2
    assert result["capabilities"]["stock_master_match_rate"] == 1.0
    assert result["capabilities"]["board_daily_quote_supported"] is False
    assert len(result["sample"]) == 2
    assert result["writes_performed"] is False
    assert fake_client.stopped is True


def test_choice_sector_source_requires_code_and_sdk(monkeypatch, tmp_path: Path):
    import app.market_universe.sector_sources as sector_sources

    missing_code = sector_sources.audit_sector_membership_source(
        source_id="choice/sector",
        sector_type="concept",
        sector_name="AI Hardware",
        as_of_date="2026-09-07",
    )
    assert missing_code["status"] == "failed"
    assert missing_code["error_type"] == "sector_code_required"

    monkeypatch.setenv("CHOICE_QUANTAPI_PYTHON3", str(tmp_path / "missing-choice-sdk"))
    missing_sdk = sector_sources.audit_sector_membership_source(
        source_id="choice/sector",
        sector_type="concept",
        sector_code="007068",
        as_of_date="2026-09-07",
    )
    assert missing_sdk["status"] == "failed"
    assert missing_sdk["error_type"] == "RuntimeError"


def test_unknown_sector_source_is_explicitly_failed():
    import app.market_universe.sector_sources as sector_sources

    result = sector_sources.audit_sector_membership_source(
        source_id="unknown/provider",
        sector_type="industry",
        sector_name="Solar PV",
    )

    assert result["status"] == "failed"
    assert result["error_type"] == "unsupported_source"
    assert result["writes_performed"] is False


def test_index_member_all_audit_requires_closed_intervals_and_honored_filter(monkeypatch):
    import app.market_universe.sector_sources as sector_sources

    rows = pd.DataFrame(
        [
            {
                "l1_code": "801080.SI",
                "l1_name": "电子",
                "l2_code": "801084.SI",
                "l2_name": "光学光电子",
                "l3_code": "850831.SI",
                "l3_name": "面板",
                "ts_code": "000001.SZ",
                "name": "Ping An Bank",
                "in_date": "20000101",
                "out_date": None,
                "is_new": "Y",
            }
        ]
    )

    def fake_query(api_name, *, params=None, fields=""):
        assert api_name == "index_member_all"
        assert fields == ""
        return rows

    monkeypatch.setattr(sector_sources, "query_tushare_df", fake_query)
    result = sector_sources.audit_sector_membership_source(
        source_id="tushare/index_member_all",
        sector_type="industry",
        sector_name="电子",
        sample_limit=1,
    )

    assert result["status"] == "degraded"
    assert result["capabilities"]["historical_interval_ready"] is False
    assert "closed_intervals_incomplete" in result["capabilities"]["blockers"]
    assert "sector_filter_not_honored" in result["capabilities"]["blockers"]
    assert result["writes_performed"] is False


def test_index_member_all_audit_rejects_concept_scope():
    import app.market_universe.sector_sources as sector_sources

    result = sector_sources.audit_sector_membership_source(
        source_id="tushare/index_member_all",
        sector_type="concept",
        sector_name="AI Hardware",
    )

    assert result["status"] == "failed"
    assert result["error_type"] == "unsupported_sector_type"

